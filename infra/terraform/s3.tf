locals {
  account_suffix = var.use_localstack ? "local" : data.aws_caller_identity.current.account_id
  bucket_name    = "${var.project_name}-${var.environment}-lakehouse-${local.account_suffix}"
}

resource "aws_s3_bucket" "lakehouse" {
  bucket        = local.bucket_name
  force_destroy = var.environment == "dev" # Safe teardown for portfolio testing
}

resource "aws_s3_bucket_public_access_block" "lakehouse" {
  bucket = aws_s3_bucket.lakehouse.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lakehouse" {
  bucket = aws_s3_bucket.lakehouse.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "lakehouse" {
  bucket = aws_s3_bucket.lakehouse.id

  rule {
    id     = "cleanup-athena-staging"
    status = "Enabled"

    filter {
      prefix = "athena-results/"
    }

    expiration {
      days = 7
    }
  }

  rule {
    id     = "expire-old-bronze-dev"
    status = "Enabled"

    filter {
      prefix = "bronze/"
    }

    expiration {
      days = 90
    }
  }
}