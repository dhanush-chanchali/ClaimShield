variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "ecr_repository_arns" {
  type = list(string)
}

variable "ssm_parameter_prefix" {
  type = string
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

resource "aws_iam_role" "ec2_runtime" {
  name = "${var.project_name}-${var.environment}-ec2-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "ec2.amazonaws.com" }
        Action    = "sts:AssumeRole"
      }
    ]
  })
}

# Least-privilege runtime policy: pull ClaimShield ECR images & read scoped SSM parameters (no secrets in code)
resource "aws_iam_role_policy" "ec2_least_privilege" {
  name = "${var.project_name}-${var.environment}-least-privilege"
  role = aws_iam_role.ec2_runtime.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ECRAuthToken"
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken"]
        Resource = "*"
      },
      {
        Sid    = "ECRPullClaimShieldImages"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:GetDownloadUrlForLayer",
        ]
        Resource = var.ecr_repository_arns
      },
      {
        Sid    = "ReadScopedSSMConfig"
        Effect = "Allow"
        Action = [
          "ssm:GetParameter",
          "ssm:GetParameters",
          "ssm:GetParametersByPath",
        ]
        Resource = "arn:aws:ssm:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:parameter${var.ssm_parameter_prefix}"
      }
    ]
  })
}

resource "aws_iam_instance_profile" "ec2_profile" {
  name = "${var.project_name}-${var.environment}-ec2-profile"
  role = aws_iam_role.ec2_runtime.name
}

output "role_arn" {
  value = aws_iam_role.ec2_runtime.arn
}

output "instance_profile_name" {
  value = aws_iam_instance_profile.ec2_profile.name
}
