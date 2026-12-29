output "vpc_id" {
  description = "ClaimShield VPC ID"
  value       = module.vpc.vpc_id
}

output "ecr_repository_urls" {
  description = "Map of ClaimShield ECR repository URLs"
  value       = module.ecr.repository_urls
}

output "iam_role_arn" {
  description = "Least-privilege IAM role ARN attached to ClaimShield EC2"
  value       = module.iam.role_arn
}

output "ec2_instance_id" {
  description = "ClaimShield hardened EC2 instance ID"
  value       = module.ec2.instance_id
}
