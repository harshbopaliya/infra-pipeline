"""Mutation tests: break the REAL code one line at a time and require the matching rule to fire.

The insecure fixture proves each rule can fail on hand-written bad code; these prove the rules see
the actual modules (references, dynamic blocks, companion resources) and are not passing by luck.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from tfpolicy import check_module, load_module

from .conftest import ROOT


@dataclass(frozen=True)
class Mutation:
    name: str
    file: str
    old: str
    new: str
    expect: str


MUTATIONS = [
    Mutation(
        "RDS made public",
        "modules/data/main.tf",
        "publicly_accessible    = false",
        "publicly_accessible    = true",
        "RDS001",
    ),
    Mutation(
        "RDS password hard-coded",
        "modules/data/main.tf",
        "manage_master_user_password   = true",
        'password = "changeme123"',
        "RDS002",
    ),
    Mutation(
        "RDS storage unencrypted",
        "modules/data/main.tf",
        "storage_encrypted     = true",
        "storage_encrypted     = false",
        "ENC002",
    ),
    Mutation(
        "SSH opened on the ALB SG",
        "modules/network/main.tf",
        "from_port         = 443\n  to_port           = 443",
        "from_port         = 22\n  to_port           = 22",
        "NET001",
    ),
    Mutation(
        "443 from internet straight to app SG",
        "modules/network/main.tf",
        'resource "aws_vpc_security_group_ingress_rule" "alb_https" {\n  security_group_id = aws_security_group.alb.id',
        'resource "aws_vpc_security_group_ingress_rule" "alb_https" {\n  security_group_id = aws_security_group.app.id',
        "NET001",
    ),
    Mutation(
        "Logs bucket allows public policies",
        "modules/app/main.tf",
        "block_public_policy     = true",
        "block_public_policy     = false",
        "S3001",
    ),
    Mutation(
        "State bucket versioning suspended", "bootstrap/main.tf", 'status = "Enabled"', 'status = "Suspended"', "S3002"
    ),
    Mutation(
        "State bucket SSE points at another bucket",
        "bootstrap/main.tf",
        'resource "aws_s3_bucket_server_side_encryption_configuration" "state" {\n  bucket = aws_s3_bucket.state.id',
        'resource "aws_s3_bucket_server_side_encryption_configuration" "state" {\n  bucket = aws_s3_bucket.other.id',
        "ENC001",
    ),
    Mutation("Deploy role gets iam:*", "modules/github-oidc/main.tf", '"iam:CreateRole",', '"iam:*",', "IAM001"),
    Mutation(
        "Task policy gets * on *",
        "modules/iam/main.tf",
        'actions   = ["secretsmanager:GetSecretValue"]\n    resources = [var.db_secret_arn]',
        'actions   = ["*"]\n    resources = ["*"]',
        "IAM001",
    ),
    Mutation(
        "Inline jsonencode policy",
        "modules/iam/main.tf",
        "policy = data.aws_iam_policy_document.execution.json",
        "policy = jsonencode({ Statement = [] })",
        "IAM002",
    ),
    Mutation(
        "Plan role gets AdministratorAccess",
        "modules/github-oidc/main.tf",
        "policy/ReadOnlyAccess",
        "policy/AdministratorAccess",
        "IAM003",
    ),
    Mutation(
        "Owner tag dropped from defaults", "envs/dev/providers.tf", "      Owner       = var.owner\n", "", "TAG001"
    ),
    Mutation(
        "VPC untagged",
        "modules/network/main.tf",
        "  enable_dns_hostnames = true\n\n  tags = { Name = var.name }",
        "  enable_dns_hostnames = true",
        "TAG002",
    ),
    Mutation(
        "Terraform version unbounded",
        "envs/dev/versions.tf",
        'required_version = "~> 1.10.0"',
        'required_version = ">= 1.10.0"',
        "VER001",
    ),
    Mutation(
        "Provider version unbounded", "envs/dev/versions.tf", 'version = "~> 5.80"', 'version = ">= 5.80"', "VER002"
    ),
    Mutation(
        "State locking disabled", "envs/dev/backend.tf", "use_lockfile = true", "use_lockfile = false", "STATE001"
    ),
    Mutation(
        "State encryption disabled", "envs/dev/backend.tf", "encrypt      = true", "encrypt      = false", "STATE001"
    ),
    Mutation(
        "Static keys in provider",
        "envs/dev/providers.tf",
        "region = var.region",
        'region = var.region\n  access_key = "AKIAEXAMPLE"',
        "CRED001",
    ),
]


def mutate(tmp: Path, m: Mutation) -> Path:
    src = ROOT / m.file
    module_copy = tmp / src.parent.name
    shutil.copytree(src.parent, module_copy)
    target = module_copy / src.name
    text = target.read_text(encoding="utf-8")
    assert text.count(m.old) >= 1, f"mutation anchor not found in {m.file}: {m.old!r}"
    target.write_text(text.replace(m.old, m.new, 1), encoding="utf-8")
    return module_copy


@pytest.mark.parametrize("m", MUTATIONS, ids=lambda m: m.name)
def test_mutation_is_caught(tmp_path, m):
    original = {f.rule for f in check_module(load_module(ROOT / Path(m.file).parent))}
    assert original == set()
    found = check_module(load_module(mutate(tmp_path, m)))
    assert m.expect in {f.rule for f in found}, f"{m.name}: expected {m.expect}, got {[str(f) for f in found]}"
