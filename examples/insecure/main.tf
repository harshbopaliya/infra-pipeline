# DELIBERATELY INSECURE. Never apply. This fixture exists so the policy tests prove they can fail:
# every rule in tfpolicy must report at least one finding here (tests/test_insecure_fixture.py).

terraform {
  # VER001: no required_version
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 4.0" # VER002: no upper bound
    }
  }

  backend "s3" {
    bucket = "some-state-bucket"
    key    = "insecure/terraform.tfstate"
    region = "us-east-1"
    # STATE001: no encrypt, no use_lockfile / dynamodb_table
  }
}

provider "aws" {
  region     = "us-east-1"
  access_key = "AKIAEXAMPLEEXAMPLE00" # CRED001 (fake value)
  secret_key = "fake-secret-for-the-fixture-only"
  # TAG001: no default_tags
}

resource "aws_security_group" "web" {
  name   = "web"
  vpc_id = "vpc-123"

  ingress {
    description = "SSH from anywhere" # NET001
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  # TAG002: no tags
}

resource "aws_vpc_security_group_ingress_rule" "db_open" {
  security_group_id = aws_security_group.web.id
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
  cidr_ipv4         = "0.0.0.0/0" # NET001

  tags = { Name = "db-open" }
}

resource "aws_security_group_rule" "all_ipv6" {
  type              = "ingress"
  security_group_id = aws_security_group.web.id
  from_port         = 0
  to_port           = 65535
  protocol          = "-1"
  ipv6_cidr_blocks  = ["::/0"] # NET001
}

resource "aws_db_instance" "db" {
  identifier          = "insecure"
  engine              = "postgres"
  instance_class      = "db.t4g.micro"
  allocated_storage   = 20
  username            = "postgres"
  password            = "hunter2hunter2" # RDS002
  publicly_accessible = true             # RDS001
  storage_encrypted   = false            # ENC002
  skip_final_snapshot = true

  tags = { Name = "insecure" }
}

resource "aws_s3_bucket" "data" {
  bucket = "insecure-data-bucket"
  # ENC001 / S3001 / S3002: no SSE, public access block or versioning resources
  tags = { Name = "insecure-data" }
}

resource "aws_s3_bucket" "half" {
  bucket = "insecure-half-bucket"

  tags = { Name = "insecure-half" }
}

resource "aws_s3_bucket_public_access_block" "half" {
  bucket                  = aws_s3_bucket.half.id
  block_public_acls       = true
  block_public_policy     = false # S3001: not all four
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_ebs_volume" "disk" {
  availability_zone = "us-east-1a"
  size              = 10
  encrypted         = false # ENC003

  tags = { Name = "disk" }
}

resource "aws_launch_template" "lt" {
  name = "insecure"

  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_size = 20
      # ENC003: encrypted not set
    }
  }

  tags = { Name = "lt" }
}

data "aws_iam_policy_document" "admin" {
  statement {
    actions   = ["*"] # IAM001
    resources = ["*"]
  }
}

resource "aws_iam_policy" "admin" {
  name   = "everything"
  policy = data.aws_iam_policy_document.admin.json

  tags = { Name = "everything" }
}

resource "aws_iam_role_policy" "inline_json" {
  name = "inline"
  role = "some-role"
  # IAM002: jsonencode cannot be statically verified; IAM001 via heredoc below too
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "s3:*", Resource = "*" }] })
}

resource "aws_iam_user_policy" "heredoc" {
  name   = "heredoc"
  user   = "ci-user"
  policy = <<EOT
{
  "Version": "2012-10-17",
  "Statement": [{"Effect": "Allow", "Action": "iam:*", "Resource": "*"}]
}
EOT
}

resource "aws_iam_role_policy_attachment" "admin" {
  role       = "some-role"
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess" # IAM003
}
