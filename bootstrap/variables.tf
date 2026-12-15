variable "project" {
  description = "Project prefix used in bucket, key and role names."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be 2-21 chars of lowercase letters, digits and hyphens."
  }
}

variable "region" {
  description = "Home region for state and the workloads."
  type        = string

  validation {
    condition     = can(regex("^[a-z]{2}(-gov)?-[a-z]+-[0-9]$", var.region))
    error_message = "region must look like us-east-1."
  }
}

variable "account_id" {
  description = "AWS account this stack may touch (provider allowed_account_ids)."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "account_id must be 12 digits."
  }
}

variable "owner" {
  description = "Team that owns the stack (Owner tag)."
  type        = string
}

variable "github_repository" {
  description = "owner/repo whose workflows may assume the deploy roles."
  type        = string
}

variable "state_noncurrent_version_days" {
  description = "How long superseded state versions are kept (the rollback window for state itself)."
  type        = number
  default     = 90

  validation {
    condition     = var.state_noncurrent_version_days >= 30
    error_message = "Keep at least 30 days of state history."
  }
}
