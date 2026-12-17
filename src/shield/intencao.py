"""Especialista de intenção: decompõe a pergunta em MEDIDA e DIMENSÃO por dicionários.

"Quanto foi gasto com cardiologia por mês?" -> medida=valor, dimensão=mes.
O par (medida, dimensão) aponta uma consulta aprovada. Regras explicáveis, testáveis e
rápidas; o roteador lexical (TF-IDF) fica como reserva quando a decomposição não basta.
"""

import re
from dataclasses import dataclass

from shield.texto import normalizar

# Raízes (início de palavra, texto sem acento). A ordem dos grupos importa: valor_medio antes
# de valor, porque "valor médio" contém "valor".
_MEDIDAS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("valor_medio", ("ticket", "medio", "media", "unitari", "em media", "caro", "cara", "barat")),
    (
        "valor",
        ("valor", "custo", "custou", "custa", "gast", "despesa", "montante", "fatur",
         "reais", "pago", "paga", "pagamos", "cobr", "preco", "dinheiro", "receita",
         "dispendio", "desembols", "sinistro"),
    ),
    (
        "beneficiarios",
        ("beneficiari", "vidas", "segurad", "conveniad", "cliente", "usuarios vinculados",
         "carteira", "cadastrad", "populacao", "assistid", "idosos", "criancas", "pessoas de"),
    ),
    (
        "atendimentos",
        ("atend", "guia", "consulta", "procura", "demanda", "volume", "registro", "casos",
         "utilizac", "uso da rede", "internac", "exame", "procedimento"),
    ),
)  # fmt: skip

_DIMENSOES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "mes",
        ("por mes", "mes a mes", "mensal", "ao longo", "evolu", "tendenc", "cresc", "caiu",
         "cairam", "variou", "variac", "historic", "serie", "cada mes", "de um mes",
         "meses", "sazonal"),
    ),
    (
        "uf",
        ("estado", "uf", "ufs", "unidade federativa", "unidades federativas",
         "unidade da federacao", "unidades da federacao", "regiao", "regioes", "regional"),
    ),
    ("grupo_cid", ("cid", "diagnost", "doenc", "capitulo", "agrupamento", "enfermidade")),
    ("faixa_etaria", ("faixa", "idade", "etari", "escalao", "geracao", "jovens, adultos")),
    (
        "plano",
        ("plano", "planos", "modalidade", "produto", "segmentac", "cobertura", "acomodac",
         "categoria de plano"),
    ),
    (
        "especialidade",
        ("especialidade", "area medica", "areas medicas", "area clinica", "areas clinicas",
         "ramo", "areas da medicina", "area da medicina", "servico medico"),
    ),
)  # fmt: skip

# Assuntos que os dados não cobrem: melhor dizer "não sei" do que responder outra coisa.
# Palavras inteiras (não raízes): "uti" não pode casar com "utilização".
_FORA_DO_ESCOPO = (
    "uti", "duraram", "duracao", "tempo de permanencia", "medicamento", "medicamentos",
    "prescritos", "prescricao", "remedio", "remedios", "sinistralidade", "mensalidade",
    "reajuste", "previsao do tempo", "clima", "futebol", "dolar", "bolsa", "eleicao", "bolo",
    "medico especifico", "qual medico", "glosa", "glosas", "fila de espera", "satisfacao",
    "nps", "reclamacao", "reclamacoes", "prestador", "prestadores", "credenciado",
    "credenciados", "hospital", "hospitais", "laboratorio", "laboratorios", "morreu",
    "morreram", "morte", "mortes", "obito", "obitos", "mortalidade", "faleceu", "faleceram",
)  # fmt: skip

CONSULTA_POR_INTENCAO: dict[tuple[str, str | None], str] = {
    ("atendimentos", "especialidade"): "atendimentos_por_especialidade",
    ("atendimentos", "uf"): "atendimentos_por_uf",
    ("atendimentos", "mes"): "evolucao_mensal",
    ("atendimentos", "grupo_cid"): "atendimentos_por_grupo_cid",
    ("valor", None): "valor_total",
    ("valor", "uf"): "valor_por_uf",
    ("valor", "especialidade"): "valor_por_especialidade",
    ("valor", "mes"): "valor_total",
    ("valor_medio", None): "ticket_medio_especialidade",
    ("valor_medio", "especialidade"): "ticket_medio_especialidade",
    ("valor_medio", "uf"): "ticket_medio_especialidade",
    ("beneficiarios", "faixa_etaria"): "beneficiarios_por_faixa",
    ("beneficiarios", "plano"): "beneficiarios_por_plano",
    ("beneficiarios", None): "beneficiarios_por_faixa",
}


@dataclass(frozen=True)
class Intencao:
    medida: str | None
    dimensao: str | None
    fora_do_escopo: str | None  # termo que indica assunto não coberto

    def consulta_id(self, parametros: set[str], multiplos: set[str] | None = None) -> str | None:
        """multiplos: parâmetros citados com mais de um valor ("entre SP, BA e MG") viram
        dimensão de agrupamento em vez de filtro."""
        medida, dimensao = self.medida, self.dimensao
        if medida is None:
            # Sem dizer O QUE medir, a regra não decide (uma dimensão solta, como "meses",
            # aparece em perguntas de outros assuntos). Quem decide é o roteador de reserva,
            # que tem limiar de confiança. Achado da avaliação cega (routing_holdout).
            return None
        if multiplos:
            dimensao = sorted(multiplos)[0]
        if medida is None and dimensao in ("faixa_etaria", "plano"):
            medida = "beneficiarios"
        if medida is None and dimensao is not None:
            medida = "atendimentos"
        if medida == "atendimentos" and dimensao is None:
            # sem dimensão explícita, o filtro mais específico decide o recorte
            for parametro, dim in (("grupo_cid", "grupo_cid"), ("especialidade", "especialidade")):
                if parametro in parametros:
                    dimensao = dim
                    break
        if (medida, dimensao) == ("atendimentos", "mes") and "grupo_cid" in parametros:
            return "evolucao_mensal_grupo_cid"
        if medida == "beneficiarios" and dimensao is None and "plano" in parametros:
            dimensao = "faixa_etaria"
        return CONSULTA_POR_INTENCAO.get((medida, dimensao)) if medida else None


def _achar(normal: str, grupos: tuple[tuple[str, tuple[str, ...]], ...]) -> str | None:
    for nome, raizes in grupos:
        if any(re.search(rf"\b{re.escape(r)}", normal) for r in raizes):
            return nome
    return None


_MARCADOR_AGRUPAMENTO = (
    r"\b(cada|por|entre|quais?|separad[ao]s? por|aberto por|dividid[ao]s? por)\s+"
)


def _dimensao_agrupada(normal: str) -> str | None:
    """Com mais de uma dimensão citada, vale a que vem depois de "cada", "por", "entre"."""
    for nome, raizes in _DIMENSOES:
        for raiz in raizes:
            padrao = _MARCADOR_AGRUPAMENTO + r"(\w+\s+){0,2}" + re.escape(raiz)
            if re.search(padrao, normal):
                return nome
    return None


def detectar(pergunta: str) -> Intencao:
    normal = normalizar(pergunta)
    fora = next((t for t in _FORA_DO_ESCOPO if re.search(rf"\b{re.escape(t)}\b", normal)), None)
    medida = _achar(normal, _MEDIDAS)
    dimensao = _dimensao_agrupada(normal) or _achar(normal, _DIMENSOES)
    # "valor médio" pede média; "média" sozinha sem dinheiro também é ticket médio aqui
    return Intencao(medida, dimensao, fora)
