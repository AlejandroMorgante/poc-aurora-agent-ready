"""Execute PostgreSQL statements through the RDS Data API."""

import os
import subprocess
import sys
import time

from aws_cli import aws


class Database:
    def __init__(self, cluster, secret):
        self.connection = ["--resource-arn", cluster, "--secret-arn", secret]

    def execute(self, sql, transaction=None, *, capture_errors=False):
        options = ["--transaction-id", transaction] if transaction else []
        return aws(
            "rds-data",
            "execute-statement",
            *self.connection,
            "--database",
            "shop",
            *options,
            "--sql",
            sql,
            capture_errors=capture_errors,
        )

    def transaction(self, statements):
        token = aws(
            "rds-data", "begin-transaction", *self.connection, "--database", "shop"
        )["transactionId"]
        options = [*self.connection, "--transaction-id", token]
        try:
            for sql in statements:
                self.execute(sql, token)
        except Exception:
            try:
                aws("rds-data", "rollback-transaction", *options)
            except Exception as rollback_error:
                print(f"Data API rollback failed: {rollback_error}", file=sys.stderr)
            raise
        aws("rds-data", "commit-transaction", *options)


if __name__ == "__main__":
    database = Database(os.environ["CLUSTER_ARN"], os.environ["SECRET_ARN"])
    for attempt in range(60):
        try:
            response = database.execute("SELECT 1", capture_errors=True)
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr or ""
            if (
                "password authentication failed" in detail.lower()
                or "InvalidSecretException" in detail
            ):
                sys.exit(
                    "Data API rejected the database credential. Check the secret and increment credential_version to synchronize both write-only passwords."
                )
            if not any(
                code in detail
                for code in (
                    "DatabaseUnavailableException",
                    "DatabaseResumingException",
                    "HttpEndpointNotEnabledException",
                    "ServiceUnavailableError",
                    "InternalServerErrorException",
                    "DatabaseConnectionException",
                    "connection refused",
                )
            ):
                sys.exit(f"Data API SELECT 1 failed: {detail.strip()}")
            if attempt == 59:
                sys.exit(
                    f"Data API endpoint or writer remained unavailable: {detail.strip()}"
                )
            time.sleep(10)
            continue
        if not isinstance(response, dict) or response.get("records") != [
            [{"longValue": 1}]
        ]:
            sys.exit("Data API SELECT 1 returned an unexpected response.")
        break
