"""Inventory persistent resource identities in a dedicated, idle emulator."""

from aws_cli import aws


def inventory():
    calls = {
        "clusters": ("rds describe-db-clusters", "DBClusters[].DBClusterArn"),
        "instances": ("rds describe-db-instances", "DBInstances[].DBInstanceArn"),
        "snapshots": (
            "rds describe-db-cluster-snapshots",
            "DBClusterSnapshots[].DBClusterSnapshotArn",
        ),
        "backups": (
            "rds describe-db-cluster-automated-backups",
            "DBClusterAutomatedBackups[].DbClusterResourceId",
        ),
        "parameter_groups": (
            "rds describe-db-cluster-parameter-groups",
            "DBClusterParameterGroups[].DBClusterParameterGroupName",
        ),
        "subnet_groups": (
            "rds describe-db-subnet-groups",
            "DBSubnetGroups[].DBSubnetGroupName",
        ),
        "integrations": ("rds describe-integrations", "Integrations[].IntegrationArn"),
        "security_groups": ("ec2 describe-security-groups", "SecurityGroups[].GroupId"),
        "vpc_endpoints": ("ec2 describe-vpc-endpoints", "VpcEndpoints[].VpcEndpointId"),
        "interfaces": (
            "ec2 describe-network-interfaces",
            "NetworkInterfaces[].NetworkInterfaceId",
        ),
        "roles": ("iam list-roles", "Roles[].Arn"),
        "buckets": ("s3api list-buckets", "Buckets[].Name"),
        "table_buckets": ("s3tables list-table-buckets", "tableBuckets[].arn"),
        "workgroups": ("athena list-work-groups", "WorkGroups[].Name"),
        "secrets": (
            "secretsmanager list-secrets --include-planned-deletion",
            "SecretList[].ARN",
        ),
        "logs": ("logs describe-log-groups", "logGroups[].logGroupName"),
        "kms_keys": ("kms list-keys", "Keys[].KeyArn"),
    }
    result = {}
    for label, (command, query) in calls.items():
        values = aws(*command.split(), "--query", query)
        if not isinstance(values, list):
            raise ValueError(f"Unexpected inventory response for {label}: {values!r}")
        result[label] = sorted(values)
    return result
