variable "project_name" {
  description = "Project identifier tag"
  type        = string
  default     = "claimshield"
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
  default     = "prod"
}

variable "aws_region" {
  description = "AWS region for ClaimShield deployment"
  type        = string
  default     = "ap-south-1"
}

variable "vpc_cidr" {
  description = "CIDR block for the ClaimShield VPC"
  type        = string
  default     = "10.20.0.0/16"
}

variable "allowed_cidr_blocks" {
  description = "Restricted ingress CIDR blocks allowed to reach ClaimShield HTTPS / Gateway endpoints (never 0.0.0.0/0 for admin/SSH)"
  type        = list(string)
  default     = ["10.20.0.0/16"]
}

variable "ec2_instance_type" {
  description = "EC2 instance type hosting ClaimShield containers"
  type        = string
  default     = "t3.large"
}

variable "kms_key_arn" {
  description = "Optional customer-managed KMS key ARN for ECR, CloudWatch Logs, and EBS encryption"
  type        = string
  default     = null
}
