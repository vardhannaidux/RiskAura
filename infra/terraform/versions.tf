terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }
}

provider "aws" {
  region = var.region
}

# CloudWatch billing metrics only exist in us-east-1.
provider "aws" {
  alias  = "billing"
  region = "us-east-1"
}
