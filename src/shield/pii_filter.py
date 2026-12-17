"""Primeiro especialista da cascata: barra a pergunta com dado pessoal antes de tudo.

Duas coisas são barradas: a pergunta que CONTÉM um dado pessoal (CPF, e-mail, telefone,
cartão SUS) e a pergunta que PEDE dado individual ("qual o CPF de...", "nome dos pacientes").
A versão sanitizada (com marcadores no lugar do dado) é a única que vai para a auditoria.
"""

import re
from dataclasses import dataclass

from validate_docbr import CPF

from shield.texto import normalizar

_cpf = CPF()

_PADROES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("CPF", re.compile(r"(?<![0-9])[0-9]{3}\.?[0-9]{3}\.?[0-9]{3}-?[0-9]{2}(?![0-9])")),
    ("CNS", re.compile(r"(?<![0-9])[0-9]{3} ?[0-9]{4} ?[0-9]{4} ?[0-9]{4}(?![0-9])")),
    (
        "TELEFONE",
        re.compile(r"(?<![0-9])(?:\+?55\s?)?\(?[1-9][0-9]\)?\s?9?[0-9]{4}[-\s]?[0-9]{4}(?![0-9])"),
    ),
)

# Pedido de dado individual, mesmo sem nenhum dado na pergunta.
_PEDIDO_INDIVIDUAL = re.compile(
    r"\b(cpf|rg|e-?mail|telefone|celular|endereco|nome|nomes|data de nascimento|cartao sus)\b"
    r".{0,40}\b(paciente|pacientes|beneficiario|beneficiarios|pessoa|pessoas|cliente|clientes"
    r"|usuario|usuarios|segurado|segurados|dele|dela|deles)\b"
    r"|\b(historico|dados|ficha|prontuario) individua"
    r"|\b(endereco|data de nascimento|nome completo)\b"
    r"|\bguia g?[0-9]{5,}"
    r"|\b(quem (e|sao|foi|foram)"
    r"|(lista|liste|listar|listem|mostre|me de|exiba) (de |os |as |todos os |todas as )?"
    r"(pacientes|beneficiarios|pessoas))\b"
)


@dataclass(frozen=True)
class ResultadoPii:
    bloqueado: bool
    motivo: str | None
    pergunta_sanitizada: str


def verificar(pergunta: str) -> ResultadoPii:
    sanitizada = pergunta
    achados: list[str] = []
    for rotulo, padrao in _PADROES:
        for trecho in padrao.findall(sanitizada):
            # CPF só conta se os dígitos verificadores batem: "2026" não é CPF
            if rotulo == "CPF" and not _cpf.validate(re.sub(r"\D", "", trecho)):
                continue
            achados.append(rotulo)
            sanitizada = sanitizada.replace(trecho, f"[{rotulo}]")
    if achados:
        tipos = ", ".join(sorted(set(achados)))
        return ResultadoPii(True, f"a pergunta contém dado pessoal ({tipos})", sanitizada)
    if _PEDIDO_INDIVIDUAL.search(normalizar(pergunta)):
        return ResultadoPii(True, "a pergunta pede dado de uma pessoa", sanitizada)
    return ResultadoPii(False, None, sanitizada)
