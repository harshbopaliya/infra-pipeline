variable "name" {
  description = "Name prefix, e.g. orders-dev."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.name))
    error_message = "name must be 3-25 chars (ALB/target group names are capped at 32 with suffixes)."
  }
}

variable "vpc_id" {
  description = "VPC ID."
  type        = string
}

variable "public_subnet_ids" {
  description = "Subnets for the ALB (one per AZ)."
  type        = list(string)

  validation {
    condition     = length(var.public_subnet_ids) >= 2
    error_message = "An ALB needs subnets in at least 2 AZs."
  }
}

variable "private_subnet_ids" {
  description = "Subnets for the ECS tasks (one per AZ)."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "Spread tasks over at least 2 AZs."
  }
}

variable "alb_security_group_id" {
  description = "SG for the ALB."
  type        = string
}

variable "app_security_group_id" {
  description = "SG for the tasks."
  type        = string
}

variable "container_image" {
  description = "Image reference with an explicit, immutable tag (never :latest), so a plan shows exactly what will run."
  type        = string

  validation {
    condition     = can(regex("^[^\\s]+(:[A-Za-z0-9_.-]+|@sha256:[a-f0-9]{64})$", var.container_image)) && !endswith(var.container_image, ":latest")
    error_message = "container_image must carry an explicit tag or digest, and not :latest."
  }
}

variable "container_port" {
  description = "Port the container listens on."
  type        = number
}

variable "cpu" {
  description = "Fargate task CPU units."
  type        = number
  default     = 256

  validation {
    condition     = contains([256, 512, 1024, 2048, 4096], var.cpu)
    error_message = "cpu must be a valid Fargate size: 256, 512, 1024, 2048 or 4096."
  }
}

variable "memory" {
  description = "Fargate task memory (MiB). Must be a valid combination with cpu."
  type        = number
  default     = 512
}

variable "desired_count" {
  description = "Initial task count. Autoscaling owns it after creation."
  type        = number

  validation {
    condition     = var.desired_count >= 1
    error_message = "desired_count must be at least 1."
  }
}

variable "min_capacity" {
  description = "Autoscaling floor. Set >= number of AZs in prod so every AZ keeps a task."
  type        = number
}

variable "max_capacity" {
  description = "Autoscaling ceiling."
  type        = number
}

variable "use_fargate_spot" {
  description = "Run tasks on FARGATE_SPOT (about 70% cheaper, can be interrupted with 2 min notice). Dev only."
  type        = bool
  default     = false
}

variable "execution_role_arn" {
  description = "ECS task execution role."
  type        = string
}

variable "task_role_arn" {
  description = "ECS task (application) role."
  type        = string
}

variable "log_group_name" {
  description = "Log group for container logs (must match the name given to the iam module)."
  type        = string
}

variable "log_retention_days" {
  description = "Container log retention."
  type        = number
  default     = 30

  validation {
    condition     = contains([7, 14, 30, 60, 90, 180, 365], var.log_retention_days)
    error_message = "log_retention_days must be one of 7, 14, 30, 60, 90, 180, 365."
  }
}

variable "db_secret_arn" {
  description = "Secrets Manager ARN injected into the container as DB_CREDENTIALS (JSON: username/password)."
  type        = string
}

variable "db_host" {
  description = "DB hostname."
  type        = string
}

variable "db_name" {
  description = "DB name."
  type        = string
}

variable "certificate_arn" {
  description = "ACM certificate for the HTTPS listener. null = HTTP only (dev without a domain)."
  type        = string
  default     = null

  validation {
    condition     = var.certificate_arn == null || can(regex("^arn:aws[a-z-]*:acm:", var.certificate_arn))
    error_message = "certificate_arn must be null or an ACM certificate ARN."
  }
}

variable "health_check_path" {
  description = "Target group health check path."
  type        = string
  default     = "/"
}

variable "writable_paths" {
  description = "The root filesystem is read-only; these paths get a writable ephemeral volume."
  type        = list(string)
  default     = ["/tmp"]
}

variable "alb_deletion_protection" {
  description = "Block ALB deletion."
  type        = bool
  default     = false
}

variable "force_destroy_logs_bucket" {
  description = "Allow terraform destroy to delete the ALB access-log bucket with objects in it (dev convenience)."
  type        = bool
  default     = false
}
