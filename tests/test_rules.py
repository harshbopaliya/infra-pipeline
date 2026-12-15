"""Unit tests for each rule: a minimal passing and failing snippet, plus the edge cases that matter."""

from __future__ import annotations

import pytest

from tfpolicy.rules import _bounded


def ids(findings):
    return sorted(f.rule for f in findings)


# --- NET001 -----------------------------------------------------------------
def test_alb_may_open_443_and_80(scan):
    hcl = """
    resource "aws_vpc_security_group_ingress_rule" "https" {
      security_group_id = aws_security_group.alb.id
      ip_protocol = "tcp"
      from_port = 443
      to_port = 443
      cidr_ipv4 = "0.0.0.0/0"
    }
    resource "aws_vpc_security_group_ingress_rule" "http" {
      security_group_id = aws_security_group.alb.id
      ip_protocol = "tcp"
      from_port = 80
      to_port = 80
      cidr_ipv4 = "0.0.0.0/0"
    }
    """
    assert scan(hcl, "NET001") == []


@pytest.mark.parametrize(
    ("sg", "from_port", "to_port", "cidr"),
    [
        ("app", 443, 443, "0.0.0.0/0"),  # right port, wrong SG: the app must only be reachable via the ALB
        ("alb", 22, 22, "0.0.0.0/0"),  # ALB, wrong port
        ("alb", 0, 65535, "0.0.0.0/0"),  # a range that contains 443 is still not 443
        ("alb", 8443, 8443, "::/0"),  # IPv6 is the internet too
    ],
)
def test_open_ingress_rejected(scan, sg, from_port, to_port, cidr):
    attr = "cidr_ipv6" if ":" in cidr else "cidr_ipv4"
    hcl = f"""
    resource "aws_vpc_security_group_ingress_rule" "r" {{
      security_group_id = aws_security_group.{sg}.id
      ip_protocol = "tcp"
      from_port = {from_port}
      to_port = {to_port}
      {attr} = "{cidr}"
    }}
    """
    assert ids(scan(hcl, "NET001")) == ["NET001"]


def test_inline_and_dynamic_sg_ingress_are_inspected(scan):
    hcl = """
    resource "aws_security_group" "web" {
      dynamic "ingress" {
        for_each = [22]
        content {
          from_port = 22
          to_port = 22
          protocol = "tcp"
          cidr_blocks = ["0.0.0.0/0"]
        }
      }
    }
    """
    assert ids(scan(hcl, "NET001")) == ["NET001"]


def test_ingress_from_a_security_group_is_fine(scan):
    hcl = """
    resource "aws_vpc_security_group_ingress_rule" "db" {
      security_group_id = aws_security_group.db.id
      ip_protocol = "tcp"
      from_port = 5432
      to_port = 5432
      referenced_security_group_id = aws_security_group.app.id
    }
    """
    assert scan(hcl, "NET001") == []


# --- RDS / encryption -------------------------------------------------------
def test_rds_secure_baseline_passes(scan):
    hcl = """
    resource "aws_db_instance" "db" {
      storage_encrypted = true
      publicly_accessible = false
      manage_master_user_password = true
    }
    """
    assert scan(hcl, "RDS001", "RDS002", "ENC002") == []


def test_encryption_from_a_variable_is_not_trusted(scan):
    # "storage_encrypted = var.encrypt" could be false in some tfvars; the rule wants a literal.
    hcl = """
    resource "aws_db_instance" "db" {
      storage_encrypted = var.encrypt
      publicly_accessible = var.public
      manage_master_user_password = true
    }
    """
    assert ids(scan(hcl, "RDS001", "ENC002")) == ["ENC002", "RDS001"]


def test_db_without_any_password_source_fails(scan):
    hcl = """
    resource "aws_db_instance" "db" {
      storage_encrypted = true
    }
    """
    assert ids(scan(hcl, "RDS002")) == ["RDS002"]


def test_instance_root_volume_must_be_encrypted(scan):
    hcl = """
    resource "aws_instance" "vm" {
      root_block_device {
        volume_size = 20
      }
      tags = { Name = "vm" }
    }
    """
    assert ids(scan(hcl, "ENC003")) == ["ENC003"]


# --- S3 ---------------------------------------------------------------------
GOOD_BUCKET = """
resource "aws_s3_bucket" "b" {
  bucket = "x"
  tags = { Name = "x" }
}
resource "aws_s3_bucket_public_access_block" "b" {
  bucket = aws_s3_bucket.b.id
  block_public_acls = true
  block_public_policy = true
  ignore_public_acls = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_versioning" "b" {
  bucket = aws_s3_bucket.b.id
  versioning_configuration {
    status = "Enabled"
  }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "b" {
  bucket = aws_s3_bucket.b.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
  }
}
"""


