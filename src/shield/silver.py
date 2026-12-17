"""Raw -> Silver: só o que passou no Quality Gate, com token HMAC, faixa etária e redação.

Redação por projeção: a consulta à Raw não seleciona nome, e-mail nem telefone. O que
não é lido não tem como vazar. O token é calculado aqui no Python, não em SQL, para a
chave não passar pelo banco (logs de consulta, pg_stat_statements).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import psycopg

from shield.carga import ETL_USER
from shield.config import Settings
from shield.privacy import faixa_etaria, tokenizar
from shield.synthetic import DATA_CORTE

# Colunas lidas da Raw. nome, email e telefone ficam de fora de propósito.
_SELECT_BENEFICIARIOS = """
    SELECT b.beneficiario_id, b.cpf, b.data_nascimento, b.plano, b.uf, b.municipio
    FROM raw_restricted.raw_beneficiarios b
    WHERE NOT EXISTS (
        SELECT 1 FROM raw_restricted.quarentena q
        WHERE q.tabela_origem = 'raw_beneficiarios' AND q.chave = b.beneficiario_id::text
    )
"""

_SELECT_ATENDIMENTOS = """
    SELECT a.guia, a.beneficiario_id, a.especialidade, a.grupo_cid, a.tipo_procedimento,
           a.valor_cobrado, a.data_atendimento, a.prestador
    FROM raw_restricted.raw_atendimentos a
    WHERE NOT EXISTS (
        SELECT 1 FROM raw_restricted.quarentena q
        WHERE q.tabela_origem = 'raw_atendimentos' AND q.chave = a.guia
    )
"""


@dataclass(frozen=True)
class BeneficiarioSilver:
    beneficiario_token: str
    token_key_version: int
    faixa_etaria: str
    plano: str
    uf: str
    municipio: str


@dataclass(frozen=True)
class AtendimentoSilver:
    guia: str
    beneficiario_token: str
    especialidade: str
    grupo_cid: str
    tipo_procedimento: str
    valor_cobrado: Decimal
    data_atendimento: date
    prestador: str


@dataclass(frozen=True)
class ResultadoSilver:
    beneficiarios: list[BeneficiarioSilver]
    atendimentos: list[AtendimentoSilver]


def transformar(
    beneficiarios: list[tuple[Any, ...]],
    atendimentos: list[tuple[Any, ...]],
    chave: bytes,
    versao_chave: int,
    data_corte: date = DATA_CORTE,
) -> ResultadoSilver:
    """Função pura (testável sem banco). Recebe linhas no formato das consultas acima."""
    token_por_id: dict[Any, str] = {}
    silver_benef: list[BeneficiarioSilver] = []
    for beneficiario_id, cpf, nascimento, plano, uf, municipio in beneficiarios:
        token = tokenizar(cpf, chave)
        token_por_id[beneficiario_id] = token
        silver_benef.append(
            BeneficiarioSilver(
                beneficiario_token=token,
                token_key_version=versao_chave,
                faixa_etaria=faixa_etaria(nascimento, data_corte),
                plano=plano,
                uf=uf,
                municipio=municipio,
            )
        )

    silver_atend = [
        AtendimentoSilver(
            guia=guia,
            beneficiario_token=token_por_id[beneficiario_id],
            especialidade=especialidade,
            grupo_cid=grupo_cid,
            tipo_procedimento=tipo,
            valor_cobrado=valor,
            data_atendimento=data,
            prestador=prestador,
        )
        for guia, beneficiario_id, especialidade, grupo_cid, tipo, valor, data, prestador in (
            atendimentos
        )
        # sem beneficiário na Silver, sem atendimento (o Quality Gate já barra esses casos)
        if beneficiario_id in token_por_id
    ]
    return ResultadoSilver(silver_benef, silver_atend)


def processar_silver(settings: Settings) -> ResultadoSilver:
    """Recria a Silver a partir da Raw fora da quarentena, numa transação só."""
    conninfo = settings.conninfo(ETL_USER, settings.login_password(ETL_USER))
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        beneficiarios = cur.execute(_SELECT_BENEFICIARIOS).fetchall()
        atendimentos = cur.execute(_SELECT_ATENDIMENTOS).fetchall()
        resultado = transformar(
            beneficiarios, atendimentos, settings.chave_hmac(), settings.hmac_key_version
        )

        cur.execute("DELETE FROM silver_masked.atendimentos")
        cur.execute("DELETE FROM silver_masked.beneficiarios")
        cur.executemany(
            "INSERT INTO silver_masked.beneficiarios (beneficiario_token, token_key_version, "
            "faixa_etaria, plano, uf, municipio) VALUES (%s, %s, %s, %s, %s, %s)",
            [
                (
                    b.beneficiario_token,
                    b.token_key_version,
                    b.faixa_etaria,
                    b.plano,
                    b.uf,
                    b.municipio,
                )
                for b in resultado.beneficiarios
            ],
        )
        cur.executemany(
            "INSERT INTO silver_masked.atendimentos (guia, beneficiario_token, especialidade, "
            "grupo_cid, tipo_procedimento, valor_cobrado, data_atendimento, prestador) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    a.guia,
                    a.beneficiario_token,
                    a.especialidade,
                    a.grupo_cid,
                    a.tipo_procedimento,
                    a.valor_cobrado,
                    a.data_atendimento,
                    a.prestador,
                )
                for a in resultado.atendimentos
            ],
        )
    return resultado
