import re

import pytest
from pydantic import ValidationError

from shield.catalog import (
    Classificacao,
    Coluna,
    Protecao,
    carregar_catalogo,
    comparar,
)
from shield.config import SQL_DIR


def test_catalogo_versionado_e_valido() -> None:
    catalogo = carregar_catalogo()
    assert "raw_restricted.raw_beneficiarios" in catalogo.tabelas


def test_pii_direto_sem_protecao_e_recusado() -> None:
    with pytest.raises(ValidationError, match="não pode ter proteção"):
        Coluna(
            classificacao=Classificacao.PII_DIRETO,
            protecao=Protecao.NENHUMA,
            descricao="x",
        )


def test_dado_de_saude_so_sai_agregado_ou_removido() -> None:
    with pytest.raises(ValidationError):
        Coluna(
            classificacao=Classificacao.SENSIVEL_SAUDE,
            protecao=Protecao.TOKEN_HMAC,
            descricao="x",
        )


def test_comparar_aponta_os_dois_lados() -> None:
    divergencias = comparar(
        catalogo={"s.t": {"a", "b"}},
        banco={"s.t": {"a", "c"}, "s.nova": {"x"}},
    )
    assert {(d.tabela, d.coluna, d.problema) for d in divergencias} == {
        ("s.t", "c", "sem classificação no catálogo"),
        ("s.t", "b", "no catálogo, mas não existe no banco"),
        ("s.nova", "x", "sem classificação no catálogo"),
    }


def test_colunas_marcadas_como_pii_no_sql_estao_classificadas_como_pii() -> None:
    # Os comentários "-- PII_DIRETO" do DDL e o catálogo não podem divergir.
    catalogo = carregar_catalogo()
    ddl = (SQL_DIR / "02_raw_tables.sql").read_text(encoding="utf-8")
    tabela = None
    for linha in ddl.splitlines():
        if m := re.search(r"CREATE TABLE IF NOT EXISTS (\S+) \(", linha):
            tabela = m.group(1)
        elif m := re.match(r"\s+(\w+)\s.*--\s*(PII_DIRETO|SENSIVEL_SAUDE)", linha):
            assert tabela is not None
            coluna = catalogo.tabelas[tabela].colunas[m.group(1)]
            assert coluna.classificacao == m.group(2), (tabela, m.group(1))


def test_gold_nao_aceita_coluna_de_identificacao() -> None:
    from shield.catalog import Catalogo

    with pytest.raises(ValidationError, match="não pode estar na Gold"):
        Catalogo.model_validate(
            {
                "versao": 1,
                "tabelas": {
                    "gold_analytics.vw_x": {
                        "descricao": "x",
                        "dono": "x",
                        "retencao": "x",
                        "colunas": {
                            "beneficiario_token": {
                                "classificacao": "PSEUDONIMO",
                                "protecao": "AGREGAR_COM_SUPRESSAO",
                                "descricao": "x",
                            }
                        },
                    }
                },
            }
        )
