# ClaimShield v1.0 (CO6) — Root AWS Terraform Composition
# Modules: VPC (Flow Logs + restricted default SG), Least-Privilege IAM, Immutable Scanned ECR, Hardened IMDSv2 EC2

module "vpc" {
  source              = "./modules/vpc"
  project_name        = var.project_name
  environment         = var.environment
  vpc_cidr            = var.vpc_cidr
  kms_key_arn         = var.kms_key_arn
}

module "ecr" {
  source       = "./modules/ecr"
  project_name = var.project_name
  environment  = var.environment
  kms_key_arn  = var.kms_key_arn
  repositories = [
    "claimshield-gateway",
    "claimshield-rag",
    "claimshield-model",
    "claimshield-frontend",
  ]
}

module "iam" {
  source                = "./modules/iam"
  project_name          = var.project_name
  environment           = var.environment
  ecr_repository_arns   = module.ecr.repository_arns
  ssm_parameter_prefix  = "/${var.project_name}/${var.environment}/*"
}

module "ec2" {
  source                = "./modules/ec2"
  project_name          = var.project_name
  environment           = var.environment
  vpc_id                = module.vpc.vpc_id
  subnet_id             = module.vpc.private_subnet_id
  instance_type         = var.ec2_instance_type
  instance_profile_name = module.iam.instance_profile_name
  allowed_cidr_blocks   = var.allowed_cidr_blocks
  kms_key_arn           = var.kms_key_arn
}
