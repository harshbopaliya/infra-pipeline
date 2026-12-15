variable "project" {
  description = "Project prefix."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be 2-21 chars of lowercase letters, digits and hyphens."
  }
}

variable "environment" {
  description = "Environment name; must match the GitHub Environment and the state key."
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be dev or prod."
  }
}

variable "region" {
  description = "AWS region."
  type        = string
}

variable "account_id" {
  description = "AWS account this environment lives in (provider allowed_account_ids)."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "owner" {
  description = "Owning team (Owner tag)."
  type        = string
}

variable "repository" {
  description = "Source repository (Repository tag), so anyone looking at a resource can find its code."
  type        = string
}

variable "vpc_cidr" {
  description = "VPC CIDR (/16)."
  type        = string
}

variable "azs" {
  description = "Availability zones."
  type        = list(string)
}

variable "single_nat_gateway" {
  description = "One shared NAT (dev) vs one per AZ (prod)."
  type        = bool
}

variable "container_image" {
  description = "Image with an immutable tag."
  type        = string
}

variable "container_port" {
  description = "Container port."
  type        = number
  default     = 8080
}

variable "task_cpu" {
  description = "Fargate CPU units."
  type        = number
}

variable "task_memory" {
  description = "Fargate memory (MiB)."
  type        = number
}

variable "desired_count" {
  description = "Initial task count."
  type        = number
}

variable "min_capacity" {
  description = "Autoscaling floor."
  type        = number
}

variable "max_capacity" {
  description = "Autoscaling ceiling."
  type        = number
}

variable "use_fargate_spot" {
  description = "Run on FARGATE_SPOT."
  type        = bool
  default     = false
}

variable "certificate_arn" {
  description = "ACM certificate for HTTPS (null = HTTP only; rejected for prod)."
  type        = string
  default     = null

  validation {
    condition     = var.environment != "prod" || var.certificate_arn != null
    error_message = "prod must serve HTTPS: set certificate_arn."
  }
}

variable "db_instance_class" {
  description = "RDS instance class."
  type        = string
}

variable "db_multi_az" {
  description = "RDS Multi-AZ standby."
  type        = bool

  validation {
    condition     = var.environment != "prod" || var.db_multi_az
    error_message = "prod databases must be Multi-AZ."
  }
}

variable "db_backup_retention_days" {
  description = "RDS backup retention."
  type        = number
}

variable "db_deletion_protection" {
  description = "RDS deletion protection."
  type        = bool

  validation {
    condition     = var.environment != "prod" || var.db_deletion_protection
    error_message = "prod databases must have deletion protection."
  }
}

variable "log_retention_days" {
  description = "Retention for app and flow logs."
  type        = number
}
