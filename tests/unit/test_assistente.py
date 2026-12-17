"""Especialistas do assistente, sem banco: filtro de dado pessoal, parâmetros, intenção, frase."""

import re
from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from shield import pii_filter
from shield.consultas import carregar_consultas
from shield.gateway import redigir
from shield.params import extrair
from shield.router import Roteador
from shield.sql_guard import validar

CONSULTAS = {c.id: c for c in carregar_consultas()}


@pytest.mark.parametrize(
    "pergunta",
    [
        "Qual o CPF do paciente 52998224725?",
        "dados do cpf 529.982.247-25",
        "mande para fulano@exemplo.com",
        "o telefone (71) 99876-5432 é de quem?",
        "liste os nomes dos pacientes de oncologia",
        "quem são os beneficiários com câncer",
        "endereço dos segurados de SP",
        "histórico individual do beneficiário de Campinas",
        "quem atendeu a guia G00000123",
    ],
)
def test_pergunta_com_ou_pedindo_dado_pessoal_e_bloqueada(pergunta: str) -> None:
    assert pii_filter.verificar(pergunta).bloqueado


@pytest.mark.parametrize(
    "pergunta",
    [
        "quantos atendimentos em 2026",
        "atendimentos em 03/2026",
        "valor total de 12345678901 reais",  # 11 dígitos, mas não é CPF válido
        "quantos idosos no plano enfermaria",
        "ranking de especialidades",
    ],
)
def test_pergunta_agregada_passa(pergunta: str) -> None:
    assert not pii_filter.verificar(pergunta).bloqueado


def test_auditoria_recebe_pergunta_sem_o_cpf() -> None:
    resultado = pii_filter.verificar("Qual o CPF do paciente 52998224725?")
    assert "52998224725" not in resultado.pergunta_sanitizada
    assert "[CPF]" in resultado.pergunta_sanitizada


@pytest.mark.parametrize(
    ("pergunta", "esperado"),
    [
        ("cardiologia na Bahia em março", {"uf": "BA", "especialidade": "Cardiologia",
                                           "mes": "2026-03-01"}),
        ("clínico geral no Rio de Janeiro", {"uf": "RJ", "especialidade": "Clínica Médica"}),
        ("câncer em dezembro de 2025", {"grupo_cid": "C00-D48", "mes": "2025-12-01"}),
        ("idosos no plano apartamento", {"plano": "Apartamento", "faixa_etaria": "59+"}),
        ("pe em maio", {"mes": "2026-05-01"}),  # "pe" minúsculo é palavra, não UF
        ("PE em maio", {"uf": "PE", "mes": "2026-05-01"}),
        ("segurados de 29-33 anos", {"faixa_etaria": "29-33"}),
        ("jovens de 19 a 23 anos", {"faixa_etaria": "19-23"}),
        ("beneficiários com 40 anos", {"faixa_etaria": "39-43"}),
    ],
)  # fmt: skip
def test_extracao_de_parametros(pergunta: str, esperado: dict[str, object]) -> None:
    assert extrair(pergunta).valores == esperado


def test_varios_valores_viram_agrupamento_e_nao_filtro() -> None:
    p = extrair("divisão entre Ambulatorial, Enfermaria e Apartamento")
    assert "plano" not in p.valores
    assert p.multiplos == {"plano"}


def test_periodo_fora_dos_dados_gera_aviso() -> None:
    assert extrair("atendimentos em 2024").avisos


@given(st.text(max_size=120))
def test_extracao_nunca_devolve_valor_fora_das_listas(texto: str) -> None:
    valores = extrair(texto).valores
    for nome, valor in valores.items():
        if nome == "mes":
            assert re.fullmatch(r"20\d\d-\d\d-01", str(valor))
        elif nome == "ano":
            assert isinstance(valor, int)
        else:
            assert isinstance(valor, str) and len(valor) <= 30


def test_toda_consulta_aprovada_passa_no_sql_guard() -> None:
    for consulta in CONSULTAS.values():
        veredito = validar(consulta.sql)
        assert veredito.permitido, (consulta.id, veredito.motivo)


def test_parametros_declarados_batem_com_o_sql() -> None:
    for consulta in CONSULTAS.values():
        usados = set(re.findall(r"%\((\w+)\)s", consulta.sql))
        assert usados == set(consulta.parametros), consulta.id


def test_exemplos_de_cada_consulta_levam_a_ela() -> None:
    roteador = Roteador(list(CONSULTAS.values()))
    for consulta in CONSULTAS.values():
        for exemplo in consulta.exemplos:
            p = extrair(exemplo)
            rota = roteador.escolher(exemplo, set(p.valores), p.multiplos)
            assert rota.consulta is not None and rota.consulta.id == consulta.id, exemplo


@given(st.lists(st.integers(0, 10**7), min_size=1, max_size=8))
def test_frase_so_usa_numeros_que_estao_no_resultado(valores: list[int]) -> None:
    consulta = CONSULTAS["atendimentos_por_especialidade"]
    linhas = [(f"Especialidade {i}", Decimal(v)) for i, v in enumerate(valores)]
    texto = redigir(consulta, {}, linhas)
    numeros_texto = {int(n.replace(".", "")) for n in re.findall(r"\d[\d.]*", texto)}
    permitidos = set(valores) | set(range(len(valores) + 1))  # rótulos e "e mais N"
    assert numeros_texto <= permitidos


def test_frase_explica_supressao_quando_nao_ha_linhas() -> None:
    texto = redigir(CONSULTAS["valor_total"], {"uf": "AC"}, [(None,)])
    assert "menos de 5" in texto


def test_serie_menciona_o_pico() -> None:
    linhas = [(date(2026, 1, 1), Decimal(10)), (date(2026, 2, 1), Decimal(30))]
    texto = redigir(CONSULTAS["evolucao_mensal"], {}, linhas)
    assert "02/2026" in texto and "30" in texto


def test_idades_que_cruzam_faixas_geram_aviso() -> None:
    p = extrair("quantos beneficiários de 30 a 50 anos?")
    assert "faixa_etaria" not in p.valores and p.avisos


@pytest.mark.parametrize(
    "pergunta", ["qual hospital atendeu mais?", "quantos pacientes morreram em 2025?"]
)
def test_assunto_sem_dados_nao_e_respondido(pergunta: str) -> None:
    p = extrair(pergunta)
    rota = Roteador(list(CONSULTAS.values())).escolher(pergunta, set(p.valores), p.multiplos)
    assert rota.fora_do_escopo
