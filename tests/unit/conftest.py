import logging
from datetime import datetime

import pytest
from unit_support import (
    FIXED_NOW,
    FakeDatabase,
    FakePublisher,
    FakeRepository,
    FakeS3,
    FakeSns,
    FakeStorage,
)

from report.consumers import ConsumerContext
from report.report_catalog import ReportPipeline, UnknownReportTypeError


@pytest.fixture(autouse=True)
def capture_logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.DEBUG)
    return caplog


@pytest.fixture
def repository() -> FakeRepository:
    return FakeRepository()


@pytest.fixture
def storage() -> FakeStorage:
    return FakeStorage()


@pytest.fixture
def publisher() -> FakePublisher:
    return FakePublisher()


@pytest.fixture
def database() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def s3() -> FakeS3:
    return FakeS3()


@pytest.fixture
def sns() -> FakeSns:
    return FakeSns()


@pytest.fixture
def fixed_clock():
    def clock() -> datetime:
        return FIXED_NOW

    return clock


@pytest.fixture
def pipeline_calls() -> list[tuple]:
    return []


@pytest.fixture
def context(repository, storage, publisher, database, fixed_clock, pipeline_calls) -> ConsumerContext:
    def fetch(connection, client_id, period_from, period_to):
        pipeline_calls.append(("fetch", connection, client_id, period_from, period_to))
        return "report-data"

    def render(report, generated_at):
        pipeline_calls.append(("render", report, generated_at))
        return b"%PDF-fake"

    def find_pipeline(report_type: str) -> ReportPipeline:
        if report_type != "sales-by-product":
            raise UnknownReportTypeError(report_type)
        return ReportPipeline(fetch=fetch, render=render)

    return ConsumerContext(
        connection_provider=database,
        repository=repository,
        find_pipeline=find_pipeline,
        storage=storage,
        publisher=publisher,
        clock=fixed_clock,
    )
