# Aurora PostgreSQL to S3 Tables

This PoC follows a sale from PostgreSQL into a daily sales report. The Aurora PostgreSQL integration with Amazon S3 Tables replicates `public.sales` into an Iceberg table. Athena runs DuckDB SQL to calculate the amount of each sale in `silver.sales` and aggregate it in `gold.daily_sales`. You can query that same gold table from Aurora.

Both the Aurora integration with S3 Tables and the DuckDB engine in Athena are in preview. [AWS Service Terms](https://aws.amazon.com/service-terms/)

The [Athena transformations](sql/athena) and [PostgreSQL table definitions](sql/postgres) are in `sql/`.

## Try it locally

With Docker Compose installed, run `make emulator`. It creates and destroys the supported resources locally and compares the inventories. The pinned emulator lacks Aurora PostgreSQL 18.6, so a successful cleanup ends with `Partial apply and destroy passed` and exit code 2. The full sales pipeline still needs a trial on AWS.

## Run it on AWS

Use Terraform 1.11+, AWS CLI v2 (the validator uses 2.43.2), Python 3.11 and credentials for the target account. In `us-east-1`, choose two subnets in different availability zones with an S3 gateway endpoint for file reads. Terraform adds an S3 Tables interface endpoint for metadata requests and allows HTTPS from the writer. Private DNS applies across the VPC, and the endpoint incurs an hourly charge per selected availability zone. The writer is private and the demo connects through the Data API. The preflight check requires `lakeformation:ListResources` to detect Lake Formation registrations. Enable the regional S3 Tables analytics integration with **IAM access control** for Athena DuckDB. It registers all table buckets in the account and region with Glue.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env_example .env
```

Set your AWS profile and both subnet IDs in the local `.env`, then run `make plan`. The AWS targets read this file on each run. Review the plan before deploying. The private `db.r8gd.xlarge` writer incurs charges until you destroy it.

```sh
make deploy
make demo
make verify
```

To see the result, open the RDS Query Editor, choose the demo cluster and database `shop`, and connect with the existing secret ARN from `terraform -chdir=infra output -raw db_secret_arn`. Avoid **Add new database credentials**. It creates a separate secret outside Terraform that remains after `make destroy`.

```sql
SELECT sold_on, sale_count, net_amount FROM gold.daily_sales;
```

After the demo, expect two sales totaling **110.00** for December 1, 2026.

## Clean up

Run `make destroy` when you finish, including after a failed demo. Keep the local Terraform state until cleanup completes. Destroy removes the project tables and their buckets, so use them only for this demo.

On first use, AWS may create the regional keys `alias/aws/rds` and `alias/aws/secretsmanager`, and the account roles `AWSServiceRoleForRDS` and `AWSServiceRoleForAmazonAthena`. They remain after destroy and have no monthly key-storage or role fee. The regional Glue catalog also remains.

[MIT license](LICENSE) · [Agent notes](AGENTS.md)
