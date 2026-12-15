variable "name" {
  description = "Name prefix, e.g. orders-dev. Role names start with it (the deploy role may only manage roles with this prefix)."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.name))
    error_message = "name must be 3-31 chars of lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "log_group_name" {
  description = "CloudWatch log group the containers write to. Passed by name (not ARN) to avoid a module cycle with app."
  type        = string
}

variable "db_secret_arn" {
  description = "Secrets Manager secret the execution role may read to inject DB credentials into the task."
  type        = string

  validation {
    condition     = can(regex("^arn:aws[a-z-]*:secretsmanager:", var.db_secret_arn))
    error_message = "db_secret_arn must be a Secrets Manager ARN."
  }
}

variable "db_kms_key_arn" {
  description = "CMK that encrypts the DB secret."
  type        = string
}

variable "ecr_repository_arns" {
  description = "Private ECR repositories the tasks pull from. Empty = public images only, and no ECR permissions are granted."
  type        = list(string)
  default     = []
}

variable "permissions_boundary_arn" {
  description = "Permissions boundary for every role created here (required by the deploy role's IAM conditions)."
  type        = string
}
