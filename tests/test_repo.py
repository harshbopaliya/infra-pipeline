"""The real modules pass every rule; the insecure fixture fails every rule; envs stay in lockstep."""

from __future__ import annotations

import re

import pytest

from tfpolicy import RULES, check_module, check_paths, load_module
from tfpolicy.__main__ import main as cli
from tfpolicy.hcl import discover

from .conftest import ROOT

REAL = [ROOT / "bootstrap", ROOT / "modules", ROOT / "envs"]
MODULE_DIRS = discover(REAL)
INSECURE = ROOT / "examples" / "insecure"


def test_all_terraform_directories_are_found():
    names = {d.relative_to(ROOT).as_posix() for d in MODULE_DIRS}
    assert names == {
        "bootstrap",
        "envs/dev",
        "envs/prod",
        "modules/app",
        "modules/data",
        "modules/github-oidc",
        "modules/iam",
        "modules/network",
    }


@pytest.mark.parametrize("module_dir", MODULE_DIRS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_real_module_has_no_findings(module_dir):
    findings = check_module(load_module(module_dir))
    assert findings == [], "\n".join(map(str, findings))


@pytest.mark.parametrize("rule_id", list(RULES))
def test_every_rule_fires_on_the_insecure_fixture(rule_id):
    """Proves no rule is vacuous: each one must catch something in examples/insecure."""
    assert check_module(load_module(INSECURE), [rule_id]), f"{rule_id} found nothing in the insecure fixture"


def test_cli_exit_codes(capsys):
    assert cli([str(p) for p in REAL]) == 0
    assert cli([str(INSECURE)]) == 1
    out = capsys.readouterr().out
    assert "NET001" in out and "findings" in out


def test_rules_inspect_a_meaningful_amount_of_code():
    """Guard against a parser regression that silently returns nothing (all rules would 'pass')."""
    resources = [b for d in MODULE_DIRS for b in load_module(d).blocks if b.kind == "resource"]
    assert len(resources) >= 70
    types = {b.type for b in resources}
    for t in (
        "aws_vpc",
        "aws_nat_gateway",
        "aws_db_instance",
        "aws_ecs_service",
        "aws_lb",
        "aws_s3_bucket",
        "aws_iam_role",
        "aws_flow_log",
    ):
        assert t in types
    assert check_paths(REAL) == []


def test_dev_and_prod_run_identical_code():
    for name in ("main.tf", "variables.tf", "outputs.tf", "versions.tf", "providers.tf"):
        dev = (ROOT / "envs/dev" / name).read_text(encoding="utf-8")
        prod = (ROOT / "envs/prod" / name).read_text(encoding="utf-8")
        assert dev == prod, f"envs/dev/{name} and envs/prod/{name} differ; put differences in tfvars"


def _tfvars(env: str) -> dict:
    import hcl2

    with (ROOT / f"envs/{env}/terraform.tfvars").open(encoding="utf-8") as fh:
        raw = hcl2.load(fh)
    return {k: (v.strip('"') if isinstance(v, str) else v) for k, v in raw.items() if not k.startswith("__")}


def test_environment_sizing_differs_where_it_should():
    dev, prod = _tfvars("dev"), _tfvars("prod")
    assert dev["environment"] == "dev" and prod["environment"] == "prod"
    assert dev["single_nat_gateway"] is True and prod["single_nat_gateway"] is False
    assert dev["db_multi_az"] is False and prod["db_multi_az"] is True
    assert prod["db_deletion_protection"] is True
    assert len(prod["azs"]) == 3 and prod["min_capacity"] >= len(prod["azs"])  # a task in every AZ
    assert prod["certificate_arn"].startswith("arn:aws:acm:")
    assert dev["vpc_cidr"] != prod["vpc_cidr"]  # peering / VPN later needs non-overlapping ranges


def test_each_environment_has_its_own_state_key():
    keys = {}
    for env in ("dev", "prod"):
        text = (ROOT / f"envs/{env}/backend.tf").read_text(encoding="utf-8")
        keys[env] = re.search(r'key\s*=\s*"([^"]+)"', text).group(1)
        assert re.search(r"use_lockfile\s*=\s*true", text)
    assert keys == {"dev": "envs/dev/terraform.tfstate", "prod": "envs/prod/terraform.tfstate"}


def test_every_variable_and_output_is_documented_and_typed():
    for d in MODULE_DIRS:
        for b in load_module(d).blocks:
            if b.kind == "variable":
                assert b.body.get("description") and b.body.get("type"), f"{d}: variable {b.name}"
            if b.kind == "output":
                assert b.body.get("description"), f"{d}: output {b.name}"


def test_modules_validate_their_inputs():
    count = sum(
        1 for d in MODULE_DIRS for b in load_module(d).blocks if b.kind == "variable" and b.body.get("validation")
    )
    assert count >= 30


def test_ci_terraform_version_satisfies_roots():
    wf = (ROOT / ".github/workflows/terraform.yml").read_text(encoding="utf-8")
    ci = re.search(r'TF_VERSION: "(\d+)\.(\d+)\.(\d+)"', wf).groups()
    for root in ("bootstrap", "envs/dev", "envs/prod"):
        text = (ROOT / root / "versions.tf").read_text(encoding="utf-8")
        major, minor = re.search(r'required_version = "~> (\d+)\.(\d+)\.\d+"', text).groups()
        assert (ci[0], ci[1]) == (major, minor), root
