import hashlib
import re
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from shield.privacy import FAIXAS_ANS, faixa_etaria, idade_em, normalizar_cpf, tokenizar

CHAVE = bytes.fromhex("0f" * 32)
OUTRA_CHAVE = bytes.fromhex("a1" * 32)
REF = date(2026, 6, 30)


def test_token_deterministico_e_com_formato_fixo() -> None:
    token = tokenizar("52998224725", CHAVE)
    assert token == tokenizar("52998224725", CHAVE)
    assert re.fullmatch(r"[0-9a-f]{64}", token)


def test_cpf_formatado_ou_nao_gera_o_mesmo_token() -> None:
    assert tokenizar("529.982.247-25", CHAVE) == tokenizar("52998224725", CHAVE)
    assert normalizar_cpf("529.982.247-25") == "52998224725"


def test_chave_diferente_gera_token_diferente() -> None:
    assert tokenizar("52998224725", CHAVE) != tokenizar("52998224725", OUTRA_CHAVE)


def test_token_nao_e_sha256_puro() -> None:
    # SHA-256 sem chave seria reversível por força bruta (CPF tem só 11 dígitos)
    puro = hashlib.sha256(b"52998224725").hexdigest()
    assert tokenizar("52998224725", CHAVE) != puro


def test_chave_curta_e_recusada() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        tokenizar("52998224725", b"curta")


@pytest.mark.parametrize(
    ("nascimento", "esperado"),
    [
        (date(2026, 6, 30), "00-18"),
        (date(2007, 7, 1), "00-18"),  # faz 19 só amanhã
        (date(2007, 6, 30), "19-23"),  # faz 19 exatamente na data de corte
        (date(1967, 7, 1), "54-58"),  # 58 anos
        (date(1967, 6, 30), "59+"),  # 59 anos
        (date(1936, 1, 1), "59+"),
    ],
)
def test_faixas_da_ans_nas_bordas(nascimento: date, esperado: str) -> None:
    assert faixa_etaria(nascimento, REF) == esperado


def test_nascimento_depois_da_referencia_e_erro() -> None:
    with pytest.raises(ValueError):
        faixa_etaria(date(2026, 7, 1), REF)


@given(st.dates(min_value=date(1900, 1, 1), max_value=REF))
def test_toda_idade_cai_em_exatamente_uma_faixa(nascimento: date) -> None:
    idade = idade_em(nascimento, REF)
    faixas = [r for lo, hi, r in FAIXAS_ANS if idade >= lo and (hi is None or idade <= hi)]
    assert faixas == [faixa_etaria(nascimento, REF)]


@given(st.from_regex(r"[0-9]{11}", fullmatch=True))
def test_token_nunca_contem_o_cpf(cpf: str) -> None:
    assert cpf not in tokenizar(cpf, CHAVE)


@given(st.text(max_size=30))
def test_qualquer_texto_vira_token_ou_erro_claro(texto: str) -> None:
    # caso real achado pelo Hypothesis: "0000000000\u0660" (dígito arábico) quebrava o encode
    try:
        token = tokenizar(texto, CHAVE)
    except ValueError:
        return
    assert re.fullmatch(r"[0-9a-f]{64}", token)
