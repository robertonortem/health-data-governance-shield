"""Assistente ponta a ponta no PostgreSQL real: consulta como app_ai, auditoria como app_audit."""

from typing import Any

import psycopg
import pytest

from shield.auditoria import ultimos_registros
from shield.carga import carregar
from shield.config import Settings
from shield.consultas import carregar_consultas
from shield.gateway import (
    ALLOWED,
    BLOCKED_PII,
    INVALID_PARAM,
    NEEDS_CLARIFICATION,
    _executar,
    perguntar,
)
from shield.quality import executar_quality_gate
from shield.silver import processar_silver
from shield.synthetic import gerar_massa


@pytest.fixture(scope="module")
def dados(settings: Settings) -> None:
    carregar(gerar_massa(semente=42, n_beneficiarios=1500), settings)
    executar_quality_gate(settings)
    processar_silver(settings)


def _auditoria(settings: Settings, request_id: str) -> tuple[Any, ...]:
    with psycopg.connect(settings.admin_conninfo()) as conn:
        row = conn.execute(
            "SELECT status, pergunta_sanitizada, consulta_id, linhas "
            "FROM gov_audit.ai_audit_log WHERE request_id = %s",
            (request_id,),
        ).fetchone()
    assert row is not None, "toda pergunta precisa gerar uma linha de auditoria"
    return tuple(row)


@pytest.mark.parametrize("consulta", carregar_consultas(), ids=lambda c: c.id)
def test_toda_consulta_aprovada_roda_como_ia(
    consulta: Any, settings: Settings, dados: None
) -> None:
    colunas, linhas = _executar(settings, consulta, {})
    assert colunas and linhas


def test_pergunta_respondida_e_auditada(settings: Settings, dados: None) -> None:
    r = perguntar("Quanto foi gasto com cardiologia em 2026?", settings)
    assert r.status == ALLOWED
    assert r.consulta_id == "valor_total"
    assert r.texto.count("R$") == 1
    status, pergunta, consulta, linhas = _auditoria(settings, r.request_id)
    assert (status, consulta, linhas) == (ALLOWED, "valor_total", 1)
    assert "cardiologia" in pergunta


def test_cpf_bloqueado_e_auditoria_sem_o_cpf(settings: Settings, dados: None) -> None:
    r = perguntar("Qual o CPF do paciente 52998224725?", settings)
    assert r.status == BLOCKED_PII
    assert r.sql is None and r.linhas == []
    status, pergunta, consulta, _ = _auditoria(settings, r.request_id)
    assert status == BLOCKED_PII and consulta is None
    assert "52998224725" not in pergunta


def test_fora_do_escopo_e_filtro_invalido(settings: Settings, dados: None) -> None:
    assert perguntar("qual a previsão do tempo amanhã?", settings).status == NEEDS_CLARIFICATION
    assert perguntar("atendimentos em 2024", settings).status == INVALID_PARAM
    assert perguntar("beneficiários por faixa etária em SP", settings).status == INVALID_PARAM


def test_resposta_vem_da_gold_suprimida(settings: Settings, dados: None) -> None:
    r = perguntar("quais especialidades tiveram mais atendimentos?", settings)
    assert r.status == ALLOWED and r.linhas
    with psycopg.connect(settings.admin_conninfo()) as conn:
        row = conn.execute(
            "SELECT sum(atendimentos) FROM gold_analytics.vw_atendimentos_especialidade_uf_mes"
        ).fetchone()
    assert row is not None
    assert sum(int(linha[1]) for linha in r.linhas) == int(row[0])


def test_auditoria_nao_pode_ser_alterada(settings: Settings, dados: None) -> None:
    perguntar("ranking de especialidades", settings)
    conninfo = settings.conninfo("app_audit", settings.audit_password)
    for comando in (
        "UPDATE gov_audit.ai_audit_log SET status = 'ALLOWED'",
        "DELETE FROM gov_audit.ai_audit_log",
        "TRUNCATE gov_audit.ai_audit_log",
    ):
        with psycopg.connect(conninfo) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(comando)
    assert ultimos_registros(settings, 5)


def test_ia_nao_le_a_auditoria(settings: Settings, dados: None) -> None:
    conninfo = settings.conninfo("app_ai", settings.ai_password)
    with psycopg.connect(conninfo) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM gov_audit.ai_audit_log")


def test_interface_responde_no_chat(settings: Settings, dados: None) -> None:
    from unittest.mock import patch

    from streamlit.testing.v1 import AppTest

    from shield.config import PROJECT_ROOT

    with (
        patch("shield.config.Settings", return_value=settings),
        patch("shield.ui.app.Settings", return_value=settings),
    ):
        antes = len(ultimos_registros(settings, 1000))
        at = AppTest.from_file(str(PROJECT_ROOT / "src" / "shield" / "ui" / "app.py"))
        at.run(timeout=60)
        assert not at.exception
        at.chat_input[0].set_value("Quantos idosos temos em cada plano?").run(timeout=60)
        assert not at.exception
        textos = " ".join(m.value for m in at.markdown)
        assert "beneficiários" in textos
        # a pergunta foi para o banco do teste (e não para outro): gerou auditoria aqui
        assert len(ultimos_registros(settings, 1000)) == antes + 1
