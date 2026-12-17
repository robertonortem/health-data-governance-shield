"""Consultas aprovadas (governance/approved_queries.yaml): o único SQL que o assistente executa."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator

from shield.config import PROJECT_ROOT

CONSULTAS_PATH = PROJECT_ROOT / "governance" / "approved_queries.yaml"
PARAMETROS_CONHECIDOS = ("uf", "especialidade", "grupo_cid", "plano", "faixa_etaria", "mes", "ano")


class _Consulta(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    descricao: str
    formato: Literal["ranking", "valor", "serie"]
    parametros: list[str]
    rotulo: str
    metrica: str
    unidade: str
    exemplos: list[str]
    sql: str

    @field_validator("parametros")
    @classmethod
    def _parametros_conhecidos(cls, valor: list[str]) -> list[str]:
        desconhecidos = set(valor) - set(PARAMETROS_CONHECIDOS)
        if desconhecidos:
            raise ValueError(f"parâmetros desconhecidos: {sorted(desconhecidos)}")
        return valor


@dataclass(frozen=True)
class ConsultaAprovada:
    id: str
    descricao: str
    formato: str
    parametros: list[str]
    rotulo: str
    metrica: str
    unidade: str
    exemplos: list[str]
    sql: str


def carregar_consultas(path: Path = CONSULTAS_PATH) -> list[ConsultaAprovada]:
    dados = yaml.safe_load(path.read_text(encoding="utf-8"))
    consultas = [ConsultaAprovada(**_Consulta(**c).model_dump()) for c in dados["consultas"]]
    ids = [c.id for c in consultas]
    if len(ids) != len(set(ids)):
        raise ValueError("ids de consulta repetidos")
    return consultas
