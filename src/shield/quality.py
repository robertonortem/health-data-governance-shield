"""Quality Gate: valida a Raw com Pandera e marca na quarentena o que falhou.

A Raw fica intacta (ela é o registro do que chegou). A quarentena guarda só a chave e o
nome das regras que falharam; a Silver (semana 3) lê apenas o que não está lá.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd
import pandera.pandas as pa
import psycopg
from pandera.errors import SchemaErrors
from validate_docbr import CPF

from shield.carga import ETL_USER
from shield.config import Settings
from shield.synthetic import DATA_CORTE

CPF_INVALIDO = "cpf_invalido"
VALOR_NEGATIVO = "valor_negativo"
DATA_APOS_CORTE = "data_apos_corte"
BENEFICIARIO_EM_QUARENTENA = "beneficiario_em_quarentena"

_cpf = CPF()


def schema_beneficiarios() -> pa.DataFrameSchema:
    return pa.DataFrameSchema(
        {
            "beneficiario_id": pa.Column(nullable=False, unique=True),
            "cpf": pa.Column(
                nullable=False,
                checks=pa.Check(_cpf.validate, element_wise=True, name=CPF_INVALIDO),
            ),
        },
        strict=False,
    )


def schema_atendimentos(data_corte: date = DATA_CORTE) -> pa.DataFrameSchema:
    return pa.DataFrameSchema(
        {
            "guia": pa.Column(nullable=False, unique=True),
            "valor_cobrado": pa.Column(
                nullable=False,
                checks=pa.Check(lambda v: v >= 0, element_wise=True, name=VALOR_NEGATIVO),
            ),
            "data_atendimento": pa.Column(
                nullable=False,
                checks=pa.Check(lambda d: d <= data_corte, element_wise=True, name=DATA_APOS_CORTE),
            ),
        },
        strict=False,
    )


def falhas_por_linha(schema: pa.DataFrameSchema, df: pd.DataFrame) -> dict[int, set[str]]:
    """Roda a validação lazy (junta todas as falhas) e devolve posição da linha -> regras."""
    falhas: dict[int, set[str]] = defaultdict(set)
    try:
        schema.validate(df, lazy=True)
    except SchemaErrors as erro:
        for caso in erro.failure_cases.itertuples(index=False):
            if caso.index is None or pd.isna(caso.index):
                # falha do conjunto (ex.: coluna ausente): não dá para isolar a linha
                raise
            # check sem nome (nulo, duplicado) vira "coluna:check", e mesmo assim barra a linha
            regra = caso.check if caso.check in _REGRAS_NOMEADAS else f"{caso.column}:{caso.check}"
            falhas[int(caso.index)].add(str(regra))
    return dict(falhas)


_REGRAS_NOMEADAS = {CPF_INVALIDO, VALOR_NEGATIVO, DATA_APOS_CORTE}


@dataclass(frozen=True)
class ResultadoQualidade:
    total_beneficiarios: int
    total_atendimentos: int
    # (tabela_origem, chave) -> regras que falharam
    quarentena: dict[tuple[str, str], frozenset[str]]

    def contagem_por_regra(self) -> Counter[str]:
        return Counter(regra for regras in self.quarentena.values() for regra in regras)

    def em_quarentena(self, tabela: str) -> int:
        return sum(1 for t, _ in self.quarentena if t == tabela)


def _ler(cur: psycopg.Cursor[Any], consulta: str) -> pd.DataFrame:
    cur.execute(consulta)
    colunas = [c.name for c in cur.description or []]
    return pd.DataFrame(cur.fetchall(), columns=colunas)


def avaliar(
    beneficiarios: pd.DataFrame, atendimentos: pd.DataFrame, data_corte: date = DATA_CORTE
) -> dict[tuple[str, str], frozenset[str]]:
    """Regras puras sobre DataFrames (testáveis sem banco)."""
    quarentena: dict[tuple[str, str], set[str]] = defaultdict(set)

    benef = beneficiarios.reset_index(drop=True)
    for pos, regras in falhas_por_linha(schema_beneficiarios(), benef).items():
        quarentena[("raw_beneficiarios", str(benef.at[pos, "beneficiario_id"]))] |= regras

    ids_barrados = {int(chave) for t, chave in quarentena if t == "raw_beneficiarios"}

    atend = atendimentos.reset_index(drop=True)
    for pos, regras in falhas_por_linha(schema_atendimentos(data_corte), atend).items():
        quarentena[("raw_atendimentos", str(atend.at[pos, "guia"]))] |= regras

    # Atendimento de beneficiário barrado também é barrado: senão o registro ruim
    # voltaria para a Silver pela junção.
    filhos = atend[atend["beneficiario_id"].isin(ids_barrados)]
    for guia in filhos["guia"]:
        quarentena[("raw_atendimentos", str(guia))].add(BENEFICIARIO_EM_QUARENTENA)

    return {chave: frozenset(regras) for chave, regras in quarentena.items()}


def _linhas(
    quarentena: dict[tuple[str, str], frozenset[str]],
) -> Iterable[tuple[str, str, list[str]]]:
    for (tabela, chave), regras in sorted(quarentena.items()):
        yield tabela, chave, sorted(regras)


def executar_quality_gate(settings: Settings, data_corte: date = DATA_CORTE) -> ResultadoQualidade:
    """Lê a Raw, avalia as regras e regrava a quarentena numa transação só."""
    conninfo = settings.conninfo(ETL_USER, settings.login_password(ETL_USER))
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        beneficiarios = _ler(
            cur, "SELECT beneficiario_id, cpf FROM raw_restricted.raw_beneficiarios"
        )
        atendimentos = _ler(
            cur,
            "SELECT guia, beneficiario_id, valor_cobrado, data_atendimento "
            "FROM raw_restricted.raw_atendimentos",
        )
        quarentena = avaliar(beneficiarios, atendimentos, data_corte)

        cur.execute("DELETE FROM raw_restricted.quarentena")
        cur.executemany(
            "INSERT INTO raw_restricted.quarentena (tabela_origem, chave, regras_falhas) "
            "VALUES (%s, %s, %s)",
            list(_linhas(quarentena)),
        )

    return ResultadoQualidade(
        total_beneficiarios=len(beneficiarios),
        total_atendimentos=len(atendimentos),
        quarentena=quarentena,
    )
