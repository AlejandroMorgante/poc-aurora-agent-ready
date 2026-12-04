"""Run sequentially against the dedicated demo tables."""

from functools import cache
from dataclasses import dataclass
import os
import re
from pathlib import Path
import subprocess
import sys
import secrets
import json
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from aws_cli import REGION, aws, wait_for
from data_api import Database

root = Path(__file__).resolve().parents[1]


@dataclass
class Settings:
    cluster: str
    database: Database
    lake: str
    raw: str
    workgroup: str
    control: str

    @property
    def catalog(self):
        return "s3tablescatalog/" + self.lake.split("/")[-1]

    @property
    def raw_catalog(self):
        return "s3tablescatalog/" + self.raw.split("/")[-1]


@cache
def settings():
    result = subprocess.check_output(
        ["terraform", "-chdir=infra", "output", "-json"], cwd=root, text=True
    )
    values = {name: entry["value"] for name, entry in json.loads(result).items()}
    return Settings(
        cluster=values["cluster_arn"],
        database=Database(values["cluster_arn"], values["db_secret_arn"]),
        lake=values["lake"],
        raw=values["raw"],
        workgroup=values["workgroup"],
        control=values["control_workgroup"],
    )


def query(sql, group=None, athena_database="silver", query_catalog=None):
    query_id = aws(
        "athena",
        "start-query-execution",
        "--work-group",
        group or settings().workgroup,
        "--query-execution-context",
        f"Catalog={query_catalog or settings().catalog},Database={athena_database}",
        "--query-string",
        sql,
    )["QueryExecutionId"]

    def finished():
        execution = aws(
            "athena", "get-query-execution", "--query-execution-id", query_id
        )
        status = execution["QueryExecution"]["Status"]
        if status["State"] in {"FAILED", "CANCELLED"}:
            raise RuntimeError(f"{query_id}: {status}")
        return status["State"] == "SUCCEEDED"

    wait_for(finished, f"Athena query {query_id}", interval=2)
    return query_id


def verify(expected, sale_count=2):
    result = settings().database.execute(
        "SELECT sale_count, net_amount FROM gold.daily_sales WHERE sold_on = DATE '2026-12-01'"
    )["records"]
    if (
        len(result) != 1
        or result[0][0]["longValue"] != sale_count
        or Decimal(result[0][1]["stringValue"]) != expected
    ):
        raise ValueError(
            f"Expected {sale_count} sales totaling {expected}, got {result!r}"
        )
    print(f"PostgreSQL gold.daily_sales: {sale_count} sales totaling {expected}")


def rows(sql, group=None, athena_database="bronze_shop", query_catalog=None):
    qid = query(sql, group, athena_database, query_catalog or settings().raw_catalog)
    result = aws("athena", "get-query-results", "--query-execution-id", qid)
    return [
        [v.get("VarCharValue") for v in row["Data"]]
        for row in result["ResultSet"]["Rows"][1:]
    ]


def table_ready():
    integrations = aws("rds", "describe-integrations")["Integrations"]
    config = settings()
    matches = [
        item
        for item in integrations
        if item["SourceArn"] == config.cluster
        and item["TargetArn"] == config.raw
        and item["Status"] != "deleting"
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected one non-deleting RDS integration from {config.cluster} to {config.raw}, found {len(matches)}"
        )
    (item,) = matches
    uid = UUID(item["IntegrationArn"].rsplit(":", 1)[-1])
    name = "integration_table_status_" + str(uid).replace("-", "_")
    listed = aws("s3tables", "list-tables", "--table-bucket-arn", config.raw)["tables"]
    if not any(
        t["name"] == name and t["namespace"] == ["integrations_metadata"]
        for t in listed
    ):
        return False
    result = rows(
        f'SELECT target_table_current_state, status_reason, status_detail FROM "{name}" '
        "WHERE source_table_name = 'shop.public.sales' ORDER BY last_modified_time DESC LIMIT 1",
        settings().control,
        "integrations_metadata",
    )
    if result and result[0][0] == "FAILED":
        raise RuntimeError(f"Replication of shop.public.sales failed: {result[0]}")
    return result and result[0][0] == "SYNCED"


def check_snapshot(marker, expected, sale_count, record):
    args = [
        "s3tables",
        "get-table-metadata-location",
        "--table-bucket-arn",
        settings().raw,
        "--namespace",
        "bronze_shop",
        "--name",
        "public_sales",
    ]
    location = aws(*args)["metadataLocation"]
    record.update(
        metadataLocation=location, v3=None, duckdb=None, equality_delete_files=None
    )
    sql = f"""SELECT count(CASE WHEN sale_id = {marker} THEN 1 END),
        count(CASE WHEN sale_id > 0 THEN 1 END),
        count(DISTINCT CASE WHEN sale_id > 0 THEN sale_id END),
        sum(CASE WHEN sale_id > 0 THEN quantity * unit_price ELSE 0 END)
        FROM public_sales"""
    # Read the control first so a preview-engine failure has a reference result.
    (baseline,) = rows(sql, settings().control)
    record["v3"] = baseline
    if int(baseline[0]) == 0:
        return False
    expected_row = (1, sale_count, sale_count, Decimal(expected))

    def normalized(row):
        return tuple(map(int, row[:3])) + (Decimal(row[3]),)

    if normalized(baseline) != expected_row:
        raise ValueError(
            f"Engine v3 saw the committed marker but returned {baseline}; expected {expected_row}"
        )
    (files,) = rows(
        "SELECT count(*) FROM iceberg_files('bronze_shop.public_sales') WHERE content = 2"
    )
    print(
        f"Bronze metadata {location}, live equality-delete files: {files[0]}",
        flush=True,
    )
    record["equality_delete_files"] = int(files[0])
    (observed,) = rows(sql)
    record["duckdb"] = observed
    if aws(*args)["metadataLocation"] != location:
        return False  # Compaction or replication committed while comparing the two engines.
    if normalized(observed) != expected_row:
        raise ValueError(
            f"DuckDB disagrees with engine v3 on {location}: DuckDB={observed}, v3={baseline}"
        )
    verdict = (
        "observed in this snapshot"
        if int(files[0])
        else "inconclusive (no live equality-delete files)"
    )
    print(f"CDC rows match; equality-delete coverage: {verdict}")
    record["snapshot_verdict"] = verdict
    return True


