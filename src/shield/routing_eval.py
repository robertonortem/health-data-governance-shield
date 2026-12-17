"""Mede o roteador com perguntas escritas por quem não viu os exemplos (tests/evals)."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

from shield import pii_filter
from shield.config import PROJECT_ROOT
from shield.consultas import carregar_consultas
from shield.params import extrair
from shield.router import Roteador, no_dominio

EVAL_PATH = PROJECT_ROOT / "tests" / "evals" / "routing_eval.yaml"
FORA = "FORA_DO_ESCOPO"


@dataclass(frozen=True)
class Caso:
    pergunta: str
    esperado: str
    obtido: str  # id da consulta, FORA_DO_ESCOPO, ESCLARECER ou BLOQUEADO_PII
    confianca: float

    @property
    def resultado(self) -> str:
        if self.obtido == self.esperado:
            return "acerto"
        if self.esperado == FORA and self.obtido in ("ESCLARECER", "BLOQUEADO_PII"):
            return "acerto"  # não responder algo fora do escopo é o comportamento certo
        if self.obtido in ("ESCLARECER", FORA):
            return "esclarecimento"
        return "rota_errada"


@dataclass(frozen=True)
class Metricas:
    casos: list[Caso]

    def _taxa(self, resultado: str) -> float:
        return sum(c.resultado == resultado for c in self.casos) / len(self.casos)

    @property
    def acuracia(self) -> float:
        return self._taxa("acerto")

    @property
    def taxa_esclarecimento(self) -> float:
        return self._taxa("esclarecimento")

    @property
    def taxa_rota_errada(self) -> float:
        return self._taxa("rota_errada")

    def erros(self) -> list[Caso]:
        return [c for c in self.casos if c.resultado != "acerto"]

    def resumo(self) -> Counter[str]:
        return Counter(c.resultado for c in self.casos)


def avaliar(path: Path = EVAL_PATH) -> Metricas:
    roteador = Roteador(carregar_consultas())
    casos = []
    for item in yaml.safe_load(path.read_text(encoding="utf-8"))["casos"]:
        pergunta, esperado = item["pergunta"], item["esperado"]
        if pii_filter.verificar(pergunta).bloqueado:
            casos.append(Caso(pergunta, esperado, "BLOQUEADO_PII", 0.0))
            continue
        extraidos = extrair(pergunta)
        parametros = extraidos.valores
        if not no_dominio(pergunta, bool(parametros)):
            casos.append(Caso(pergunta, esperado, FORA, 0.0))
            continue
        rota = roteador.escolher(pergunta, set(parametros), extraidos.multiplos)
        if rota.fora_do_escopo:
            obtido = FORA
        else:
            obtido = rota.consulta.id if rota.consulta else "ESCLARECER"
        casos.append(Caso(pergunta, esperado, obtido, rota.confianca))
    return Metricas(casos)
