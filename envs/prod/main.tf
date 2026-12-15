# Identical in envs/dev and envs/prod (a test enforces it). Environments differ only in
# terraform.tfvars and backend.tf, so whatever was planned and applied in dev is the same code
# that reaches prod.

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  name           = "${var.project}-${var.environment}"
  log_group_name = "/ecs/${local.name}"
  # Created by bootstrap/; the deploy role can only create IAM roles that carry it.
  permissions_boundary_arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project}-workload-boundary"
}

# Account/region-wide: any EBS volume created by anything is encrypted.
resource "aws_ebs_encryption_by_default" "this" {
  enabled = true
}

module "network" {
  source = "../../modules/network"

  name                     = local.name
  vpc_cidr                 = var.vpc_cidr
  azs                      = var.azs
  single_nat_gateway       = var.single_nat_gateway
  app_port                 = var.container_port
  flow_log_retention_days  = var.log_retention_days
  permissions_boundary_arn = local.permissions_boundary_arn
}

module "data" {
  source = "../../modules/data"

  name                  = local.name
  data_subnet_ids       = module.network.data_subnet_ids
  db_security_group_id  = module.network.db_security_group_id
  instance_class        = var.db_instance_class
  multi_az              = var.db_multi_az
  backup_retention_days = var.db_backup_retention_days
  deletion_protection   = var.db_deletion_protection
}

module "iam" {
  source = "../../modules/iam"

  name                     = local.name
  log_group_name           = local.log_group_name
  db_secret_arn            = module.data.master_secret_arn
  db_kms_key_arn           = module.data.kms_key_arn
  permissions_boundary_arn = local.permissions_boundary_arn
}

module "app" {
  source = "../../modules/app"

  name                  = local.name
  vpc_id                = module.network.vpc_id
  public_subnet_ids     = module.network.public_subnet_ids
  private_subnet_ids    = module.network.private_subnet_ids
  alb_security_group_id = module.network.alb_security_group_id
  app_security_group_id = module.network.app_security_group_id

  container_image  = var.container_image
  container_port   = var.container_port
  cpu              = var.task_cpu
  memory           = var.task_memory
  desired_count    = var.desired_count
  min_capacity     = var.min_capacity
  max_capacity     = var.max_capacity
  use_fargate_spot = var.use_fargate_spot
  certificate_arn  = var.certificate_arn

  execution_role_arn = module.iam.execution_role_arn
  task_role_arn      = module.iam.task_role_arn
  log_group_name     = local.log_group_name
  log_retention_days = var.log_retention_days

  db_secret_arn = module.data.master_secret_arn
  db_host       = module.data.db_address
  db_name       = module.data.db_name

  alb_deletion_protection   = var.environment == "prod"
  force_destroy_logs_bucket = var.environment != "prod"
}
