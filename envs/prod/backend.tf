terraform {
  # Bucket and key are created by bootstrap/. S3-native locking (use_lockfile, Terraform >= 1.10)
  # writes envs/prod/terraform.tfstate.tflock with a conditional PUT, so no DynamoDB table is needed.
  backend "s3" {
    bucket       = "orders-tfstate-111111111111-us-east-1"
    key          = "envs/prod/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    kms_key_id   = "alias/orders-tfstate"
    use_lockfile = true
  }
}
