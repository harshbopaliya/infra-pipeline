"""Structural guarantees of the pipeline, checked without running GitHub Actions."""

from __future__ import annotations

import re

import pytest
import yaml

from .conftest import ROOT

WF_TEXT = (ROOT / ".github/workflows/terraform.yml").read_text(encoding="utf-8")
WF = yaml.safe_load(WF_TEXT)
JOBS = WF["jobs"]
TRIGGERS = WF[True]  # PyYAML (YAML 1.1) parses the bare key `on` as boolean True


def steps(job: str) -> list[dict]:
    return JOBS[job]["steps"]


def runs(job: str) -> str:
    return "\n".join(s.get("run", "") for s in steps(job))


def test_triggers():
    assert set(TRIGGERS) == {"pull_request", "push", "schedule", "workflow_dispatch"}
    assert TRIGGERS["push"]["branches"] == ["main"]
    assert TRIGGERS["schedule"][0]["cron"]


def test_no_long_lived_aws_keys_anywhere():
    assert not re.search(
        r"AWS_(ACCESS_KEY_ID|SECRET_ACCESS_KEY|SESSION_TOKEN)|aws-access-key-id|aws-secret-access-key", WF_TEXT
    )
    for job in ("plan", "apply-dev", "apply-prod", "drift"):
        aws = [s for s in steps(job) if s.get("uses", "").startswith("aws-actions/configure-aws-credentials")]
        assert len(aws) == 1 and "role-to-assume" in aws[0]["with"], job
        assert JOBS[job]["permissions"]["id-token"] == "write", job


def test_default_token_is_read_only():
    assert WF["permissions"] == {"contents": "read"}
    assert "id-token" not in JOBS["static"].get("permissions", {})


def test_static_job_runs_every_gate():
    text = runs("static")
    for needle in (
        "terraform fmt -check",
        "validate",
        "init -backend=false",
        "tflint --recursive",
        "pytest",
        "python -m tfpolicy",
    ):
        assert needle in text, needle
    assert any(s.get("uses", "").startswith("bridgecrewio/checkov-action") for s in steps("static"))


def test_plan_runs_per_environment_and_is_published():
    assert JOBS["plan"]["strategy"]["matrix"]["env"] == ["dev", "prod"]
    assert JOBS["plan"]["needs"] == "static"
    assert "-out=tfplan" in runs("plan") and "-detailed-exitcode" in runs("plan")
    upload = next(s for s in steps("plan") if s.get("uses", "").startswith("actions/upload-artifact"))
    assert "${{ github.sha }}" in upload["with"]["name"]
    comment = next(s for s in steps("plan") if s.get("uses", "").startswith("actions/github-script"))
    assert comment["if"] == "github.event_name == 'pull_request'"
    assert "updateComment" in comment["with"]["script"]  # one comment per env, updated in place
    assert JOBS["plan"]["permissions"]["pull-requests"] == "write"


@pytest.mark.parametrize("env", ["dev", "prod"])
def test_apply_only_on_main_from_the_saved_plan(env):
    job = JOBS[f"apply-{env}"]
    assert job["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    assert job["environment"] == env
    assert job["concurrency"] == {"group": f"terraform-apply-{env}", "cancel-in-progress": False}
    dl = next(s for s in steps(f"apply-{env}") if s.get("uses", "").startswith("actions/download-artifact"))
    assert dl["with"]["name"] == f"tfplan-{env}-${{{{ github.sha }}}}"
    applies = [line for line in runs(f"apply-{env}").splitlines() if "terraform apply" in line]
    assert applies and all(line.rstrip().endswith(" tfplan") for line in applies)
    assert "-auto-approve" not in runs(f"apply-{env}")  # a saved plan needs no approval flag; nothing re-plans
    assert "terraform plan" not in runs(f"apply-{env}")


def test_prod_waits_for_dev():
    assert "apply-dev" in JOBS["apply-prod"]["needs"]


def test_pr_runs_cannot_reach_apply_roles():
    # apply jobs are the only ones that declare an environment, and only they can get an apply-role token
    for name, job in JOBS.items():
        if name.startswith("apply-"):
            continue
        assert "environment" not in job, name
        assert "AWS_APPLY_ROLE_ARN" not in yaml.safe_dump(job), name


def test_drift_detection_is_scheduled_and_reports():
    job = JOBS["drift"]
    assert "schedule" in job["if"]
    assert "-detailed-exitcode" in runs("drift")
    assert job["permissions"]["issues"] == "write"


def test_concurrency_never_cancels_main():
    expr = WF["concurrency"]["cancel-in-progress"]
    assert expr == "${{ github.event_name == 'pull_request' }}"
    assert "drift" in WF["concurrency"]["group"]


def test_every_action_is_version_pinned():
    uses = re.findall(r"uses:\s*([^\s#]+)", WF_TEXT)
    assert uses
    for u in uses:
        assert re.search(r"@(v\d+(\.\d+)*|[0-9a-f]{40})$", u), u


def test_aws_jobs_skip_until_an_aws_role_is_configured():
    # Without AWS (a fork, or this repo before bootstrap/ is applied) only the static job runs;
    # apply-dev and apply-prod need plan, so they are skipped with it.
    for name in ("plan", "drift"):
        assert "vars.AWS_PLAN_ROLE_ARN != ''" in JOBS[name]["if"], name
    assert "vars.AWS_PLAN_ROLE_ARN" not in JOBS["static"]["if"]
    assert JOBS["apply-dev"]["needs"] == "plan"
    assert "plan" in JOBS["apply-prod"]["needs"]
