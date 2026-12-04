variable "credential_version" {
  type    = number
  default = 1
  validation {
    condition     = var.credential_version >= 1 && floor(var.credential_version) == var.credential_version
    error_message = "Use a positive integer for the shared credential version."
  }
}

ephemeral "random_password" "database" {
  length  = 48
  special = false
}

resource "aws_secretsmanager_secret" "database" {
  name                    = "rds-db-credentials/${local.name}"
  recovery_window_in_days = 0
  kms_key_id              = var.existing_keys.secretsmanager
  depends_on              = [terraform_data.kms_prerequisites]
}

resource "aws_secretsmanager_secret_version" "database" {
  secret_id                = aws_secretsmanager_secret.database.id
  secret_string_wo         = jsonencode({ username = "shop_admin", password = ephemeral.random_password.database.result })
  secret_string_wo_version = var.credential_version
}

# Read the committed version so a later cluster replacement reuses the actual credential.
ephemeral "aws_secretsmanager_secret_version" "current" {
  secret_id  = aws_secretsmanager_secret.database.id
  version_id = aws_secretsmanager_secret_version.database.version_id
}

output "db_secret_arn" { value = aws_secretsmanager_secret.database.arn }
output "cluster_arn" { value = aws_rds_cluster.shop.arn }

resource "terraform_data" "data_api_smoke" {
  depends_on = [terraform_data.integration]
  triggers_replace = [
    aws_rds_cluster.shop.cluster_resource_id,
    aws_rds_cluster_instance.writer.dbi_resource_id,
    aws_secretsmanager_secret_version.database.version_id,
  ]
  provisioner "local-exec" {
    command = "python3 ../scripts/data_api.py"
    environment = {
      CLUSTER_ARN = aws_rds_cluster.shop.arn
      SECRET_ARN  = aws_secretsmanager_secret.database.arn
    }
  }
}
