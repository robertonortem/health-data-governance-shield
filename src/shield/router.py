"""Segundo especialista: escolhe a consulta aprovada pelo sentido da pergunta.

Versão 1, lexical: TF-IDF de palavras e de trigramas de caracteres sobre os exemplos de cada
consulta, similaridade do cosseno. Roda em qualquer CPU, sem download e sem GPU. O limiar de
confiança decide entre responder e pedir esclarecimento; ele é medido em tests/evals.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

from shield.consultas import ConsultaAprovada
from shield.intencao import detectar
from shield.params import (
    _SINONIMOS_ESPECIALIDADE,
    FAIXAS,
    GRUPOS_CID,
    MESES,
    UFS,
)
from shield.synthetic import ESPECIALIDADES, PLANOS
from shield.texto import normalizar

LIMIAR_CONFIANCA = 0.30
MARGEM_MINIMA = 0.02
BONUS_PARAMETRO = 0.05
PENALIDADE_PARAMETRO = 0.15

_PALAVRAS_VAZIAS = """
    a o as os um uma de da do das dos em no na nos nas por para com sem e ou que qual quais
    quanto quantos quanta quantas como foi foram e sao ser ter tem teve tiveram houve ha cada
    me mostre mostra diga liste listar ver veja sobre entre ao aos pelo pela pelos pelas mais
    menos muito muitos todo todos toda todas isso esse essa este esta nosso nossa nossos"""
_STOPWORDS = set(_PALAVRAS_VAZIAS.split())
# valores de parâmetro não dizem qual é a consulta: viram um marcador genérico
_VALORES = sorted(
    {
        *(normalizar(e) for e in ESPECIALIDADES),
        *(s for sinonimos in _SINONIMOS_ESPECIALIDADE.values() for s in sinonimos),
        *UFS.values(),
        *MESES,
        *(normalizar(p) for p in PLANOS),
        *(t for termos in FAIXAS.values() for t in termos),
    },
    key=len,
    reverse=True,
)
_RAIZES_CID = sorted({r for raizes in GRUPOS_CID.values() for r in raizes}, key=len, reverse=True)

# Escopo: sem nenhuma destas raízes (nem um parâmetro reconhecido), a pergunta é de outro assunto.
_RAIZES_DO_DOMINIO = (
    "atend", "especial", "benefici", "plano", "valor", "gast", "cust", "pag", "cobr", "preco",
    "ticket", "cid", "doenc", "diagnost", "faixa", "idade", "etari", "estado", "uf", "mes",
    "mensal", "consult", "internac", "procedimento", "carteira", "evolu", "tendenc", "medic",
    "saude", "caso", "vida", "vidas", "pessoas", "clientes", "segurados", "usuarios",
)  # fmt: skip


def _limpar(texto: str) -> str:
    normal = normalizar(texto)
    for valor in _VALORES:
        normal = re.sub(rf"\b{valor}\b", " ", normal)
    for raiz in _RAIZES_CID:
        normal = re.sub(rf"\b{raiz}\w*", " ", normal)
    normal = re.sub(r"\b20[0-9]{2}\b|\b[0-9]+/[0-9]+\b", " ", normal)
    return normal


def no_dominio(pergunta: str, tem_parametro: bool) -> bool:
    normal = normalizar(pergunta)
    intencao = detectar(pergunta)
    if intencao.medida or intencao.dimensao:
        return True
    return tem_parametro or any(re.search(rf"\b{raiz}", normal) for raiz in _RAIZES_DO_DOMINIO)


def _radical(palavra: str) -> str:
    for sufixo in ("mentos", "mento", "coes", "cao", "idades", "idade", "ios", "io", "s"):
        if len(palavra) > len(sufixo) + 3 and palavra.endswith(sufixo):
            return palavra[: -len(sufixo)]
    return palavra


def _termos(texto: str) -> Counter[str]:
    palavras = [_radical(p) for p in _limpar(texto).split() if p not in _STOPWORDS]
    termos: Counter[str] = Counter(f"w:{p}" for p in palavras)
    for p in palavras:
        borda = f"#{p}#"
        termos.update(f"c:{borda[i : i + 3]}" for i in range(len(borda) - 2))
    return termos


CONFIANCA_REGRAS = 0.95


@dataclass(frozen=True)
class Rota:
    consulta: ConsultaAprovada | None  # None: confiança baixa, pedir esclarecimento
    confianca: float
    candidatas: list[tuple[str, float]]  # (id, score) das 3 mais próximas
    fonte: str = "lexical"  # "regras" (medida + dimensão) ou "lexical" (TF-IDF)
    fora_do_escopo: str | None = None  # termo de assunto não coberto, se houver


class Roteador:
    def __init__(self, consultas: list[ConsultaAprovada]) -> None:
        self.consultas = {c.id: c for c in consultas}
        documentos = [
            (c.id, _termos(texto)) for c in consultas for texto in [c.descricao, *c.exemplos]
        ]
        frequencia: Counter[str] = Counter()
        for _, termos in documentos:
            frequencia.update(set(termos))
        total = len(documentos)
        self._idf = {t: math.log((1 + total) / (1 + n)) + 1 for t, n in frequencia.items()}
        self._vetores = [(cid, self._vetor(termos)) for cid, termos in documentos]

    def _vetor(self, termos: Counter[str]) -> dict[str, float]:
        vetor = {t: (1 + math.log(n)) * self._idf.get(t, 0.0) for t, n in termos.items()}
        norma = math.sqrt(sum(v * v for v in vetor.values())) or 1.0
        return {t: v / norma for t, v in vetor.items() if v}

    def escolher(
        self, pergunta: str, parametros: set[str], multiplos: set[str] | None = None
    ) -> Rota:
        """Cascata: assunto não coberto -> regras (medida + dimensão) -> TF-IDF de reserva."""
        intencao = detectar(pergunta)
        if intencao.fora_do_escopo:
            return Rota(None, 0.0, [], "regras", intencao.fora_do_escopo)
        cid = intencao.consulta_id(parametros, multiplos)
        if cid is not None:
            return Rota(self.consultas[cid], CONFIANCA_REGRAS, [(cid, CONFIANCA_REGRAS)], "regras")
        return self.rotear(pergunta, parametros)

    def rotear(self, pergunta: str, parametros: set[str] | None = None) -> Rota:
        """parametros: nomes dos parâmetros reconhecidos na pergunta (ajustam o score)."""
        consulta_vetor = self._vetor(_termos(pergunta))
        melhor: dict[str, float] = {}
        for cid, vetor in self._vetores:
            score = sum(peso * vetor.get(t, 0.0) for t, peso in consulta_vetor.items())
            melhor[cid] = max(melhor.get(cid, 0.0), score)
        for cid, consulta in self.consultas.items():
            aceitos = set(consulta.parametros)
            for nome in parametros or set():
                melhor[cid] += BONUS_PARAMETRO if nome in aceitos else -PENALIDADE_PARAMETRO
        ranking = sorted(melhor.items(), key=lambda kv: kv[1], reverse=True)
        (top_id, top), segundo = ranking[0], ranking[1][1] if len(ranking) > 1 else 0.0
        candidatas = [(cid, round(s, 3)) for cid, s in ranking[:3]]
        if top < LIMIAR_CONFIANCA or top - segundo < MARGEM_MINIMA:
            return Rota(None, round(top, 3), candidatas)
        return Rota(self.consultas[top_id], round(top, 3), candidatas)
