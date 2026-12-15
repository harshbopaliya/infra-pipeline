# Cost notes: dev vs prod

These are approximate **us-east-1 on-demand list prices**, rounded and per month (730 h). They
exclude data transfer, NAT data processing ($0.045/GB), LCUs, storage I/O, CloudWatch ingestion and
tax. They are for comparing dev with prod, not for a budget. Check them with the AWS Pricing
Calculator, and remember that **nothing here was deployed**.

| Item | dev | prod | Why it differs |
|---|---|---|---|
| NAT gateways | 1 × ~$33 | 3 × ~$33 = ~$99 | `single_nat_gateway`. Prod keeps egress alive in each AZ independently |
| NAT public IPv4 (EIP) | 1 × ~$3.65 | 3 × ~$3.65 | Public IPv4 is billed per hour since 2024 |
| ALB | ~$16 + LCU | ~$16 + LCU | Same |
| Fargate (ARM64) | 1 × 0.25 vCPU / 0.5 GB on **Spot** ≈ $2-3 | 3-12 × 0.5 vCPU / 1 GB on-demand ≈ $43 at the floor | Spot is ~70% cheaper but can be interrupted with 2 minutes' notice: fine for dev. Prod keeps ≥ 1 task per AZ |
| RDS Postgres | db.t4g.micro single-AZ ≈ $12 | db.m7g.large **Multi-AZ** ≈ $245 | Multi-AZ doubles instance cost (a synchronous standby). Prod also gets a real instance class |
| RDS storage | 20 GB gp3 ≈ $2.3 | ×2 for Multi-AZ | |
| Backups | 3 days | 14 days | Free up to the DB size, then per GB |
| KMS CMKs | 1 (DB) + shared state key, $1 each | same | |
| Flow logs / app logs | 14-day retention | 90-day retention | CloudWatch storage plus ingestion ($0.50/GB) is often the hidden cost; flow logs at `ALL` can be big |
| **Rough fixed total** | **~$70-75 / month** | **~$430+ / month** | |

## Choices made for cost

- **Single NAT in dev** saves about $73/month, at the price of losing internet egress in the other
  AZs if the NAT's AZ fails. That's acceptable for dev. In prod, NAT per AZ removes a cross-AZ
  dependency and avoids cross-AZ data charges for egress.
- **S3 gateway endpoint** (free): ECR image layers come from S3, so image pulls skip NAT data
  processing.
- **Graviton (ARM64)** for Fargate and RDS: roughly 20% cheaper than x86 at the same size.
- **No interface endpoints** for ECR, Secrets Manager or Logs. Each costs about $7.30/month per AZ,
  so 3 AZs × 4 services ≈ $88/month, which is more than the NAT traffic they'd save at this scale.
  They become worth it if NAT data volume grows, or if you want the private subnets to have no
  internet route at all.
- **No WAF** (~$5/month + $1 per rule + request charges). It's listed as a next step.
- dev tears down cleanly: `force_destroy` on the dev log bucket, no deletion protection. A
  scheduled `terraform destroy` of dev at night is an easy further saving, but it isn't implemented.
