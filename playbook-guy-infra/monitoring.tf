resource "aws_sns_topic" "alerts" {
  name = "${var.project_name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# Fires within seconds of a code-level failure, independent of the
# daily-period alarms below. This is the fast path.
resource "aws_lambda_function_event_invoke_config" "research_runner" {
  function_name = aws_lambda_function.research_runner.function_name

  maximum_retry_attempts = 2

  destination_config {
    on_failure {
      destination = aws_sns_topic.alerts.arn
    }
  }
}

# Slower path, once-a-day evaluation to match a once-a-day job.
# treat_missing_data = "notBreaching" here on purpose: total silence
# (schedule never fired) is already caught by the zero-picks alarm
# below, so this one only needs to catch "it ran and errored".
resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "${var.project_name}-lambda-errors"
  alarm_description   = "The daily research Lambda threw an error"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.research_runner.function_name }
  statistic           = "Sum"
  period              = 86400
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# Custom metric — the Lambda publishes "PicksProduced" itself (see
# handler.py). treat_missing_data = "breaching" here is deliberate:
# if the function crashed before it could publish anything, that's
# exactly as alarm-worthy as publishing a real zero. An off day, an
# API outage, and a genuine bug all look identical from the outside —
# you find out which one it was by checking, not by the alarm
# pre-judging it for you.
resource "aws_cloudwatch_metric_alarm" "zero_picks" {
  alarm_name          = "${var.project_name}-zero-picks"
  alarm_description   = "The daily run produced no picks, or never completed"
  namespace           = "PlaybookGuy"
  metric_name         = "PicksProduced"
  statistic           = "Sum"
  period              = 86400
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "LessThanOrEqualToThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
