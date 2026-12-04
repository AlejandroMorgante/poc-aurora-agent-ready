import os
import subprocess
import json

from aws_cli import REGION, aws


def main():
    model = json.loads(
        subprocess.check_output(
            ["aws", "rds", "create-integration", "--generate-cli-skeleton", "input"],
            text=True,
            timeout=300,
        )
    )
    if "DataRules" not in model:
        raise SystemExit(
            "Install an AWS CLI release with RDS CreateIntegration.DataRules support."
        )
    account = aws("sts", "get-caller-identity")["Account"]
    catalog = aws("glue", "get-catalog", "--catalog-id", f"{account}:s3tablescatalog")[
        "Catalog"
    ]
    bucket_prefix = f"arn:aws:s3tables:{REGION}:{account}:bucket/"
    registrations = {
        bucket_prefix + name
        for name in ("*", "aurora-agent-ready-raw", "aurora-agent-ready-analytics")
    }
    resources = aws("lakeformation", "list-resources")["ResourceInfoList"]
    uses_iam_defaults = all(
        any(
            entry["Principal"]["DataLakePrincipalIdentifier"]
            == "IAM_ALLOWED_PRINCIPALS"
            and "ALL" in entry["Permissions"]
            for entry in catalog.get(setting, [])
        )
        for setting in (
            "CreateDatabaseDefaultPermissions",
            "CreateTableDefaultPermissions",
        )
    )
    if not uses_iam_defaults or any(
        item["ResourceArn"] in registrations for item in resources
    ):
        raise SystemExit(
            f"Athena DuckDB requires IAM access control for s3tablescatalog in {REGION}. "
            "Verify the regional integration with the account owner before deploying."
        )

    # Include implicit associations with the main VPC route table.
    if selected := os.environ.get("CHECK_NETWORK_SUBNETS"):
        subnet_ids = json.loads(selected)
        subnets = aws("ec2", "describe-subnets", "--subnet-ids", *subnet_ids)["Subnets"]
        vpcs = {subnet["VpcId"] for subnet in subnets}
        if len(vpcs) != 1 or len({s["AvailabilityZone"] for s in subnets}) < 2:
            raise SystemExit("Select subnets within one VPC spanning at least two AZs.")
        vpc_filter = f"Name=vpc-id,Values={vpcs.pop()}"
        tables = aws("ec2", "describe-route-tables", "--filters", vpc_filter)[
            "RouteTables"
        ]
        endpoints = aws(
            "ec2",
            "describe-vpc-endpoints",
            "--filters",
            vpc_filter,
            f"Name=service-name,Values=com.amazonaws.{REGION}.s3",
        )["VpcEndpoints"]
        s3_routes = {
            table
            for endpoint in endpoints
            if endpoint["State"] == "available"
            and endpoint["VpcEndpointType"] == "Gateway"
            for table in endpoint["RouteTableIds"]
        }
        for subnet in subnet_ids:
            explicit = [
                table
                for table in tables
                if any(a.get("SubnetId") == subnet for a in table["Associations"])
            ]
            matches = explicit or [
                table
                for table in tables
                if any(a.get("Main") for a in table["Associations"])
            ]
            if len(matches) != 1:
                raise SystemExit(
                    f"Cannot resolve the effective route table for {subnet}"
                )
            table = matches[0]
            nat = any(
                route.get("State") == "active"
                and route.get("NatGatewayId")
                and route.get("DestinationCidrBlock") == "0.0.0.0/0"
                for route in table["Routes"]
            )
            if table["RouteTableId"] not in s3_routes and not nat:
                raise SystemExit(
                    f"{subnet} ({table['RouteTableId']}) needs an S3 gateway endpoint or an active default NAT route"
                )


if __name__ == "__main__":
    main()
