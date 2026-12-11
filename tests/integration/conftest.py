import json
import logging
import uuid
from collections.abc import Iterator
from typing import Any

import pg8000.dbapi
import pytest
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer

from integration.containers import (
    POSTGRES_PORT,
    REPORT_DB_NAME,
    REPORT_DB_PASSWORD,
    REPORT_DB_USER,
    moto_endpoint,
    running_moto,
    running_postgres,
)
from integration.support import REPORT_READY, Deliver, ReportReadyInbox, execute, sqs_event
from report import handler
from report.aws import build_s3_client, build_sns_client, build_sqs_client
from report.config import Settings
from report.db import connect
from report.handler import Dependencies, build_dependencies, process_batch
from report.migrations import migrate

AWS_REGION = "us-east-1"
AWS_TEST_CREDENTIAL = "test"


@pytest.fixture(scope="session")
def postgres() -> Iterator[PostgresContainer]:
    with running_postgres() as container:
        yield container


@pytest.fixture(scope="session")
def moto() -> Iterator[DockerContainer]:
    with running_moto() as container:
        yield container


@pytest.fixture(scope="session")
def settings(postgres: PostgresContainer, moto: DockerContainer) -> Iterator[Settings]:
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("REPORT_DB_HOST", postgres.get_container_host_ip())
        environment.setenv("REPORT_DB_PORT", str(postgres.get_exposed_port(POSTGRES_PORT)))
        environment.setenv("REPORT_DB_NAME", REPORT_DB_NAME)
        environment.setenv("REPORT_DB_USER", REPORT_DB_USER)
        environment.setenv("REPORT_DB_PASSWORD", REPORT_DB_PASSWORD)
        environment.setenv("REPORT_DB_SSL", "false")
        environment.setenv("REPORT_AWS_ENDPOINT_URL", moto_endpoint(moto))
        environment.setenv("REPORT_AWS_REGION", AWS_REGION)
        environment.delenv("REPORT_TOPIC_ARN", raising=False)
        environment.setenv("AWS_ACCESS_KEY_ID", AWS_TEST_CREDENTIAL)
        environment.setenv("AWS_SECRET_ACCESS_KEY", AWS_TEST_CREDENTIAL)
        yield Settings.from_env()


@pytest.fixture(scope="session")
def migrated_database(settings: Settings) -> None:
    connection = connect(settings)
    try:
        migrate(connection)
    finally:
        connection.close()


@pytest.fixture(scope="session")
def db(settings: Settings, migrated_database: None) -> Iterator[pg8000.dbapi.Connection]:
    connection = connect(settings)
    connection.autocommit = True
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def clean_tables(db: pg8000.dbapi.Connection) -> None:
    execute(db, "TRUNCATE order_lines, orders, products")


@pytest.fixture(scope="session")
def s3_client(settings: Settings) -> Any:
    return build_s3_client(settings)


@pytest.fixture(scope="session")
def sqs_client(settings: Settings) -> Any:
    return build_sqs_client(settings)


@pytest.fixture(scope="session")
def topic_arn(settings: Settings) -> str:
    return build_sns_client(settings).create_topic(Name=settings.topic_name)["TopicArn"]


@pytest.fixture(scope="session")
def bucket(settings: Settings, s3_client: Any) -> str:
    s3_client.create_bucket(Bucket=settings.bucket)
    return settings.bucket


@pytest.fixture(scope="session")
def report_ready_inbox(settings: Settings, sqs_client: Any, topic_arn: str) -> Iterator[ReportReadyInbox]:
    queue_url = sqs_client.create_queue(QueueName=f"report-it-{uuid.uuid4().hex}")["QueueUrl"]
    queue_arn = sqs_client.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])["Attributes"][
        "QueueArn"
    ]
    sns_client = build_sns_client(settings)
    subscription_arn = sns_client.subscribe(
        TopicArn=topic_arn,
        Protocol="sqs",
        Endpoint=queue_arn,
        Attributes={"RawMessageDelivery": "true", "FilterPolicy": json.dumps({"eventType": [REPORT_READY]})},
        ReturnSubscriptionArn=True,
    )["SubscriptionArn"]
    yield ReportReadyInbox(sqs_client, queue_url)
    sns_client.unsubscribe(SubscriptionArn=subscription_arn)
    sqs_client.delete_queue(QueueUrl=queue_url)


@pytest.fixture(scope="session")
def dependencies(
    settings: Settings, migrated_database: None, topic_arn: str, bucket: str, report_ready_inbox: ReportReadyInbox
) -> Dependencies:
    return build_dependencies(settings)


@pytest.fixture
def deliver(dependencies: Dependencies) -> Deliver:
    def deliver_events(*events: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
        return process_batch(sqs_event(*events), dependencies)

    return deliver_events


def close_cached_connection() -> None:
    if handler._load_dependencies.cache_info().currsize:
        handler._load_dependencies().database().close()


@pytest.fixture
def cold_lambda(
    migrated_database: None, topic_arn: str, bucket: str, report_ready_inbox: ReportReadyInbox
) -> Iterator[Deliver]:
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    handler._load_dependencies.cache_clear()

    def invoke(*events: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
        return handler.lambda_handler(sqs_event(*events), None)

    yield invoke
    close_cached_connection()
    handler._load_dependencies.cache_clear()
    root.handlers, root.level = saved_handlers, saved_level
