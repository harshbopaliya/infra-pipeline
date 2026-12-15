variable "name" {
  description = "Name prefix, e.g. orders-dev. Used as the RDS identifier."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.name))
    error_message = "name must be 3-31 chars of lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "data_subnet_ids" {
  description = "Isolated data subnets (no internet route). Must span at least 2 AZs for Multi-AZ."
  type        = list(string)

  validation {
    condition     = length(var.data_subnet_ids) >= 2
    error_message = "RDS subnet groups need subnets in at least 2 AZs."
  }
}

variable "db_security_group_id" {
  description = "SG that only admits the app tier on the DB port."
  type        = string
}

variable "engine_version" {
  description = "Postgres major.minor. Minor upgrades are applied automatically in the maintenance window."
  type        = string
  default     = "16.4"

  validation {
    condition     = can(regex("^16\\.[0-9]+$", var.engine_version))
    error_message = "engine_version must be a Postgres 16.x version (matches the postgres16 parameter group family)."
  }
}

variable "instance_class" {
  description = "RDS instance class."
  type        = string

  validation {
    condition     = can(regex("^db\\.[a-z0-9]+\\.[a-z0-9]+$", var.instance_class))
    error_message = "instance_class must look like db.t4g.micro."
  }
}

variable "allocated_storage_gb" {
  description = "Initial gp3 storage."
  type        = number
  default     = 20

  validation {
    condition     = var.allocated_storage_gb >= 20 && var.allocated_storage_gb <= 1000
    error_message = "allocated_storage_gb must be between 20 and 1000."
  }
}

variable "max_allocated_storage_gb" {
  description = "Storage autoscaling ceiling."
  type        = number
  default     = 100
}

variable "multi_az" {
  description = "Synchronous standby in a second AZ with automatic failover. Roughly doubles instance cost."
  type        = bool
}

variable "backup_retention_days" {
  description = "Automated backup / PITR window."
  type        = number

  validation {
    condition     = var.backup_retention_days >= 1 && var.backup_retention_days <= 35
    error_message = "backup_retention_days must be 1-35 (0 would disable backups and PITR)."
  }
}

variable "deletion_protection" {
  description = "Block DeleteDBInstance. Should be true for prod."
  type        = bool
}

variable "db_name" {
  description = "Initial database name."
  type        = string
  default     = "app"

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{0,62}$", var.db_name))
    error_message = "db_name must be lowercase letters, digits, underscores, starting with a letter."
  }
}

variable "master_username" {
  description = "Master user name. The password is generated and rotated by RDS in Secrets Manager; it never appears in Terraform state."
  type        = string
  default     = "app_admin"

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{2,15}$", var.master_username)) && var.master_username != "postgres"
    error_message = "master_username must be 3-16 chars, lowercase, and not the well-known 'postgres'."
  }
}

variable "performance_insights_enabled" {
  description = "Enable Performance Insights (7 days retention is free tier)."
  type        = bool
  default     = true
}
