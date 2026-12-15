# State management and locking

## Where state lives

| Stack | Backend | Key |
|---|---|---|
| `bootstrap/` | local on first apply, then migrated to S3 (`backend.tf.example`) | `bootstrap/terraform.tfstate` |
| `envs/dev` | S3 | `envs/dev/terraform.tfstate` |
| `envs/prod` | S3 | `envs/prod/terraform.tfstate` |

There is one bucket per account: `<project>-tfstate-<account>-<region>`. It's created by
`bootstrap/` and has these properties:

- **Versioning on.** Every apply writes a new object version, and old versions are kept for 90 days
  (at least the 20 newest). This is the state rollback mechanism.
- **SSE-KMS with a dedicated CMK.** Rotation is on, and S3 Bucket Keys cut KMS request cost. The
  bucket policy **denies `PutObject` with any other key** and **denies non-TLS access**.
- **Public access block**, all four flags. Policy rule S3001 enforces this for every bucket,
  including this one.
- **`BucketOwnerEnforced`**: ACLs are disabled.
- **`prevent_destroy`** on both the bucket and the key. The apply roles also carry explicit denies
  on `DeleteBucket` and `PutBucketPolicy`/`PutBucketVersioning`/encryption changes, and on every
  key-admin KMS action for the state key.

## Locking

`use_lockfile = true` uses Terraform's S3-native locking (GA in 1.10, which is why the roots pin
`~> 1.10.0`). Terraform creates `<key>.tflock` next to the state with a conditional write
(`If-None-Match`). A second writer gets a precondition failure and waits up to `-lock-timeout`.

Why S3-native locking and not a DynamoDB table:

- **Fewer moving parts.** There's no table to provision, pay for, back up or grant access to.
- **The IAM rules are simpler.** The plan role gets `PutObject`/`DeleteObject` on `*.tflock` only.
  It can take a lock but can't overwrite state.
- **DynamoDB locking is deprecated** in Terraform 1.11+ and is slated for removal.

Policy rule STATE001 still accepts `dynamodb_table` for repos that haven't moved yet.

## Defence in depth against two writers

Pipeline concurrency stops two applies before they reach the S3 lock:

1. Workflow concurrency: PR runs cancel superseded runs, and main runs queue without being
   cancelled. Drift runs have their own group, so a scheduled run never displaces a pending deploy.
2. Job concurrency: `terraform-apply-dev` and `terraform-apply-prod`, with `cancel-in-progress:
   false`. An apply is never interrupted halfway.
3. The S3 lock itself, which also catches a human running `terraform apply` from a laptop.
4. **Saved plans.** `apply tfplan` refuses to run if state has changed since the plan was made
   ("Saved plan is stale"), so a race can't end in an apply nobody reviewed.

## Isolation

Each apply role can only read and write `envs/<its env>/*` in the state bucket. dev credentials
can't read or corrupt prod state. The plan role can read all state, because drift detection and
PR plans need it, but it can't write state objects.

## Recovering state

- **Stuck lock** (a runner died mid-apply): confirm no run is active, then
  `terraform force-unlock <ID>`. The ID is in the error message.
- **Corrupted or bad state write**: list the versions with
  `aws s3api list-object-versions --bucket … --prefix envs/prod/terraform.tfstate`, copy the
  previous version over the current one, then run `terraform plan` to see what reality differs from.
- **Accidental `state rm`**: restore the previous version as above, or `terraform import` the
  resource.
