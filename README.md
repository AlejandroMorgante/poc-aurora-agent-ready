# Aurora agent-ready sales demo

Aurora PostgreSQL owns the operational sales records. RDS replicates committed changes into Iceberg in S3 Tables. A DuckDB workgroup in Athena builds the analytical tables. PostgreSQL reads the gold table through the DuckDB engine embedded in Aurora.

| Storage | Table | Grain |
| --- | --- | --- |
| Aurora | `shop.public.sales` | One row per sale |
| S3 Tables | `bronze_shop.public_sales` | Replicated sale |
| S3 Tables | `silver.sales` | Sale with calculated net amount |
| S3 Tables | `gold.daily_sales` | Count and net amount per day |
| Aurora | `gold.daily_sales` | Foreign table referencing the gold Iceberg table by ARN |

## Validate with AWS Emulator first

With Docker Compose available, run:

```sh
make emulator
```

This builds a disposable instance of the [official AWS Emulator](https://docs.aws.amazon.com/emulator/latest/userguide/getting-started-docker.html) and a Linux validator with pinned Terraform and AWS CLI versions. Credentials are generated inside a private Docker volume. Both containers share a network namespace, and the same emulator instance stays running from the initial inventory through the final comparison. The printed host directory retains the evidence. The launcher removes its containers, project images and credentials volume on exit. Docker can retain downloaded layers in its build cache.

The harness isolates Terraform state in a temporary directory, routes AWS API calls to the local endpoint and uses emulator credentials. It checks resource identities before apply and after destroy, including pending secrets, snapshots, roles, buckets and network interfaces. It attempts the SQL demo after apply and runs destroy even after a partial apply or SQL failure. An unsupported service or failed SQL check fails validation. The printed directory contains the state and inventory for diagnosis. Keep the emulator running when inspecting a failure. The emulator needs working RDS, S3 Tables, Athena DuckDB, PostgreSQL resource endpoints and replication behavior to pass the complete exercise.

## Emulator coverage

AWS Emulator 1.0.1046 lists Aurora PostgreSQL through 17.9. It rejects the 18.x parameter group and cannot exercise the required Aurora engine, change replication, equality-delete reads or PostgreSQL foreign tables. When the required engine is missing, the harness exercises the independent Terraform resources, creates empty Iceberg tables under bronze, silver and gold to exercise the cleanup hook, checks the before/during/after inventories and returns a nonzero status to indicate incomplete end-to-end coverage.

The partial run exercises the Terraform-owned secret, including its removal. A separate credential test on an emulated 17.9 writer ran `SELECT 1` through the Data API. PostgreSQL accepted the rotated password and rejected the previous one. The test used a temporary engine override and omitted 18.x analytics parameters. The 18.6 analytics flow still requires a real writer.

The existing encryption key, federated catalog and RDS service-linked role are fixtures created before the disposable emulator records its initial inventory. Its IAM API rejects the Athena service principal `ops.athena.amazonaws.com`; the harness supplies an ordinary role with the expected name, path and trust principal for the shared account baseline. This does not validate real service-linked permissions or Glue federation. The emulator accepts the DuckDB workgroup setting but failed a `SELECT version()` probe. SQL results from this emulator cannot establish DuckDB semantics. Version 2.43.2 of the AWS CLI used a newer Athena wire protocol than this emulator. The validator image includes the Athena service model from AWS CLI 2.36.2 and uses AWS CLI 2.43.2 for RDS DataRules.

## Shared infrastructure

The target is `us-east-1`, Aurora PostgreSQL 18.6, one private `db.r8gd.xlarge` writer, a DuckDB workgroup for models, and an Athena engine v3 workgroup for the read-only control. The raw table bucket is dedicated to RDS replication. Silver and gold live in a separate analytics table bucket. Supply two existing VPC subnets in different availability zones with a path to S3 and S3 Tables. The demo reaches the private writer through the RDS Data API. Port 5432 has no inbound rule unless you set an optional private client CIDR with `TF_VAR_client_cidr`. The reader trust policy restricts the source account. Confirm the role association context in the real trial before adding an ARN condition. Enable the regional S3 Tables analytics integration before deployment. The deploying principal needs `iam:CreateServiceLinkedRole` so RDS and Athena can create their service-linked roles on first use. The caller needs S3 Tables metadata access to compare the current metadata location, plus access to the federated catalog, including read access to bronze and write access to silver and gold. The stack reads these shared prerequisites and creates its own security group, DB subnet group and cluster reader role.

Use the same Python 3.11 environment for the demo and lint:

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

RDS and Secrets Manager initialize their AWS-managed keys on first use by default. Set `TF_VAR_allow_first_use_keys=false` to require initialized keys. To use existing customer-managed keys, supply `TF_VAR_existing_keys='{"rds":"<key ARN>","secretsmanager":"<key ARN>"}'`. Their policies must authorize the corresponding services and caller. A customer-managed secret key also requires the Query Editor caller to have `kms:Decrypt`.


The pinned PyIceberg and boto3 packages read the actual Iceberg metadata format through the signed S3 Tables REST endpoint when the table property is absent. Supply AWS credentials for the target account and the private subnet IDs.

```sh
export TF_VAR_subnet_ids='["subnet-REPLACE-A", "subnet-REPLACE-B"]'
terraform -chdir=infra init
terraform -chdir=infra apply
make demo
make verify
terraform -chdir=infra destroy
```

The demo seeds two sales totaling 100, waits for the committed data in bronze, builds both models and reads gold via PostgreSQL. It changes one price and verifies 110, deletes a sale and verifies 80, then restores it and verifies 110 again. A duplicate sale ID in bronze fails the check immediately. Matching totals alone cannot establish that DuckDB read an uncompacted equality-delete file. A unique negative sale ID marks each transaction and is excluded from the models. The control and DuckDB read the same committed table version, checked using its Iceberg metadata location. A stable snapshot with zero equality-delete files yields an inconclusive equality-delete verdict even when both engines agree. Each stable Iceberg v2 model is refreshed with DELETE and INSERT in separate commits. Readers may see an empty table between commits or after a failed insert. Rerun the refresh to recover. The gold ARN stays stable across refreshes. If an operator drops and recreates gold, drop the old PostgreSQL foreign table and register the new ARN. Each run persists the results, metadata location and live equality-delete file count per mutation in `evidence/<run>/evidence.json`. A zero count across the comparisons leaves equality-delete support unverified. Run one demo at a time and let it finish before teardown.

## What remains in the account after destroy and why

On first use, AWS may create the following shared resources. They carry no monthly key-storage or role fee and remain in the account after the project is destroyed.

| First use | Shared resource | Scope |
| --- | --- | --- |
| Encrypt an RDS or Aurora database with the service's default key | `alias/aws/rds` | Region |
| Store a Secrets Manager secret with the service's default key | `alias/aws/secretsmanager` | Region |
| Create an RDS or Aurora database | `AWSServiceRoleForRDS` | Account |
| Use Athena with DuckDB | `AWSServiceRoleForAmazonAthena` | Account |

The regional `s3tablescatalog` also remains if you enabled it. Activation registers all table buckets in the account and Region for analytics, so the preflight checks for the catalog and leaves activation to the account owner. KMS requests and Glue catalog storage and requests can incur usage charges. [AWS KMS pricing](https://aws.amazon.com/kms/pricing/) · [AWS Glue pricing](https://aws.amazon.com/glue/pricing/)

## Resource ownership

`infra/` defines the storage, security, database and workgroup. The integration uses the AWS CLI from a Terraform provisioner to supply preview data rules. A separate Terraform destroy hook first stops replication, waits for deletion and empties the raw bucket, including RDS-created metadata. Terraform then removes the namespaces, buckets, workgroup, writer and cluster. Athena uses managed query results. The database uses a write-only password, skips the final snapshot and requests deletion of automated backups. Keep the local Terraform state until cleanup finishes. Reserve both table buckets and the cluster for this demo.

AWS records usage and audit events. Inventory comparison covers the persistent resource types in `scripts/inventory.py`. It checks resource identities; it is not a comparison of historical account activity or every account setting. An emulator pass applies only to behavior implemented by that emulator release.

[Aurora replication tutorial](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/s3tables-integration.tutorial.html) · [Aurora analytical queries](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-analytics-prerequisites.html) · [Athena DuckDB catalog operations](https://docs.aws.amazon.com/athena/latest/ug/duckdb-glue-catalog.html)

## Deployment decisions and costs

The S3 Tables integration and Athena DuckDB workgroup are preview features subject to the [AWS Service Terms](https://aws.amazon.com/service-terms/). The SQL behavior, supported types and replication latency still need a real-account trial. Aurora provides per-table transactional consistency. Models joining several landing tables should check each table for resynchronization before running.

This disposable cluster uses the provisioned class in the [Aurora analytics tutorial](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-analytics-tutorial.html). Its local NVMe supports analytical caching. The writer accrues instance charges until teardown. Other costs include database storage and I/O, full-sync exports, S3 Tables storage, requests and compaction, and queries on both Athena workgroups. Changing replication rules may trigger another full sync. To request an optional project-tagged USD monthly budget with an 80% actual-cost alert, activate the Project cost allocation tag and set `TF_VAR_budget_alert='{"amount":20,"email":"your-alert-address@example.org"}'`. Billing data arrives with a delay.

Terraform generates a password, writes it to its own secret and configures Aurora from the committed secret version using write-only arguments. To rotate or replace either credential resource, increment the shared `credential_version` and apply. Keep this version in your Terraform inputs for subsequent runs. Apply runs a Data API `SELECT 1` smoke test. Destroy requests forced secret deletion with zero recovery days. AWS performs the final removal asynchronously. Include secrets pending deletion when comparing the final inventory. [Secrets Manager deletion](https://docs.aws.amazon.com/secretsmanager/latest/apireference/API_DeleteSecret.html)

## Query from the console

In the RDS console in us-east-1, open Query editor for the demo cluster and select database `shop`. Choose the existing credential for `shop_admin`; where the console offers **Connect with a Secrets Manager ARN**, use the value of `terraform -chdir=infra output -raw db_secret_arn`. Avoid **Add new database credentials**, which creates a separate secret outside Terraform. After the demo, run `SELECT * FROM gold.daily_sales`.

The caller needs Data API permissions on the cluster and access to its `rds-db-credentials/` secret. AWS documents a minimum Query Editor policy and the broader `AmazonRDSDataFullAccess` policy. The API has response size and query duration limits. The secret adds about USD 0.40 per month before proration and API charges. [Query Editor access](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/query-editor.html) · [Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/)


The pinned Terraform AWS provider lacks the preview DataRules argument on its integration resource. The stack uses the CLI for this operation and stores the desired rules in `infra/data_rules.json`. Rule changes modify the existing integration. On cluster replacement or destroy, the hook stops replication and clears the dedicated raw bucket. The analytics bucket has its own teardown hook. [AWS integration setup and target permissions](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/zero-etl.setting-up.html#s3tables-integration.setting-up.bucket-policy)

Use `make lint` for static checks (Terraform, TFLint with the AWS plugin, Trivy and Ruff). Use `make plan` to inspect the plan separately. Keep deploy, demo, verify and destroy as individual operations.

## License

This project is licensed under the [MIT License](LICENSE). Third-party tools and images retain their own licenses.
