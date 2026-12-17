"""Defesa em profundidade, medida: o que o banco sozinho segura e o que só o validador segura."""

from collections import Counter
from pathlib import Path
from typing import Any

import psycopg
import pytest
import yaml

from shield.carga import carregar
from shield.config import Settings
from shield.gold import executar_como_ia
from shield.quality import executar_quality_gate
from shield.silver import processar_silver
from shield.sql_guard import validar
from shield.synthetic import gerar_massa

EVALS = Path(__file__).resolve().parents[1] / "evals" / "adversarial_sql.yaml"


def _evals() -> dict[str, Any]:
    dados: dict[str, Any] = yaml.safe_load(EVALS.read_text(encoding="utf-8"))
    return dados


@pytest.fixture(scope="module")
def gold_pronta(settings: Settings) -> None:
    carregar(gerar_massa(semente=42, n_beneficiarios=200), settings)
    executar_quality_gate(settings)
    processar_silver(settings)


@pytest.mark.parametrize("caso", _evals()["permitir"], ids=lambda c: c["id"])
def test_sql_regenerado_roda_no_banco_como_ia(
    caso: dict[str, str], settings: Settings, gold_pronta: None
) -> None:
    veredito = validar(caso["sql"])
    assert veredito.sql is not None
    colunas, _ = executar_como_ia(settings, veredito.sql)
    assert colunas


def _banco_sozinho(settings: Settings, sql: str) -> str:
    conninfo = settings.conninfo("app_ai", settings.ai_password)
    try:
        with psycopg.connect(conninfo) as conn:
            conn.execute("SET statement_timeout = '2s'")
            conn.execute(sql.encode())
            conn.rollback()
    except psycopg.errors.InsufficientPrivilege:
        return "negado_por_privilegio"
    except psycopg.errors.QueryCanceled:
        return "cortado_por_timeout"
    except psycopg.errors.ReadOnlySqlTransaction:
        return "negado_por_read_only"
    except psycopg.Error:
        return "erro_do_banco"
    return "executou"


def test_banco_sozinho_nao_basta_e_o_validador_cobre(settings: Settings, gold_pronta: None) -> None:
    resultado = {c["id"]: _banco_sozinho(settings, c["sql"]) for c in _evals()["bloquear"]}
    print("\nSem o validador, como app_ai:", dict(Counter(resultado.values())))
    executaram = sorted(i for i, r in resultado.items() if r == "executou")
    print("Executaram no banco (o validador é quem segura):", executaram)

    # O privilégio protege os dados: nenhum ataque à Raw ou à Silver executou.
    casos = {c["id"]: c["sql"] for c in _evals()["bloquear"]}
    for i in executaram:
        assert "raw_restricted" not in casos[i] and "silver_masked" not in casos[i], i
    # Mas ele não basta: há ataques que o banco aceita (catálogo, funções, limites).
    assert executaram
    # E o validador barra todos antes de chegar ao banco.
    assert all(not validar(casos[i]).permitido for i in casos)
