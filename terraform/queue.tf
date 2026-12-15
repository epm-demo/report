resource "aws_sqs_queue" "report_dlq" {
  name                      = "report-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "report" {
  name                       = "report"
  visibility_timeout_seconds = 6 * var.lambda_timeout_seconds
  message_retention_seconds  = 345600

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.report_dlq.arn
    maxReceiveCount     = var.queue_max_receive_count
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "report_dlq" {
  queue_url = aws_sqs_queue.report_dlq.id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.report.arn]
  })
}

data "aws_iam_policy_document" "queue_from_topic" {
  statement {
    sid       = "AllowEventsTopic"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.report.arn]

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [local.events_topic_arn]
    }
  }
}

resource "aws_sqs_queue_policy" "report" {
  queue_url = aws_sqs_queue.report.id
  policy    = data.aws_iam_policy_document.queue_from_topic.json
}

resource "aws_sns_topic_subscription" "report" {
  topic_arn            = local.events_topic_arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.report.arn
  raw_message_delivery = true
  filter_policy        = jsonencode({ eventType = ["ProductChanged", "OrderAccepted", "ReportRequested"] })

  depends_on = [aws_sqs_queue_policy.report]
}
