# The running site. `make down` removes all of it; reports and backups live in ../base.
terraform {
  required_version = "~> 1.17.0"
  required_providers {
    aws = { source = "hashicorp/aws", version = "6.75.0" }
  }
  backend "s3" {
    key          = "site.tfstate"
    region       = "us-east-2"
    use_lockfile = true
  }
}

provider "aws" {
  region = "us-east-2"
  default_tags { tags = { Project = "plumbline" } }
}

variable "domain" {
  type    = string
  default = "plumbline.tyo.ai"
}

variable "alert_email" {
  description = "Where cost and failure alerts go; none are created when empty"
  type        = string
  default     = ""
  sensitive   = true
}

variable "monthly_budget_usd" {
  type    = number
  default = 25
}

data "aws_caller_identity" "me" {}
data "aws_s3_bucket" "data" { bucket = "plumbline-data-${data.aws_caller_identity.me.account_id}" }
data "aws_ecr_repository" "app" { name = "plumbline" }
data "aws_vpc" "default" { default = true }
data "aws_ssm_parameter" "ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

# --- Queue ---

resource "aws_sqs_queue" "dead" {
  name                      = "plumbline-reviews-dead"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "reviews" {
  name                       = "plumbline-reviews"
  visibility_timeout_seconds = 960 # longer than the 15 minutes after which a run counts as abandoned
  message_retention_seconds  = 86400
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dead.arn
    maxReceiveCount     = 3
  })
}

# --- Secrets: the values are written by scripts/infra.sh and never reach the Terraform state ---

resource "aws_secretsmanager_secret" "app" {
  name                    = "plumbline"
  recovery_window_in_days = 0
}

# --- Server ---

resource "aws_cloudwatch_log_group" "app" {
  name              = "/plumbline"
  retention_in_days = 14
}

data "aws_iam_policy_document" "server_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "server" {
  statement {
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:us-east-2::foundation-model/amazon.titan-embed-text-v2:0"]
  }
  statement {
    actions   = ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage"]
    resources = [aws_sqs_queue.reviews.arn]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${data.aws_s3_bucket.data.arn}/reports/*", "${data.aws_s3_bucket.data.arn}/backups/*"]
  }
  statement {
    actions   = ["s3:ListBucket"]
    resources = [data.aws_s3_bucket.data.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["backups/*"]
    }
  }
  statement {
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.app.arn]
  }
  statement {
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
    resources = [data.aws_ecr_repository.app.arn]
  }
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.app.arn}:*"]
  }
}

resource "aws_iam_role" "server" {
  name               = "plumbline-server"
  assume_role_policy = data.aws_iam_policy_document.server_trust.json
}

resource "aws_iam_role_policy" "server" {
  name   = "app"
  role   = aws_iam_role.server.id
  policy = data.aws_iam_policy_document.server.json
}

resource "aws_iam_role_policy_attachment" "session_manager" {
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "server" {
  name = "plumbline-server"
  role = aws_iam_role.server.name
}

resource "aws_security_group" "web" {
  name        = "plumbline-web"
  description = "Web traffic only; the server is managed through Session Manager"
  vpc_id      = data.aws_vpc.default.id
}

resource "aws_vpc_security_group_ingress_rule" "web" {
  for_each          = { http = 80, https = 443 }
  security_group_id = aws_security_group.web.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = each.value
  to_port           = each.value
}

resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.web.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

resource "aws_instance" "app" {
  ami                    = data.aws_ssm_parameter.ami.insecure_value
  instance_type          = "t4g.small"
  iam_instance_profile   = aws_iam_instance_profile.server.name
  vpc_security_group_ids = [aws_security_group.web.id]
  user_data              = file("${path.module}/server.sh")
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 2 # containers are one hop further away
  }
  credit_specification { cpu_credits = "standard" } # slows down instead of costing more
  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }
  tags = { Name = "plumbline", Project = "plumbline" }
  lifecycle { ignore_changes = [ami, user_data] } # a newer image must not replace the server
}

resource "aws_eip" "app" {
  instance = aws_instance.app.id
}

resource "aws_ssm_document" "deploy" {
  name            = "plumbline-deploy"
  document_type   = "Command"
  document_format = "YAML"
  content = yamlencode({
    schemaVersion = "2.2"
    description   = "Deploys one image of Plumbline"
    parameters = {
      commit = { type = "String", allowedPattern = "^[0-9a-f]{40}$" }
    }
    mainSteps = [{
      action = "aws:runShellScript"
      name   = "deploy"
      inputs = {
        timeoutSeconds = "900"
        runCommand = [
          "set -eu",
          "cloud-init status --wait > /dev/null || true",
          "export REGISTRY=${split("/", data.aws_ecr_repository.app.repository_url)[0]}",
          "export IMAGE=${data.aws_ecr_repository.app.repository_url}:{{ commit }}",
          "export BUCKET=${data.aws_s3_bucket.data.id} QUEUE_URL=${aws_sqs_queue.reviews.url}",
          "export DOMAIN=${var.domain} AWS_REGION=us-east-2",
          "aws ecr get-login-password | docker login -u AWS --password-stdin \"$REGISTRY\" 2> /dev/null",
          "docker pull -q \"$IMAGE\"",
          "release=/opt/plumbline/releases/{{ commit }}",
          "mkdir -p \"$release\"",
          "docker run --rm --entrypoint tar \"$IMAGE\" -C /deploy -cf - . | tar -xf - -C \"$release\"",
          "exec bash \"$release/deploy.sh\"",
        ]
      }
    }]
  })
}

# --- Alerts ---

resource "aws_sns_topic" "alerts" {
  count = var.alert_email == "" ? 0 : 1
  name  = "plumbline-alerts"
}

resource "aws_sns_topic_subscription" "alerts" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts[0].arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "dead_reviews" {
  alarm_name          = "plumbline-reviews-given-up"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dead.name }
  statistic           = "Maximum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  period              = 300
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = aws_sns_topic.alerts[*].arn
}

resource "aws_cloudwatch_metric_alarm" "server" {
  alarm_name          = "plumbline-server-down"
  namespace           = "AWS/EC2"
  metric_name         = "StatusCheckFailed"
  dimensions          = { InstanceId = aws_instance.app.id }
  statistic           = "Maximum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  period              = 60
  evaluation_periods  = 5
  alarm_actions       = aws_sns_topic.alerts[*].arn
}

resource "aws_budgets_budget" "month" {
  count        = var.alert_email == "" ? 0 : 1
  name         = "plumbline"
  budget_type  = "COST"
  limit_amount = var.monthly_budget_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  cost_types { include_credit = false } # otherwise credits hide the real cost
  dynamic "notification" {
    for_each = { ACTUAL = 80, FORECASTED = 100 }
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = notification.key
      subscriber_email_addresses = [var.alert_email]
    }
  }
}

output "ip" { value = aws_eip.app.public_ip }
output "instance" { value = aws_instance.app.id }
