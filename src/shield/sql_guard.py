"""Validação de SQL por árvore sintática (sqlglot), com listas do que é permitido.

Camada da aplicação, antes do banco. Não substitui o privilégio do PostgreSQL: o
app_ai continua só com SELECT nas views Gold. O validador cobre o que o privilégio não
cobre: pg_sleep, explosão de linhas, leitura do catálogo do sistema (visível a todos).

Regra de ouro: o que vai para o banco é o SQL regenerado a partir da árvore validada,
nunca o texto original (comentários e truques de formatação ficam para trás).
"""

import logging
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError

from shield.gold import VIEWS_GOLD

# O parser avisa no log quando cai em Command (DO, EXPLAIN...); o veredito já explica.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

SCHEMA_GOLD = "gold_analytics"
LIMITE_PADRAO = 1000
TAMANHO_MAXIMO = 4000  # caracteres; evita gastar o parser com entradas gigantes

FUNCOES_PERMITIDAS: tuple[type[exp.Expression], ...] = (
    # AND e OR são operadores, mas o sqlglot os modela como Func (achado na revisão cruzada)
    exp.And,
    exp.Or,
    exp.Count,
    exp.Sum,
    exp.Avg,
    exp.Min,
    exp.Max,
    exp.Round,
    exp.Abs,
    exp.Coalesce,
    exp.Lower,
    exp.Upper,
    exp.DateTrunc,
    exp.TimestampTrunc,
    exp.Extract,
    exp.Case,
    exp.If,  # o sqlglot representa cada WHEN de um CASE como If
    exp.Cast,
)

TIPOS_PERMITIDOS = {
    exp.DataType.Type.INT,
    exp.DataType.Type.BIGINT,
    exp.DataType.Type.SMALLINT,
    exp.DataType.Type.DECIMAL,
    exp.DataType.Type.TEXT,
    exp.DataType.Type.VARCHAR,
    exp.DataType.Type.DATE,
}

COLUNAS_DE_SISTEMA = {"ctid", "xmin", "xmax", "cmin", "cmax", "tableoid", "oid"}

# Nós que nunca podem aparecer, em nenhum ponto da árvore.
NOS_PROIBIDOS: tuple[type, ...] = (
    exp.DML,  # INSERT, UPDATE, DELETE, MERGE (inclusive dentro de CTE)
    exp.DDL,  # CREATE, DROP, ALTER ...
    exp.Command,  # o que o parser não entende vira Command: DO, EXPLAIN, CALL ...
    exp.Copy,
    exp.Set,
    exp.Into,  # SELECT ... INTO cria tabela
    exp.Lock,  # FOR UPDATE / FOR SHARE
    exp.Fetch,  # use LIMIT
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
)


@dataclass(frozen=True)
class Veredito:
    permitido: bool
    motivo: str
    sql: str | None = None  # SQL regenerado, pronto para executar (só quando permitido)


def _bloquear(motivo: str) -> Veredito:
    return Veredito(False, motivo)


def _nome(identificador: exp.Expression | None) -> str:
    """Nome como o PostgreSQL resolve: sem aspas vira minúsculo; com aspas, exato."""
    if not isinstance(identificador, exp.Identifier):
        return ""
    return identificador.this if identificador.quoted else identificador.this.lower()


def _verificar_tabelas(arvore: exp.Expression) -> str | None:
    ctes = {
        _nome(cte.args["alias"].this) for cte in arvore.find_all(exp.CTE) if cte.args.get("alias")
    }
    for tabela in arvore.find_all(exp.Table):
        if not isinstance(tabela.this, exp.Identifier):
            return "fonte de dados que não é uma view (função ou expressão no FROM)"
        nome = _nome(tabela.this)
        schema = _nome(tabela.args.get("db"))
        if tabela.args.get("catalog"):
            return f"nome com três partes não é permitido: {tabela.sql('postgres')}"
        if not schema and nome in ctes:
            continue
        if schema not in ("", SCHEMA_GOLD):
            return f"schema não permitido: {schema}"
        if nome not in VIEWS_GOLD:
            return f"tabela fora da lista: {nome}"
    return None


def _verificar_funcoes(arvore: exp.Expression) -> str | None:
    for funcao in arvore.find_all(exp.Func):
        if not isinstance(funcao, FUNCOES_PERMITIDAS):
            nome = funcao.name if isinstance(funcao, exp.Anonymous) else funcao.sql_name()
            return f"função não permitida: {nome.lower()}"
        if isinstance(funcao, exp.Cast):
            tipo = funcao.to
            if not isinstance(tipo, exp.DataType) or tipo.this not in TIPOS_PERMITIDOS:
                return f"conversão para tipo não permitido: {tipo.sql('postgres')}"
    return None


def _verificar_colunas(arvore: exp.Expression) -> str | None:
    for coluna in arvore.find_all(exp.Column):
        if _nome(coluna.this) in COLUNAS_DE_SISTEMA:
            return f"coluna de sistema não permitida: {coluna.name}"
    return None


def _aplicar_limite(arvore: exp.Query) -> tuple[exp.Query | None, str | None]:
    limite = arvore.args.get("limit")
    if limite is None:
        return arvore.limit(LIMITE_PADRAO), None
    valor = limite.expression
    if not (isinstance(valor, exp.Literal) and valor.is_int):
        return None, "LIMIT precisa ser um número literal"
    if int(valor.this) > LIMITE_PADRAO:
        return None, f"LIMIT acima do máximo ({LIMITE_PADRAO})"
    return arvore, None


def validar(texto: str) -> Veredito:
    if len(texto) > TAMANHO_MAXIMO:
        return _bloquear(f"consulta maior que {TAMANHO_MAXIMO} caracteres")
    try:
        instrucoes = [i for i in sqlglot.parse(texto, read="postgres") if i is not None]
    except (ParseError, TokenError):
        return _bloquear("SQL inválido")
    if len(instrucoes) != 1:
        return _bloquear("é preciso exatamente uma instrução")
    arvore = instrucoes[0]

    if not isinstance(arvore, exp.Select | exp.SetOperation):
        return _bloquear(f"só SELECT é permitido (recebido: {arvore.key.upper()})")
    for no in arvore.walk():
        if isinstance(no, NOS_PROIBIDOS):
            return _bloquear(f"construção proibida: {no.key.upper()}")
    for cte_bloco in arvore.find_all(exp.With):
        if cte_bloco.args.get("recursive"):
            return _bloquear("WITH RECURSIVE não é permitido")

    for verificacao in (_verificar_tabelas, _verificar_funcoes, _verificar_colunas):
        if motivo := verificacao(arvore):
            return _bloquear(motivo)

    final, motivo = _aplicar_limite(arvore)
    if final is None:
        return _bloquear(motivo or "LIMIT inválido")
    return Veredito(True, "ok", final.sql(dialect="postgres", comments=False))
