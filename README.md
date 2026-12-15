# Infrastructure Through a Pipeline (Terraform, AWS)

A production-style AWS stack, written as reviewed Terraform and shipped only through CI. It runs a
containerised service behind an ALB, with a Multi-AZ Postgres database, across 3 availability zones.

> **Nothing here has been applied to AWS.** There were no cloud credentials, and Terraform wasn't
> installed on the build machine (see [Limitations](#limitations)). Everything under *Results* was run
> locally, and the outputs are in [`reports/`](reports/).

## Overview

- **Network:** a VPC with public, private and data subnet tiers; NAT per AZ, or a single NAT in
  dev; flow logs; NACLs.
- **App:** an ECS Fargate service behind a public ALB.
- **Database:** RDS Postgres, Multi-AZ, encrypted, never public, with its password managed in
  Secrets Manager.
- **IAM:** least-privilege task roles, and GitHub OIDC deploy roles scoped per environment. There
  are no long-lived keys anywhere.
- **State:** a versioned, KMS-encrypted S3 backend with S3-native locking, created by a
  `bootstrap/` stack.
- **Pipeline:** on a PR it runs fmt, validate, tflint, checkov and the policy tests, then plans
  each environment and comments the plan on the PR. On merge it applies dev from the saved plan,
  then prod behind required reviewers. A schedule runs drift detection.
- **Policy-as-code:** 17 Python rules over the HCL. They need no cloud credentials and no
  terraform binary. They pass on the real modules and fail on a deliberately insecure fixture.

## Architecture

```mermaid
flowchart LR
    U([internet]) -->|443 / 80→301| ALB
    subgraph VPC["VPC · 3 AZs"]
      subgraph pub[public ×3]
        ALB[ALB]
        NAT[NAT ×3 prod / ×1 dev]
      end
      subgraph priv[private ×3]
        ECS[Fargate tasks ×3+]
      end
      subgraph data[data ×3 · no internet route]
        RDS[(Postgres Multi-AZ<br/>KMS · force_ssl)]
      end
    end
    ALB -->|SG: app_port from alb only| ECS
    ECS -->|SG: 5432 from app only| RDS
    ECS -->|443| NAT --> IGW[IGW]
    SM[Secrets Manager<br/>RDS-managed secret] -.->|injected at start| ECS
```

More detail is in [`docs/architecture.md`](docs/architecture.md): the SG/NACL tables, module
wiring and the IAM model.

```mermaid
flowchart LR
    PR[PR] --> S[static:<br/>fmt · validate · tflint<br/>checkov · tfpolicy · pytest]
    S --> PL[plan dev + plan prod<br/>PR comment + artifact]
    PL -->|merge| M[main: static → re-plan]
    M --> AD[apply dev<br/>saved plan · smoke test]
    AD --> RV{{prod reviewers}}
    RV --> AP[apply prod<br/>saved plan · smoke test]
    C[(cron)] --> DR[drift: plan -detailed-exitcode<br/>→ issue]
```

## Tech stack

- **Infrastructure:** Terraform `>= 1.10.0, < 2.0.0` (CI pins 1.10.5) with the `hashicorp/aws`
  provider `>= 5.80.0, < 6.0.0`
- **AWS services:** VPC, ALB, ECS Fargate, RDS for PostgreSQL 16, S3, KMS, Secrets Manager, IAM
  (including the GitHub OIDC provider)
- **Policy engine:** Python 3.11+, `python-hcl2` 8.x, with pytest, ruff and PyYAML as dev extras
- **CI:** GitHub Actions, `hashicorp/setup-terraform@v3`, tflint v0.55.0, and checkov (3.4.14 for
  the reports in this repo; CI uses `bridgecrewio/checkov-action@v12`)

## Project structure

```
bootstrap/              one-time stack: state bucket + CMK, GitHub OIDC provider, plan/apply roles, permissions boundary
modules/network         VPC, 3×3 subnets, IGW, NAT (per-AZ | single), route tables, S3 endpoint, NACLs, SG chain, flow logs
modules/app             ALB (+ access-log bucket), target group, listeners, ECS cluster/service/task def, autoscaling
modules/data            RDS Postgres 16 (Multi-AZ, CMK, managed secret, force_ssl), subnet + parameter group
modules/iam             ECS execution role + task role (bounded, least privilege)
modules/github-oidc     OIDC provider, read-only plan role, apply role per environment, workload boundary
envs/dev, envs/prod     identical main.tf; differ only in terraform.tfvars + backend.tf
examples/insecure       deliberately insecure fixture: every policy rule must fire on it
tfpolicy/               policy engine: rules.py (17 rules), hcl.py (python-hcl2), fmtcheck.py (approximate fmt checker), __main__.py (CLI)
tests/                  104 tests: rule unit tests, repo compliance, mutation tests, workflow structure, fmt
.github/                workflows/terraform.yml, CODEOWNERS, PR template, dependabot
.tflint.hcl             tflint config (Terraform plugin, local module calls)
docs/                   architecture · state & locking · delivery & rollback · cost
reports/                outputs of every validation actually run
scripts/run_validations.sh  runs every validation that needs no cloud credentials and writes reports/
```

## Getting started

Prerequisites: Python 3.11 or newer. Terraform 1.10.x is only needed for the `terraform fmt` and
`validate` steps; CI uses 1.10.5.

```bash
pip install -e ".[dev]"
```

### Deploying to AWS (not done here)

1. Set your account ID, repo and region in `bootstrap/terraform.tfvars`. As an admin, run
   `terraform apply` in `bootstrap/`, then migrate its state using `backend.tf.example`.
2. Put the bucket name in `envs/*/backend.tf` and the account IDs in `envs/*/terraform.tfvars`.
   Set a real ACM certificate for prod.
3. In GitHub, create the repository variable `AWS_PLAN_ROLE_ARN`. Create Environments `dev` and
   `prod`, each with its own `AWS_APPLY_ROLE_ARN`; give `prod` required reviewers and a `main`-only
   branch rule. Then protect `main` (see
   [`docs/delivery-and-rollback.md`](docs/delivery-and-rollback.md)). Until `AWS_PLAN_ROLE_ARN`
   exists, the workflow runs only the static checks; plan, apply and drift are skipped instead of
   failing.
4. Commit `.terraform.lock.hcl` from a first `terraform init` in each root.

## Testing

```bash
pytest                                   # 104 tests, no credentials
python -m tfpolicy                       # bootstrap/ modules/ envs/ → 0 findings
python -m tfpolicy examples/insecure     # 26 findings, exit 1
python -m tfpolicy.fmtcheck bootstrap modules envs
CHECKOV=checkov bash scripts/run_validations.sh   # regenerates reports/

# with terraform 1.10.x installed (what CI does):
terraform fmt -check -recursive
for d in bootstrap envs/dev envs/prod modules/*; do terraform -chdir=$d init -backend=false && terraform -chdir=$d validate; done
```

The CI job `static` in `.github/workflows/terraform.yml` runs `terraform fmt`, `validate`, tflint,
checkov and the policy tests on every PR.

## Results

All of these ran locally on Windows 11 with Python 3.12. Commands are in
`scripts/run_validations.sh`, and full outputs are in `reports/`.

| Validation | Result |
|---|---|
| `pytest` | **104 passed** ([`reports/pytest.txt`](reports/pytest.txt)) |
| `python -m tfpolicy bootstrap modules envs` | 8 modules, 17 rules, **0 findings**, exit 0 |
| `python -m tfpolicy examples/insecure` | **26 findings; all 17 rules fire**, exit 1 |
| Mutation tests: one-line breakages of the *real* code | **19 / 19 caught** by the expected rule |
| checkov 3.4.14 on the repo (fixture excluded) | **339 passed, 0 failed, 48 skipped.** Every skip is an inline `checkov:skip` with a reason (35 in code; modules instantiated by both envs count twice) |
| checkov 3.4.14 on `examples/insecure` | 43 passed, **58 failed**: an independent tool agrees the fixture is bad |
| `ruff check .` | clean |
| `tfpolicy.fmtcheck` (approximate `terraform fmt -check`) | 41 files, 0 need formatting |
| `terraform fmt` / `validate`, `tflint` | **Not run locally.** No terraform binary, and Docker wasn't running. CI runs them (job `static`) |

The mutation tests copy a real module, change one line, and require the matching rule to fire:

| Mutation | Caught by |
|---|---|
| `publicly_accessible = true` on RDS | RDS001 |
| hard-coded `password` instead of `manage_master_user_password` | RDS002 |
| `storage_encrypted = false` | ENC002 |
| ALB SG rule changed from 443 to 22 | NET001 |
| internet-facing 443 rule moved from SG `alb` to SG `app` | NET001 |
| logs bucket `block_public_policy = false` | S3001 |
| state bucket versioning `Suspended` | S3002 |
| state bucket SSE config pointing at a different bucket | ENC001 |
| deploy role `iam:CreateRole` → `iam:*` | IAM001 |
| execution role statement → `*` on `*` | IAM001 |
| policy switched to inline `jsonencode` | IAM002 |
| plan role `ReadOnlyAccess` → `AdministratorAccess` | IAM003 |
| `Owner` removed from provider `default_tags` | TAG001 |
| `tags` removed from the VPC | TAG002 |
| `required_version` `~> 1.10.0` → `>= 1.10.0` | VER001 |
| provider `~> 5.80` → `>= 5.80` | VER002 |
| `use_lockfile = false` | STATE001 |
| `encrypt = false` | STATE001 |
| `access_key` added to the provider | CRED001 |

Size: 79 resource blocks across 8 Terraform directories (count and for_each expand this into more
resources per environment); 43 variables with `validation` blocks.

## Policy rules (`python -m tfpolicy --list`)

| ID | Rule |
|---|---|
| NET001 | No ingress from `0.0.0.0/0` or `::/0`, except a load-balancer SG on TCP 80/443 exactly |
| RDS001 | Databases never publicly accessible: the attribute must be absent or literally `false` |
| RDS002 | No literal DB passwords; a password source is required (`manage_master_user_password`) |
| ENC001 | Every S3 bucket has an SSE configuration resource pointing at it |
| ENC002 | RDS `storage_encrypted` is literally `true` (a variable could be false in some tfvars) |
| ENC003 | EBS volumes, instance disks and launch-template disks are encrypted |
| IAM001 | No Allow of `*` on `*`, no Allow+NotAction on `*`, no `iam:*` / `sts:*` (Deny statements are exempt) |
| IAM002 | Policies are built with `aws_iam_policy_document`, so the rule above can actually read them |
| IAM003 | No AdministratorAccess / IAMFullAccess / PowerUserAccess attachments |
| TAG001 | Every `aws` provider has `default_tags` with Project, Environment, Owner, ManagedBy |
| TAG002 | Every taggable resource sets `tags` (types that can't be tagged are allow-listed) |
| VER001 | `required_version` has an upper bound |
| VER002 | Every used provider is in `required_providers` with a source and a bounded version |
| S3001 | Every bucket, including the state bucket, has a public access block with all four flags `true` |
| S3002 | Every bucket has versioning `Enabled` |
| STATE001 | S3 backends set `encrypt = true` and lock (`use_lockfile` or `dynamodb_table`); other backends are rejected |
| CRED001 | No `access_key` / `secret_key` / `token` in provider blocks |

## Design decisions

- **Plan and apply are different roles, and apply is bound to a GitHub Environment.**
  - The plan role trusts `pull_request` and `main` tokens. It's read-only, and has explicit denies
    on `GetSecretValue`, SSM parameters, object reads outside the state bucket, and `kms:Decrypt`
    outside the state key. A malicious PR can't read data, even though PR code executes during
    `plan`.
  - The apply roles trust only `sub = repo:…:environment:<env>`. A job only gets that subject if
    it runs in the Environment, and the `prod` Environment has required reviewers and a `main`-only
    branch rule. So prod access is gated by GitHub's approval, not by the YAML, which anyone could
    edit on a branch.
- **The deploy role can't mint an admin.** It can only create, or attach policies to, roles named
  `<project>-<env>-*`, and only if they carry the workload permissions boundary (the
  `iam:PermissionsBoundary` condition). An explicit deny stops it removing the boundary or editing
  the boundary policy. `iam:PassRole` is limited to ECS tasks and flow logs.
- **Apply executes the saved plan, re-planned on the merge commit.** The PR plan is for review; the
  plan of `main` is what gets applied, from the artifact named by SHA. If state moved in between,
  Terraform refuses the stale plan rather than applying something unreviewed.
- **Both environments run identical code.** `envs/dev/main.tf` equals `envs/prod/main.tf`, and a
  test enforces it. Differences live in tfvars, and the prod requirements are variable validations
  on the shared code: prod must be Multi-AZ, have deletion protection and set a certificate.
  Skipping the dev stage can't produce a prod-only bug from a prod-only code path.
- **S3-native locking (`use_lockfile`)** instead of a DynamoDB table. It's one less resource and
  one less IAM grant, and DynamoDB locking is deprecated in Terraform 1.11+. Lock files are the
  only objects the plan role may write. See [`docs/state-and-locking.md`](docs/state-and-locking.md).
- **Security groups chain by SG reference** (internet → alb → app → db), all defined in `network`.
  Neither `app` nor `data` can widen the other's rules, and the module graph has no cycles.
- **No secrets in state or in PR comments.** RDS generates and rotates the master password in
  Secrets Manager (`manage_master_user_password`). ECS injects it at task start through the
  execution role. Terraform only ever sees the ARN.
- **`wait_for_steady_state` and the deployment circuit breaker**: a broken image fails the apply
  and rolls ECS back, instead of the pipeline reporting green.
- **`allowed_account_ids` in every provider**, so a plan for one account can't be applied with
  another account's credentials.
- **Policy rules distrust variables.** `storage_encrypted = var.x` fails ENC002, because the rule
  can't prove what every tfvars will pass. Security-critical attributes are literals in the
  modules, and environment-specific ones (Multi-AZ, deletion protection) are enforced by
  validation blocks.
- **Why our own policy engine as well as checkov?** checkov is broad, but its IAM checks also
  flagged a permissions boundary and KMS key policies (false positives, skipped with reasons), and
  it has no notion of "only the ALB may be internet-facing". The 17 rules here encode *this* repo's
  standards, run in milliseconds, and are tested both ways.

## Docs

- [Architecture, SG/NACL design, IAM model](docs/architecture.md)
- [State management and locking](docs/state-and-locking.md)
- [Change flow PR → prod, and rollback](docs/delivery-and-rollback.md)
- [Cost notes: dev vs prod](docs/cost.md). Fixed cost is roughly $70/month for dev and $430+/month
  for prod. The big items are 3 NAT gateways (about $99) and Multi-AZ RDS, which doubles the
  instance cost.

## Limitations

- **No apply, no plan, no `terraform validate` was run.** There were no AWS credentials, and the
  terraform binary wasn't installed. Docker Desktop wasn't running, so the pinned
  `hashicorp/terraform` image couldn't be used either.
  - The HCL parses with python-hcl2, all 17 policy rules pass on it, and checkov (which evaluates
    the HCL itself) passes it.
  - Errors only the Terraform/AWS provider schema would catch, such as a wrong argument name or
    type, are therefore still possible until CI's `validate` runs.
  - `tfpolicy.fmtcheck` re-implements only hclwrite's indentation and alignment rules. It isn't
    `terraform fmt`.
- **The workflow has never run on GitHub.** Its structure is checked by 12 tests in
  `tests/test_workflow.py` (OIDC-only, apply gated to main + Environment, saved-plan apply,
  concurrency, pinned actions), but it hasn't been executed. Actions are pinned to major-version
  tags, not commit SHAs. SHA pinning plus Dependabot is the stricter option.
- **`.terraform.lock.hcl` is not committed.** It can only be generated by `terraform init`. Without
  it, `init` in the apply job could select a newer provider than the plan used within `~> 5.80`.
  Committing it is step 4 under *Deploying to AWS*.
- **The AWS provider is pinned to 5.x** (`~> 5.80`). The 6.x line changes some arguments
  (for example `aws_region.name` → `region`), and a migration would be its own PR.
- **One AWS account for both environments** (placeholder `111111111111`). IAM and state
  prefixes separate them, but an account per environment (AWS Organizations, SCPs) is the proper
  boundary. The apply roles still hold service wildcards such as `ec2:*`; see the IAM model doc
  for what constrains them.
- **Not included:** WAF on the ALB, interface VPC endpoints, KMS encryption of CloudWatch log
  groups, RDS enhanced monitoring, cross-region replication of the state bucket. Each is a
  documented `checkov:skip` with its reason, and they're listed in the cost notes.
- **The policy engine is static.** It sees literals and references, not evaluated values: a CIDR
  built by a function call, or a module input that flows into an SG rule, isn't resolved. For that
  you'd run checks on `terraform show -json tfplan`, which needs a real plan.
- The sample image (`nginx-unprivileged`) comes from Docker Hub. A real service would pull from a
  private ECR repository with immutable tags (`ecr_repository_arns` on the iam module).
