terraform {
  required_version = ">= 1.11"
  required_providers {
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
provider "aws" {
  region = trimspace(file("${path.module}/region.txt"))
  default_tags {
    tags = merge({ Project = "aurora-agent-ready", Environment = "poc", ManagedBy = "terraform" }, var.owner == null ? {} : { Owner = var.owner })
  }
}

variable "owner" {
  description = "Owner tag for chargeback, when supplied."
  type        = string
  default     = null
}
