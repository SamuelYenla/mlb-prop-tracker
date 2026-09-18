# Containers only — no secret_string on purpose. Terraform state isn't
# a safe place for API keys by default, so the actual values get set
# with the AWS CLI after `apply` (see README). Rotating a key later is
# the same CLI command, no redeploy needed — the Lambda always reads
# whatever is currently in the secret at runtime.

resource "aws_secretsmanager_secret" "anthropic_api_key" {
  name        = "${var.project_name}/anthropic-api-key"
  description = "Anthropic API key used by the daily research Lambda"
}

resource "aws_secretsmanager_secret" "sports_data_api_key" {
  name        = "${var.project_name}/sports-data-api-key"
  description = "Sports data provider API key used by the daily research Lambda"
}
