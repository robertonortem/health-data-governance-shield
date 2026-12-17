"""Interface de linha de comando para inicialização e auditoria do banco."""

import io
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import NoReturn

import psycopg
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

import shield
from shield.access_matrix import ProbeResult, run_probes
from shield.carga import carregar
from shield.catalog import verificar_catalogo
from shield.config import PROJECT_ROOT, Settings
from shield.db import bootstrap
from shield.gateway import perguntar
from shield.gold import VIEWS_GOLD, executar_como_ia, ler_view
from shield.quality import executar_quality_gate
from shield.setup_env import gerar_env
from shield.silver import processar_silver
from shield.sql_guard import validar
from shield.synthetic import gerar_massa

_CONNECTION_ERROR_MESSAGE = (
    "[red]Não foi possível conectar ao banco de dados.\n"
    "O PostgreSQL está rodando? Tente `docker compose up -d`[/red]"
)

# No Windows, saída redirecionada (pipe ou arquivo) usa cp1252, que não tem ✔/✘ nem
# garante os acentos. Força UTF-8 para o relatório funcionar também em CI e em arquivo.
for _stream in (sys.stdout, sys.stderr):
    if isinstance(_stream, io.TextIOWrapper) and _stream.encoding.lower() != "utf-8":
        _stream.reconfigure(encoding="utf-8")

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
data_app = typer.Typer(no_args_is_help=True, help="Massa sintética e Quality Gate.")
app.add_typer(data_app, name="data")
catalog_app = typer.Typer(no_args_is_help=True, help="Catálogo de dados.")
app.add_typer(catalog_app, name="catalog")
gold_app = typer.Typer(no_args_is_help=True, help="Views Gold, lidas como o usuário de IA.")
app.add_typer(gold_app, name="gold")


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


@data_app.command("generate")
def data_generate(
    seed: int = typer.Option(42, "--seed", help="Semente: a mesma semente gera os mesmos dados."),
    beneficiarios: int = typer.Option(500, "--beneficiarios", min=1, max=100_000),
) -> None:
    """Gera a massa sintética e recarrega a Raw (apaga a carga anterior e a quarentena)."""
    massa = gerar_massa(seed, beneficiarios)
    try:
        resultado = carregar(massa, Settings())
    except psycopg.OperationalError:
        _abort_connection_error()
    console.print(
        f"[green]Carga concluída[/green] (semente {seed}): "
        f"{resultado.beneficiarios} beneficiários, {resultado.atendimentos} atendimentos."
    )


@data_app.command("check")
def data_check() -> None:
    """Valida a Raw e regrava a quarentena com os registros que falharam."""
    try:
        resultado = executar_quality_gate(Settings())
    except psycopg.OperationalError:
        _abort_connection_error()

    table = Table(title="Quality Gate")
    table.add_column("Regra", style="cyan")
    table.add_column("Registros", justify="right")
    for regra, total in sorted(resultado.contagem_por_regra().items()):
        table.add_row(regra, str(total))
    console.print(table)
    console.print(
        f"Beneficiários: {resultado.total_beneficiarios} "
        f"({resultado.em_quarentena('raw_beneficiarios')} em quarentena). "
        f"Atendimentos: {resultado.total_atendimentos} "
        f"({resultado.em_quarentena('raw_atendimentos')} em quarentena)."
    )


@data_app.command("transform")
def data_transform() -> None:
    """Recria a Silver (token HMAC, faixa etária, sem nome/e-mail/telefone) fora da quarentena."""
    try:
        resultado = processar_silver(Settings())
    except psycopg.OperationalError:
        _abort_connection_error()
    console.print(
        f"[green]Silver recriada[/green]: {len(resultado.beneficiarios)} beneficiários, "
        f"{len(resultado.atendimentos)} atendimentos. As views Gold leem dela direto."
    )


@gold_app.command("show")
def gold_show(
    view: str = typer.Argument(help=f"Uma de: {', '.join(VIEWS_GOLD)}"),
    limite: int = typer.Option(20, "--limite", min=1, max=200),
) -> None:
    """Mostra uma view Gold conectando como app_ai (o mesmo acesso da IA)."""
    if view not in VIEWS_GOLD:
        console.print(f"[red]View desconhecida.[/red] Use uma de: {', '.join(VIEWS_GOLD)}")
        raise typer.Exit(code=2)
    try:
        colunas, linhas = ler_view(Settings(), view, limite)
    except psycopg.OperationalError:
        _abort_connection_error()
    table = Table(title=f"gold_analytics.{view} (como app_ai)")
    for coluna in colunas:
        table.add_column(coluna)
    for linha in linhas:
        table.add_row(*(str(v) for v in linha))
    console.print(table)


