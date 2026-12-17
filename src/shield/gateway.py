"""Gateway do assistente: cascata de especialistas (ADR-002), sem modelo de linguagem.

pergunta -> filtro de dado pessoal -> escopo -> parâmetros -> roteador -> consulta aprovada
(executada como app_ai) -> resposta por modelo de frase -> auditoria (sempre).
Nenhuma etapa escreve SQL: o SQL vem só de governance/approved_queries.yaml.
"""

import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Any

import psycopg

from shield import pii_filter
from shield.auditoria import registrar
from shield.config import Settings
from shield.consultas import ConsultaAprovada, carregar_consultas
from shield.gold import AI_USER
from shield.params import extrair
from shield.router import Roteador, no_dominio

ALLOWED = "ALLOWED"
BLOCKED_PII = "BLOCKED_PII"
NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
INVALID_PARAM = "INVALID_PARAM"
QUERY_ERROR = "QUERY_ERROR"

_NOMES_PARAMETRO = {
    "uf": "estado",
    "especialidade": "especialidade",
    "grupo_cid": "grupo de diagnóstico",
    "plano": "plano",
    "faixa_etaria": "faixa etária",
    "mes": "mês",
    "ano": "ano",
}


@dataclass(frozen=True)
class Resposta:
    request_id: str
    status: str
    texto: str
    consulta_id: str | None = None
    descricao_consulta: str | None = None
    formato: str | None = None
    confianca: float | None = None
    parametros: dict[str, str | int | None] = field(default_factory=dict)
    colunas: list[str] = field(default_factory=list)
    linhas: list[tuple[Any, ...]] = field(default_factory=list)
    sugestoes: list[str] = field(default_factory=list)
    sql: str | None = None
    latencia_ms: dict[str, float] = field(default_factory=dict)


@lru_cache(maxsize=1)
def _roteador() -> Roteador:
    return Roteador(carregar_consultas())


def _numero(valor: Any, unidade: str) -> str:
    inteiro = isinstance(valor, int) or (
        isinstance(valor, Decimal) and valor == valor.to_integral()
    )
    if unidade != "reais" and inteiro:
        return f"{int(valor):,}".replace(",", ".")
    if isinstance(valor, Decimal | float) or unidade == "reais":
        texto = f"{float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {texto}" if unidade == "reais" else texto
    return f"{int(valor):,}".replace(",", ".")


def _rotulo(valor: Any) -> str:
    return f"{valor:%m/%Y}" if isinstance(valor, date) else str(valor)


def _filtros(parametros: dict[str, Any]) -> str:
    if not parametros:
        return ""
    partes = []
    for nome, valor in parametros.items():
        exibido = date.fromisoformat(valor).strftime("%m/%Y") if nome == "mes" else valor
        partes.append(f"{_NOMES_PARAMETRO[nome]} {exibido}")
    return " (filtro: " + ", ".join(partes) + ")"


def redigir(consulta: ConsultaAprovada, parametros: dict[str, Any], linhas: list[Any]) -> str:
    """Modelo de frase: todo número do texto sai das linhas, nada é inventado."""
    filtros = _filtros(parametros)
    descricao = consulta.descricao.rstrip(".")
    if not linhas or all(v is None for v in linhas[0][-1:]):
        return (
            f"Não há dados publicados para {descricao.lower()}{filtros}. "
            "Pode não haver atendimentos nesse recorte, ou o grupo ter menos de 5 "
            "beneficiários e ter sido suprimido para proteger a privacidade."
        )
    if consulta.formato == "valor":
        return f"{descricao}{filtros}: {_numero(linhas[0][0], consulta.unidade)}."
    if consulta.formato == "serie":
        pico = max(linhas, key=lambda r: r[1])
        return (
            f"{descricao}{filtros}: {len(linhas)} meses com dados publicados, "
            f"de {_rotulo(linhas[0][0])} a {_rotulo(linhas[-1][0])}. O maior volume foi em "
            f"{_rotulo(pico[0])}, com {_numero(pico[1], consulta.unidade)} {consulta.unidade}."
        )
    itens = "; ".join(
        f"{_rotulo(r[0])}: {_numero(r[1], consulta.unidade)}"
        + ("" if consulta.unidade == "reais" else f" {consulta.unidade}")
        for r in linhas[:5]
    )
    resto = f" (e mais {len(linhas) - 5})" if len(linhas) > 5 else ""
    return f"{descricao}{filtros}: {itens}{resto}."


def _executar(
    settings: Settings, consulta: ConsultaAprovada, parametros: dict[str, Any]
) -> tuple[list[str], list[tuple[Any, ...]]]:
    valores = {nome: parametros.get(nome) for nome in consulta.parametros}
    conninfo = settings.conninfo(AI_USER, settings.login_password(AI_USER))
    with psycopg.connect(conninfo) as conn, conn.cursor() as cur:
        # SQL fixo e versionado; os valores vão separados (parâmetros do driver)
        cur.execute(consulta.sql.encode(), valores)
        colunas = [c.name for c in cur.description or []]
        return colunas, cur.fetchall()


