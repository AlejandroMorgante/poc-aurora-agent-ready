"""Manage preview replication and remove generated tables inside this stack's bucket."""

from pathlib import Path
import json
import os
import sys

from aws_cli import aws, wait_for

source = os.environ.get("SOURCE")
target = os.environ["TARGET"]
bucket_args = ["--table-bucket-arn", target]


def integration():
    for item in aws("rds", "describe-integrations")["Integrations"]:
        if (item["SourceArn"], item["TargetArn"]) == (source, target):
            return item
    return None


def create():
    def writer_status():
        cluster = aws("rds", "describe-db-clusters", "--db-cluster-identifier", source)[
            "DBClusters"
        ][0]
        return next(
            member
            for member in cluster["DBClusterMembers"]
            if member["IsClusterWriter"]
        )

    writer = writer_status()
    if writer["DBClusterParameterGroupStatus"] == "pending-reboot":
        identifier = writer["DBInstanceIdentifier"]
        aws("rds", "reboot-db-instance", "--db-instance-identifier", identifier)
        aws(
            "rds",
            "wait",
            "db-instance-available",
            "--db-instance-identifier",
            identifier,
            timeout=1900,  # The RDS waiter can poll for 30 minutes.
        )
    wait_for(
        lambda: writer_status()["DBClusterParameterGroupStatus"] == "in-sync",
        "Waiting for writer parameters",
    )
    rules = json.loads(
        (Path(__file__).resolve().parents[1] / "infra/data_rules.json").read_text()
    )
    item = integration()
    current_rules = (item or {}).get("DataRules")
    if isinstance(current_rules, str):
        current_rules = json.loads(current_rules)
    if not item:
        aws(
            "rds",
            "create-integration",
            "--integration-name",
            "aurora-agent-ready",
            "--source-arn",
            source,
            "--target-arn",
            target,
            "--data-rules",
            json.dumps(rules),
        )

    elif json.dumps(current_rules, sort_keys=True) != json.dumps(rules, sort_keys=True):
        aws(
            "rds",
            "modify-integration",
            "--integration-identifier",
            item["IntegrationArn"],
            "--data-rules",
            json.dumps(rules),
        )

    def active():
        item = integration()
        if item and item["Status"] in {"failed", "needs_attention"}:
            raise RuntimeError(item.get("Errors") or item["Status"])
        return item and item["Status"] == "active"

    wait_for(active, "Waiting for the RDS integration")


def destroy():
    item = integration()
    if item:
        if item["Status"] != "deleting":
            aws(
                "rds",
                "delete-integration",
                "--integration-identifier",
                item["IntegrationArn"],
            )
        wait_for(lambda: integration() is None, "Waiting for replication to stop")
    empty_bucket()  # This hook owns the dedicated raw bucket, including on cluster replacement.


def empty_bucket():
    for entry in aws("s3tables", "list-namespaces", *bucket_args)["namespaces"]:
        (namespace,) = entry["namespace"]
        args = [*bucket_args, "--namespace", namespace]
        for table in aws("s3tables", "list-tables", *args)["tables"]:
            aws("s3tables", "delete-table", *args, "--name", table["name"])
        if namespace not in {"silver", "gold"}:
            aws("s3tables", "delete-namespace", *args)


if __name__ == "__main__":
    {"create": create, "destroy": destroy, "empty-bucket": empty_bucket}[sys.argv[1]]()
