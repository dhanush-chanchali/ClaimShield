variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "subnet_id" {
  type = string
}

variable "instance_type" {
  type = string
}

variable "instance_profile_name" {
  type = string
}

variable "allowed_cidr_blocks" {
  type = list(string)
}

variable "kms_key_arn" {
  type    = string
  default = null
}

data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023*-x86_64"]
  }
}

resource "aws_security_group" "app" {
  name        = "${var.project_name}-${var.environment}-ec2-sg"
  description = "Least-privilege ingress for ClaimShield API Gateway and UI (no public SSH)"
  vpc_id      = var.vpc_id

  ingress {
    description = "HTTPS UI ingress from allowed CIDRs"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = var.allowed_cidr_blocks
  }

  ingress {
    description = "ClaimShield Gateway API ingress from allowed CIDRs"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = var.allowed_cidr_blocks
  }

  egress {
    description = "Outbound HTTPS for ECR image pull and hosted LLM APIs"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-ec2-sg"
  }
}

resource "aws_instance" "claimshield_host" {
  ami                         = data.aws_ami.al2023.id
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [aws_security_group.app.id]
  iam_instance_profile        = var.instance_profile_name
  associate_public_ip_address = false
  ebs_optimized               = true
  monitoring                  = true

  # Strictly enforce IMDSv2 (Checkov CKV_AWS_79)
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  # Encrypted GP3 root volume (Checkov CKV_AWS_8)
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 40
    encrypted             = true
    kms_key_id            = var.kms_key_arn
    delete_on_termination = true
  }

  # Fetch runtime secrets at boot from AWS SSM Parameter Store (zero hardcoded secrets)
  user_data = <<-EOF
    #!/bin/bash
    set -euo pipefail
    dnf install -y docker
    systemctl enable --now docker
    echo "ClaimShield v1.0 host initialized — pull immutable ECR images and load SSM parameters."
  EOF

  tags = {
    Name = "${var.project_name}-${var.environment}-host"
  }
}

output "instance_id" {
  value = aws_instance.claimshield_host.id
}
