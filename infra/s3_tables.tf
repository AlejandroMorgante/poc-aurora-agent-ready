data "aws_caller_identity" "current" {}
locals {
  account = data.aws_caller_identity.current.account_id
}
resource "aws_s3tables_table_bucket" "raw" {
  name = "${local.name}-raw"
}
resource "aws_s3tables_table_bucket" "lake" {
  name = "${local.name}-analytics"
}
resource "aws_s3tables_namespace" "model" {
  for_each         = toset(["silver", "gold"])
  namespace        = each.key
  table_bucket_arn = aws_s3tables_table_bucket.lake.arn
}
resource "aws_s3tables_table_bucket_policy" "replication" {
  resource_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [for scope in [
      {
        resource = aws_s3tables_table_bucket.raw.arn
        actions  = ["s3tables:GetTableBucket", "s3tables:CreateNamespace", "s3tables:GetNamespace", "s3tables:DeleteNamespace", "s3tables:ListNamespaces", "s3tables:CreateTable", "s3tables:ListTables"]
      },
      {
        resource = "${aws_s3tables_table_bucket.raw.arn}/table/*"
        actions  = ["s3tables:DeleteTable", "s3tables:GetTable", "s3tables:RenameTable", "s3tables:GetTableData", "s3tables:PutTableData", "s3tables:GetTableMetadataLocation", "s3tables:UpdateTableMetadataLocation"]
      }
      ] : {
      Effect    = "Allow"
      Principal = { Service = "export.rds.amazonaws.com" }
      Resource  = scope.resource
      Action    = scope.actions
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account }
        ArnEquals    = { "aws:SourceArn" = aws_rds_cluster.shop.arn }
      }
    }]
  })
  table_bucket_arn = aws_s3tables_table_bucket.raw.arn
}
output "raw" { value = aws_s3tables_table_bucket.raw.arn }
output "lake" { value = aws_s3tables_table_bucket.lake.arn }
