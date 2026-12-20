# Secrets Manager holds everything sensitive. ECS injects the values into the container
# at start; they never appear in the task definition or in Terraform outputs.
#
# The watsonx.ai credentials are placeholders: set the real values once, outside
# Terraform, so they never enter the state file:
#   aws secretsmanager put-secret-value --secret-id p2p-copilot/watsonx \
#     --secret-string '{"api_key":"...","project_id":"..."}'

resource "aws_secretsmanager_secret" "database_url" {
  name                    = "${var.name}/database-url"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "database_url" {
  secret_id = aws_secretsmanager_secret.database_url.id
  secret_string = format(
    "postgresql+psycopg://%s:%s@%s/%s?sslmode=require",
    aws_db_instance.main.username, random_password.db.result,
    aws_db_instance.main.endpoint, aws_db_instance.main.db_name,
  )
}

resource "aws_secretsmanager_secret" "watsonx" {
  name                    = "${var.name}/watsonx"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "watsonx_placeholder" {
  secret_id     = aws_secretsmanager_secret.watsonx.id
  secret_string = jsonencode({ api_key = "set-me", project_id = "set-me" })
  lifecycle {
    ignore_changes = [secret_string] # the real value is set outside Terraform
  }
}

resource "random_password" "origin_verify" {
  length  = 40
  special = false
}
