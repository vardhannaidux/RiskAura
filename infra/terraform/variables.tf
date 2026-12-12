variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "name" {
  type    = string
  default = "riskaura"
}

variable "allowed_cidr" {
  description = "Your public IP as a /32 (e.g. 203.0.113.7/32). Allowed to reach SSH and the API ports. No default on purpose."
  type        = string

  validation {
    condition     = can(cidrhost(var.allowed_cidr, 0)) && var.allowed_cidr != "0.0.0.0/0"
    error_message = "allowed_cidr must be a valid CIDR and must not be 0.0.0.0/0."
  }
}

variable "key_name" {
  description = "Existing EC2 key pair name for SSH."
  type        = string
}

variable "instance_type" {
  type    = string
  default = "t3.micro" # free-tier eligible in most regions; use t3.small for the full stack
}

variable "billing_alert_email" {
  description = "Email that receives the billing alarm."
  type        = string
}

variable "billing_threshold_usd" {
  type    = number
  default = 10
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}
