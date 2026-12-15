from typing import Any

import boto3
from botocore.config import Config

from report.config import Settings

_PATH_STYLE = Config(s3={"addressing_style": "path"})


def build_s3_client(settings: Settings) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=settings.aws_endpoint_url,
        region_name=settings.aws_region,
        config=_PATH_STYLE,
    )


def build_sns_client(settings: Settings) -> Any:
    return boto3.client(
        "sns",
        endpoint_url=settings.aws_endpoint_url,
        region_name=settings.aws_region,
    )


def build_sqs_client(settings: Settings) -> Any:
    return boto3.client(
        "sqs",
        endpoint_url=settings.aws_endpoint_url,
        region_name=settings.aws_region,
    )


def build_rds_client(settings: Settings) -> Any:
    return boto3.client("rds", region_name=settings.aws_region)
