# Tables created by SQL and replication are outside Terraform state.
resource "terraform_data" "generated_tables" {
  input            = aws_s3tables_table_bucket.lake.arn
  triggers_replace = aws_s3tables_table_bucket.lake.arn
  depends_on       = [aws_s3tables_namespace.model]
  provisioner "local-exec" {
    when        = destroy
    command     = "python3 ../scripts/integration.py empty-bucket"
    environment = { TARGET = self.input }
  }
}

resource "terraform_data" "raw_tables" {
  input            = aws_s3tables_table_bucket.raw.arn
  triggers_replace = aws_s3tables_table_bucket.raw.arn
  provisioner "local-exec" {
    when        = destroy
    command     = "python3 ../scripts/integration.py empty-bucket"
    environment = { TARGET = self.input }
  }
}

# Arm cleanup before creating the integration. If the create/wait is interrupted,
# destroy can still find the integration by its source and destination ARNs.
resource "terraform_data" "cleanup" {
  input = {
    source = aws_rds_cluster.shop.arn
    target = aws_s3tables_table_bucket.raw.arn
  }
  triggers_replace = [aws_rds_cluster.shop.cluster_resource_id, aws_s3tables_table_bucket.raw.arn]
  depends_on       = [terraform_data.raw_tables, aws_s3tables_table_bucket_policy.replication, aws_rds_cluster_instance.writer]
  provisioner "local-exec" {
    when        = destroy
    command     = "python3 ../scripts/integration.py destroy"
    environment = { SOURCE = self.input.source, TARGET = self.input.target }
  }
}
# hashicorp/aws 6.70.0 exposes data_filter but not the S3 Tables DataRules input.
resource "terraform_data" "integration" {
  depends_on       = [aws_rds_cluster_role_association.analytics]
  triggers_replace = [terraform_data.cleanup.id, sha256(jsonencode(jsondecode(file("${path.module}/data_rules.json"))))]
  provisioner "local-exec" {
    command     = "python3 ../scripts/integration.py create"
    environment = { SOURCE = terraform_data.cleanup.output.source, TARGET = terraform_data.cleanup.output.target }
  }
}
