output "lakehouse_bucket_name" {
  description = "S3 bucket name for Bronze/Silver/Gold lakehouse data"
  value       = aws_s3_bucket.lakehouse.bucket
}

output "payment_queue_url" {
  description = "SQS URL consumed by the API producer and Lambda worker"
  value       = aws_sqs_queue.payment_events.url
}

output "payment_dlq_url" {
  description = "Dead-letter queue URL for failed ingestion events"
  value       = aws_sqs_queue.payment_events_dlq.url
}

output "api_role_arn" {
  description = "Least-privilege IAM Role ARN for the Payment API"
  value       = aws_iam_role.api_role.arn
}

output "worker_role_arn" {
  description = "Least-privilege IAM Role ARN for the Lambda Lakehouse Worker"
  value       = aws_iam_role.worker_role.arn
}