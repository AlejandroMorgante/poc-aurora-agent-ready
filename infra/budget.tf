variable "budget_alert" {
  description = "Optional project budget in USD with an email recipient. Requires the Project cost allocation tag to be active."
  type        = object({ amount = number, email = string })
  default     = null
  validation {
    condition     = var.budget_alert == null ? true : var.budget_alert.amount > 0 && can(regex("^[^@ ]+@[^@ ]+$", var.budget_alert.email))
    error_message = "Supply a positive USD amount and a budget alert recipient."
  }
}
resource "aws_budgets_budget" "project" {
  count        = var.budget_alert == null ? 0 : 1
  name         = local.name
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.budget_alert.amount)
  limit_unit   = "USD"
  cost_filter {
    name   = "TagKeyValue"
    values = ["user:Project$aurora-agent-ready"]
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_alert.email]
  }
}
