output "db_address" {
  description = "DB hostname (resolves to the current primary; changes target on Multi-AZ failover)."
  value       = aws_db_instance.this.address
}

output "db_port" {
  description = "DB port."
  value       = aws_db_instance.this.port
}

output "db_name" {
  description = "Initial database name."
  value       = aws_db_instance.this.db_name
}

output "master_secret_arn" {
  description = "ARN of the RDS-managed Secrets Manager secret holding the master credentials."
  value       = aws_db_instance.this.master_user_secret[0].secret_arn
}

output "kms_key_arn" {
  description = "CMK encrypting the DB, its snapshots and its secret."
  value       = aws_kms_key.db.arn
}

output "db_instance_id" {
  description = "RDS instance identifier."
  value       = aws_db_instance.this.identifier
}
