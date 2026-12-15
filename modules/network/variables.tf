variable "name" {
  description = "Name prefix for every resource, e.g. orders-dev. IAM roles created here start with it, which is what the deploy role is scoped to."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.name))
    error_message = "name must be 3-31 chars of lowercase letters, digits and hyphens, starting with a letter."
  }
}

variable "vpc_cidr" {
  description = "VPC CIDR. Split into /20s: 3 public, 3 private (app), 3 data subnets."
  type        = string

  validation {
    condition     = can(cidrhost(var.vpc_cidr, 0)) && tonumber(split("/", var.vpc_cidr)[1]) <= 16
    error_message = "vpc_cidr must be a valid IPv4 CIDR of /16 or larger."
  }
}

variable "azs" {
  description = "Availability zones to spread subnets over (one subnet of each tier per AZ)."
  type        = list(string)

  validation {
    condition     = length(var.azs) >= 2 && length(var.azs) <= 3 && length(distinct(var.azs)) == length(var.azs)
    error_message = "azs must contain 2 or 3 distinct availability zones."
  }
}

variable "single_nat_gateway" {
  description = "true = one NAT gateway shared by all AZs (dev: cheaper, but an AZ outage cuts egress for the others). false = one NAT per AZ (prod)."
  type        = bool
  default     = false
}

variable "app_port" {
  description = "Port the application containers listen on. The only port the ALB may reach the app on."
  type        = number

  validation {
    condition     = var.app_port >= 1024 && var.app_port <= 65535
    error_message = "app_port must be an unprivileged port (1024-65535) so containers can run as non-root."
  }
}

variable "db_port" {
  description = "Database port. The only port the app tier may reach the data tier on."
  type        = number
  default     = 5432
}

variable "flow_log_retention_days" {
  description = "CloudWatch retention for VPC flow logs."
  type        = number
  default     = 30

  validation {
    condition     = contains([7, 14, 30, 60, 90, 180, 365], var.flow_log_retention_days)
    error_message = "flow_log_retention_days must be one of 7, 14, 30, 60, 90, 180, 365."
  }
}

variable "permissions_boundary_arn" {
  description = "Permissions boundary attached to every IAM role this module creates. The CI deploy role can only create roles that carry it."
  type        = string
}
