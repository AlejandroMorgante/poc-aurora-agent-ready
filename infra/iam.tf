resource "aws_iam_role" "reader" {
  name = "${local.name}-reader"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "rds.amazonaws.com" }, Action = "sts:AssumeRole", Condition = { StringEquals = { "aws:SourceAccount" = local.account } } }]
  })
}
resource "aws_iam_role_policy" "read_gold" {
  name = "read-gold"
  role = aws_iam_role.reader.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3tables:GetTableBucket", "s3tables:GetNamespace"], Resource = aws_s3tables_table_bucket.lake.arn },
      { Effect = "Allow", Action = ["s3tables:GetTable", "s3tables:GetTableMetadataLocation", "s3tables:GetTableData"], Resource = "${aws_s3tables_table_bucket.lake.arn}/table/*", Condition = { StringEquals = { "s3tables:namespace" = "gold" } } }
    ]
  })
}
resource "aws_rds_cluster_role_association" "analytics" {
  db_cluster_identifier = aws_rds_cluster.shop.id
  feature_name          = "AuroraAnalytics"
  role_arn              = aws_iam_role.reader.arn
  depends_on            = [aws_rds_cluster_instance.writer, aws_iam_role_policy.read_gold]
}
