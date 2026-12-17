"""Ponta a ponta no PostgreSQL real: gera, carrega como app_etl, valida e confere a quarentena."""

import psycopg
import psycopg.sql
import pytest

from shield.carga import ResultadoCarga, carregar
from shield.catalog import verificar_catalogo
from shield.config import Settings
from shield.quality import (
    BENEFICIARIO_EM_QUARENTENA,
    CPF_INVALIDO,
    ResultadoQualidade,
    executar_quality_gate,
)
from shield.synthetic import MassaSintetica, gerar_massa

Carga = tuple[MassaSintetica, ResultadoCarga, ResultadoQualidade]


@pytest.fixture(scope="module")
def carga(settings: Settings) -> Carga:
    massa = gerar_massa(semente=42, n_beneficiarios=200)
    resultado_carga = carregar(massa, settings)
    resultado = executar_quality_gate(settings)
    return massa, resultado_carga, resultado


def _quarentena_no_banco(settings: Settings) -> dict[tuple[str, str], set[str]]:
    with psycopg.connect(settings.admin_conninfo()) as conn:
        rows = conn.execute(
            "SELECT tabela_origem, chave, regras_falhas FROM raw_restricted.quarentena"
        ).fetchall()
    return {(t, c): set(r) for t, c, r in rows}


def test_quarentena_gravada_bate_com_o_gabarito(carga: Carga, settings: Settings) -> None:
    massa, resultado_carga, resultado = carga
    no_banco = _quarentena_no_banco(settings)
    assert no_banco == {k: set(v) for k, v in resultado.quarentena.items()}

    ids_barrados = {str(resultado_carga.ids_beneficiarios[i]) for i in massa.cpf_invalido_idx}
    benef_no_banco = {c for (t, c), r in no_banco.items() if t == "raw_beneficiarios"}
    assert benef_no_banco == ids_barrados
    assert all(no_banco[("raw_beneficiarios", c)] == {CPF_INVALIDO} for c in ids_barrados)

    guias_anomalas = massa.valor_negativo_guias | massa.data_apos_corte_guias
    atend_no_banco = {c for (t, c), _ in no_banco.items() if t == "raw_atendimentos"}
    assert guias_anomalas <= atend_no_banco
    # o resto dos atendimentos barrados é só por herança do beneficiário
    for guia in atend_no_banco - guias_anomalas:
        assert no_banco[("raw_atendimentos", guia)] == {BENEFICIARIO_EM_QUARENTENA}


def _contar(settings: Settings, tabela: str) -> int:
    with psycopg.connect(settings.admin_conninfo()) as conn:
        row = conn.execute(
            psycopg.sql.SQL("SELECT count(*) FROM raw_restricted.{}").format(
                psycopg.sql.Identifier(tabela)
            )
        ).fetchone()
    assert row is not None
    return int(row[0])


def test_raw_continua_intacta(carga: Carga, settings: Settings) -> None:
    massa, _, resultado = carga
    assert _contar(settings, "raw_beneficiarios") == len(massa.beneficiarios)
    assert _contar(settings, "raw_atendimentos") == len(massa.atendimentos)
    assert resultado.total_atendimentos == len(massa.atendimentos)


def test_quarentena_nao_guarda_dado_pessoal(settings: Settings) -> None:
    with psycopg.connect(settings.admin_conninfo()) as conn:
        colunas = {
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'raw_restricted' AND table_name = 'quarentena'"
            )
        }
    assert colunas == {"quarentena_id", "tabela_origem", "chave", "regras_falhas", "detectado_em"}


def test_ia_nao_le_a_quarentena(settings: Settings) -> None:
    conninfo = settings.conninfo("app_ai", settings.ai_password)
    with psycopg.connect(conninfo) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT count(*) FROM raw_restricted.quarentena")


def test_quality_gate_e_idempotente(carga: Carga, settings: Settings) -> None:
    _, _, resultado = carga
    assert executar_quality_gate(settings).quarentena == resultado.quarentena


def test_catalogo_confere_com_o_banco(settings: Settings) -> None:
    assert verificar_catalogo(settings) == []


def test_sabotagem_coluna_nova_sem_classificacao_e_detectada(settings: Settings) -> None:
    with psycopg.connect(settings.admin_conninfo(), autocommit=True) as conn:
        conn.execute("ALTER TABLE raw_restricted.raw_beneficiarios ADD COLUMN nome_mae TEXT")
        try:
            divergencias = verificar_catalogo(settings)
            assert [(d.tabela, d.coluna) for d in divergencias] == [
                ("raw_restricted.raw_beneficiarios", "nome_mae")
            ]
        finally:
            conn.execute("ALTER TABLE raw_restricted.raw_beneficiarios DROP COLUMN nome_mae")
    assert verificar_catalogo(settings) == []
