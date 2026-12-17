"""Terceiro especialista: extrai parâmetros da pergunta por regras (sem modelo).

Cada parâmetro só aceita valores de uma lista fechada. O que não é reconhecido não vira
filtro: não existe caminho para um texto livre do usuário chegar ao SQL.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from shield.synthetic import DATA_CORTE, ESPECIALIDADES, INICIO_PERIODO, PLANOS
from shield.texto import normalizar

Valor = str | int | None

UFS = {
    "AC": "acre", "AL": "alagoas", "AP": "amapa", "AM": "amazonas", "BA": "bahia",
    "CE": "ceara", "DF": "distrito federal", "ES": "espirito santo", "GO": "goias",
    "MA": "maranhao", "MT": "mato grosso", "MS": "mato grosso do sul", "MG": "minas gerais",
    "PA": "para", "PB": "paraiba", "PR": "parana", "PE": "pernambuco", "PI": "piaui",
    "RJ": "rio de janeiro", "RN": "rio grande do norte", "RS": "rio grande do sul",
    "RO": "rondonia", "RR": "roraima", "SC": "santa catarina", "SP": "sao paulo",
    "SE": "sergipe", "TO": "tocantins",
}  # fmt: skip
# Siglas que também são palavras comuns: só valem escritas em maiúsculas.
_SIGLAS_AMBIGUAS = {"AL", "AM", "ES", "MA", "PA", "PE", "SE", "TO", "DF"}
_APELIDOS_UF = {"minas": "MG", "rio": "RJ", "sampa": "SP", "goias": "GO"}

MESES = (
    "janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto",
    "setembro", "outubro", "novembro", "dezembro",
)  # fmt: skip

_SINONIMOS_ESPECIALIDADE = {
    "cardiologia": ("cardio", "cardiologista", "coracao", "cardiaco"),
    "clinica medica": ("clinico geral", "clinica geral", "clinico"),
    "endocrinologia": ("endocrino", "endocrinologista", "diabetes"),
    "ortopedia": ("ortopedista", "ortopedico", "ortopedicos"),
    "pediatria": ("pediatra", "pediatrico", "infantil"),
    "psiquiatria": ("psiquiatra", "psiquiatrico"),
    "ginecologia e obstetricia": ("ginecologia", "ginecologista", "obstetricia", "obstetra"),
    "oncologia": ("oncologista", "oncologico"),
}

GRUPOS_CID = {
    "A00-B99": ("infecciosa", "infecciosas", "parasitaria", "parasitarias", "infeccao"),
    "C00-D48": ("cancer", "neoplasia", "neoplasias", "tumor", "tumores", "oncologic"),
    "E00-E90": ("endocrina", "endocrinas", "metabolica", "metabolicas", "nutricional"),
    "F00-F99": ("mental", "mentais", "psiquiatric", "transtorno", "transtornos"),
    "I00-I99": ("circulatori", "cardiovascular", "cardiovasculares", "hipertensao"),
    "J00-J99": ("respiratori", "pulmonar", "pulmonares", "gripe", "pneumonia"),
    "K00-K93": ("digestiv", "gastrointestinal", "gastro"),
    "M00-M99": ("osteomuscular", "osteomusculares", "musculoesqueletic", "coluna"),
    "N00-N99": ("geniturinari", "urinari", "renal", "renais"),
    "O00-O99": ("gravidez", "gestacao", "parto", "gestante", "gestantes"),
    "R00-R99": ("sintoma", "sintomas", "sinais"),
    "S00-T98": ("lesao", "lesoes", "trauma", "traumas", "fratura", "fraturas", "envenenamento"),
}

FAIXAS = {
    "59+": ("idoso", "idosos", "terceira idade", "59+", "acima de 59", "mais de 59", "60+"),
    "00-18": ("crianca", "criancas", "menores", "menor de idade", "adolescentes", "jovens"),
}


@dataclass(frozen=True)
class Parametros:
    valores: dict[str, Valor] = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)  # o que foi reconhecido mas não vale
    # citados com 2 ou mais valores ("entre SP e BA"): agrupamento, não filtro
    multiplos: set[str] = field(default_factory=set)


def _uf(original: str, normal: str) -> str | None:
    for sigla, nome in sorted(UFS.items(), key=lambda kv: -len(kv[1])):
        if re.search(rf"\b{nome}\b", normal):
            # "são paulo" e "rio de janeiro" também são cidades: dá na mesma UF
            return sigla
    for apelido, sigla in _APELIDOS_UF.items():
        if re.search(rf"\b{apelido}\b", normal):
            return sigla
    for sigla in UFS:
        if re.search(rf"\b{sigla}\b", original):
            return sigla
        if sigla not in _SIGLAS_AMBIGUAS and re.search(rf"\b{sigla.lower()}\b", normal):
            return sigla
    return None


def _especialidade(normal: str) -> str | None:
    nomes = {normalizar(e): e for e in ESPECIALIDADES}
    for chave, oficial in nomes.items():
        termos = (chave, *_SINONIMOS_ESPECIALIDADE.get(chave, ()))
        if any(re.search(rf"\b{re.escape(t)}\b", normal) for t in termos):
            return oficial
    return None


def _grupo_cid(normal: str) -> str | None:
    codigo = re.search(r"\b([a-z][0-9]{2})-([a-z][0-9]{2})\b", normal)
    if codigo:
        candidato = f"{codigo.group(1)}-{codigo.group(2)}".upper()
        if candidato in GRUPOS_CID:
            return candidato
    for grupo, raizes in GRUPOS_CID.items():
        if any(re.search(rf"\b{raiz}", normal) for raiz in raizes):
            return grupo
    return None


def _plano(normal: str) -> str | None:
    for plano in PLANOS:
        if re.search(rf"\b{normalizar(plano)}\b", normal):
            return plano
    return None


_LIMITES_FAIXAS = ((0, 18), (19, 23), (24, 28), (29, 33), (34, 38), (39, 43), (44, 48),
                   (49, 53), (54, 58))  # fmt: skip


def _faixa_da_idade(idade: int) -> str:
    for inicio, fim in _LIMITES_FAIXAS:
        if inicio <= idade <= fim:
            return f"{inicio:02d}-{fim:02d}"
    return "59+"


def _idades(normal: str) -> tuple[int, int] | None:
    """ "de 19 a 23 anos", "entre 30 e 33 anos", "com 40 anos"."""
    intervalo = re.search(r"\b(\d{1,3})\s*(?:a|e|ate|-)\s*(\d{1,3})\s*anos\b", normal)
    if intervalo:
        return int(intervalo.group(1)), int(intervalo.group(2))
    unica = re.search(r"\b(\d{1,3})\s*anos\b", normal)
    if unica:
        return int(unica.group(1)), int(unica.group(1))
    return None


def _faixa(normal: str, avisos: list[str] | None = None) -> str | None:
    idades = _idades(normal)
    if idades:
        inicio, fim = _faixa_da_idade(idades[0]), _faixa_da_idade(idades[1])
        if inicio == fim:
            return inicio
        if avisos is not None:
            avisos.append(
                f"as idades {idades[0]} a {idades[1]} anos cruzam faixas da ANS ({inicio} e "
                f"{fim}); os dados só existem por faixa, pergunte por uma delas"
            )
        return None
    rotulo = re.search(r"\b(00-18|19-23|24-28|29-33|34-38|39-43|44-48|49-53|54-58)\b", normal)
    if rotulo:
        return rotulo.group(1)
    for faixa, termos in FAIXAS.items():
        if any(t in normal for t in termos):
            return faixa
    return None


def _ano_do_mes(mes: int) -> int:
    """Mês sem ano: o do período do lote (jul/2025 a jun/2026)."""
    return INICIO_PERIODO.year if mes >= INICIO_PERIODO.month else DATA_CORTE.year


def _periodo(normal: str) -> tuple[date | None, int | None]:
    numerico = re.search(r"\b(0?[1-9]|1[0-2])/(20[0-9]{2})\b", normal) or None
    if numerico:
        return date(int(numerico.group(2)), int(numerico.group(1)), 1), None
    iso = re.search(r"\b(20[0-9]{2})-(0[1-9]|1[0-2])\b", normal)
    if iso:
        return date(int(iso.group(1)), int(iso.group(2)), 1), None
    ano_match = re.search(r"\b(20[0-9]{2})\b", normal)
    ano = int(ano_match.group(1)) if ano_match else None
    for i, nome in enumerate(MESES, start=1):
        if re.search(rf"\b{nome}\b", normal):
            return date(ano or _ano_do_mes(i), i, 1), None
    return None, ano


def extrair(pergunta: str) -> Parametros:
    normal = normalizar(pergunta)
    # "rio de JANEIRO" não é o mês: tira nomes de estado antes de procurar o período
    sem_estados = normal
    for nome in sorted(UFS.values(), key=len, reverse=True):
        sem_estados = re.sub(rf"\b{nome}\b", " ", sem_estados)
    mes, ano = _periodo(sem_estados)
    avisos: list[str] = []
    valores: dict[str, Valor] = {
        "uf": _uf(pergunta, normal),
        "especialidade": _especialidade(normal),
        "grupo_cid": _grupo_cid(normal),
        "plano": _plano(normal),
        "faixa_etaria": _faixa(normal, avisos),
        "mes": mes.isoformat() if mes else None,
        "ano": ano,
    }
    if mes and not (INICIO_PERIODO <= mes <= DATA_CORTE):
        avisos.append(
            f"o mês {mes:%m/%Y} está fora do período dos dados "
            f"({INICIO_PERIODO:%m/%Y} a {DATA_CORTE:%m/%Y})"
        )
    if ano and ano not in (INICIO_PERIODO.year, DATA_CORTE.year):
        avisos.append(f"o ano {ano} está fora do período dos dados")
    multiplos = _multiplos(normal)
    for nome in multiplos:
        valores[nome] = None
    return Parametros({k: v for k, v in valores.items() if v is not None}, avisos, multiplos)


def _multiplos(normal: str) -> set[str]:
    contagem = {
        "plano": sum(bool(re.search(rf"\b{normalizar(p)}\b", normal)) for p in PLANOS),
        "especialidade": sum(
            bool(re.search(rf"\b{re.escape(normalizar(e))}\b", normal)) for e in ESPECIALIDADES
        ),
        "uf": sum(bool(re.search(rf"\b{nome}\b", normal)) for nome in UFS.values()),
    }
    return {nome for nome, n in contagem.items() if n >= 2}
