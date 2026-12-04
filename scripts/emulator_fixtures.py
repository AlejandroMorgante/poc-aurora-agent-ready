"""Initialize shared account prerequisites in a disposable AWS Emulator instance."""

import json
import os

from aws_cli import REGION, aws


def initialize(account):
    if os.environ.get("AWS_ENDPOINT_URL") != "https://127.0.0.1:9297":
        raise ValueError("Fixtures require the local AWS Emulator endpoint")
    # Stand in for the account's existing encryption key before recording baseline.
    alias = "alias/aurora-emulator-fixture"
    aliases = aws("kms", "list-aliases")["Aliases"]
    key_id = next(
        (a.get("TargetKeyId") for a in aliases if a["AliasName"] == alias), None
    )
    if not key_id:
        key_id = aws(
            "kms", "create-key", "--description", "Emulator-only shared prerequisite"
        )["KeyMetadata"]["KeyId"]
        aws("kms", "create-alias", "--alias-name", alias, "--target-key-id", key_id)
    arn = aws("kms", "describe-key", "--key-id", key_id)["KeyMetadata"]["Arn"]
    os.environ["TF_VAR_existing_keys"] = json.dumps({"rds": arn, "secretsmanager": arn})
    catalogs = aws("glue", "get-catalogs").get("CatalogList", [])
    if not any(item["CatalogId"] == f"{account}:s3tablescatalog" for item in catalogs):
        defaults = [
            {
                "Principal": {"DataLakePrincipalIdentifier": "IAM_ALLOWED_PRINCIPALS"},
                "Permissions": ["ALL"],
            }
        ]
        catalog = {
            "FederatedCatalog": {
                "Identifier": f"arn:aws:s3tables:{REGION}:{account}:bucket/*",
                "ConnectionName": "aws:s3tables",
            },
            "CreateDatabaseDefaultPermissions": defaults,
            "CreateTableDefaultPermissions": defaults,
        }
        aws(
            "glue",
            "create-catalog",
            "--name",
            "s3tablescatalog",
            "--catalog-input",
            json.dumps(catalog),
        )
    roles = aws("iam", "list-roles", "--query", "Roles[].RoleName")
    if "AWSServiceRoleForRDS" not in roles:
        aws(
            "iam",
            "create-service-linked-role",
            "--aws-service-name",
            "rds.amazonaws.com",
        )
    if "AWSServiceRoleForAmazonAthena" not in roles:
        # The emulator does not implement Athena's service-linked role. This fixture represents
        # the shared role in the baseline and grants no permissions.
        trust = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "ops.athena.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
        aws(
            "iam",
            "create-role",
            "--role-name",
            "AWSServiceRoleForAmazonAthena",
            "--path",
            "/aws-service-role/ops.athena.amazonaws.com/",
            "--description",
            "Emulator-only lookup fixture",
            "--assume-role-policy-document",
            json.dumps(trust),
        )
