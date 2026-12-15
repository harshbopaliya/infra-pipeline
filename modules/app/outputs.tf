output "alb_dns_name" {
  description = "Public DNS name of the ALB."
  value       = aws_lb.this.dns_name
}

output "alb_zone_id" {
  description = "Hosted zone of the ALB (for a Route 53 alias record)."
  value       = aws_lb.this.zone_id
}

output "url" {
  description = "Base URL of the service."
  value       = "${local.use_https ? "https" : "http"}://${aws_lb.this.dns_name}"
}

output "cluster_name" {
  description = "ECS cluster name."
  value       = aws_ecs_cluster.this.name
}

output "service_name" {
  description = "ECS service name."
  value       = aws_ecs_service.app.name
}

output "task_definition_arn" {
  description = "Task definition revision currently deployed (the rollback target is the previous revision)."
  value       = aws_ecs_task_definition.app.arn
}
