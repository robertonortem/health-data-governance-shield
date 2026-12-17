"""Regras do Quality Gate sobre DataFrames, sem banco: o gabarito do gerador é a resposta."""

from decimal import Decimal

import pandas as pd
import pytest

from shield.quality import (
    BENEFICIARIO_EM_QUARENTENA,
    CPF_INVALIDO,
    DATA_APOS_CORTE,
    VALOR_NEGATIVO,
    avaliar,
)
from shield.synthetic import MassaSintetica, gerar_massa


def _frames(massa: MassaSintetica) -> tuple[pd.DataFrame, pd.DataFrame]:
    # ids começando em 1001 para não confundir posição com id
    ids = [1001 + i for i in range(len(massa.beneficiarios))]
    benef = pd.DataFrame({"beneficiario_id": ids, "cpf": [b.cpf for b in massa.beneficiarios]})
    atend = pd.DataFrame(
        {
            "guia": [a.guia for a in massa.atendimentos],
            "beneficiario_id": [ids[a.beneficiario_idx] for a in massa.atendimentos],
            "valor_cobrado": [a.valor_cobrado for a in massa.atendimentos],
            "data_atendimento": [a.data_atendimento for a in massa.atendimentos],
        }
    )
    return benef, atend


@pytest.fixture(scope="module")
def massa() -> MassaSintetica:
    return gerar_massa(semente=42, n_beneficiarios=300)


def test_quarentena_igual_ao_gabarito(massa: MassaSintetica) -> None:
    quarentena = avaliar(*_frames(massa))

    esperado: dict[tuple[str, str], set[str]] = {}
    for idx in massa.cpf_invalido_idx:
        esperado[("raw_beneficiarios", str(1001 + idx))] = {CPF_INVALIDO}
    for a in massa.atendimentos:
        regras = set()
        if a.guia in massa.valor_negativo_guias:
            regras.add(VALOR_NEGATIVO)
        if a.guia in massa.data_apos_corte_guias:
            regras.add(DATA_APOS_CORTE)
        if a.beneficiario_idx in massa.cpf_invalido_idx:
            regras.add(BENEFICIARIO_EM_QUARENTENA)
        if regras:
            esperado[("raw_atendimentos", a.guia)] = regras

    assert {k: set(v) for k, v in quarentena.items()} == esperado


def test_lote_limpo_nao_gera_quarentena() -> None:
    benef = pd.DataFrame({"beneficiario_id": [1], "cpf": ["52998224725"]})
    atend = pd.DataFrame(
        {
            "guia": ["G1"],
            "beneficiario_id": [1],
            "valor_cobrado": [Decimal("10.00")],
            "data_atendimento": [pd.Timestamp("2026-01-10").date()],
        }
    )
    assert avaliar(benef, atend) == {}


def test_varias_falhas_no_mesmo_registro_sao_todas_registradas() -> None:
    benef = pd.DataFrame({"beneficiario_id": [1], "cpf": ["52998224724"]})
    atend = pd.DataFrame(
        {
            "guia": ["G1"],
            "beneficiario_id": [1],
            "valor_cobrado": [Decimal("-1.00")],
            "data_atendimento": [pd.Timestamp("2027-01-01").date()],
        }
    )
    quarentena = avaliar(benef, atend)
    assert quarentena[("raw_atendimentos", "G1")] == {
        VALOR_NEGATIVO,
        DATA_APOS_CORTE,
        BENEFICIARIO_EM_QUARENTENA,
    }


def test_guia_duplicada_tambem_e_barrada() -> None:
    benef = pd.DataFrame({"beneficiario_id": [1], "cpf": ["52998224725"]})
    data = pd.Timestamp("2026-01-10").date()
    atend = pd.DataFrame(
        {
            "guia": ["G1", "G1"],
            "beneficiario_id": [1, 1],
            "valor_cobrado": [Decimal("1"), Decimal("2")],
            "data_atendimento": [data, data],
        }
    )
    quarentena = avaliar(benef, atend)
    assert quarentena[("raw_atendimentos", "G1")] == {"guia:field_uniqueness"}
