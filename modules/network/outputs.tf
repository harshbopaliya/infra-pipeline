output "vpc_id" {
  description = "VPC ID."
  value       = aws_vpc.this.id
}

output "public_subnet_ids" {
  description = "Public subnets (ALB, NAT), one per AZ."
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "Private app subnets (ECS tasks), one per AZ."
  value       = aws_subnet.private[*].id
}

output "data_subnet_ids" {
  description = "Isolated data subnets (RDS), one per AZ."
  value       = aws_subnet.data[*].id
}

output "alb_security_group_id" {
  description = "SG for the public ALB."
  value       = aws_security_group.alb.id
}

output "app_security_group_id" {
  description = "SG for the ECS tasks."
  value       = aws_security_group.app.id
}

output "db_security_group_id" {
  description = "SG for the database."
  value       = aws_security_group.db.id
}

output "nat_public_ips" {
  description = "Egress IPs of the NAT gateways (for third-party allow-lists)."
  value       = aws_eip.nat[*].public_ip
}

output "flow_log_group_name" {
  description = "CloudWatch log group receiving VPC flow logs."
  value       = aws_cloudwatch_log_group.flow_logs.name
}
