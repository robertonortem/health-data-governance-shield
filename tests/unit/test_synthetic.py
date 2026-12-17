from datetime import date

import pytest
from validate_docbr import CPF

from shield.synthetic import (
    DATA_CORTE,
    MassaSintetica,
    corromper_cpf,
    digito_verificador_cpf,
    gerar_cpf,
    gerar_massa,
)

_cpf = CPF()


@pytest.fixture(scope="module")
def massa() -> MassaSintetica:
    return gerar_massa(semente=42, n_beneficiarios=500)


def test_mesma_semente_gera_os_mesmos_dados(massa: MassaSintetica) -> None:
    assert gerar_massa(semente=42, n_beneficiarios=500) == massa


def test_semente_diferente_gera_dados_diferentes(massa: MassaSintetica) -> None:
    assert gerar_massa(semente=7, n_beneficiarios=500).beneficiarios != massa.beneficiarios


def test_digito_verificador_de_cpf_conhecido() -> None:
    # 529.982.247-25 é o exemplo clássico de CPF válido em documentação
    base = [5, 2, 9, 9, 8, 2, 2, 4, 7]
    assert digito_verificador_cpf(base) == 2
    assert digito_verificador_cpf([*base, 2]) == 5


def test_cpf_gerado_confere_com_biblioteca_independente() -> None:
    import random

    rng = random.Random(0)
    for _ in range(2_000):
        cpf = gerar_cpf(rng)
        assert _cpf.validate(cpf), cpf
        assert not _cpf.validate(corromper_cpf(cpf)), cpf


def test_apenas_os_cpfs_sorteados_sao_invalidos(massa: MassaSintetica) -> None:
    invalidos = {i for i, b in enumerate(massa.beneficiarios) if not _cpf.validate(b.cpf)}
    assert invalidos == massa.cpf_invalido_idx
    assert len(invalidos) == 5  # 1% de 500


def test_cpfs_unicos(massa: MassaSintetica) -> None:
    assert len({b.cpf for b in massa.beneficiarios}) == len(massa.beneficiarios)


def test_anomalias_de_atendimento_batem_com_o_gabarito(massa: MassaSintetica) -> None:
    negativos = {a.guia for a in massa.atendimentos if a.valor_cobrado < 0}
    apos_corte = {a.guia for a in massa.atendimentos if a.data_atendimento > DATA_CORTE}
    assert negativos == massa.valor_negativo_guias
    assert apos_corte == massa.data_apos_corte_guias
    assert negativos.isdisjoint(apos_corte)
    assert negativos and apos_corte


def test_taxa_total_de_anomalias_no_maximo_3_por_cento(massa: MassaSintetica) -> None:
    anomalias = (
        len(massa.cpf_invalido_idx)
        + len(massa.valor_negativo_guias)
        + len(massa.data_apos_corte_guias)
    )
    total = len(massa.beneficiarios) + len(massa.atendimentos)
    assert 0.005 <= anomalias / total <= 0.03


def test_atendimento_valido_nao_antecede_o_nascimento(massa: MassaSintetica) -> None:
    for a in massa.atendimentos:
        nascimento = massa.beneficiarios[a.beneficiario_idx].data_nascimento
        assert a.data_atendimento >= nascimento


def test_nada_depende_do_relogio(massa: MassaSintetica) -> None:
    # todas as datas válidas ficam dentro do período do lote, longe de "hoje"
    assert all(b.data_nascimento <= DATA_CORTE for b in massa.beneficiarios)
    assert min(a.data_atendimento for a in massa.atendimentos) >= date(2025, 7, 1)


def test_quantidade_invalida() -> None:
    with pytest.raises(ValueError, match="pelo menos 1"):
        gerar_massa(semente=1, n_beneficiarios=0)
