"""Carga da massa sintética na Raw, feita pelo usuário de ETL (não pelo administrador).

O app_etl não tem TRUNCATE nem DDL: limpa com DELETE, que é o que ele pode fazer.
Usar o usuário de menor privilégio na carga também prova o modelo de acesso no caminho real.
"""

from dataclasses import dataclass

import psycopg

from shield.config import Settings
from shield.synthetic import MassaSintetica

ETL_USER = "app_etl"


@dataclass(frozen=True)
class ResultadoCarga:
    beneficiarios: int
    atendimentos: int
    # posição na massa -> beneficiario_id gerado pelo banco
    ids_beneficiarios: list[int]


def carregar(massa: MassaSintetica, settings: Settings) -> ResultadoCarga:
    """Apaga Raw e quarentena e recarrega a massa, tudo numa transação só."""
    conninfo = settings.conninfo(ETL_USER, settings.login_password(ETL_USER))
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        # Silver derivada da carga anterior também sai: não pode sobrar dado de outro lote.
        cur.execute("DELETE FROM silver_masked.atendimentos")
        cur.execute("DELETE FROM silver_masked.beneficiarios")
        cur.execute("DELETE FROM raw_restricted.quarentena")
        cur.execute("DELETE FROM raw_restricted.raw_atendimentos")
        cur.execute("DELETE FROM raw_restricted.raw_beneficiarios")

        ids: list[int] = []
        for b in massa.beneficiarios:
            cur.execute(
                """
                INSERT INTO raw_restricted.raw_beneficiarios
                    (cpf, nome, data_nascimento, email, telefone, plano, uf, municipio)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING beneficiario_id
                """,
                (b.cpf, b.nome, b.data_nascimento, b.email, b.telefone, b.plano, b.uf, b.municipio),
            )
            row = cur.fetchone()
            if row is None:  # INSERT ... RETURNING sempre devolve a linha
                raise RuntimeError("INSERT sem RETURNING em raw_beneficiarios")
            ids.append(row[0])

        cur.executemany(
            """
            INSERT INTO raw_restricted.raw_atendimentos
                (guia, beneficiario_id, especialidade, grupo_cid, tipo_procedimento,
                 valor_cobrado, data_atendimento, prestador)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    a.guia,
                    ids[a.beneficiario_idx],
                    a.especialidade,
                    a.grupo_cid,
                    a.tipo_procedimento,
                    a.valor_cobrado,
                    a.data_atendimento,
                    a.prestador,
                )
                for a in massa.atendimentos
            ],
        )

    return ResultadoCarga(
        beneficiarios=len(massa.beneficiarios),
        atendimentos=len(massa.atendimentos),
        ids_beneficiarios=ids,
    )
