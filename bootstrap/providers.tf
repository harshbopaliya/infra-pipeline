provider "aws" {
  region = var.region

  # Refuse to run against any account other than the one named in tfvars.
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      Project     = var.project
      Environment = "shared"
      Owner       = var.owner
      ManagedBy   = "terraform"
      Stack       = "bootstrap"
    }
  }
}
