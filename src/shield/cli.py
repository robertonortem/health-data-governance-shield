"""Interface de linha de comando para inicialização e auditoria do banco."""

from typing import NoReturn

import psycopg
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

import shield
from shield.access_matrix import ProbeResult, run_probes
from shield.config import Settings
from shield.db import bootstrap

_CONNECTION_ERROR_MESSAGE = (
    "[red]Não foi possível conectar ao banco de dados.\n"
    "O PostgreSQL está rodando? Tente `docker compose up -d`[/red]"
)

console = Console()
app = typer.Typer(
    no_args_is_help=True,
    help="Governança de dados, mascaramento LGPD e auditoria de acesso para dados de saúde.",
)
db_app = typer.Typer(
    no_args_is_help=True,
    help="Comandos de inicialização e verificação de privilégios no PostgreSQL.",
)
app.add_typer(db_app, name="db")


def _format_ok(result: ProbeResult) -> str:
    """Formata a coluna de status final da sondagem para exibição na tabela."""
    if result.ok:
        return "[green]✔[/green]"
    if result.detail:
        return f"[red]✘[/red] {escape(result.detail)}"
    return "[red]✘[/red]"


def _abort_connection_error() -> NoReturn:
    """Exibe orientação amigável sem expor credenciais e encerra com código 2."""
    console.print(_CONNECTION_ERROR_MESSAGE)
    raise typer.Exit(code=2) from None


@db_app.command("init")
def db_init() -> None:
    """Cria schemas, roles, usuários de login e privilégios mínimos no banco."""
    try:
        bootstrap(Settings())
    except psycopg.OperationalError:
        _abort_connection_error()
    console.print("[green]Banco de dados inicializado com sucesso.[/green]")


@db_app.command("check")
def db_check() -> None:
    """Executa a matriz de acesso no banco e valida os privilégios esperados."""
    try:
        results = run_probes(Settings())
    except psycopg.OperationalError:
        _abort_connection_error()

    table = Table(title="Matriz de Acesso PostgreSQL")
    table.add_column("Usuário", style="cyan", no_wrap=True)
    table.add_column("Ação")
    table.add_column("Esperado", no_wrap=True)
    table.add_column("Resultado", no_wrap=True)
    table.add_column("OK")

    for item in results:
        table.add_row(
            item.user,
            item.description,
            item.expected,
            item.status,
            _format_ok(item),
        )

    console.print(table)
    if not all(item.ok for item in results):
        raise typer.Exit(code=1)


@app.command("version")
def version() -> None:
    """Exibe a versão atual do pacote."""
    console.print(shield.__version__)
