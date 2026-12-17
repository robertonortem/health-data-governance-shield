"""Massa de dados 100% sintética e reprodutível: mesma semente, mesmos dados.

Nenhuma função aqui consulta o relógio nem o gerador aleatório global. Tudo sai de
`random.Random(semente)` e de uma instância de Faker com a mesma semente, e as datas são
relativas à DATA_CORTE do lote. Assim, o resultado não muda de máquina para máquina nem
com o passar do tempo (com as versões travadas no uv.lock).
"""

import random
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from faker import Faker

# O lote representa uma extração com data de referência fixa.
DATA_CORTE = date(2026, 6, 30)
INICIO_PERIODO = date(2025, 7, 1)
# Taxa de cada tipo de anomalia (três tipos, cerca de 3% no total).
TAXA_POR_ANOMALIA = 0.01

PLANOS = ("Ambulatorial", "Enfermaria", "Apartamento")

# (uf, município, peso). Pesos desiguais de propósito: UFs pequenas geram células com
# poucos beneficiários, que a Gold vai precisar suprimir (semana 3).
LOCAIS: tuple[tuple[str, str, int], ...] = (
    ("SP", "São Paulo", 30),
    ("BA", "Salvador", 20),
    ("MG", "Belo Horizonte", 15),
    ("RJ", "Rio de Janeiro", 12),
    ("PE", "Recife", 8),
    ("RS", "Porto Alegre", 6),
    ("CE", "Fortaleza", 5),
    ("AC", "Rio Branco", 2),
    ("RR", "Boa Vista", 1),
)

# especialidade -> grupos da CID-10 (capítulos) plausíveis para ela
ESPECIALIDADES: dict[str, tuple[str, ...]] = {
    "Cardiologia": ("I00-I99", "R00-R99"),
    "Clínica Médica": ("J00-J99", "K00-K93", "R00-R99"),
    "Endocrinologia": ("E00-E90",),
    "Ortopedia": ("M00-M99", "S00-T98"),
    "Pediatria": ("J00-J99", "A00-B99", "R00-R99"),
    "Psiquiatria": ("F00-F99",),
    "Ginecologia e Obstetrícia": ("N00-N99", "O00-O99"),
    "Oncologia": ("C00-D48",),
}

# tipo de procedimento -> faixa de valor em reais
PROCEDIMENTOS: dict[str, tuple[int, int]] = {
    "Consulta": (90, 350),
    "Exame": (40, 1_200),
    "Procedimento ambulatorial": (200, 3_000),
    "Internação": (2_500, 45_000),
}

PRESTADORES = (
    "Hospital Sintético Central",
    "Clínica Modelo Norte",
    "Laboratório Exemplo",
    "Policlínica Fictícia Sul",
)


@dataclass(frozen=True)
class Beneficiario:
    cpf: str
    nome: str
    data_nascimento: date
    email: str
    telefone: str
    plano: str
    uf: str
    municipio: str


@dataclass(frozen=True)
class Atendimento:
    guia: str
    beneficiario_idx: int  # posição na lista de beneficiários (o id real vem do banco)
    especialidade: str
    grupo_cid: str
    tipo_procedimento: str
    valor_cobrado: Decimal
    data_atendimento: date
    prestador: str


@dataclass(frozen=True)
class MassaSintetica:
    semente: int
    beneficiarios: list[Beneficiario]
    atendimentos: list[Atendimento]
    # gabarito do que foi injetado, para os testes conferirem a quarentena
    cpf_invalido_idx: frozenset[int] = field(default_factory=frozenset)
    valor_negativo_guias: frozenset[str] = field(default_factory=frozenset)
    data_apos_corte_guias: frozenset[str] = field(default_factory=frozenset)


def digito_verificador_cpf(base: list[int]) -> int:
    """Dígito verificador do CPF (módulo 11) para uma base de 9 ou 10 dígitos."""
    pesos = range(len(base) + 1, 1, -1)
    resto = sum(d * p for d, p in zip(base, pesos, strict=True)) % 11
    return 0 if resto < 2 else 11 - resto


def gerar_cpf(rng: random.Random) -> str:
    """CPF com dígitos verificadores corretos, só com números. Nunca é de uma pessoa real
    de propósito; se coincidir com um, é acaso, e não há nenhum outro dado real junto."""
    while True:
        base = [rng.randrange(10) for _ in range(9)]
        if len(set(base)) > 1:  # 111.111.111-11 e parecidos são inválidos por regra
            break
    d1 = digito_verificador_cpf(base)
    d2 = digito_verificador_cpf([*base, d1])
    return "".join(str(d) for d in [*base, d1, d2])


