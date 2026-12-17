"""Catálogo de dados como contrato: validado por esquema e conferido contra o banco real."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Self

import psycopg
import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from shield.config import PROJECT_ROOT, Settings

CATALOG_PATH = PROJECT_ROOT / "governance" / "data_catalog.yaml"
SCHEMAS_GOVERNADOS = ("raw_restricted", "silver_masked", "gold_analytics", "gov_audit")


class Classificacao(StrEnum):
    PUBLICO = "PUBLICO"
    INTERNO = "INTERNO"
    PII_DIRETO = "PII_DIRETO"
    PSEUDONIMO = "PSEUDONIMO"  # token HMAC: continua sendo dado pessoal
    SENSIVEL_SAUDE = "SENSIVEL_SAUDE"


class Protecao(StrEnum):
    NENHUMA = "NENHUMA"
    TOKEN_HMAC = "TOKEN_HMAC"  # noqa: S105 - nome de técnica, não é senha  # nosec B105
    REMOVER = "REMOVER"
    FAIXA_ETARIA = "FAIXA_ETARIA"
    AGREGAR_COM_SUPRESSAO = "AGREGAR_COM_SUPRESSAO"


# O que cada classificação aceita como proteção ao sair da Raw.
PROTECOES_PERMITIDAS: dict[Classificacao, set[Protecao]] = {
    Classificacao.PUBLICO: set(Protecao),
    Classificacao.INTERNO: set(Protecao),
    Classificacao.PII_DIRETO: {Protecao.TOKEN_HMAC, Protecao.REMOVER, Protecao.FAIXA_ETARIA},
    Classificacao.PSEUDONIMO: {Protecao.AGREGAR_COM_SUPRESSAO, Protecao.REMOVER},
    Classificacao.SENSIVEL_SAUDE: {Protecao.AGREGAR_COM_SUPRESSAO, Protecao.REMOVER},
}

# Na Gold (consumida pela IA) não pode existir coluna de identificação, nem pseudônimo.
PROIBIDAS_NA_GOLD = {Classificacao.PII_DIRETO, Classificacao.PSEUDONIMO}


class Coluna(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    classificacao: Classificacao
    protecao: Protecao
    descricao: str

    @model_validator(mode="after")
    def _protecao_compativel(self) -> Self:
        if self.protecao not in PROTECOES_PERMITIDAS[self.classificacao]:
            raise ValueError(
                f"{self.classificacao} não pode ter proteção {self.protecao}; "
                f"use uma de {sorted(PROTECOES_PERMITIDAS[self.classificacao])}"
            )
        return self


class Tabela(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    descricao: str
    dono: str
    retencao: str
    colunas: dict[str, Coluna]


class Catalogo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    versao: int
    tabelas: dict[str, Tabela]  # chave: "schema.tabela"

    @model_validator(mode="after")
    def _gold_sem_identificacao(self) -> Self:
        for nome, tabela in self.tabelas.items():
            if not nome.startswith("gold_analytics."):
                continue
            for coluna, info in tabela.colunas.items():
                if info.classificacao in PROIBIDAS_NA_GOLD:
                    raise ValueError(
                        f"{nome}.{coluna}: {info.classificacao} não pode estar na Gold"
                    )
        return self

    def colunas_por_tabela(self) -> dict[str, set[str]]:
        return {nome: set(t.colunas) for nome, t in self.tabelas.items()}


def carregar_catalogo(path: Path = CATALOG_PATH) -> Catalogo:
    return Catalogo.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Divergencia:
    tabela: str
    coluna: str
    problema: str  # "sem classificação no catálogo" ou "no catálogo, mas não existe no banco"


def comparar(catalogo: dict[str, set[str]], banco: dict[str, set[str]]) -> list[Divergencia]:
    divergencias: list[Divergencia] = []
    for tabela in sorted(catalogo.keys() | banco.keys()):
        no_catalogo = catalogo.get(tabela, set())
        no_banco = banco.get(tabela, set())
        divergencias += [
            Divergencia(tabela, c, "sem classificação no catálogo")
            for c in sorted(no_banco - no_catalogo)
        ]
        divergencias += [
            Divergencia(tabela, c, "no catálogo, mas não existe no banco")
            for c in sorted(no_catalogo - no_banco)
        ]
    return divergencias


def colunas_do_banco(settings: Settings) -> dict[str, set[str]]:
    """Colunas reais de tabelas e views nos schemas governados. Usa o administrador porque
    o information_schema só mostra a cada usuário o que ele pode acessar."""
    banco: dict[str, set[str]] = {}
    with psycopg.connect(settings.admin_conninfo()) as conn:
        rows = conn.execute(
            """
            SELECT c.table_schema, c.table_name, c.column_name
            FROM information_schema.columns c
            JOIN information_schema.tables t USING (table_schema, table_name)
            WHERE c.table_schema = ANY(%s) AND t.table_type IN ('BASE TABLE', 'VIEW')
            """,
            (list(SCHEMAS_GOVERNADOS),),
        ).fetchall()
    for schema, tabela, coluna in rows:
        banco.setdefault(f"{schema}.{tabela}", set()).add(coluna)
    return banco


def verificar_catalogo(settings: Settings, path: Path = CATALOG_PATH) -> list[Divergencia]:
    return comparar(carregar_catalogo(path).colunas_por_tabela(), colunas_do_banco(settings))
