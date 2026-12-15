output "function_name" {
  value = aws_lambda_function.report.function_name
}

output "queue_arn" {
  value = aws_sqs_queue.report.arn
}

output "reports_bucket" {
  value = aws_s3_bucket.reports.id
}
