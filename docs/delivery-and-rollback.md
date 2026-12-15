# How a change reaches prod, and how to undo it

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Engineer
    participant GH as GitHub (PR)
    participant CI as Actions: static
    participant P as Actions: plan [dev, prod]
    participant AWS as AWS (plan role, read-only)
    participant A1 as apply-dev (Environment dev)
    participant R as Reviewers (Environment prod)
    participant A2 as apply-prod (Environment prod)
    Dev->>GH: open PR (CODEOWNERS auto-requested)
    GH->>CI: fmt -check · validate ×8 · tflint · checkov · pytest + tfpolicy
    CI-->>GH: fail fast on any finding
    GH->>P: plan per env (OIDC → plan role)
    P->>AWS: refresh + plan -out=tfplan (takes S3 lock)
    P-->>GH: plan comment per env (updated in place), artifact tfplan-<env>-<sha>
    Dev->>GH: approval from code owners → merge
    GH->>CI: push to main: static again
    GH->>P: plan again on the merge commit (this is the plan that gets applied)
    P->>A1: artifact tfplan-dev-<sha>
    A1->>AWS: OIDC → apply-dev role · terraform apply tfplan · ECS waits for steady state
    A1->>A1: smoke test: GET <url>/ until 2xx (5 min max)
    A1->>R: prod deployment waits
    R-->>A2: approve (they read the prod plan from the run summary / artifact)
    A2->>AWS: OIDC → apply-prod role · terraform apply tfplan · smoke test
```

## Why each step is there

| Step | Protects against |
|---|---|
| `fmt -check`, `validate`, `tflint` | Syntax and type errors, unused declarations, invalid instance types (tflint-aws), undocumented variables |
| `checkov` + `tfpolicy` | Insecure configuration: open SGs, public or unencrypted data, admin IAM, missing tags, unpinned versions, unlocked state |
| Plan for **both** envs on every PR | Reviewers see the prod impact before merge, not after dev has already changed |
| Plan comment updated in place | One readable comment per environment, not a new wall of text per push |
| Re-plan on the merge commit | The PR plan was made against the PR branch. After merge (and after other PRs merged), only a plan of `main` is trustworthy |
| `apply tfplan` (saved plan) | What gets applied is byte-for-byte what was planned. A stale plan is refused |
| `wait_for_steady_state` + circuit breaker | A bad image fails the apply (the pipeline goes red) and ECS rolls back to the last healthy task definition |
| Smoke test | The service answers through the ALB, end to end |
| Environment `prod` with required reviewers | Human gate. The prod apply role trusts **only** tokens issued to jobs in that Environment, so the gate can't be bypassed by editing the workflow on a branch (Environment branch rules: `main` only) |
| Drift detection (weekdays) | Console changes. `plan -detailed-exitcode` exits 2, which opens or updates a `drift` issue and fails the run |

## GitHub settings this relies on (not expressible in the repo)

- Branch protection on `main`: PR required, code owner review required, status checks
  `static`, `plan (dev)` and `plan (prod)` required, no force pushes.
- Environment `dev`: deployment branches = `main`; variable `AWS_APPLY_ROLE_ARN` = apply-dev ARN.
- Environment `prod`: required reviewers (platform + security), deployment branches = `main`,
  optional wait timer; variable `AWS_APPLY_ROLE_ARN` = apply-prod ARN.
- Repository variable `AWS_PLAN_ROLE_ARN`.

## Rollback

Terraform has no "undo". Every rollback is a forward change through the same pipeline, plus a few
break-glass paths for when the pipeline itself is the problem.

| Situation | Rollback |
|---|---|
| Bad app image / task definition | Usually automatic: the ECS circuit breaker rolls back to the previous healthy revision, and the apply fails. Then revert the PR, and the pipeline re-applies the old image tag |
| Bad infra change (SG rule, scaling, listener) | `git revert` the merge commit → PR → plan shows the inverse diff → merge → dev → prod |
| Change already in dev, not yet approved for prod | Reject the prod deployment. Revert the PR; dev re-converges on the next run |
| A destroy/replace of a stateful resource slipped through | Prevention: the PR template asks for `-/+` on RDS/KMS/buckets to be called out; `deletion_protection` (prod RDS), `prevent_destroy` (state bucket and key) and `skip_final_snapshot = false` make destroys fail or leave a final snapshot. Recovery: restore from the final snapshot or PITR into a new instance, then point the app at it |
| Database data | Automated backups with PITR (3 days dev, 14 days prod), plus the final snapshot on delete |
| Corrupt or bad state | Restore the previous S3 object version of the state file (see state-and-locking.md) |
| Pipeline down, prod on fire | Break-glass: an admin role (outside this repo) can run `terraform apply` locally with the same backend. The S3 lock prevents a clash with CI. Codify the change in a PR immediately afterwards, or drift detection will flag it the next morning |
