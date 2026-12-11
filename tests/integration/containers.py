from collections.abc import Iterator
from contextlib import contextmanager

import pg8000.dbapi
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

POSTGRES_IMAGE = "postgres:17"
POSTGRES_PORT = 5432
POSTGRES_SUPERUSER = "postgres"
POSTGRES_SUPERUSER_PASSWORD = "postgres"

MOTO_IMAGE = "motoserver/moto:5.2.7"
MOTO_PORT = 5000
MOTO_HEALTH_PATH = "/moto-api/"

REPORT_DB_NAME = "report"
REPORT_DB_USER = "report"
REPORT_DB_PASSWORD = "report"


@contextmanager
def running_postgres() -> Iterator[PostgresContainer]:
    container = PostgresContainer(
        POSTGRES_IMAGE,
        port=POSTGRES_PORT,
        username=POSTGRES_SUPERUSER,
        password=POSTGRES_SUPERUSER_PASSWORD,
        dbname=POSTGRES_SUPERUSER,
        driver=None,
    )
    with container:
        create_report_database(container)
        yield container


def create_report_database(container: PostgresContainer) -> None:
    connection = pg8000.dbapi.connect(
        host=container.get_container_host_ip(),
        port=container.get_exposed_port(POSTGRES_PORT),
        database=POSTGRES_SUPERUSER,
        user=POSTGRES_SUPERUSER,
        password=POSTGRES_SUPERUSER_PASSWORD,
    )
    connection.autocommit = True
    try:
        cursor = connection.cursor()
        cursor.execute(f"CREATE ROLE {REPORT_DB_USER} WITH LOGIN PASSWORD '{REPORT_DB_PASSWORD}'")
        cursor.execute(f"CREATE DATABASE {REPORT_DB_NAME} OWNER {REPORT_DB_USER}")
    finally:
        connection.close()


@contextmanager
def running_moto() -> Iterator[DockerContainer]:
    container = (
        DockerContainer(MOTO_IMAGE)
        .with_exposed_ports(MOTO_PORT)
        .waiting_for(HttpWaitStrategy(MOTO_PORT, MOTO_HEALTH_PATH).for_status_code(200))
    )
    with container:
        yield container


def moto_endpoint(container: DockerContainer) -> str:
    return f"http://{container.get_container_host_ip()}:{container.get_exposed_port(MOTO_PORT)}"