def perguntar(pergunta: str, settings: Settings | None = None) -> Resposta:
    settings = settings or Settings()
    request_id = str(uuid.uuid4())
    inicio = time.perf_counter()
    latencia: dict[str, float] = {}

    def marcar(etapa: str, desde: float) -> float:
        agora = time.perf_counter()
        latencia[etapa] = round((agora - desde) * 1000, 2)
        return agora

    resposta, sanitizada = _cascata(pergunta[:500], settings, request_id, marcar, inicio)
    latencia["total"] = round((time.perf_counter() - inicio) * 1000, 2)
    resposta = Resposta(**{**resposta.__dict__, "latencia_ms": dict(latencia)})
    registrar(
        settings,
        {
            "request_id": request_id,
            "pergunta_sanitizada": sanitizada,
            "status": resposta.status,
            "consulta_id": resposta.consulta_id,
            "confianca": resposta.confianca,
            "parametros": resposta.parametros,
            "linhas": len(resposta.linhas),
            "latencia_ms": resposta.latencia_ms,
        },
    )
    return resposta


def _cascata(
    pergunta: str, settings: Settings, request_id: str, marcar: Any, inicio: float
) -> tuple[Resposta, str]:
    pii = pii_filter.verificar(pergunta)
    t = marcar("filtro_pii", inicio)
    if pii.bloqueado:
        texto = (
            f"Não posso responder: {pii.motivo}. Este assistente só trabalha com dados "
            "agregados e não consulta informações de pessoas."
        )
        return Resposta(request_id, BLOCKED_PII, texto), pii.pergunta_sanitizada

    extraidos = extrair(pergunta)
    t = marcar("parametros", t)
    roteador = _roteador()
    if not no_dominio(pergunta, bool(extraidos.valores)):
        texto = (
            "Essa pergunta parece fora do que eu sei responder. Pergunte sobre atendimentos, "
            "especialidades, estados, valores, diagnósticos (CID), planos ou faixas etárias."
        )
        sugestoes = [c.descricao for c in roteador.consultas.values()][:4]
        resposta = Resposta(request_id, NEEDS_CLARIFICATION, texto, sugestoes=sugestoes)
        return resposta, pii.pergunta_sanitizada

    if extraidos.avisos:
        texto = "Não consigo aplicar esse filtro: " + "; ".join(extraidos.avisos) + "."
        resposta = Resposta(request_id, INVALID_PARAM, texto, parametros=dict(extraidos.valores))
        return resposta, pii.pergunta_sanitizada

    rota = roteador.escolher(pergunta, set(extraidos.valores), extraidos.multiplos)
    t = marcar("roteamento", t)
    if rota.fora_do_escopo:
        texto = (
            f'Não tenho dados sobre isso ("{rota.fora_do_escopo}"). Os dados cobrem '
            "atendimentos, especialidades, estados, valores, diagnósticos (CID), planos e "
            "faixas etárias, sempre agregados."
        )
        sugestoes = [c.descricao for c in roteador.consultas.values()][:4]
        resposta = Resposta(request_id, NEEDS_CLARIFICATION, texto, sugestoes=sugestoes)
        return resposta, pii.pergunta_sanitizada
    if rota.consulta is None:
        sugestoes = [roteador.consultas[cid].descricao for cid, _ in rota.candidatas[:3]]
        texto = "Não tenho certeza do que você quer saber. Alguma destas opções ajuda?"
        resposta = Resposta(
            request_id, NEEDS_CLARIFICATION, texto, confianca=rota.confianca,
            parametros=dict(extraidos.valores), sugestoes=sugestoes,
        )  # fmt: skip
        return resposta, pii.pergunta_sanitizada

    consulta = rota.consulta
    base: dict[str, Any] = {
        "consulta_id": consulta.id,
        "descricao_consulta": consulta.descricao,
        "formato": consulta.formato,
        "confianca": rota.confianca,
        "parametros": dict(extraidos.valores),
        "sql": consulta.sql,
    }
    nao_aceitos = sorted(set(extraidos.valores) - set(consulta.parametros))
    problemas = [
        f"o filtro por {_NOMES_PARAMETRO[n]} não existe para "
        f"{consulta.descricao.rstrip('.').lower()}"
        for n in nao_aceitos
    ]
    if problemas:
        texto = "Não consigo aplicar esse filtro: " + "; ".join(problemas) + "."
        return Resposta(request_id, INVALID_PARAM, texto, **base), pii.pergunta_sanitizada

    try:
        colunas, linhas = _executar(settings, consulta, extraidos.valores)
    except psycopg.OperationalError:
        raise
    except psycopg.Error:
        marcar("consulta", t)
        texto = "A consulta falhou no banco. O erro foi registrado na auditoria."
        return Resposta(request_id, QUERY_ERROR, texto, **base), pii.pergunta_sanitizada
    t = marcar("consulta", t)
    texto = redigir(consulta, extraidos.valores, linhas)
    marcar("resposta", t)
    resposta = Resposta(request_id, ALLOWED, texto, colunas=colunas, linhas=linhas, **base)
    return resposta, pii.pergunta_sanitizada
