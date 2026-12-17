"""Pipeline completo no PostgreSQL real: Raw -> quarentena -> Silver -> Gold, como cada usuário."""

import re
from typing import Any

import psycopg
import pytest
from psycopg import sql

from shield.carga import carregar
from shield.catalog import verificar_catalogo
from shield.config import SQL_DIR, Settings
from shield.gold import VIEWS_GOLD, ler_view
from shield.privacy import tokenizar
from shield.quality import executar_quality_gate
from shield.silver import ResultadoSilver, processar_silver
from shield.synthetic import MassaSintetica, gerar_massa

Pipeline = tuple[MassaSintetica, ResultadoSilver]


@pytest.fixture(scope="module")
def pipeline(settings: Settings) -> Pipeline:
    massa = gerar_massa(semente=42, n_beneficiarios=300)
    carregar(massa, settings)
    executar_quality_gate(settings)
    return massa, processar_silver(settings)


def _todas_as_linhas(settings: Settings, relacao: str) -> list[tuple[Any, ...]]:
    schema, nome = relacao.split(".")
    with psycopg.connect(settings.admin_conninfo()) as conn:
        return conn.execute(
            sql.SQL("SELECT * FROM {}.{}").format(sql.Identifier(schema), sql.Identifier(nome))
        ).fetchall()


def test_silver_so_tem_o_que_passou_no_quality_gate(pipeline: Pipeline, settings: Settings) -> None:
    massa, resultado = pipeline
    tokens_barrados = {
        tokenizar(massa.beneficiarios[i].cpf, settings.chave_hmac()) for i in massa.cpf_invalido_idx
    }
    tokens_silver = {r[0] for r in _todas_as_linhas(settings, "silver_masked.beneficiarios")}
    assert tokens_silver.isdisjoint(tokens_barrados)
    assert len(tokens_silver) == len(massa.beneficiarios) - len(massa.cpf_invalido_idx)

    guias_silver = {r[0] for r in _todas_as_linhas(settings, "silver_masked.atendimentos")}
    assert guias_silver.isdisjoint(massa.valor_negativo_guias | massa.data_apos_corte_guias)
    assert len(guias_silver) == len(resultado.atendimentos)


def test_nenhum_dado_pessoal_no_banco_fora_da_raw(pipeline: Pipeline, settings: Settings) -> None:
    massa, _ = pipeline
    proibidos = set()
    for b in massa.beneficiarios:
        proibidos |= {b.cpf, b.nome, b.email, b.telefone}
    relacoes = ["silver_masked.beneficiarios", "silver_masked.atendimentos"] + [
        f"gold_analytics.{v}" for v in VIEWS_GOLD
    ]
    for relacao in relacoes:
        for linha in _todas_as_linhas(settings, relacao):
            for campo in linha:
                texto = str(campo)
                vazou = [p for p in proibidos if p in texto]
                assert not vazou, (relacao, vazou)


def test_gold_suprime_celulas_pequenas(pipeline: Pipeline, settings: Settings) -> None:
    for view in VIEWS_GOLD:
        linhas = _todas_as_linhas(settings, f"gold_analytics.{view}")
        assert linhas, view
        with psycopg.connect(settings.admin_conninfo()) as conn:
            cur = conn.execute(
                sql.SQL("SELECT * FROM gold_analytics.{} LIMIT 0").format(sql.Identifier(view))
            )
            colunas = [c.name for c in cur.description or []]
        pos = colunas.index("beneficiarios_distintos")
        assert min(linha[pos] for linha in linhas) >= 5, view


def test_supressao_na_borda_4_some_5_aparece(pipeline: Pipeline, settings: Settings) -> None:
    """Célula artificial: 4 beneficiários não aparecem; com o 5º, aparece."""
    chave = settings.chave_hmac()
    cpfs = ["52998224725", "11144477735", "12345678909", "98765432100", "39053344705"]
    tokens = [tokenizar(c, chave) for c in cpfs]
    consulta = (
        "SELECT beneficiarios_distintos FROM gold_analytics.vw_atendimentos_especialidade_uf_mes "
        "WHERE especialidade = 'Teste de Borda' AND uf = 'ZZ'"
    )
    etl = settings.conninfo("app_etl", settings.etl_password)
    with psycopg.connect(etl) as conn:
        for i, token in enumerate(tokens):
            conn.execute(
                "INSERT INTO silver_masked.beneficiarios VALUES (%s, 1, '19-23', 'Enfermaria', "
                "'ZZ', 'Teste', now())",
                (token,),
            )
            conn.execute(
                "INSERT INTO silver_masked.atendimentos VALUES (%s, %s, 'Teste de Borda', "
                "'R00-R99', 'Consulta', 100, '2026-01-15', 'Teste', now())",
                (f"BORDA{i}", token),
            )
            visivel = conn.execute(consulta).fetchall()
            if i < 4:
                assert visivel == [], f"{i + 1} beneficiários não podiam aparecer"
            else:
                assert visivel == [(5,)]
        conn.rollback()  # a célula de teste não fica no banco


def test_ia_le_a_gold_mas_nao_a_silver(pipeline: Pipeline, settings: Settings) -> None:
    colunas, linhas = ler_view(settings, "vw_beneficiarios_faixa_plano")
    assert colunas == ["faixa_etaria", "plano", "beneficiarios_distintos"]
    assert linhas
    ia = settings.conninfo("app_ai", settings.ai_password)
    with psycopg.connect(ia) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM silver_masked.beneficiarios")


def test_view_desconhecida_e_recusada_antes_do_banco(settings: Settings) -> None:
    with pytest.raises(ValueError, match="view desconhecida"):
        ler_view(settings, "vw_atendimentos_grupo_cid_mes; DROP TABLE x")


def test_grants_da_ia_iguais_a_lista_de_views(settings: Settings) -> None:
    with psycopg.connect(settings.admin_conninfo()) as conn:
        concedidas = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.role_table_grants "
                "WHERE grantee = 'role_ai_readonly' AND privilege_type = 'SELECT'"
            )
        }
    assert concedidas == set(VIEWS_GOLD)
    ddl = (SQL_DIR / "05_gold_views.sql").read_text(encoding="utf-8")
    assert set(re.findall(r"GRANT SELECT ON gold_analytics\.(\w+)", ddl)) == set(VIEWS_GOLD)


def test_catalogo_cobre_silver_e_gold(pipeline: Pipeline, settings: Settings) -> None:
    assert verificar_catalogo(settings) == []
