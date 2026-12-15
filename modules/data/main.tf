data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

# Explicit key policy: the account (i.e. IAM policies) administers the key, and RDS and Secrets
# Manager may use it only on behalf of callers in this account.
data "aws_iam_policy_document" "db_key" {
  # checkov:skip=CKV_AWS_109:key policy - Resource "*" means this key only; admin stays with the account root (AWS default pattern)
  # checkov:skip=CKV_AWS_111:key policy - Resource "*" means this key only; admin stays with the account root (AWS default pattern)
  # checkov:skip=CKV_AWS_356:key policy - Resource "*" means this key only; admin stays with the account root (AWS default pattern)
  statement {
    sid       = "AccountAdministersViaIam"
    actions   = ["kms:*"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }

  statement {
    sid       = "UseViaRdsAndSecretsManagerOnly"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:CreateGrant", "kms:DescribeKey"]
    resources = ["*"]

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "StringEquals"
      variable = "kms:CallerAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }

    condition {
      test     = "StringLike"
      variable = "kms:ViaService"
      values   = ["rds.*.amazonaws.com", "secretsmanager.*.amazonaws.com"]
    }
  }
}

# A dedicated CMK (not the aws/rds default key) so access to the data, the snapshots and the
# master-password secret can be granted, audited and revoked independently.
resource "aws_kms_key" "db" {
  description             = "${var.name} RDS storage, snapshots, Performance Insights and master secret"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.db_key.json

  tags = { Name = "${var.name}-db" }
}

resource "aws_kms_alias" "db" {
  name          = "alias/${var.name}-db"
  target_key_id = aws_kms_key.db.key_id
}

resource "aws_db_subnet_group" "this" {
  name        = "${var.name}-data"
  description = "Isolated data subnets for ${var.name}"
  subnet_ids  = var.data_subnet_ids

  tags = { Name = "${var.name}-data" }
}

resource "aws_db_parameter_group" "this" {
  name        = "${var.name}-pg16"
  family      = "postgres16"
  description = "TLS-only connections, slow-query logging"

  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  parameter {
    name  = "log_min_duration_statement"
    value = "500"
  }

  parameter {
    name  = "log_connections"
    value = "1"
  }

  tags = { Name = "${var.name}-pg16" }
}

resource "aws_db_instance" "this" {
  # checkov:skip=CKV_AWS_157:multi_az is per environment; envs/*/variables.tf rejects prod without it
  # checkov:skip=CKV_AWS_293:deletion_protection is per environment; envs/*/variables.tf rejects prod without it
  # checkov:skip=CKV_AWS_118:Performance Insights + exported Postgres logs instead of enhanced monitoring (needs another role)
  identifier     = var.name
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class

  db_name  = var.db_name
  username = var.master_username

  # RDS generates the password and stores/rotates it in Secrets Manager. Nothing secret enters
  # Terraform state or the plan output posted to the PR.
  manage_master_user_password   = true
  master_user_secret_kms_key_id = aws_kms_key.db.arn

  allocated_storage     = var.allocated_storage_gb
  max_allocated_storage = var.max_allocated_storage_gb
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = aws_kms_key.db.arn

  multi_az               = var.multi_az
  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.db_security_group_id]
  publicly_accessible    = false
  parameter_group_name   = aws_db_parameter_group.this.name
  port                   = 5432

  iam_database_authentication_enabled = true

  backup_retention_period   = var.backup_retention_days
  backup_window             = "03:00-04:00"
  maintenance_window        = "sun:04:30-sun:05:30"
  copy_tags_to_snapshot     = true
  delete_automated_backups  = false
  deletion_protection       = var.deletion_protection
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name}-final"

  auto_minor_version_upgrade      = true
  allow_major_version_upgrade     = false
  apply_immediately               = false
  enabled_cloudwatch_logs_exports = ["postgresql", "upgrade"]

  performance_insights_enabled          = var.performance_insights_enabled
  performance_insights_kms_key_id       = var.performance_insights_enabled ? aws_kms_key.db.arn : null
  performance_insights_retention_period = var.performance_insights_enabled ? 7 : null

  tags = { Name = var.name }
}
