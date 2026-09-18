# EventBridge Scheduler (aws_scheduler_schedule) — not the older
# aws_cloudwatch_event_rule. Scheduler is the one with native
# schedule_expression_timezone support, which is what actually
# survives the DST switch mid-season without manual offset math.

resource "aws_iam_role" "scheduler_invocation" {
  name = "${var.project_name}-scheduler-invoke"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
      }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler_invoke_lambda" {
  name = "${var.project_name}-scheduler-invoke-lambda"
  role = aws_iam_role.scheduler_invocation.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.research_runner.arn
    }]
  })
}

resource "aws_scheduler_schedule" "daily_run" {
  name       = "${var.project_name}-daily-6am"
  group_name = "default"
  state      = var.schedule_state

  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = var.schedule_timezone

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.research_runner.arn
    role_arn = aws_iam_role.scheduler_invocation.arn
    input    = jsonencode({ trigger = "daily-6am" })

    retry_policy {
      maximum_retry_attempts = 2
    }
  }
}
