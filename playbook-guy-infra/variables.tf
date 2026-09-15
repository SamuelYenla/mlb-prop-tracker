variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "us-east-2" # Ohio — closest region to Columbus
}

variable "project_name" {
  description = "Short name used to prefix all resources"
  type        = string
  default     = "playbook-guy"
}

variable "schedule_expression" {
  description = "EventBridge Scheduler cron expression (6 fields: min hour dom month dow year)"
  type        = string
  default     = "cron(0 6 * * ? *)"
}

variable "schedule_timezone" {
  description = "IANA timezone for the schedule. EventBridge Scheduler handles DST automatically — this is the whole reason to use it over classic EventBridge Rules."
  type        = string
  default     = "America/New_York"
}

variable "schedule_state" {
  description = "ENABLED or DISABLED. The in-code kill switch — flip and re-apply. For an instant pause without touching Terraform, use the AWS Console (see README)."
  type        = string
  default     = "ENABLED"

  validation {
    condition     = contains(["ENABLED", "DISABLED"], var.schedule_state)
    error_message = "schedule_state must be ENABLED or DISABLED."
  }
}

variable "lambda_timeout" {
  description = "Lambda timeout in seconds. Hard AWS ceiling is 900. If the real data pull + Claude scoring call needs more than a few minutes, that's a signal to move to Step Functions or Fargate, not to just max this out."
  type        = number
  default     = 300
}

variable "lambda_memory" {
  description = "Lambda memory in MB"
  type        = number
  default     = 512
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for the Lambda's log group"
  type        = number
  default     = 30
}

variable "alert_email" {
  description = "Email for failure / zero-picks alerts. AWS sends a subscription-confirmation email after the first apply — click it, or nothing will ever actually arrive."
  type        = string
}
