variable "project" {
  description = "Project prefix. Roles the deploy role may create must start with <project>-<env>-."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be 2-21 chars of lowercase letters, digits and hyphens."
  }
}

variable "github_repository" {
  description = "owner/repo allowed to assume the roles. Tokens from any other repo are rejected by the trust policy."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "github_repository must be in owner/repo form."
  }
}

variable "environments" {
  description = "One apply role per environment; each trusts only its GitHub Environment (where required reviewers are enforced)."
  type        = list(string)
  default     = ["dev", "prod"]

  validation {
    condition     = alltrue([for e in var.environments : can(regex("^[a-z]+$", e))])
    error_message = "Environment names must be lowercase letters."
  }
}

variable "default_branch" {
  description = "Branch whose pushes and scheduled drift checks may use the plan role."
  type        = string
  default     = "main"
}

variable "allowed_regions" {
  description = "The apply roles can only act in these regions."
  type        = list(string)

  validation {
    condition     = length(var.allowed_regions) > 0
    error_message = "At least one region is required."
  }
}

variable "state_bucket_arn" {
  description = "Terraform state bucket."
  type        = string
}

variable "state_kms_key_arn" {
  description = "CMK encrypting the state bucket."
  type        = string
}