def refresh(expected, sale_count):
    for layer, name, schema in [
        ("silver", "sales", "sale_id BIGINT, sold_on DATE, net_amount DECIMAL(18,2)"),
        (
            "gold",
            "daily_sales",
            "sold_on DATE, sale_count BIGINT, net_amount DECIMAL(18,2)",
        ),
    ]:
        table = f"{layer}.{name}"
        query(
            f"CREATE TABLE IF NOT EXISTS {table} ({schema}) WITH (type='ICEBERG', 'format-version'='2')"
        )
        properties = rows(
            f"SELECT value FROM iceberg_table_properties('{table}') WHERE key='format-version'",
            settings().workgroup,
            layer,
            settings().catalog,
        )
        if not properties:
            # Iceberg stores format-version at the top level of metadata JSON.
            from pyiceberg.catalog import load_catalog

            endpoint = os.environ.get(
                "AWS_ENDPOINT_URL", f"https://s3tables.{REGION}.amazonaws.com"
            )
            rest = load_catalog(
                "analytics",
                **{
                    "type": "rest",
                    "warehouse": settings().lake,
                    "uri": endpoint + "/iceberg",
                    "rest.sigv4-enabled": "true",
                    "rest.signing-name": "s3tables",
                    "rest.signing-region": REGION,
                },
            )
            properties = [[str(rest.load_table((layer, name)).metadata.format_version)]]
        if properties != [["2"]]:
            raise ValueError(f"{table} requires Iceberg v2; got {properties}")
        query(f"DELETE FROM {table}")
        select = (
            (root / "sql" / "athena" / layer / f"{name}.sql")
            .read_text()
            .format(raw_catalog=settings().raw_catalog)
        )
        query(f"INSERT INTO {table} {select}")
        rows(
            f"SELECT count(*) FROM {table}",
            settings().control,
            layer,
            settings().catalog,
        )
    arn = aws(
        "s3tables",
        "get-table",
        "--table-bucket-arn",
        settings().lake,
        "--namespace",
        "gold",
        "--name",
        "daily_sales",
    )["tableARN"]
    if not re.fullmatch(
        r"arn:aws:s3tables:[a-z0-9-]+:[0-9]{12}:bucket/[a-z0-9-]+/table/[a-zA-Z0-9-]+",
        arn,
    ):
        raise ValueError(f"Unexpected S3 Tables ARN: {arn!r}")
    literal = "'" + arn.replace("'", "''") + "'"
    ddl = (
        (root / "sql/postgres/expose_daily_sales.sql")
        .read_text()
        .replace("{gold_arn}", literal)
    )
    settings().database.transaction(
        [statement.strip() for statement in ddl.split(";") if statement.strip()]
    )
    verify(expected, sale_count)


def run():
    settings().database.execute((root / "sql/postgres/create_sales.sql").read_text())
    evidence = []
    directory = Path(os.environ.get("EVIDENCE_DIR", root / "evidence")) / datetime.now(
        timezone.utc
    ).strftime("%Y%m%dT%H%M%S%fZ")
    directory.mkdir(parents=True)
    for name, mutation, expected, count in [
        ("seed", (root / "sql/postgres/seed_sales.sql").read_text(), 100, 2),
        ("update", "UPDATE public.sales SET unit_price=80 WHERE sale_id=2", 110, 2),
        ("delete", "DELETE FROM public.sales WHERE sale_id=1", 80, 1),
        (
            "reinsert",
            "INSERT INTO public.sales VALUES (1, DATE '2026-12-01', 2, 15)",
            110,
            2,
        ),
    ]:
        marker = -1 - secrets.randbits(60)
        settings().database.transaction(
            [
                mutation,
                f"INSERT INTO public.sales VALUES ({marker}, DATE '2000-01-01', 1, 0)",
            ]
        )
        record = {
            "mutation": name,
            "marker": marker,
            "metadataLocation": None,
            "equality_delete_files": None,
            "v3": None,
            "duckdb": None,
            "snapshot_verdict": None,
            "step_status": "pending",
            "error": None,
        }
        evidence.append(record)
        try:
            wait_for(table_ready, "shop.public.sales has not synced")
            wait_for(
                lambda: check_snapshot(marker, expected, count, record),
                f"Waiting for sale marker {marker}",
            )
            refresh(expected, count)
            record["step_status"] = "ok"
        except Exception as exc:
            record.update(step_status="failed", error=str(exc))
            raise
        finally:
            path = directory / "evidence.json"
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(evidence, indent=2) + "\n")
            temporary.replace(path)
            checked = [
                step for step in evidence if step["snapshot_verdict"] is not None
            ]
            observed = sum(
                step["snapshot_verdict"] == "observed in this snapshot"
                for step in checked
            )
            print(
                f"Live equality-delete files observed in {observed}/{len(checked)} checked snapshots. Evidence: {path}"
            )


if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        verify(110)
    else:
        run()
