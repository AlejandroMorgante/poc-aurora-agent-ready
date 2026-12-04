# Athena automatically encrypts managed query results with an AWS-owned key.
#trivy:ignore:AVD-AWS-0006
resource "aws_athena_workgroup" "models" {
  name          = local.name
  force_destroy = true
  configuration {
    enforce_workgroup_configuration = true
    engine_version { selected_engine_version = "DuckDB" }
    managed_query_results_configuration { enabled = true }
  }
}
output "workgroup" { value = aws_athena_workgroup.models.name }
# Athena automatically encrypts managed query results with an AWS-owned key.
#trivy:ignore:AVD-AWS-0006
resource "aws_athena_workgroup" "control" {
  name          = "${local.name}-control"
  force_destroy = true
  configuration {
    enforce_workgroup_configuration = true
    engine_version { selected_engine_version = "Athena engine version 3" }
    managed_query_results_configuration { enabled = true }
  }
}
output "control_workgroup" { value = aws_athena_workgroup.control.name }
