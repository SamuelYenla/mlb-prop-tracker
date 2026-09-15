resource "aws_s3_bucket" "picks_output" {
  bucket = "${var.project_name}-picks-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_versioning" "picks_output" {
  bucket = aws_s3_bucket.picks_output.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "picks_output" {
  bucket = aws_s3_bucket.picks_output.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "picks_output" {
  bucket                  = aws_s3_bucket.picks_output.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "picks_output" {
  bucket = aws_s3_bucket.picks_output.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"

    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }
}
