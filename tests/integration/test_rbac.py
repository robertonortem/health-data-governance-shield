"""Prova, contra um PostgreSQL real, que o modelo de acesso é imposto pelo próprio banco."""

import time

import psycopg
import pytest
from psycopg import sql
from pydantic import SecretStr

from shield.access_matrix import ERRO, PERMITIDO, PROBES, Probe, run_probe, run_probes
from shield.config import Settings
from shield.db import bootstrap


@pytest.mark.parametrize("probe", PROBES, ids=lambda p: f"{p.user}: {p.description}")
def test_matriz_de_acesso(settings: Settings, probe: Probe) -> None:
    resultado = run_probe(settings, probe)
    assert resultado.status != ERRO, resultado.detail
    assert resultado.ok, f"esperado {probe.expected}, obtido {resultado.status}: {resultado.detail}"


def test_negacao_vem_do_banco_com_permission_denied(settings: Settings) -> None:
    probe = PROBES[0]  # app_ai lendo raw_restricted
    resultado = run_probe(settings, probe)
    assert "permission denied" in resultado.detail


def test_sessao_de_ia_ja_nasce_endurecida(settings: Settings) -> None:
    conninfo = settings.conninfo("app_ai", settings.ai_password)
    with psycopg.connect(conninfo) as conn:

        def show(param: str) -> str:
            row = conn.execute(sql.SQL("SHOW {}").format(sql.Identifier(param))).fetchone()
            assert row is not None
            return str(row[0])

        assert show("default_transaction_read_only") == "on"
        assert show("statement_timeout") == "5s"
        assert show("search_path") == "gold_analytics"


def test_statement_timeout_interrompe_consulta_longa(settings: Settings) -> None:
    conninfo = settings.conninfo("app_ai", settings.ai_password)
    inicio = time.monotonic()
    with psycopg.connect(conninfo) as conn, pytest.raises(psycopg.errors.QueryCanceled):
        conn.execute("SELECT pg_sleep(30)")
    assert time.monotonic() - inicio < 15


def test_usuario_fora_dos_grupos_nao_conecta(settings: Settings) -> None:
    with psycopg.connect(settings.admin_conninfo(), autocommit=True) as admin:
        admin.execute("DROP ROLE IF EXISTS intruso")
        admin.execute("CREATE ROLE intruso LOGIN PASSWORD 'intruso-teste'")
    try:
        with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
            psycopg.connect(settings.conninfo("intruso", SecretStr("intruso-teste")))
    finally:
        with psycopg.connect(settings.admin_conninfo(), autocommit=True) as admin:
            admin.execute("DROP ROLE IF EXISTS intruso")


def test_bootstrap_e_idempotente(settings: Settings) -> None:
    bootstrap(settings)
    bootstrap(settings)
    assert all(r.ok for r in run_probes(settings))


def test_sabotagem_permissao_a_mais_e_detectada(settings: Settings) -> None:
    """Teste do teste: com um GRANT indevido, a matriz precisa acusar a falha."""
    probe = PROBES[0]  # app_ai lendo raw_restricted (esperado: NEGADO)
    with psycopg.connect(settings.admin_conninfo(), autocommit=True) as admin:
        admin.execute("GRANT USAGE ON SCHEMA raw_restricted TO role_ai_readonly")
        admin.execute("GRANT SELECT ON raw_restricted.raw_beneficiarios TO role_ai_readonly")
    try:
        sabotado = run_probe(settings, probe)
        assert sabotado.status == PERMITIDO
        assert not sabotado.ok
    finally:
        with psycopg.connect(settings.admin_conninfo(), autocommit=True) as admin:
            admin.execute("REVOKE SELECT ON raw_restricted.raw_beneficiarios FROM role_ai_readonly")
            admin.execute("REVOKE USAGE ON SCHEMA raw_restricted FROM role_ai_readonly")
    assert run_probe(settings, probe).ok
