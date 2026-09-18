output "picks_bucket_name" {
  value = aws_s3_bucket.picks_output.bucket
}

output "lambda_function_name" {
  value = aws_lambda_function.research_runner.function_name
}

output "schedule_name" {
  value = aws_scheduler_schedule.daily_run.name
}

output "anthropic_secret_name" {
  value = aws_secretsmanager_secret.anthropic_api_key.name
}

output "sports_data_secret_name" {
  value = aws_secretsmanager_secret.sports_data_api_key.name
}

output "alerts_topic_arn" {
  value = aws_sns_topic.alerts.arn
}
