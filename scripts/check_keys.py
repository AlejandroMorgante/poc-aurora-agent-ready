"""Check existing encryption keys without materializing unused AWS-managed aliases."""

import json
import os

from aws_cli import aws


def check_keys(keys, allow_first_use=True):
    aliases = {
        a["AliasName"]: a.get("TargetKeyId")
        for a in aws("kms", "list-aliases")["Aliases"]
    }
    for service, arn in keys.items():
        key = arn or aliases.get(f"alias/aws/{service}")
        if not key and allow_first_use:
            print(
                f"First use of alias/aws/{service} may create a permanent AWS-managed key."
            )
            continue
        if not key:
            raise SystemExit(
                f"alias/aws/{service} has no backing key. Supply an existing {service} key ARN in TF_VAR_existing_keys."
            )
        details = aws("kms", "describe-key", "--key-id", key)["KeyMetadata"]
        if (
            details["KeyState"] != "Enabled"
            or details["KeyUsage"] != "ENCRYPT_DECRYPT"
            or details["KeySpec"] != "SYMMETRIC_DEFAULT"
        ):
            raise SystemExit(
                f"The existing {service} key must be enabled for symmetric encryption."
            )


if __name__ == "__main__":
    check_keys(
        json.loads(os.environ["EXISTING_KEYS"]),
        os.environ.get("ALLOW_FIRST_USE_KEYS", "true") == "true",
    )
