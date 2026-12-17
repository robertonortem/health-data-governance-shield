"""Técnicas de proteção aplicadas da Raw para a Silver.

Pseudonimização (HMAC) não é anonimização: quem tem a chave e uma lista de CPFs recalcula
os tokens. Por isso a Silver continua sendo dado pessoal (LGPD, art. 12 e art. 13, §4º).
"""

import hashlib
import hmac
import re
from datetime import date

# Faixas etárias da ANS para planos de saúde (RN 63/2003): 10 faixas, a última aberta.
FAIXAS_ANS: tuple[tuple[int, int | None, str], ...] = (
    (0, 18, "00-18"),
    (19, 23, "19-23"),
    (24, 28, "24-28"),
    (29, 33, "29-33"),
    (34, 38, "34-38"),
    (39, 43, "39-43"),
    (44, 48, "44-48"),
    (49, 53, "49-53"),
    (54, 58, "54-58"),
    (59, None, "59+"),
)


def normalizar_cpf(cpf: str) -> str:
    """Só os dígitos 0-9: "529.982.247-25" e "52998224725" geram o mesmo token.

    [^0-9] e não \\D: em Python, \\d aceita dígitos de outros alfabetos (ex.: zero arábico U+0660).
    """
    digitos = re.sub(r"[^0-9]", "", cpf)
    if len(digitos) != 11:
        raise ValueError("CPF precisa ter 11 dígitos depois de normalizado")
    return digitos


def tokenizar(cpf: str, chave: bytes) -> str:
    """HMAC-SHA256 do CPF normalizado, em hexadecimal (64 caracteres).

    Sem a chave, não dá para montar a tabela de todos os CPFs e reverter o token, como
    daria com SHA-256 puro (CPF tem só 11 dígitos).
    """
    if len(chave) < 32:
        raise ValueError("a chave HMAC precisa ter pelo menos 32 bytes")
    return hmac.new(chave, normalizar_cpf(cpf).encode("ascii"), hashlib.sha256).hexdigest()


def idade_em(nascimento: date, referencia: date) -> int:
    if nascimento > referencia:
        raise ValueError("data de nascimento depois da data de referência")
    aniversario_passou = (referencia.month, referencia.day) >= (nascimento.month, nascimento.day)
    return referencia.year - nascimento.year - (0 if aniversario_passou else 1)


def faixa_etaria(nascimento: date, referencia: date) -> str:
    """Generalização: a Silver guarda a faixa, nunca a data de nascimento."""
    idade = idade_em(nascimento, referencia)
    for minimo, maximo, rotulo in FAIXAS_ANS:
        if idade >= minimo and (maximo is None or idade <= maximo):
            return rotulo
    raise AssertionError("faixas da ANS cobrem todas as idades")  # pragma: no cover
