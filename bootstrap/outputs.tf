output "state_bucket" {
  description = "Put this in envs/*/backend.tf."
  value       = aws_s3_bucket.state.id
}

output "state_kms_key_arn" {
  description = "CMK for state objects."
  value       = aws_kms_key.state.arn
}

output "plan_role_arn" {
  description = "Set as the AWS_PLAN_ROLE_ARN repository variable."
  value       = module.github_oidc.plan_role_arn
}

output "apply_role_arns" {
  description = "Set each as AWS_APPLY_ROLE_ARN on the matching GitHub Environment."
  value       = module.github_oidc.apply_role_arns
}

output "workload_boundary_arn" {
  description = "Permissions boundary every pipeline-created role must carry."
  value       = module.github_oidc.workload_boundary_arn
}
