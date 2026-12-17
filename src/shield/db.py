"""Inicialização do banco: camadas, roles, usuários de login e endurecimento da sessão de IA."""

from pathlib import Path

import psycopg
from psycopg import sql

from shield.config import SQL_DIR, Settings

# usuário de login -> role de grupo que concede os privilégios
LOGIN_ROLES: dict[str, str] = {
    "app_etl": "role_etl_writer",
    "app_ai": "role_ai_readonly",
    "app_audit": "role_audit_writer",
}


def sql_files(sql_dir: Path = SQL_DIR) -> list[Path]:
    """Scripts versionados, executados em ordem (01_, 02_, ...)."""
    return sorted(sql_dir.glob("[0-9][0-9]_*.sql"))


def bootstrap(settings: Settings) -> None:
    """Aplica os scripts SQL e cria ou atualiza os usuários de login. Idempotente."""
    with psycopg.connect(settings.admin_conninfo(), autocommit=True) as conn:
        for path in sql_files():
            # Conteúdo de arquivo versionado no repositório, nunca de entrada do usuário.
            conn.execute(path.read_bytes())

        for user, group in LOGIN_ROLES.items():
            _upsert_login_role(conn, user, settings.login_password(user).get_secret_value())
            conn.execute(
                sql.SQL("GRANT {} TO {}").format(sql.Identifier(group), sql.Identifier(user))
            )

        database = sql.Identifier(settings.db_name)
        # Sem CONNECT para PUBLIC: um usuário fora dos grupos nem se conecta.
        conn.execute(
            sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(database)
        )
        conn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                database,
                sql.SQL(", ").join(sql.Identifier(g) for g in LOGIN_ROLES.values()),
            )
        )

        # Endurecimento da sessão de IA. ALTER ROLE ... SET vale para o usuário de login,
        # não é herdado da role de grupo. read_only é defesa adicional: a barreira real
        # são os privilégios.
        conn.execute("ALTER ROLE app_ai SET default_transaction_read_only = on")
        conn.execute("ALTER ROLE app_ai SET search_path = gold_analytics")
        conn.execute(
            sql.SQL("ALTER ROLE app_ai SET statement_timeout = {}").format(
                sql.Literal(settings.ai_statement_timeout)
            )
        )


def _upsert_login_role(conn: psycopg.Connection, user: str, password: str) -> None:
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    verb = sql.SQL("ALTER ROLE") if exists else sql.SQL("CREATE ROLE")
    conn.execute(
        sql.SQL("{} {} LOGIN PASSWORD {}").format(verb, sql.Identifier(user), sql.Literal(password))
    )
