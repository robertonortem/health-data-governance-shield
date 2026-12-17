"""Propriedade: para qualquer massa sintética, nenhum CPF, nome, e-mail ou telefone chega à Silver.

O Hypothesis sorteia semente e tamanho da massa (e reduz o caso, se achar uma falha).
"""

from dataclasses import astuple
from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from shield.silver import AtendimentoSilver, BeneficiarioSilver, ResultadoSilver, transformar
from shield.synthetic import MassaSintetica, gerar_massa

CHAVE = bytes.fromhex("0f" * 32)


def linhas_raw(massa: MassaSintetica) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Mesmo formato das consultas de silver.py (que não selecionam nome, e-mail, telefone)."""
    benef = [
        (i + 1, b.cpf, b.data_nascimento, b.plano, b.uf, b.municipio)
        for i, b in enumerate(massa.beneficiarios)
    ]
    atend = [
        (
            a.guia,
            a.beneficiario_idx + 1,
            a.especialidade,
            a.grupo_cid,
            a.tipo_procedimento,
            a.valor_cobrado,
            a.data_atendimento,
            a.prestador,
        )
        for a in massa.atendimentos
    ]
    return benef, atend


def valores_pessoais(massa: MassaSintetica) -> set[str]:
    valores: set[str] = set()
    for b in massa.beneficiarios:
        valores |= {b.cpf, b.nome, b.email, b.telefone}
    return valores


def encontrar_vazamentos(resultado: ResultadoSilver, proibidos: set[str]) -> list[str]:
    """Procura cada valor pessoal, inteiro ou como trecho, em todo campo de texto da Silver."""
    achados: list[str] = []
    linhas: list[BeneficiarioSilver | AtendimentoSilver] = [
        *resultado.beneficiarios,
        *resultado.atendimentos,
    ]
    for linha in linhas:
        for campo in astuple(linha):
            texto = str(campo)
            achados += [p for p in proibidos if p in texto]
    return achados


def test_detector_acha_vazamento_plantado() -> None:
    # teste do teste: se o detector não acha um CPF plantado, a propriedade abaixo não vale nada
    massa = gerar_massa(semente=1, n_beneficiarios=3)
    resultado = transformar(*linhas_raw(massa), CHAVE, 1)
    b = resultado.beneficiarios[0]
    plantado = type(b)(**{**b.__dict__, "municipio": massa.beneficiarios[0].cpf})
    sabotado = ResultadoSilver([plantado], [])
    assert encontrar_vazamentos(sabotado, valores_pessoais(massa))


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(semente=st.integers(min_value=0, max_value=2**32 - 1), n=st.integers(1, 40))
def test_nenhum_dado_pessoal_chega_a_silver(semente: int, n: int) -> None:
    massa = gerar_massa(semente=semente, n_beneficiarios=n)
    resultado = transformar(*linhas_raw(massa), CHAVE, 1)
    assert encontrar_vazamentos(resultado, valores_pessoais(massa)) == []
    # e nenhuma data de nascimento: a Silver de beneficiários não tem campo de data
    assert all(len(astuple(b)) == 6 for b in resultado.beneficiarios)


@settings(max_examples=40, deadline=None)
@given(semente=st.integers(min_value=0, max_value=2**32 - 1), n=st.integers(1, 40))
def test_tokens_unicos_e_estaveis(semente: int, n: int) -> None:
    massa = gerar_massa(semente=semente, n_beneficiarios=n)
    primeiro = transformar(*linhas_raw(massa), CHAVE, 1)
    segundo = transformar(*linhas_raw(massa), CHAVE, 1)
    tokens = [b.beneficiario_token for b in primeiro.beneficiarios]
    assert len(set(tokens)) == len(tokens)  # CPFs únicos -> tokens únicos
    assert primeiro == segundo