def test_fully_configured_bucket_passes(scan):
    assert scan(GOOD_BUCKET, "ENC001", "S3001", "S3002", "TAG002") == []


def test_companion_resources_must_point_at_the_right_bucket(scan):
    # Config attached to another bucket does not protect this one.
    assert ids(
        scan(GOOD_BUCKET.replace("aws_s3_bucket.b.id", "aws_s3_bucket.other.id"), "ENC001", "S3001", "S3002")
    ) == [
        "ENC001",
        "S3001",
        "S3002",
    ]


def test_suspended_versioning_fails(scan):
    assert ids(scan(GOOD_BUCKET.replace('"Enabled"', '"Suspended"'), "S3002")) == ["S3002"]


# --- IAM --------------------------------------------------------------------
def test_specific_actions_on_star_resource_are_allowed(scan):
    # ecr:GetAuthorizationToken has no resource-level permissions; "*" is the only valid resource.
    hcl = """
    data "aws_iam_policy_document" "p" {
      statement {
        actions = ["ecr:GetAuthorizationToken"]
        resources = ["*"]
      }
    }
    """
    assert scan(hcl, "IAM001") == []


def test_broad_deny_is_a_guardrail_not_a_grant(scan):
    hcl = """
    data "aws_iam_policy_document" "p" {
      statement {
        effect = "Deny"
        actions = ["*"]
        resources = ["*"]
      }
    }
    """
    assert scan(hcl, "IAM001") == []


@pytest.mark.parametrize(
    "statement",
    [
        'actions = ["*"]\n resources = ["*"]',
        'not_actions = ["s3:GetObject"]\n resources = ["*"]',
        'actions = ["iam:*"]\n resources = ["arn:aws:iam::1:role/x"]',
    ],
)
def test_admin_equivalent_statements_fail(scan, statement):
    hcl = f"""
    data "aws_iam_policy_document" "p" {{
      dynamic "statement" {{
        for_each = [1]
        content {{
          {statement}
        }}
      }}
    }}
    """
    assert ids(scan(hcl, "IAM001")) == ["IAM001"]


def test_jsonencode_policy_is_not_verifiable(scan):
    hcl = """
    resource "aws_iam_role" "r" {
      assume_role_policy = jsonencode({ Statement = [] })
      tags = { Name = "r" }
    }
    """
    assert ids(scan(hcl, "IAM002")) == ["IAM002"]


# --- tags / versions / backend / creds --------------------------------------
def test_default_tags_must_have_all_required_keys(scan):
    hcl = """
    provider "aws" {
      default_tags {
        tags = { Project = "p", Environment = "dev", Owner = "me" }
      }
    }
    """
    found = scan(hcl, "TAG001")
    assert ids(found) == ["TAG001"] and "ManagedBy" in found[0].message


def test_untaggable_types_are_exempt(scan):
    hcl = """
    resource "aws_route" "r" {
      route_table_id = "rtb-1"
    }
    resource "aws_subnet" "s" {
      vpc_id = "vpc-1"
    }
    """
    assert [f.address for f in scan(hcl, "TAG002")] == ["aws_subnet.s"]


@pytest.mark.parametrize(
    ("constraint", "bounded"),
    [
        ("~> 5.80", True),
        (">= 5.80.0, < 6.0.0", True),
        ("1.10.5", True),
        ("= 1.10.5", True),
        (">= 4.0", False),
        (None, False),
    ],
)
def test_version_constraint_bounds(constraint, bounded):
    assert _bounded(constraint) is bounded


def test_provider_used_but_not_declared(scan):
    hcl = """
    terraform {
      required_version = "~> 1.10.0"
    }
    resource "random_id" "x" {
      byte_length = 4
    }
    """
    assert ids(scan(hcl, "VER001", "VER002")) == ["VER002"]


def test_backend_with_dynamodb_lock_is_accepted(scan):
    hcl = """
    terraform {
      backend "s3" {
        bucket = "b"
        key = "k"
        encrypt = true
        dynamodb_table = "locks"
      }
    }
    """
    assert scan(hcl, "STATE001") == []


def test_local_backend_is_rejected(scan):
    hcl = """
    terraform {
      backend "local" {
        path = "terraform.tfstate"
      }
    }
    """
    assert ids(scan(hcl, "STATE001")) == ["STATE001"]


def test_static_credentials_rejected(scan):
    hcl = """
    provider "aws" {
      access_key = var.key
    }
    """
    assert ids(scan(hcl, "CRED001")) == ["CRED001"]
