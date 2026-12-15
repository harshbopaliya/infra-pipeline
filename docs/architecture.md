# Architecture

## Runtime (one environment)

```mermaid
flowchart TB
    U([users]) -->|443 / 80→301| ALB
    subgraph VPC["VPC 10.x.0.0/16 · 3 AZs"]
      subgraph PUB["public subnets ×3  (NACL: 80, 443, ephemeral in)"]
        ALB[Application Load Balancer<br/>SG alb: 0.0.0.0/0 → 80/443 only]
        NAT1[NAT a] & NAT2[NAT b] & NAT3[NAT c]
      end
      subgraph PRIV["private subnets ×3  (NACL: VPC + ephemeral in)"]
        T1[Fargate task] & T2[Fargate task] & T3[Fargate task]
      end
      subgraph DATA["data subnets ×3  (NACL: 5432 from private CIDRs only · no internet route)"]
        DB[(RDS Postgres 16<br/>primary)] -. sync standby .- DBS[(standby<br/>other AZ)]
      end
      S3E[S3 gateway endpoint]
    end
    ALB -->|SG app: app_port from SG alb only| T1 & T2 & T3
    T1 & T2 & T3 -->|SG db: 5432 from SG app only| DB
    T1 & T2 & T3 -->|443 out| NAT1 & NAT2 & NAT3
    T1 & T2 & T3 -. image layers .-> S3E
    NAT1 & NAT2 & NAT3 --> IGW[Internet gateway]
    SM[Secrets Manager<br/>RDS-managed master secret] -. injected at task start .-> T1
    KMS[KMS CMK] -. encrypts .- DB & SM
    FL[VPC flow logs → CloudWatch] -. ALL traffic .- VPC
```

dev sets `single_nat_gateway = true`: one NAT, so every private route table points at NAT a.

## Security-group chain

Each hop names the previous security group, not a CIDR. Only the ALB faces the internet, and the
policy rule NET001 enforces that: `0.0.0.0/0` ingress is only allowed on an `alb` security group,
TCP, on exactly port 80 or 443.

| SG | Ingress | Egress |
|---|---|---|
| `alb` | 443, 80 from `0.0.0.0/0` | app_port → SG `app` |
| `app` | app_port from SG `alb` | 5432 → SG `db`; 443 → internet (ECR, Secrets Manager, Logs via NAT) |
| `db` | 5432 from SG `app` | none |
| default SG | none (adopted and emptied) | none |

NACLs are a coarse second fence per tier. They are stateless, so the public and private tiers have
to admit ephemeral ports (1024-65535) for return traffic. The data tier only accepts 5432 from the
three private /20s, and only replies to them.

## Terraform layout

```mermaid
flowchart LR
    subgraph bootstrap["bootstrap/  (applied once by an admin, local → migrated state)"]
      SB[(state bucket<br/>versioned · SSE-KMS · PAB)]
      SK[state CMK]
      OIDC[module github-oidc<br/>OIDC provider · plan role · apply-dev · apply-prod · workload boundary]
    end
    subgraph env["envs/dev, envs/prod  (identical main.tf; tfvars + backend differ)"]
      N[module network] --> D[module data]
      N --> A[module app]
      D --> I[module iam]
      I --> A
      D --> A
    end
    env -- "backend s3, key envs/&lt;env&gt;/terraform.tfstate, use_lockfile" --> SB
```

Module wiring avoids cycles on purpose:

- All three security groups live in `network`, so `data` and `app` only consume IDs.
- `iam` builds the log-group ARN from a *name*, which `app` also receives. The roles don't depend
  on the log group resource.
- The DB secret is RDS-managed (`manage_master_user_password`), so `data` outputs its ARN. `iam`
  grants `GetSecretValue` on exactly that ARN, and `app` injects it as `DB_CREDENTIALS`.

## IAM model

| Principal | Trusted by (OIDC `sub`) | Can do |
|---|---|---|
| `orders-github-plan` | `repo:<org>/<repo>:pull_request`, `…:ref:refs/heads/main` | `ReadOnlyAccess`, read state, write/delete `*.tflock` only. **Explicit deny** on `secretsmanager:GetSecretValue`, `ssm:GetParameter*`, `s3:GetObject` outside the state bucket, and `kms:Decrypt` outside the state key |
| `orders-github-apply-dev` | `repo:<org>/<repo>:environment:dev` | Stack services in allowed regions; IAM only on `role/orders-dev-*`, and only when the role carries the workload boundary; `iam:PassRole` only to ECS tasks / flow logs; its own state prefix |
| `orders-github-apply-prod` | `repo:<org>/<repo>:environment:prod` (behind required reviewers) | Same, for `orders-prod-*` and `envs/prod/*` |
| `orders-<env>-ecs-execution` | `ecs-tasks` (SourceAccount + SourceArn) | Write its own log group, read one secret, `kms:Decrypt` on that key via Secrets Manager only |
| `orders-<env>-ecs-task` | `ecs-tasks` | Nothing (the app makes no AWS calls yet) |
| `orders-<env>-vpc-flow-logs` | `vpc-flow-logs` (SourceAccount) | Write one log group |
| workload boundary | attached to all of the above | Ceiling: logs / secrets read / decrypt / ECR pull / rds-db:connect; denies `iam:*`, `sts:AssumeRole` |

The apply roles still hold service-level wildcards (`ec2:*`, `rds:*`, …). Terraform has to
create, modify and delete those resources, and AWS doesn't support resource-level scoping for many
EC2 actions. What limits them:

- region conditions
- the permissions boundary on everything they create in IAM
- explicit denies on the state key, the state bucket configuration and the boundary itself
- per-environment trust

The real next step is an AWS account per environment (see README, Limits).
