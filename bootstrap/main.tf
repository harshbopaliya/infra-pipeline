# One-time stack, applied by a human administrator with local credentials. It creates the things
# the pipeline needs before it can run at all: the state bucket and its key, and the OIDC roles the
# pipeline assumes. Everything else is applied by CI.

locals {
  state_bucket = "${var.project}-tfstate-${var.account_id}-${var.region}"
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

# Key administration stays with the account (IAM policies decide who); usage is granted to the
# CI roles by their own IAM policies (modules/github-oidc).
data "aws_iam_policy_document" "state_key" {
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
}

resource "aws_kms_key" "state" {
  description             = "${var.project} Terraform state"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.state_key.json

  tags = { Name = "${var.project}-tfstate" }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_kms_alias" "state" {
  name          = "alias/${var.project}-tfstate"
  target_key_id = aws_kms_key.state.key_id
}

resource "aws_s3_bucket" "state" {
  # checkov:skip=CKV_AWS_18:state access is audited with CloudTrail data events rather than S3 server access logs
  # checkov:skip=CKV_AWS_144:versioned single-region state; cross-region replication is a DR next step (README Limits)
  # checkov:skip=CKV2_AWS_62:no consumer for state-object events
  bucket = local.state_bucket

  tags = { Name = local.state_bucket }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# Versioning is the state rollback mechanism: every apply writes a new object version.
resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.state.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    id     = "expire-old-state-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days           = var.state_noncurrent_version_days
      newer_noncurrent_versions = 20
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  depends_on = [aws_s3_bucket_versioning.state]
}

data "aws_iam_policy_document" "state_bucket" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }

  # Objects must be written with the state CMK, never SSE-S3 or another key.
  statement {
    sid       = "DenyWrongKey"
    effect    = "Deny"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.state.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "StringNotEqualsIfExists"
      variable = "s3:x-amz-server-side-encryption-aws-kms-key-id"
      values   = [aws_kms_key.state.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = data.aws_iam_policy_document.state_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.state]
}

module "github_oidc" {
  source = "../modules/github-oidc"

  project           = var.project
  github_repository = var.github_repository
  environments      = ["dev", "prod"]
  allowed_regions   = [var.region]
  state_bucket_arn  = aws_s3_bucket.state.arn
  state_kms_key_arn = aws_kms_key.state.arn
}
