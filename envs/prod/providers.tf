provider "aws" {
  region = var.region

  # A dev plan can never be applied to the wrong account, even with the wrong credentials.
  allowed_account_ids = [var.account_id]

  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      Owner       = var.owner
      ManagedBy   = "terraform"
      Repository  = var.repository
    }
  }
}
