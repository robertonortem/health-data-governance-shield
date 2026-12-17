"""Matriz de acesso: tenta ações reais no banco com cada usuário e compara com o esperado.

Cada sondagem roda numa transação que sempre sofre rollback, então nada é gravado.
"""

from dataclasses import dataclass
from typing import LiteralString

import psycopg

from shield.config import Settings

PERMITIDO = "PERMITIDO"
NEGADO = "NEGADO"
ERRO = "ERRO"

# Torna a transação de leitura e escrita antes de tentar escrever (precisa ser o primeiro
# comando da transação). Assim o teste prova que quem bloqueia é o privilégio, e não o
# read_only, que o próprio usuário consegue desligar.
_READ_WRITE: LiteralString = "SET TRANSACTION READ WRITE"
_INSERT_RAW: LiteralString = (
    "INSERT INTO raw_restricted.raw_beneficiarios"
    " (cpf, nome, data_nascimento, plano, uf, municipio)"
    " VALUES ('00000000000', 'Sondagem', '2000-01-01', 'P', 'ES', 'Sondagem')"
)


@dataclass(frozen=True)
class Probe:
    user: str
    description: str
    statements: tuple[LiteralString, ...]
    expected: str  # PERMITIDO ou NEGADO


@dataclass(frozen=True)
class ProbeResult:
    user: str
    description: str
    expected: str
    status: str  # PERMITIDO, NEGADO ou ERRO
    detail: str

    @property
    def ok(self) -> bool:
        return self.status == self.expected


PROBES: tuple[Probe, ...] = (
    # IA: nada fora das views Gold
    Probe(
        "app_ai",
        "Ler dados brutos com PII",
        ("SELECT cpf FROM raw_restricted.raw_beneficiarios LIMIT 1",),
        NEGADO,
    ),
    Probe(
        "app_ai",
        "Ler view Gold agregada (com supressão)",
        ("SELECT 1 FROM gold_analytics.vw_atendimentos_especialidade_uf_mes LIMIT 1",),
        PERMITIDO,
    ),
    Probe(
        "app_ai",
        "Ler a camada Silver (pseudonimizada)",
        ("SELECT 1 FROM silver_masked.atendimentos LIMIT 1",),
        NEGADO,
    ),
    Probe(
        "app_ai",
        "Desligar read_only e escrever em dados brutos",
        (_READ_WRITE, _INSERT_RAW),
        NEGADO,
    ),
    Probe(
        "app_ai",
        "Criar tabela na camada Gold",
        (_READ_WRITE, "CREATE TABLE gold_analytics.sondagem (x int)"),
        NEGADO,
    ),
    Probe(
        "app_ai",
        "Criar tabela no schema public",
        (_READ_WRITE, "CREATE TABLE public.sondagem (x int)"),
        NEGADO,
    ),
    Probe(
        "app_ai",
        "Ler a trilha de auditoria",
        ("SELECT 1 FROM gov_audit.ai_audit_log LIMIT 1",),
        NEGADO,
    ),
    # ETL: lê e escreve nas camadas de dados, sem DDL
    Probe(
        "app_etl",
        "Ler dados brutos",
        ("SELECT count(*) FROM raw_restricted.raw_beneficiarios",),
        PERMITIDO,
    ),
    Probe("app_etl", "Inserir em dados brutos", (_INSERT_RAW,), PERMITIDO),
    Probe(
        "app_etl",
        "Criar tabela (DDL é só do administrador)",
        ("CREATE TABLE raw_restricted.sondagem (x int)",),
        NEGADO,
    ),
    # Auditoria: nada além do próprio schema
    Probe(
        "app_audit",
        "Ler dados brutos com PII",
        ("SELECT cpf FROM raw_restricted.raw_beneficiarios LIMIT 1",),
        NEGADO,
    ),
    Probe(
        "app_audit",
        "Alterar a trilha de auditoria",
        ("UPDATE gov_audit.ai_audit_log SET status = 'ALLOWED'",),
        NEGADO,
    ),
    Probe(
        "app_audit",
        "Apagar a trilha de auditoria",
        ("DELETE FROM gov_audit.ai_audit_log",),
        NEGADO,
    ),
)


def run_probe(settings: Settings, probe: Probe) -> ProbeResult:
    conninfo = settings.conninfo(probe.user, settings.login_password(probe.user))
    with psycopg.connect(conninfo) as conn:
        try:
            with conn.cursor() as cur:
                for statement in probe.statements:
                    cur.execute(statement)
            status, detail = PERMITIDO, ""
        except psycopg.errors.InsufficientPrivilege as exc:
            status, detail = NEGADO, exc.diag.message_primary or "permission denied"
        except psycopg.Error as exc:
            # Qualquer outro erro (tabela inexistente, read_only...) não prova o controle.
            status, detail = ERRO, f"{type(exc).__name__}: {exc.diag.message_primary or exc}"
        finally:
            conn.rollback()
    return ProbeResult(probe.user, probe.description, probe.expected, status, detail)


def run_probes(settings: Settings, probes: tuple[Probe, ...] = PROBES) -> list[ProbeResult]:
    return [run_probe(settings, probe) for probe in probes]
