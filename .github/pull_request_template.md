## What changes

<!-- One or two sentences. Link the ticket. -->

## Environments affected

- [ ] dev
- [ ] prod

## Review checklist

- [ ] I read the **plan comment for every environment** below, not only the diff
- [ ] No resource is **destroyed or replaced** unexpectedly (`-/+` or `-` in the plan); if one is, the reason is explained here
- [ ] Stateful resources (RDS, state bucket, KMS keys) are not replaced; if they are, a migration / snapshot plan is linked
- [ ] New IAM permissions are scoped to specific actions and resources (policy tests pass)
- [ ] New resources are tagged and encrypted (policy tests pass)
- [ ] Cost impact considered (NAT gateways, instance sizes, Multi-AZ)

## Rollback

<!-- How to undo this: revert the PR, or the specific manual step if a revert is not enough. -->
