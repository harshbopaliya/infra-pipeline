output "oidc_provider_arn" {
  description = "GitHub Actions OIDC provider."
  value       = aws_iam_openid_connect_provider.github.arn
}

output "plan_role_arn" {
  description = "Read-only role for plan and drift detection."
  value       = aws_iam_role.plan.arn
}

output "apply_role_arns" {
  description = "Map of environment -> apply role ARN."
  value       = { for env, role in aws_iam_role.apply : env => role.arn }
}

output "workload_boundary_arn" {
  description = "Permissions boundary for pipeline-created roles."
  value       = aws_iam_policy.workload_boundary.arn
}
