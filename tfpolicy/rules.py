"""The policy rules. Each rule takes one parsed module (directory) and yields Findings.

A rule must fail on examples/insecure and pass on bootstrap/, modules/ and envs/ -- the test
suite asserts both, so no rule can silently become vacuous.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tfpolicy.hcl import Block, Expr, Module, as_list, blocks_named, discover, is_false, is_true, load_module


@dataclass(frozen=True)
class Finding:
    rule: str
    module: str
    file: str
    address: str
    message: str

    def __str__(self) -> str:
        return f"{self.rule}  {self.file}  {self.address}: {self.message}"


Rule = Callable[[Module], Iterator[Finding]]
RULES: dict[str, tuple[str, Rule]] = {}


def rule(rule_id: str, title: str) -> Callable[[Rule], Rule]:
    def register(fn: Rule) -> Rule:
        RULES[rule_id] = (title, fn)
        return fn

    return register


def _f(rule_id: str, m: Module, b: Block, msg: str) -> Finding:
    return Finding(rule_id, m.path.as_posix(), b.file, b.address, msg)


def _refs(value: Any, rtype: str) -> set[str]:
    """Names of `rtype` resources referenced by an expression, e.g. aws_s3_bucket.state.id -> {'state'}."""
    return (
        set(re.findall(rf"\b{re.escape(rtype)}\.([A-Za-z0-9_-]+)\b", str(value))) if isinstance(value, Expr) else set()
    )


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------
OPEN_CIDRS = {"0.0.0.0/0", "::/0"}
PUBLIC_WEB_PORTS = {80, 443}


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _open_ingress_ok(from_port: Any, to_port: Any, protocol: Any, sg_label: str) -> bool:
    """0.0.0.0/0 is allowed only for a load balancer SG, TCP, on exactly port 80 or 443."""
    fp, tp = _int(from_port), _int(to_port)
    is_lb = "alb" in sg_label or "lb" in sg_label.split("_")
    return is_lb and fp is not None and fp == tp and fp in PUBLIC_WEB_PORTS and str(protocol) in ("tcp", "6")


@rule("NET001", "No ingress from 0.0.0.0/0 or ::/0, except a load balancer on 80/443")
def open_ingress(m: Module) -> Iterator[Finding]:
    for b in m.resources("aws_security_group"):
        for ing in blocks_named(b.body, "ingress"):
            cidrs = set(map(str, as_list(ing.get("cidr_blocks")) + as_list(ing.get("ipv6_cidr_blocks"))))
            if cidrs & OPEN_CIDRS and not _open_ingress_ok(
                ing.get("from_port"), ing.get("to_port"), ing.get("protocol"), b.name
            ):
                yield _f(
                    "NET001", m, b, f"inline ingress {ing.get('from_port')}-{ing.get('to_port')} open to the internet"
                )
    for b in m.resources("aws_security_group_rule"):
        if b.body.get("type") != "ingress":
            continue
        cidrs = set(map(str, as_list(b.body.get("cidr_blocks")) + as_list(b.body.get("ipv6_cidr_blocks"))))
        label = " ".join(_refs(b.body.get("security_group_id"), "aws_security_group"))
        if cidrs & OPEN_CIDRS and not _open_ingress_ok(
            b.body.get("from_port"), b.body.get("to_port"), b.body.get("protocol"), label
        ):
            yield _f("NET001", m, b, f"ingress {b.body.get('from_port')}-{b.body.get('to_port')} open to the internet")
    for b in m.resources("aws_vpc_security_group_ingress_rule"):
        cidrs = {str(b.body.get("cidr_ipv4")), str(b.body.get("cidr_ipv6"))}
        label = " ".join(_refs(b.body.get("security_group_id"), "aws_security_group"))
        if cidrs & OPEN_CIDRS and not _open_ingress_ok(
            b.body.get("from_port"), b.body.get("to_port"), b.body.get("ip_protocol"), label
        ):
            yield _f("NET001", m, b, f"ingress {b.body.get('from_port')}-{b.body.get('to_port')} open to the internet")


# ---------------------------------------------------------------------------
# Databases
# ---------------------------------------------------------------------------
DB_TYPES = ("aws_db_instance", "aws_rds_cluster", "aws_rds_cluster_instance")


@rule("RDS001", "Databases are never publicly accessible")
def public_db(m: Module) -> Iterator[Finding]:
    for b in m.resources(*DB_TYPES):
        v = b.body.get("publicly_accessible")
        if v is not None and not is_false(v):
            yield _f("RDS001", m, b, f"publicly_accessible = {v!r} (must be absent or literal false)")


@rule("RDS002", "No hard-coded database passwords (use manage_master_user_password / Secrets Manager)")
def db_password(m: Module) -> Iterator[Finding]:
    for b in m.resources("aws_db_instance", "aws_rds_cluster"):
        for attr in ("password", "master_password"):
            v = b.body.get(attr)
            if isinstance(v, str) and not isinstance(v, Expr):
                yield _f("RDS002", m, b, f"{attr} is a literal string")
        if (
            b.type == "aws_db_instance"
            and b.body.get("replicate_source_db") is None
            and b.body.get("password") is None
            and not is_true(b.body.get("manage_master_user_password"))
        ):
            yield _f("RDS002", m, b, "no password source: set manage_master_user_password = true")


# ---------------------------------------------------------------------------
# Encryption at rest
# ---------------------------------------------------------------------------
def _buckets_with(m: Module, companion: str, predicate: Callable[[dict], bool] = lambda _b: True) -> set[str]:
    names: set[str] = set()
    for c in m.resources(companion):
        if predicate(c.body):
            names |= _refs(c.body.get("bucket"), "aws_s3_bucket")
    return names


@rule("ENC001", "Every S3 bucket has default server-side encryption configured")
def s3_encryption(m: Module) -> Iterator[Finding]:
    encrypted = _buckets_with(m, "aws_s3_bucket_server_side_encryption_configuration")
    for b in m.resources("aws_s3_bucket"):
        if b.name not in encrypted and not b.body.get("server_side_encryption_configuration"):
            yield _f("ENC001", m, b, "no aws_s3_bucket_server_side_encryption_configuration for this bucket")


@rule("ENC002", "RDS storage is encrypted")
def rds_encryption(m: Module) -> Iterator[Finding]:
    for b in m.resources("aws_db_instance", "aws_rds_cluster"):
        if b.body.get("replicate_source_db") is None and not is_true(b.body.get("storage_encrypted")):
            yield _f("ENC002", m, b, "storage_encrypted must be literal true")


@rule("ENC003", "EBS volumes, instance disks and launch-template disks are encrypted")
def ebs_encryption(m: Module) -> Iterator[Finding]:
    for b in m.resources("aws_ebs_volume"):
        if not is_true(b.body.get("encrypted")):
            yield _f("ENC003", m, b, "encrypted must be literal true")
    for b in m.resources("aws_instance"):
        for name in ("root_block_device", "ebs_block_device"):
            for dev in blocks_named(b.body, name):
                if not is_true(dev.get("encrypted")):
                    yield _f("ENC003", m, b, f"{name} not encrypted")
    for b in m.resources("aws_launch_template"):
        for bdm in blocks_named(b.body, "block_device_mappings"):
            for ebs in blocks_named(bdm, "ebs"):
                if not is_true(ebs.get("encrypted")):
                    yield _f("ENC003", m, b, f"block device {bdm.get('device_name')} not encrypted")


# ---------------------------------------------------------------------------
# IAM
# ---------------------------------------------------------------------------
POLICY_RESOURCES = {
    "aws_iam_policy": ("policy",),
    "aws_iam_role_policy": ("policy",),
    "aws_iam_user_policy": ("policy",),
    "aws_iam_group_policy": ("policy",),
    "aws_iam_role": ("assume_role_policy",),
}
ADMIN_POLICIES = ("AdministratorAccess", "IAMFullAccess", "PowerUserAccess")


def _statement_problem(effect: str, actions: list[str], not_actions: list[str], resources: list[str]) -> str | None:
    if effect.lower() != "allow":
        return None  # broad Deny statements are guardrails, not grants
    if any(a in ("*", "*:*") for a in actions) and "*" in resources:
        return 'Allow "*" on "*" (full admin)'
    if not_actions and "*" in resources:
        return 'Allow NotAction on "*" (effectively admin)'
    if any(a.lower() in ("iam:*", "sts:*") for a in actions):
        return f"Allow {[a for a in actions if a.lower() in ('iam:*', 'sts:*')]} (privilege escalation)"
    return None


def _json_statements(doc: str) -> Iterable[dict]:
    try:
        parsed = json.loads(doc)
    except ValueError:
        return []
    return as_list(parsed.get("Statement")) if isinstance(parsed, dict) else []


@rule("IAM001", 'No Allow of "*" actions on "*" resources, and no iam:* / sts:* grants')
def iam_wildcards(m: Module) -> Iterator[Finding]:
    for b in m.data("aws_iam_policy_document"):
        for st in blocks_named(b.body, "statement"):
            problem = _statement_problem(
                str(st.get("effect", "Allow")),
                [str(a) for a in as_list(st.get("actions"))],
                [str(a) for a in as_list(st.get("not_actions"))],
                [str(r) for r in as_list(st.get("resources"))],
            )
            if problem:
                sid = f"statement {st['sid']!r}: " if st.get("sid") else ""
                yield _f("IAM001", m, b, f"{sid}{problem}")
    for b in m.resources(*POLICY_RESOURCES):
        for attr in POLICY_RESOURCES[b.type]:
            doc = b.body.get(attr)
            if isinstance(doc, str) and not isinstance(doc, Expr):
                for st in _json_statements(doc):
                    problem = _statement_problem(
                        str(st.get("Effect", "")),
                        [str(a) for a in as_list(st.get("Action"))],
                        [str(a) for a in as_list(st.get("NotAction"))],
                        [str(r) for r in as_list(st.get("Resource"))],
                    )
                    if problem:
                        yield _f("IAM001", m, b, f"{attr}: {problem}")


@rule("IAM002", "IAM policies are built with aws_iam_policy_document (statically checkable)")
def iam_policy_documents(m: Module) -> Iterator[Finding]:
    for b in m.resources(*POLICY_RESOURCES):
        for attr in POLICY_RESOURCES[b.type]:
            doc = b.body.get(attr)
            if isinstance(doc, Expr) and "data.aws_iam_policy_document." not in doc:
                yield _f(
                    "IAM002",
                    m,
                    b,
                    f"{attr} is an expression ({doc[:40]}...) that cannot be verified; use aws_iam_policy_document",
                )


@rule("IAM003", "No AWS-managed admin policies attached (AdministratorAccess, IAMFullAccess, PowerUserAccess)")
def iam_admin_attachments(m: Module) -> Iterator[Finding]:
    attach = (
        "aws_iam_role_policy_attachment",
        "aws_iam_user_policy_attachment",
        "aws_iam_group_policy_attachment",
        "aws_iam_policy_attachment",
    )
    for b in m.resources(*attach):
        arn = str(b.body.get("policy_arn", ""))
        if any(arn.endswith(f"policy/{p}") for p in ADMIN_POLICIES):
            yield _f("IAM003", m, b, f"attaches {arn}")
    for b in m.resources("aws_iam_role"):
        for arn in map(str, as_list(b.body.get("managed_policy_arns"))):
            if any(arn.endswith(f"policy/{p}") for p in ADMIN_POLICIES):
                yield _f("IAM003", m, b, f"managed_policy_arns includes {arn}")


# ---------------------------------------------------------------------------
# Tagging
# ---------------------------------------------------------------------------
REQUIRED_DEFAULT_TAGS = {"Project", "Environment", "Owner", "ManagedBy"}

# AWS resource types that do not accept a `tags` argument (they are tagged through their parent or
# not at all). Anything not listed here must set `tags`, at least a Name.
UNTAGGABLE = {
    "aws_route",
    "aws_route_table_association",
    "aws_main_route_table_association",
    "aws_security_group_rule",
    "aws_network_acl_rule",
    "aws_network_acl_association",
    "aws_iam_role_policy",
    "aws_iam_role_policy_attachment",
    "aws_iam_user_policy",
    "aws_iam_user_policy_attachment",
    "aws_iam_group_policy",
    "aws_iam_group_policy_attachment",
    "aws_iam_policy_attachment",
    "aws_kms_alias",
    "aws_s3_bucket_public_access_block",
    "aws_s3_bucket_versioning",
    "aws_s3_bucket_policy",
    "aws_s3_bucket_server_side_encryption_configuration",
    "aws_s3_bucket_ownership_controls",
    "aws_s3_bucket_lifecycle_configuration",
    "aws_s3_bucket_logging",
    "aws_s3_bucket_acl",
    "aws_ebs_encryption_by_default",
    "aws_ecs_cluster_capacity_providers",
    "aws_appautoscaling_policy",
    "aws_lb_target_group_attachment",
    "aws_lb_listener_certificate",
    "aws_volume_attachment",
    "aws_db_instance_role_association",
}


@rule("TAG001", f"Every aws provider sets default_tags with {sorted(REQUIRED_DEFAULT_TAGS)}")
def provider_default_tags(m: Module) -> Iterator[Finding]:
    for b in m.of("provider", "aws"):
        tags: dict = {}
        for dt in blocks_named(b.body, "default_tags"):
            t = dt.get("tags")
            tags.update(t if isinstance(t, dict) else {})
        missing = REQUIRED_DEFAULT_TAGS - set(tags)
        if missing:
            yield _f("TAG001", m, b, f"default_tags missing {sorted(missing)}")


@rule("TAG002", "Every taggable AWS resource sets tags (at least Name)")
def resource_tags(m: Module) -> Iterator[Finding]:
    for b in m.resources():
        if b.type.startswith("aws_") and b.type not in UNTAGGABLE and not b.body.get("tags"):
            yield _f("TAG002", m, b, "no tags")


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------
def _bounded(constraint: Any) -> bool:
    """True if a version constraint has an upper bound: ~>, <, <=, = or a bare exact version."""
    if not isinstance(constraint, str) or isinstance(constraint, Expr):
        return False
    parts = [p.strip() for p in constraint.split(",")]
    return any(p.startswith(("~>", "<", "=")) or p[:1].isdigit() for p in parts if p)


@rule("VER001", "Terraform core version is pinned with an upper bound")
def terraform_version(m: Module) -> Iterator[Finding]:
    tf_blocks = list(m.of("terraform"))
    has_code = any(b.kind in ("resource", "module", "data") for b in m.blocks)
    if not has_code:
        return
    versions = [b.body.get("required_version") for b in tf_blocks if b.body.get("required_version")]
    if not versions:
        anchor = tf_blocks[0] if tf_blocks else next(b for b in m.blocks if b.kind in ("resource", "module", "data"))
        yield _f("VER001", m, anchor, "no required_version")
    elif not any(_bounded(v) for v in versions):
        yield _f("VER001", m, tf_blocks[0], f"required_version {versions[0]!r} has no upper bound")


@rule("VER002", "Every provider is declared in required_providers with a source and a bounded version")
def provider_versions(m: Module) -> Iterator[Finding]:
    declared: dict[str, dict] = {}
    for b in m.of("terraform"):
        for rp in blocks_named(b.body, "required_providers"):
            for name, spec in rp.items():
                declared[name] = spec if isinstance(spec, dict) else {"version": spec}
                if not isinstance(spec, dict) or not spec.get("source"):
                    yield _f("VER002", m, b, f"provider {name!r} has no source")
                if not _bounded(declared[name].get("version")):
                    yield _f(
                        "VER002",
                        m,
                        b,
                        f"provider {name!r} version {declared[name].get('version')!r} has no upper bound",
                    )
    used = {b.type.split("_", 1)[0] for b in m.blocks if b.kind in ("resource", "data")}
    used |= {b.type for b in m.of("provider")}
    for prov in sorted(used - set(declared) - {"terraform"}):
        anchor = next(
            b
            for b in m.blocks
            if b.kind in ("resource", "data", "provider") and (b.type == prov or b.type.startswith(prov + "_"))
        )
        yield _f("VER002", m, anchor, f"provider {prov!r} used but not in required_providers")


# ---------------------------------------------------------------------------
# S3 and state
# ---------------------------------------------------------------------------
PAB_FLAGS = ("block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets")


@rule("S3001", "Every S3 bucket (including the state bucket) has a public access block with all four flags true")
def s3_public_access(m: Module) -> Iterator[Finding]:
    blocked = _buckets_with(
        m, "aws_s3_bucket_public_access_block", lambda body: all(is_true(body.get(f)) for f in PAB_FLAGS)
    )
    for b in m.resources("aws_s3_bucket"):
        if b.name not in blocked:
            yield _f("S3001", m, b, "no aws_s3_bucket_public_access_block with all four flags true")


@rule("S3002", "Every S3 bucket has versioning enabled")
def s3_versioning(m: Module) -> Iterator[Finding]:
    def enabled(body: dict) -> bool:
        return any(vc.get("status") == "Enabled" for vc in blocks_named(body, "versioning_configuration"))

    versioned = _buckets_with(m, "aws_s3_bucket_versioning", enabled)
    for b in m.resources("aws_s3_bucket"):
        if b.name not in versioned:
            yield _f("S3002", m, b, "no aws_s3_bucket_versioning with status Enabled")


@rule("STATE001", "S3 backends encrypt state and use locking (use_lockfile or dynamodb_table)")
def backend(m: Module) -> Iterator[Finding]:
    for b in m.of("terraform"):
        for be in as_list(b.body.get("backend")):
            for kind, cfg in be.items():
                if kind != "s3":
                    yield _f("STATE001", m, b, f"backend {kind!r}: only the encrypted, locked S3 backend is allowed")
                    continue
                if not is_true(cfg.get("encrypt")):
                    yield _f("STATE001", m, b, "backend s3 without encrypt = true")
                if not is_true(cfg.get("use_lockfile")) and not cfg.get("dynamodb_table"):
                    yield _f("STATE001", m, b, "backend s3 without locking (use_lockfile = true)")


@rule("CRED001", "No static credentials in provider blocks (CI uses OIDC)")
def static_credentials(m: Module) -> Iterator[Finding]:
    for b in m.of("provider"):
        for attr in ("access_key", "secret_key", "token"):
            if b.body.get(attr) is not None:
                yield _f("CRED001", m, b, f"provider sets {attr}")


# ---------------------------------------------------------------------------
def check_module(m: Module, only: Iterable[str] | None = None) -> list[Finding]:
    selected = set(only) if only else set(RULES)
    return [f for rid, (_title, fn) in RULES.items() if rid in selected for f in fn(m)]


def check_paths(paths: list[str | Path], only: Iterable[str] | None = None) -> list[Finding]:
    return [f for d in discover(paths) for f in check_module(load_module(d), only)]
