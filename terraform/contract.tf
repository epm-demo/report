locals {
  foundation_prefix = "/epm-demo/foundation"
  required_foundation_parameters = formatlist("${local.foundation_prefix}/%s", [
    "sg/report-lambda",
    "subnets/private",
    "sns/events-topic-arn",
    "sns/alarms-topic-arn",
    "rds/endpoint",
    "rds/port",
    "rds/resource-id",
  ])

  foundation = zipmap(
    [for name in data.aws_ssm_parameters_by_path.foundation.names : trimprefix(name, "${local.foundation_prefix}/")],
    nonsensitive(data.aws_ssm_parameters_by_path.foundation.values),
  )
}

data "aws_ssm_parameters_by_path" "foundation" {
  path      = local.foundation_prefix
  recursive = true

  lifecycle {
    postcondition {
      condition     = length(setsubtract(local.required_foundation_parameters, self.names)) == 0
      error_message = "Missing foundation SSM parameters: ${join(", ", sort(setsubtract(local.required_foundation_parameters, self.names)))}. Apply epm-demo/infra foundation first."
    }
  }
}

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

data "aws_s3_bucket" "artifacts" {
  bucket = var.artifact_bucket_name
}
