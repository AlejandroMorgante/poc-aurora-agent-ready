resource "terraform_data" "prerequisites" {
  triggers_replace = sort(var.subnet_ids)
  provisioner "local-exec" {
    environment = { CHECK_NETWORK_SUBNETS = jsonencode(var.subnet_ids) }
    command     = "python3 ../scripts/preflight.py"
  }
}
