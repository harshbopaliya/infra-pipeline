project     = "orders"
environment = "prod"
region      = "us-east-1"
account_id  = "111111111111" # placeholder; a separate prod account is the recommended next step
owner       = "platform-team"
repository  = "example-org/infra-pipeline"

vpc_cidr           = "10.20.0.0/16"
azs                = ["us-east-1a", "us-east-1b", "us-east-1c"]
single_nat_gateway = false # one NAT per AZ: an AZ outage never takes egress from the other two

container_image  = "nginxinc/nginx-unprivileged:1.27-alpine"
container_port   = 8080
task_cpu         = 512
task_memory      = 1024
desired_count    = 3
min_capacity     = 3
max_capacity     = 12
use_fargate_spot = false

certificate_arn = "arn:aws:acm:us-east-1:111111111111:certificate/00000000-0000-0000-0000-000000000000" # placeholder

db_instance_class        = "db.m7g.large"
db_multi_az              = true
db_backup_retention_days = 14
db_deletion_protection   = true

log_retention_days = 90
