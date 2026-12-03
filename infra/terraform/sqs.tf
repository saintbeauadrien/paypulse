resource "aws_sqs_queue" "payment_events_dlq" {
  name                      = "${var.project_name}-${var.environment}-payment-events-dlq"
  message_retention_seconds = 1209600 # 14 days for failure inspection
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "payment_events" {
  name                       = "${var.project_name}-${var.environment}-payment-events"
  visibility_timeout_seconds = 60 # 6x expected Lambda timeout
  message_retention_seconds  = 345600 # 4 days
  receive_wait_time_seconds  = 10 # Long polling to cut empty-receive API calls
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.payment_events_dlq.arn
    maxReceiveCount     = 3
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "payment_events_dlq_allow" {
  queue_url = aws_sqs_queue.payment_events_dlq.id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.payment_events.arn]
  })
}