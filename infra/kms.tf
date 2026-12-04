variable "existing_keys" {
  description = "Optional existing regional KMS key ARNs. Omitted services use their AWS-managed keys."
  type        = object({ rds = optional(string), secretsmanager = optional(string) })
  default     = {}
  validation {
    condition = alltrue([
      for arn in values(var.existing_keys) : arn == null || can(regex("^arn:aws:kms:[a-z0-9-]+:[0-9]{12}:key/[A-Za-z0-9-]+$", arn))
    ])
    error_message = "Provide existing key ARNs, not aliases."
  }
}

variable "allow_first_use_keys" {
  type        = bool
  default     = true
  description = "Allow services to initialize AWS-managed keys on first use."
}

resource "terraform_data" "kms_prerequisites" {
  triggers_replace = [var.existing_keys, var.allow_first_use_keys]
  provisioner "local-exec" {
    command     = "python3 ../scripts/check_keys.py"
    environment = { EXISTING_KEYS = jsonencode(var.existing_keys), ALLOW_FIRST_USE_KEYS = tostring(var.allow_first_use_keys) }
  }
}
