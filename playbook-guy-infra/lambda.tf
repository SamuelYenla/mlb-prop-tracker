data "archive_file" "lambda_zip" {
  type        = "zip"
  source_dir  = "${path.module}/lambda_src"
  output_path = "${path.module}/build/lambda.zip"
}

resource "aws_iam_role" "lambda_exec" {
  name = "${var.project_name}-lambda-exec"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "lambda_basic_logs" {
  role       = aws_iam_role.lambda_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "lambda_permissions" {
  name = "${var.project_name}-lambda-permissions"
  role = aws_iam_role.lambda_exec.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadSecrets"
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = [
          aws_secretsmanager_secret.anthropic_api_key.arn,
          aws_secretsmanager_secret.sports_data_api_key.arn,
        ]
      },
      {
        Sid      = "WritePicks"
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "${aws_s3_bucket.picks_output.arn}/picks/*"
      },
      {
        Sid       = "PublishCustomMetric"
        Effect    = "Allow"
        Action    = "cloudwatch:PutMetricData"
        Resource  = "*" # CloudWatch metrics have no resource ARNs; scoped by namespace instead
        Condition = {
          StringEquals = { "cloudwatch:namespace" = "PlaybookGuy" }
        }
      },
      {
        Sid      = "PublishFailureDestination"
        Effect   = "Allow"
        Action   = "sns:Publish"
        Resource = aws_sns_topic.alerts.arn
      },
    ]
  })
}

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.project_name}-research-runner"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "research_runner" {
  function_name = "${var.project_name}-research-runner"
  role          = aws_iam_role.lambda_exec.arn
  handler       = "handler.lambda_handler"
  runtime       = "python3.12"
  timeout       = var.lambda_timeout
  memory_size   = var.lambda_memory

  filename         = data.archive_file.lambda_zip.output_path
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256

  environment {
    variables = {
      ANTHROPIC_SECRET_ARN   = aws_secretsmanager_secret.anthropic_api_key.arn
      SPORTS_DATA_SECRET_ARN = aws_secretsmanager_secret.sports_data_api_key.arn
      OUTPUT_BUCKET          = aws_s3_bucket.picks_output.bucket
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda]
}
