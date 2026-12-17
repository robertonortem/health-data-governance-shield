"""Leitura das views Gold como o usuário de IA: prova que ele só enxerga agregados."""

from typing import Any

import psycopg
from psycopg import sql

from shield.config import Settings

AI_USER = "app_ai"

# Lista explícita, igual aos GRANTs de sql/05_gold_views.sql (um teste confere).
VIEWS_GOLD = (
    "vw_atendimentos_especialidade_uf_mes",
    "vw_atendimentos_grupo_cid_mes",
    "vw_beneficiarios_faixa_plano",
)
LIMITE_MAXIMO = 200


def executar_como_ia(
    settings: Settings, sql_validado: str
) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Executa SQL que já passou pelo sql_guard, como app_ai (read_only, timeout de 5s)."""
    conninfo = settings.conninfo(AI_USER, settings.login_password(AI_USER))
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        # Texto regenerado pelo validador a partir da árvore, não entrada crua do usuário.
        cur.execute(sql_validado.encode())
        colunas = [c.name for c in cur.description or []]
        return colunas, cur.fetchall()


def ler_view(
    settings: Settings, view: str, limite: int = 20
) -> tuple[list[str], list[tuple[Any, ...]]]:
    if view not in VIEWS_GOLD:
        raise ValueError(f"view desconhecida: {view}. Use uma de {', '.join(VIEWS_GOLD)}")
    limite = max(1, min(limite, LIMITE_MAXIMO))
    consulta = sql.SQL("SELECT * FROM gold_analytics.{} ORDER BY 1, 2 LIMIT {}").format(
        sql.Identifier(view), sql.Literal(limite)
    )
    conninfo = settings.conninfo(AI_USER, settings.login_password(AI_USER))
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        cur.execute(consulta)
        colunas = [c.name for c in cur.description or []]
        return colunas, cur.fetchall()
