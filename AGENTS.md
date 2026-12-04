# Working on the sales demo

## Where to make changes

- `infra/` defines the Aurora cluster, workgroups, buckets, IAM and teardown hooks. The raw bucket belongs to replication. Silver and gold share the analytics bucket.
- `infra/data_rules.json` selects the tables for replication. The pinned Terraform provider lacks the preview DataRules argument. `scripts/integration.py` applies those rules with the AWS CLI. Preserve their order. Changing them can trigger a full sync.
- `sql/athena/` contains the silver and gold model queries. `sql/postgres/` contains the source DDL, seed and foreign table definition. `scripts/demo.py` drives the Data API and Athena and checks the results.
- Run `make lint` for Terraform formatting and validation, TFLint with its AWS plugin, Trivy, Ruff and Python unit tests. The [README](README.md) lists the separate deployment and cleanup commands.

## Checking replication and model changes

The demo seeds two sales totaling 100, updates one price (110), deletes one sale (80), and restores it (110). Each mutation and its unique negative sale ID commit together. The marker shows when that transaction has reached bronze. Model SQL excludes negative IDs. Aurora guarantees consistency per replicated table. Check each source table's sync status before testing a model that joins several.

Compare the Athena engine v3 control result with DuckDB at the same Iceberg metadata location. Check the marker, row count, distinct sale IDs and total. A matching result with zero live equality-delete files leaves equality-delete handling unverified. Each run records these checks in `evidence/<run>/evidence.json`.

Both models use Iceberg v2. When the table property is absent, PyIceberg reads the committed metadata through the signed S3 Tables REST endpoint. Refresh uses separate DELETE and INSERT commits so the table ARN stays stable. A reader can see an empty table between commits. Rerun the refresh after an interrupted insert. If gold is dropped and recreated, register its new ARN in the PostgreSQL foreign table. Run one demo at a time.

## Interpreting emulator results

`emulator/run.sh` starts an isolated AWS Emulator and Linux validator. They share a network namespace. The credentials volume, project containers and images are removed on exit. The printed host directory retains the Terraform state and before/during/after inventories. Keep that directory private.

Emulator 1.0.1046 advertises Aurora PostgreSQL through 17.9. Its partial run creates empty Iceberg tables outside Terraform state to test cleanup. A separate 17.9 credential trial verified Data API access and password rotation. Replication, DuckDB equality-delete reads and the Aurora foreign table still need an 18.6 trial. Accepting the DuckDB workgroup setting in the emulator did not establish SQL support. A `SELECT version()` probe failed.

Shared keys, the catalog and roles are seeded before the baseline inventory. The Athena role fixture is an ordinary role because the emulator rejects Athena's service principal. It grants no permissions. The validator uses the Athena service model from AWS CLI 2.36.2 for wire compatibility and AWS CLI 2.43.2 for RDS DataRules. Compare the resource IDs in `scripts/inventory.py`, including secrets pending deletion.

## Account setup and teardown

- The deploying principal needs `iam:CreateServiceLinkedRole` for first use, S3 Tables metadata access, and catalog permissions to read bronze and write silver and gold. The Aurora reader trust policy restricts the source account. Check the real role association context before adding an ARN condition.
- The private writer uses the Data API. Port 5432 has no inbound rule by default. Set `TF_VAR_client_cidr` only for a routed private client. The provisioned writer's local NVMe supports analytical caching.
- To require initialized service keys, set `TF_VAR_allow_first_use_keys=false`. To supply existing customer-managed keys, set `TF_VAR_existing_keys` with the `rds` and `secretsmanager` key ARNs. The services and caller need access under those key policies. With a customer-managed secret key, the Query Editor caller also needs `kms:Decrypt`.
- Terraform writes the generated password to Secrets Manager and reads that committed version for Aurora's write-only password argument. To rotate or replace credentials, increment `credential_version` for both resources and retain it in subsequent inputs. Apply runs a Data API SELECT 1. In Query Editor, adding new credentials creates a secret outside Terraform. Use the stack's existing ARN.
- On cluster replacement or destroy, the hook stops replication, waits for deletion, and clears raw tables and RDS-created metadata. The analytics bucket has its own cleanup hook. The cluster skips the final snapshot and requests deletion of automated backups. Secrets Manager performs forced deletion asynchronously.
- Charges can include the writer, storage and I/O, exports, S3 Tables requests and compaction, Athena queries and the secret. To enable the optional budget, activate the Project cost allocation tag and set `TF_VAR_budget_alert='{"amount":20,"email":"your-alert-address@example.org"}'`. This sends an alert at 80% of the monthly amount. Billing data can lag.

## AWS references

- [Aurora replication tutorial](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/s3tables-integration.tutorial.html) and [integration setup and target permissions](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/zero-etl.setting-up.html#s3tables-integration.setting-up.bucket-policy)
- [Aurora analytical queries](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-analytics-prerequisites.html) and [Athena DuckDB catalog operations](https://docs.aws.amazon.com/athena/latest/ug/duckdb-glue-catalog.html)
- [Query Editor access](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/query-editor.html) and [Secrets Manager deletion](https://docs.aws.amazon.com/secretsmanager/latest/apireference/API_DeleteSecret.html)
- [AWS Service Terms for preview features](https://aws.amazon.com/service-terms/)
