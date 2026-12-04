variable "subnet_ids" {
  description = "Existing subnets across at least two availability zones with an S3 gateway endpoint."
  type        = list(string)
  validation {
    condition     = length(distinct(var.subnet_ids)) >= 2
    error_message = "Provide at least two distinct subnets."
  }
}
variable "client_cidr" {
  default     = null
  description = "Optional private psql client's routed CIDR."
  type        = string
  validation {
    condition     = var.client_cidr == null || (can(cidrnetmask(var.client_cidr)) && var.client_cidr != "0.0.0.0/0")
    error_message = "Specify the client network."
  }
}
data "aws_subnet" "selected" {
  for_each = toset(var.subnet_ids)
  id       = each.value
}
resource "aws_db_subnet_group" "shop" {
  name       = local.name
  subnet_ids = var.subnet_ids
  lifecycle {
    precondition {
      condition = (
        length(toset([for s in data.aws_subnet.selected : s.vpc_id])) == 1 &&
        length(toset([for s in data.aws_subnet.selected : s.availability_zone])) >= 2
      )
      error_message = "Aurora subnets must share one VPC and span at least two availability zones."
    }
  }
}
data "aws_ec2_managed_prefix_list" "s3" {
  name = "com.amazonaws.${trimspace(file("${path.module}/region.txt"))}.s3"
}
resource "aws_security_group" "shop" {
  description = "Network access for the Aurora sales cluster"
  name        = local.name
  vpc_id      = data.aws_subnet.selected[var.subnet_ids[0]].vpc_id
  dynamic "ingress" {
    for_each = var.client_cidr[*]
    content {
      description = "PostgreSQL from the optional private client network"
      protocol    = "tcp"
      from_port   = 5432
      to_port     = 5432
      cidr_blocks = [ingress.value]
    }
  }
  egress {
    description     = "HTTPS to the regional S3 managed prefix list"
    protocol        = "tcp"
    from_port       = 443
    to_port         = 443
    prefix_list_ids = [data.aws_ec2_managed_prefix_list.s3.id]
  }
  egress {
    description     = "HTTPS to the S3 Tables interface endpoint"
    protocol        = "tcp"
    from_port       = 443
    to_port         = 443
    security_groups = [aws_security_group.s3tables.id]
  }
}

resource "aws_security_group" "s3tables" {
  name        = "${local.name}-s3tables"
  description = "Private S3 Tables API access for the Aurora writer"
  vpc_id      = data.aws_subnet.selected[var.subnet_ids[0]].vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "s3tables" {
  description                  = "HTTPS from the Aurora writer"
  security_group_id            = aws_security_group.s3tables.id
  referenced_security_group_id = aws_security_group.shop.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

locals {
  endpoint_subnets_by_zone = { for s in data.aws_subnet.selected : s.availability_zone => s.id... }
}

resource "aws_vpc_endpoint" "s3tables" {
  vpc_id              = aws_security_group.s3tables.vpc_id
  service_name        = "com.amazonaws.${trimspace(file("${path.module}/region.txt"))}.s3tables"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = [for ids in local.endpoint_subnets_by_zone : ids[0]]
  security_group_ids  = [aws_security_group.s3tables.id]
}
