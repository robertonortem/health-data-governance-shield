"""PostgreSQL real via testcontainers, com a mesma imagem fixada do docker-compose.

Sem Docker: os testes de integração são pulados na máquina local, mas FALHAM no CI
(variável CI definida), para que o controle nunca deixe de ser provado em silêncio.
"""

import os
from collections.abc import Iterator

import pytest
from pydantic import SecretStr

from shield.config import POSTGRES_IMAGE, Settings
from shield.db import bootstrap

CHAVE_TESTE = "0f" * 32  # chave descartável, só para testes

ADMIN_USER = "shield_admin"
ADMIN_PASSWORD = "admin-teste"  # senha descartável de um container efêmero
DB_NAME = "shield"


def _docker_disponivel() -> bool:
    try:
        import docker

        docker.from_env().ping()
    except Exception:
        return False
    return True


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in str(item.path):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def postgres() -> Iterator[object]:
    if not _docker_disponivel():
        if os.getenv("CI"):
            pytest.fail("Docker indisponível no CI: os testes de integração são obrigatórios.")
        pytest.skip("Docker indisponível: inicie o Docker Desktop para rodar a integração.")

    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer(
        POSTGRES_IMAGE,
        username=ADMIN_USER,
        password=ADMIN_PASSWORD,
        dbname=DB_NAME,
        driver=None,
    ) as container:
        yield container


@pytest.fixture(scope="session")
def settings(postgres: object) -> Settings:
    s = Settings(
        db_host=postgres.get_container_host_ip(),  # type: ignore[attr-defined]
        db_port=int(postgres.get_exposed_port(5432)),  # type: ignore[attr-defined]
        db_name=DB_NAME,
        db_admin_user=ADMIN_USER,
        db_admin_password=SecretStr(ADMIN_PASSWORD),
        etl_password=SecretStr("etl-teste"),
        ai_password=SecretStr("ai-teste"),
        audit_password=SecretStr("audit-teste"),
        hmac_key=SecretStr(CHAVE_TESTE),
        _env_file=None,
    )
    bootstrap(s)
    return s
