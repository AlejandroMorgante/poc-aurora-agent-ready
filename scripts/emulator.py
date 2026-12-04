"""Run only against a loopback AWS Emulator, using its own state and credentials."""

from aws_cli import REGION
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    config = Path(
        os.environ.get("EMULATOR_CONFIG_DIR", Path.home() / ".aws/emulator/9297")
    )
    if not all(
        (config / name).is_file() for name in ("config", "emulator_credentials")
    ):
        raise SystemExit(
            f"AWS Emulator configuration missing at {config}. Start the official emulator first."
        )

    # Discard profile, endpoint overrides, web identity, and host AWS credentials.
    for key in list(os.environ):
        if key.startswith(("AWS_", "TF_")) and key not in {
            "TF_VAR_subnet_ids",
            "TF_VAR_client_cidr",
            "TF_CLI_CONFIG_FILE",
        }:
            del os.environ[key]
    endpoint = "https://127.0.0.1:9297"
    os.environ.update(
        AWS_ENDPOINT_URL=endpoint,
        AWS_CONFIG_FILE=str(config / "config"),
        AWS_SHARED_CREDENTIALS_FILE=str(config / "emulator_credentials"),
        AWS_REGION=REGION,
        AWS_EC2_METADATA_DISABLED="true",
        AWS_DISABLE_HOST_PREFIX_INJECTION="true",
        TF_INPUT="0",
    )
    if model := os.environ.get("EMULATOR_ATHENA_MODEL_DIR"):
        os.environ["AWS_DATA_PATH"] = model
    from inventory import inventory
    from aws_cli import aws, wait_for
    import json

    from emulator_fixtures import initialize

    initialize(aws("sts", "get-caller-identity")["Account"])
    if "TF_VAR_subnet_ids" not in os.environ:
        subnets = aws(
            "ec2", "describe-subnets", "--filters", "Name=default-for-az,Values=true"
        )["Subnets"]
        zones = {item["AvailabilityZone"]: item["SubnetId"] for item in subnets}
        if len(zones) < 2:
            raise SystemExit(
                "Provide TF_VAR_subnet_ids for two emulated subnets in different AZs."
            )
        os.environ["TF_VAR_subnet_ids"] = json.dumps(list(zones.values())[:2])

    run = Path(tempfile.mkdtemp(prefix="aurora-emulator-"))
    shutil.copy(config.parent / "version.txt", run / "emulator-version.txt")
    print(f"Validation directory: {run}", flush=True)
    shutil.copytree(
        root / "scripts", run / "scripts", ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copytree(root / "sql", run / "sql")
    (run / "infra").mkdir()
    for path in (root / "infra").glob("*.tf"):
        shutil.copy(path, run / "infra")
    for name in ["engine-version.txt", "region.txt", "data_rules.json"]:
        shutil.copy(root / "infra" / name, run / "infra")
    lock = root / "infra/.terraform.lock.hcl"
    if lock.exists():
        shutil.copy(lock, run / "infra")
    # Route the provider explicitly as well as the CLI used by provisioners.
    services = [
        "athena",
        "ec2",
        "glue",
        "iam",
        "rds",
        "s3",
        "s3tables",
        "secretsmanager",
        "sts",
    ]
    settings = "\n".join(f'    {service} = "{endpoint}"' for service in services)
    (run / "infra/emulator_override.tf").write_text(
        'provider "aws" {\n  s3_use_path_style = true\n'
        f"  endpoints {{\n{settings}\n  }}\n}}\n"
    )

    def terraform(*args):
        subprocess.run(["terraform", "-chdir=infra", *args], cwd=run, check=True)

    terraform("init")
    terraform("validate")
    subprocess.run(["python3", str(run / "scripts/preflight.py")], check=True)
    before = inventory()
    (run / "before.json").write_text(json.dumps(before, indent=2))
    versions = aws(
        "rds",
        "describe-db-engine-versions",
        "--engine",
        "aurora-postgresql",
        "--query",
        "DBEngineVersions[].EngineVersion",
    )
    engine = (run / "infra/engine-version.txt").read_text().strip()
    partial = engine not in versions
    targets = []
    kinds = ("clusters", "instances", "integrations", "workgroups", "table_buckets")
    if partial:
        print(
            f"Emulator lacks Aurora PostgreSQL {engine}. Testing independent resources.",
            flush=True,
        )
        targets = [
            f"-target={name}"
            for name in (
                "aws_secretsmanager_secret_version.database",
                "aws_db_subnet_group.shop",
                "aws_vpc_endpoint.s3tables",
                "aws_vpc_security_group_ingress_rule.s3tables",
                "aws_iam_role_policy.read_gold",
                "terraform_data.generated_tables",
                "terraform_data.raw_tables",
                "aws_athena_workgroup.models",
                "aws_athena_workgroup.control",
            )
        ]
        kinds = (
            "secrets",
            "subnet_groups",
            "security_groups",
            "vpc_endpoints",
            "roles",
            "workgroups",
            "table_buckets",
        )
    try:
        terraform("apply", "-auto-approve", *targets)
        during = inventory()
        (run / "during.json").write_text(json.dumps(during, indent=2))
        for kind in kinds:
            if not set(during[kind]) - set(before[kind]):
                raise RuntimeError(f"Apply did not expose a new {kind} resource")
        if partial:
            new_buckets = set(during["table_buckets"]) - set(before["table_buckets"])
            (raw,) = [arn for arn in new_buckets if arn.endswith("-raw")]
            (lake,) = [arn for arn in new_buckets if arn.endswith("-analytics")]
            args = ["--table-bucket-arn", raw]
            aws("s3tables", "create-namespace", *args, "--namespace", "bronze_shop")
            for namespace, name in (
                ("bronze_shop", "public_sales"),
                ("silver", "sales"),
                ("gold", "daily_sales"),
            ):
                aws(
                    "s3tables",
                    "create-table",
                    "--table-bucket-arn",
                    raw if namespace == "bronze_shop" else lake,
                    "--namespace",
                    namespace,
                    "--name",
                    name,
                    "--format",
                    "ICEBERG",
                )
            print(
                "Created three empty Iceberg tables to exercise the Terraform destroy hook.",
                flush=True,
            )
        else:
            subprocess.run(["python3", "scripts/demo.py"], cwd=run, check=True)
    finally:
        try:
            terraform("destroy", "-auto-approve")
        finally:

            def secrets_restored():
                values = aws(
                    "secretsmanager",
                    "list-secrets",
                    "--include-planned-deletion",
                    "--query",
                    "SecretList[].ARN",
                )
                return sorted(values) == before["secrets"]

            wait_for(
                secrets_restored,
                "Waiting for forced secret deletion",
                timeout=180,
                interval=3,
            )
            after = inventory()
            (run / "after.json").write_text(json.dumps(after, indent=2))
        if before != after:
            raise RuntimeError(
                f"Inventory changed. Compare before.json and after.json in {run}"
            )
    if partial:
        raise SystemExit(
            "Partial apply and destroy passed. Inventories match. Full Aurora/CDC/SQL validation unavailable."
        )
    print("Emulated apply and destroy passed; inventoried resource IDs match.")


if __name__ == "__main__":
    main()
