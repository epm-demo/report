resource "aws_cloudwatch_log_group" "report" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 7
}

resource "aws_ssm_parameter" "artifact_key" {
  name           = "/epm-demo/report/artifact-key"
  type           = "String"
  insecure_value = var.initial_artifact_key

  lifecycle {
    ignore_changes = [insecure_value]
  }
}

resource "aws_lambda_function" "report" {
  function_name = local.function_name
  role          = aws_iam_role.lambda.arn
  runtime       = "python3.13"
  architectures = ["x86_64"]
  handler       = "report.handler.lambda_handler"
  memory_size   = var.lambda_memory_mb
  timeout       = var.lambda_timeout_seconds
  layers        = [var.otel_python_layer_arn]

  s3_bucket = data.aws_s3_bucket.artifacts.id
  s3_key    = aws_ssm_parameter.artifact_key.insecure_value

  tracing_config {
    mode = "Active"
  }

  vpc_config {
    subnet_ids         = split(",", local.foundation["subnets/private"])
    security_group_ids = [local.foundation["sg/report-lambda"]]
  }

  environment {
    variables = {
      REPORT_DB_IAM_AUTH      = "true"
      REPORT_DB_HOST          = local.foundation["rds/endpoint"]
      REPORT_DB_PORT          = local.foundation["rds/port"]
      REPORT_DB_NAME          = var.database_name
      REPORT_DB_USER          = var.database_user
      REPORT_DB_SSL           = "true"
      REPORT_AWS_ENDPOINT_URL = ""
      REPORT_AWS_REGION       = local.region
      REPORT_TOPIC_ARN        = local.events_topic_arn
      REPORT_BUCKET           = aws_s3_bucket.reports.id
      REPORT_URL_TTL_SECONDS  = "3600"

      AWS_LAMBDA_EXEC_WRAPPER              = "/opt/otel-instrument"
      OTEL_SERVICE_NAME                    = "report"
      OTEL_AWS_APPLICATION_SIGNALS_ENABLED = "false"
      OTEL_PYTHON_DISTRO                   = "aws_distro"
      OTEL_PYTHON_CONFIGURATOR             = "aws_configurator"
      OTEL_TRACES_SAMPLER                  = "parentbased_always_on"
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.report,
    aws_iam_role_policy.lambda,
  ]

  lifecycle {
    ignore_changes = [s3_key, s3_object_version, source_code_hash]
  }
}

resource "aws_lambda_event_source_mapping" "report_queue" {
  event_source_arn        = aws_sqs_queue.report.arn
  function_name           = aws_lambda_function.report.arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = 2
  }
}
