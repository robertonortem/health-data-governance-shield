"""Normalização de texto em português: minúsculas, sem acento, só letras, números e espaço."""

import re
import unicodedata


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9/\- ]+", " ", sem_acento.lower()).strip()


def tokens(texto: str) -> list[str]:
    return normalizar(texto).split()
