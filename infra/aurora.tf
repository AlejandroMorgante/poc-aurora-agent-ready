locals {
  name           = "aurora-agent-ready"
  engine_version = trimspace(file("${path.module}/engine-version.txt"))
}
resource "aws_rds_cluster_parameter_group" "shop" {
  name   = local.name
  family = "aurora-postgresql${split(".", local.engine_version)[0]}"
  dynamic "parameter" {
    for_each = {
      "rds.logical_replication"             = "1"
      "aurora.enhanced_logical_replication" = "1"
      "aurora.logical_replication_backup"   = "0"
      "aurora.logical_replication_globaldb" = "0"
      "aurora_analytics.enabled"            = "1"
      "rds.force_ssl"                       = "1"
    }
    content {
      name         = parameter.key
      value        = parameter.value
      apply_method = parameter.key == "aurora_analytics.enabled" ? "immediate" : "pending-reboot"
    }
  }
}
# RDS uses its AWS-managed key by default; callers may supply an existing customer-managed key.
#trivy:ignore:AVD-AWS-0079
resource "aws_rds_cluster" "shop" {
  cluster_identifier              = local.name
  engine                          = "aurora-postgresql"
  engine_version                  = local.engine_version
  database_name                   = "shop"
  master_username                 = "shop_admin"
  master_password_wo              = jsondecode(ephemeral.aws_secretsmanager_secret_version.current.secret_string).password
  master_password_wo_version      = var.credential_version
  enable_http_endpoint            = true
  db_cluster_parameter_group_name = aws_rds_cluster_parameter_group.shop.name
  db_subnet_group_name            = aws_db_subnet_group.shop.name
  vpc_security_group_ids          = [aws_security_group.shop.id]

  # One day of automated backups covers this short-lived demo.
  #trivy:ignore:AVD-AWS-0077
  backup_retention_period = 1

  # The disposable cluster must support a single Terraform destroy.
  #trivy:ignore:AVD-AWS-0343
  deletion_protection      = false
  skip_final_snapshot      = true
  delete_automated_backups = true
  storage_encrypted        = true
  kms_key_id               = var.existing_keys.rds
  depends_on               = [terraform_data.prerequisites, terraform_data.kms_prerequisites]
}
# The demo verifies replicated data with SQL and does not collect performance history.
#trivy:ignore:AVD-AWS-0133
resource "aws_rds_cluster_instance" "writer" {
  identifier          = "${local.name}-writer"
  cluster_identifier  = aws_rds_cluster.shop.id
  engine              = aws_rds_cluster.shop.engine
  engine_version      = aws_rds_cluster.shop.engine_version
  instance_class      = "db.r8gd.xlarge"
  publicly_accessible = false
}
output "host" { value = aws_rds_cluster.shop.endpoint }
