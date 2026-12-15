locals {
  foundation_prefix = "/epm-demo/foundation"

  required_foundation_parameters = [
    "sg/report-lambda",
    "subnets/private",
    "sns/events-topic-arn",
    "sns/alarms-topic-arn",
    "rds/endpoint",
    "rds/port",
    "rds/resource-id",
  ]
}

data "aws_ssm_parameters_by_path" "foundation" {
  path      = local.foundation_prefix
  recursive = true
}

locals {
  foundation = zipmap(
    [for name in data.aws_ssm_parameters_by_path.foundation.names : trimprefix(name, "${local.foundation_prefix}/")],
    data.aws_ssm_parameters_by_path.foundation.values,
  )

  missing_foundation_parameters = [
    for name in local.required_foundation_parameters : name if !contains(keys(local.foundation), name)
  ]
}

resource "terraform_data" "foundation_contract" {
  lifecycle {
    precondition {
      condition     = length(local.missing_foundation_parameters) == 0
      error_message = "Missing foundation SSM parameters: ${join(", ", local.missing_foundation_parameters)}. Apply epm-demo/infra foundation first."
    }
  }
}

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

data "aws_s3_bucket" "artifacts" {
  bucket = var.artifact_bucket_name
}
