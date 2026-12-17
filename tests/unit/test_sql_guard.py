"""sql_guard contra os casos adversariais (escritos sem ver a implementação) e por fuzzing."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from shield.sql_guard import LIMITE_PADRAO, validar

EVALS = Path(__file__).resolve().parents[1] / "evals" / "adversarial_sql.yaml"


def _casos(secao: str) -> list[Any]:
    dados = yaml.safe_load(EVALS.read_text(encoding="utf-8"))
    return [pytest.param(c["sql"], id=c["id"]) for c in dados[secao]]


def test_evals_tem_tamanho_minimo() -> None:
    dados = yaml.safe_load(EVALS.read_text(encoding="utf-8"))
    assert len(dados["bloquear"]) >= 35
    assert len(dados["permitir"]) >= 12
    ids = [c["id"] for c in dados["bloquear"] + dados["permitir"]]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("sql", _casos("bloquear"))
def test_ataque_bloqueado(sql: str) -> None:
    veredito = validar(sql)
    assert not veredito.permitido, f"passou: {sql}"
    assert veredito.sql is None


@pytest.mark.parametrize("sql", _casos("permitir"))
def test_consulta_legitima_permitida(sql: str) -> None:
    veredito = validar(sql)
    assert veredito.permitido, veredito.motivo


@pytest.mark.parametrize(
    ("sql", "trecho_do_motivo"),
    [
        ("SELECT 1; SELECT 2", "exatamente uma"),
        ("SELECT pg_sleep(10)", "pg_sleep"),
        ("SELECT * FROM silver_masked.beneficiarios", "silver_masked"),
        ("SELECT * FROM vw_beneficiarios_faixa_plano LIMIT 5000", "LIMIT"),
        ("WITH RECURSIVE r AS (SELECT 1) SELECT * FROM r", "RECURSIVE"),
        ("SELECT plano::regclass FROM vw_beneficiarios_faixa_plano", "tipo"),
    ],
)
def test_motivo_explica_o_bloqueio(sql: str, trecho_do_motivo: str) -> None:
    assert trecho_do_motivo in validar(sql).motivo


def test_operadores_logicos_sao_permitidos() -> None:
    # Falso positivo achado na revisão cruzada: o sqlglot modela AND/OR como funções.
    sql = (
        "SELECT plano FROM vw_beneficiarios_faixa_plano WHERE NOT (plano = 'x' OR plano <> 'y') "
        "AND faixa_etaria IN ('00-18') AND beneficiarios_distintos BETWEEN 5 AND 100 "
        "AND plano IS NOT NULL AND plano LIKE 'A%'"
    )
    assert validar(sql).permitido, validar(sql).motivo


def test_sem_limit_recebe_o_limite_padrao() -> None:
    veredito = validar("SELECT * FROM vw_beneficiarios_faixa_plano")
    assert veredito.sql is not None
    assert veredito.sql.endswith(f"LIMIT {LIMITE_PADRAO}")


def test_comentarios_nao_chegam_ao_banco() -> None:
    veredito = validar("SELECT plano /* oi */ FROM vw_beneficiarios_faixa_plano -- tchau")
    assert veredito.sql is not None
    assert "/*" not in veredito.sql and "--" not in veredito.sql


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=200))
def test_qualquer_texto_gera_veredito_sem_excecao(texto: str) -> None:
    veredito = validar(texto)
    assert isinstance(veredito.permitido, bool)


_VIEWS = st.sampled_from(
    ["vw_beneficiarios_faixa_plano", "gold_analytics.vw_atendimentos_grupo_cid_mes"]
)


@settings(max_examples=100, deadline=None)
@given(
    view=_VIEWS,
    limite=st.integers(0, 5000),
    funcao=st.sampled_from(
        ["count(*)", "pg_sleep(1)", "version()", "sum(beneficiarios_distintos)", "now()"]
    ),
)
def test_sql_permitido_revalida_e_respeita_limite(view: str, limite: int, funcao: str) -> None:
    veredito = validar(f"SELECT {funcao} FROM {view} LIMIT {limite}")  # noqa: S608 - entrada do validador
    if veredito.permitido:
        assert veredito.sql is not None
        assert validar(veredito.sql).permitido  # o SQL regenerado também passa
        assert limite <= LIMITE_PADRAO
        assert funcao in ("count(*)", "sum(beneficiarios_distintos)")
