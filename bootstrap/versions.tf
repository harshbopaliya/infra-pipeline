terraform {
  # Pinned exactly in roots; CI installs the same version (see .github/workflows/terraform.yml).
  required_version = "~> 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }

  # First apply runs with local state (the bucket does not exist yet). Afterwards, copy
  # backend.tf.example to backend.tf and run `terraform init -migrate-state` so the bootstrap
  # stack's own state lives in the bucket it created.
}
