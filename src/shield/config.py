"""Configuração lida de variáveis de ambiente (prefixo SHIELD_) ou do arquivo .env."""

import re
from pathlib import Path

from psycopg.conninfo import make_conninfo
from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Imagem única do PostgreSQL, fixada por digest. O docker-compose.yml precisa usar a mesma
# (um teste garante isso).
POSTGRES_IMAGE = (
    "pgvector/pgvector:1.0.0-pg17"
    "@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061"
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"


class Settings(BaseSettings):
    """Parâmetros de conexão. Senhas são SecretStr: não aparecem em repr nem em logs."""

    model_config = SettingsConfigDict(env_prefix="SHIELD_", env_file=".env", extra="ignore")

    db_host: str = "localhost"
    db_port: int = 5433
    db_name: str = "shield"
    db_admin_user: str = "shield_admin"
    db_admin_password: SecretStr
    etl_password: SecretStr
    ai_password: SecretStr
    audit_password: SecretStr
    ai_statement_timeout: str = "5s"
    hmac_key: SecretStr
    hmac_key_version: int = 1

    @field_validator("hmac_key")
    @classmethod
    def _chave_forte(cls, valor: SecretStr) -> SecretStr:
        # 32 bytes em hexadecimal; recusa o marcador do .env.example e chaves curtas.
        if not re.fullmatch(r"[0-9a-fA-F]{64,}", valor.get_secret_value()):
            raise ValueError(
                "SHIELD_HMAC_KEY precisa ter pelo menos 64 caracteres hexadecimais (32 bytes). "
                'Gere com: python -c "import secrets; print(secrets.token_hex(32))"'
            )
        return valor

    def chave_hmac(self) -> bytes:
        return bytes.fromhex(self.hmac_key.get_secret_value())

    def conninfo(self, user: str, password: SecretStr) -> str:
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            dbname=self.db_name,
            user=user,
            password=password.get_secret_value(),
            connect_timeout=10,
        )

    def admin_conninfo(self) -> str:
        return self.conninfo(self.db_admin_user, self.db_admin_password)

    def login_password(self, user: str) -> SecretStr:
        passwords = {
            "app_etl": self.etl_password,
            "app_ai": self.ai_password,
            "app_audit": self.audit_password,
        }
        return passwords[user]