def corromper_cpf(cpf: str) -> str:
    """Troca o último dígito: como o verificador é único, o CPF fica inválido."""
    return cpf[:-1] + str((int(cpf[-1]) + 1) % 10)


def _quantidade(total: int) -> int:
    return max(1, round(total * TAXA_POR_ANOMALIA))


def _valor(rng: random.Random, tipo: str) -> Decimal:
    minimo, maximo = PROCEDIMENTOS[tipo]
    centavos = rng.randint(minimo * 100, maximo * 100)
    return Decimal(centavos) / 100


def gerar_massa(semente: int, n_beneficiarios: int = 500) -> MassaSintetica:
    """Gera beneficiários e atendimentos, com anomalias injetadas em posições sorteadas."""
    if n_beneficiarios < 1:
        raise ValueError("n_beneficiarios precisa ser pelo menos 1")

    rng = random.Random(semente)  # noqa: S311 - dado sintético  # nosec B311
    fake = Faker("pt_BR")
    fake.seed_instance(semente)

    locais = [(uf, municipio) for uf, municipio, _ in LOCAIS]
    pesos_locais = [peso for _, _, peso in LOCAIS]

    beneficiarios: list[Beneficiario] = []
    cpfs: set[str] = set()
    for _ in range(n_beneficiarios):
        cpf = gerar_cpf(rng)
        while cpf in cpfs:
            cpf = gerar_cpf(rng)
        cpfs.add(cpf)
        uf, municipio = rng.choices(locais, weights=pesos_locais)[0]
        beneficiarios.append(
            Beneficiario(
                cpf=cpf,
                nome=fake.name(),
                data_nascimento=DATA_CORTE - timedelta(days=rng.randint(0, 90 * 365)),
                email=fake.free_email(),
                telefone=fake.cellphone_number(),
                plano=rng.choice(PLANOS),
                uf=uf,
                municipio=municipio,
            )
        )

    atendimentos: list[Atendimento] = []
    for idx, beneficiario in enumerate(beneficiarios):
        inicio = max(INICIO_PERIODO, beneficiario.data_nascimento)
        dias_disponiveis = (DATA_CORTE - inicio).days
        for _ in range(rng.randint(1, 5)):
            especialidade = rng.choice(list(ESPECIALIDADES))
            tipo = rng.choice(list(PROCEDIMENTOS))
            atendimentos.append(
                Atendimento(
                    guia=f"G{len(atendimentos) + 1:08d}",
                    beneficiario_idx=idx,
                    especialidade=especialidade,
                    grupo_cid=rng.choice(ESPECIALIDADES[especialidade]),
                    tipo_procedimento=tipo,
                    valor_cobrado=_valor(rng, tipo),
                    data_atendimento=inicio + timedelta(days=rng.randint(0, dias_disponiveis)),
                    prestador=rng.choice(PRESTADORES),
                )
            )

    # Anomalias: posições sorteadas, sem sobreposição entre os tipos de atendimento.
    cpf_invalido_idx = frozenset(rng.sample(range(n_beneficiarios), _quantidade(n_beneficiarios)))
    for idx in cpf_invalido_idx:
        original = beneficiarios[idx]
        beneficiarios[idx] = replace(original, cpf=corromper_cpf(original.cpf))

    n_atend = len(atendimentos)
    sorteados = rng.sample(range(n_atend), min(n_atend, 2 * _quantidade(n_atend)))
    metade = len(sorteados) // 2
    negativos, futuros = sorteados[:metade], sorteados[metade:]
    for pos in negativos:
        a = atendimentos[pos]
        atendimentos[pos] = replace(a, valor_cobrado=-a.valor_cobrado)
    for pos in futuros:
        a = atendimentos[pos]
        nova_data = DATA_CORTE + timedelta(days=rng.randint(1, 180))
        atendimentos[pos] = replace(a, data_atendimento=nova_data)

    return MassaSintetica(
        semente=semente,
        beneficiarios=beneficiarios,
        atendimentos=atendimentos,
        cpf_invalido_idx=cpf_invalido_idx,
        valor_negativo_guias=frozenset(atendimentos[p].guia for p in negativos),
        data_apos_corte_guias=frozenset(atendimentos[p].guia for p in futuros),
    )