@catalog_app.command("check")
def catalog_check() -> None:
    """Confere se toda coluna do banco está classificada no catálogo, e vice-versa."""
    try:
        divergencias = verificar_catalogo(Settings())
    except psycopg.OperationalError:
        _abort_connection_error()

    if not divergencias:
        console.print("[green]Catálogo e banco conferem: todas as colunas classificadas.[/green]")
        return
    table = Table(title="Divergências do catálogo")
    table.add_column("Tabela", style="cyan")
    table.add_column("Coluna")
    table.add_column("Problema", style="red")
    for d in divergencias:
        table.add_row(d.tabela, d.coluna, d.problema)
    console.print(table)
    raise typer.Exit(code=1)


@app.command("guard")
def guard(
    consulta: str = typer.Argument(help="SQL a validar"),
    executar: bool = typer.Option(
        False, "--executar", help="Se permitido, executa como app_ai e mostra até 20 linhas."
    ),
) -> None:
    """Valida um SQL com o sql_guard (AST, listas do que é permitido, LIMIT máximo)."""
    veredito = validar(consulta)
    if not veredito.permitido or veredito.sql is None:
        console.print(f"[red]BLOQUEADO[/red]: {escape(veredito.motivo)}")
        raise typer.Exit(code=1)
    console.print(f"[green]PERMITIDO[/green]. SQL que vai ao banco:\n{escape(veredito.sql)}")
    if not executar:
        return
    try:
        colunas, linhas = executar_como_ia(Settings(), veredito.sql)
    except psycopg.OperationalError:
        _abort_connection_error()
    table = Table(title="Resultado (como app_ai)")
    for coluna in colunas:
        table.add_column(coluna)
    for linha in linhas[:20]:
        table.add_row(*(str(v) for v in linha))
    console.print(table)


@app.command("ask")
def ask(pergunta: str = typer.Argument(help="Pergunta em português")) -> None:
    """Pergunta ao assistente (mesma cascata da interface) e mostra a resposta."""
    try:
        resposta = perguntar(pergunta, Settings())
    except psycopg.OperationalError:
        _abort_connection_error()
    console.print(f"[bold]{escape(resposta.texto)}[/bold]")
    detalhes = f"status {resposta.status}"
    if resposta.consulta_id:
        detalhes += f" · consulta {resposta.consulta_id} · confiança {resposta.confianca:.0%}"
    if resposta.parametros:
        detalhes += f" · filtros {resposta.parametros}"
    console.print(f"[dim]{escape(detalhes)}[/dim]")
    for sugestao in resposta.sugestoes:
        console.print(f"  - {escape(sugestao)}")


@app.command("eval-routing")
def eval_routing() -> None:
    """Mede o roteador nos conjuntos de avaliação (sem banco)."""
    from shield.routing_eval import avaliar

    table = Table(title="Avaliação do roteador")
    for coluna in ("Conjunto", "Perguntas", "Acerto", "Esclarecimento", "Rota errada"):
        table.add_column(coluna)
    for nome in ("routing_eval", "routing_holdout"):
        m = avaliar(PROJECT_ROOT / "tests" / "evals" / f"{nome}.yaml")
        table.add_row(
            nome, str(len(m.casos)), f"{m.acuracia:.1%}", f"{m.taxa_esclarecimento:.1%}",
            f"{m.taxa_rota_errada:.1%}",
        )  # fmt: skip
    console.print(table)


@app.command("ui")
def ui() -> None:
    """Abre a interface web (Streamlit) em http://localhost:8501."""
    app_path = Path(__file__).resolve().parent / "ui" / "app.py"
    # argumentos fixos, sem entrada do usuário
    comando = [
        sys.executable, "-m", "streamlit", "run", str(app_path),
        "--server.address", "localhost", "--browser.gatherUsageStats", "false",
    ]  # fmt: skip
    subprocess.run(comando, check=False)  # noqa: S603  # nosec B603


@app.command("setup")
def setup() -> None:
    """Cria o .env local com senhas e chave HMAC aleatórias (não sobrescreve um existente)."""
    try:
        destino = gerar_env()
    except FileExistsError as erro:
        console.print(f"[yellow]{escape(str(erro))}[/yellow]")
        raise typer.Exit(code=1) from None
    console.print(f"[green].env criado[/green] em {escape(str(destino))} (fora do Git).")


@app.command("version")
def version() -> None:
    """Exibe a versão atual do pacote."""
    console.print(shield.__version__)
