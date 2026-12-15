project     = "orders"
environment = "dev"
region      = "us-east-1"
account_id  = "111111111111" # placeholder
owner       = "platform-team"
repository  = "example-org/infra-pipeline"

vpc_cidr           = "10.10.0.0/16"
azs                = ["us-east-1a", "us-east-1b", "us-east-1c"]
single_nat_gateway = true # ~$73/month saved vs one NAT per AZ; dev tolerates losing egress in an AZ outage

container_image  = "nginxinc/nginx-unprivileged:1.27-alpine"
container_port   = 8080
task_cpu         = 256
task_memory      = 512
desired_count    = 1
min_capacity     = 1
max_capacity     = 2
use_fargate_spot = true

db_instance_class        = "db.t4g.micro"
db_multi_az              = false
db_backup_retention_days = 3
db_deletion_protection   = false

log_retention_days = 14
