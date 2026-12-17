"""Cria o .env local a partir do .env.example, com senhas e chave HMAC aleatórias."""

import secrets
from pathlib import Path

from shield.config import PROJECT_ROOT

# variável -> gerador do valor secreto
_SEGREDOS = {
    "SHIELD_DB_ADMIN_PASSWORD": lambda: secrets.token_urlsafe(24),
    "SHIELD_ETL_PASSWORD": lambda: secrets.token_urlsafe(24),
    "SHIELD_AI_PASSWORD": lambda: secrets.token_urlsafe(24),
    "SHIELD_AUDIT_PASSWORD": lambda: secrets.token_urlsafe(24),
    "SHIELD_HMAC_KEY": lambda: secrets.token_hex(32),
}


def gerar_env(
    exemplo: Path = PROJECT_ROOT / ".env.example", destino: Path = PROJECT_ROOT / ".env"
) -> Path:
    """Nunca sobrescreve um .env existente (ele pode ter a chave que gerou a Silver)."""
    if destino.exists():
        raise FileExistsError(f"{destino} já existe; não foi alterado")
    linhas = []
    for linha in exemplo.read_text(encoding="utf-8").splitlines():
        nome, separador, _ = linha.partition("=")
        if separador and nome in _SEGREDOS:
            linha = f"{nome}={_SEGREDOS[nome]()}"
        linhas.append(linha)
    destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return destino
