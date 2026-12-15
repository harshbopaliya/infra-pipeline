output "url" {
  description = "Service URL."
  value       = module.app.url
}

output "vpc_id" {
  description = "VPC ID."
  value       = module.network.vpc_id
}

output "nat_public_ips" {
  description = "Egress IPs."
  value       = module.network.nat_public_ips
}

output "db_address" {
  description = "Database hostname (private)."
  value       = module.data.db_address
}

output "db_secret_arn" {
  description = "Secrets Manager ARN of the DB master credentials (the ARN, not the secret)."
  value       = module.data.master_secret_arn
}

output "ecs_cluster" {
  description = "ECS cluster."
  value       = module.app.cluster_name
}

output "ecs_service" {
  description = "ECS service."
  value       = module.app.service_name
}

output "task_definition_arn" {
  description = "Deployed task definition revision."
  value       = module.app.task_definition_arn
}
