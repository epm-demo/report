variable "initial_artifact_key" {
  description = "S3 key of the Lambda zip used on the first apply. After that deploy.yml owns the SSM value and later applies never change the code."
  type        = string

  validation {
    condition     = can(regex("^report-lambda/[0-9a-f]{40}\\.zip$", var.initial_artifact_key))
    error_message = "initial_artifact_key must look like report-lambda/<40 hex commit sha>.zip."
  }
}

variable "artifact_bucket_name" {
  description = "Existing bucket that holds the Lambda zips (read only here)."
  type        = string
  default     = "epm-demo-lambda-artifacts"
}

variable "lambda_memory_mb" {
  type    = number
  default = 512
}

variable "lambda_timeout_seconds" {
  type    = number
  default = 60
}

variable "queue_max_receive_count" {
  type    = number
  default = 10
}

variable "database_name" {
  type    = string
  default = "report"
}

variable "database_user" {
  type    = string
  default = "report"
}

variable "otel_python_layer_arn" {
  description = "Versioned ARN of the AWS Lambda Layer for OpenTelemetry (Python) in this Region. CI passes it from the OTEL_PYTHON_LAYER_ARN repository secret, which keeps the AWS account id in it out of public logs."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^arn:aws:lambda:[a-z0-9-]+:[0-9]{12}:layer:AWSOpenTelemetryDistroPython:[0-9]+$", var.otel_python_layer_arn))
    error_message = "otel_python_layer_arn must be a versioned AWSOpenTelemetryDistroPython layer ARN."
  }
}
