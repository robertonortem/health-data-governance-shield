"""Trilha de auditoria do assistente, gravada pelo app_audit (só INSERT e SELECT)."""

import json
from typing import Any

import psycopg

from shield.config import Settings

AUDIT_USER = "app_audit"


def registrar(settings: Settings, registro: dict[str, Any]) -> None:
    conninfo = settings.conninfo(AUDIT_USER, settings.login_password(AUDIT_USER))
    with psycopg.connect(conninfo) as conn:
        conn.execute(
            "INSERT INTO gov_audit.ai_audit_log (request_id, pergunta_sanitizada, status, "
            "consulta_id, confianca, parametros, linhas, latencia_ms) "
            "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb)",
            (
                registro["request_id"],
                registro["pergunta_sanitizada"],
                registro["status"],
                registro.get("consulta_id"),
                registro.get("confianca"),
                json.dumps(registro.get("parametros", {}), ensure_ascii=False),
                registro.get("linhas", 0),
                json.dumps(registro.get("latencia_ms", {})),
            ),
        )


def ultimos_registros(settings: Settings, limite: int = 100) -> list[dict[str, Any]]:
    conninfo = settings.conninfo(AUDIT_USER, settings.login_password(AUDIT_USER))
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT request_id::text, criado_em, pergunta_sanitizada, status, consulta_id, "
            "confianca::float, parametros, linhas, latencia_ms "
            "FROM gov_audit.ai_audit_log ORDER BY criado_em DESC LIMIT %s",
            (max(1, min(limite, 1000)),),
        )
        registros = []
        for row in cur.fetchall():
            latencia = row[8] or {}
            registros.append(
                {
                    "request_id": row[0],
                    "criado_em": row[1],
                    "pergunta_sanitizada": row[2],
                    "status": row[3],
                    "consulta_id": row[4],
                    "confianca": row[5],
                    "parametros": row[6] or {},
                    "linhas": row[7],
                    "latencia_total_ms": round(float(latencia.get("total", 0.0)), 1),
                }
            )
        return registros
