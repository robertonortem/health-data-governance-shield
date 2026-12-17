import re

from pydantic import SecretStr

from shield.config import POSTGRES_IMAGE, PROJECT_ROOT, Settings
from shield.db import LOGIN_ROLES, sql_files


def _settings() -> Settings:
    return Settings(
        db_admin_password=SecretStr("admin-secreta"),
        etl_password=SecretStr("etl-secreta"),
        ai_password=SecretStr("ai-secreta"),
        audit_password=SecretStr("audit-secreta"),
        _env_file=None,
    )


def test_senhas_nao_aparecem_em_repr_nem_str() -> None:
    settings = _settings()
    for texto in (repr(settings), str(settings), str(settings.model_dump())):
        assert "secreta" not in texto


def test_conninfo_usa_o_usuario_e_a_senha_do_login() -> None:
    settings = _settings()
    conninfo = settings.conninfo("app_ai", settings.login_password("app_ai"))
    assert "user=app_ai" in conninfo
    assert "password=ai-secreta" in conninfo
    assert "connect_timeout=10" in conninfo


def test_todo_usuario_de_login_tem_senha_configurada() -> None:
    settings = _settings()
    for user in LOGIN_ROLES:
        assert settings.login_password(user).get_secret_value()


def test_scripts_sql_em_ordem() -> None:
    nomes = [p.name for p in sql_files()]
    assert nomes == sorted(nomes)
    assert nomes[0] == "01_schemas_and_roles.sql"


def test_docker_compose_usa_a_mesma_imagem_fixada() -> None:
    compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    imagens = re.findall(r"^\s*image:\s*(\S+)", compose, flags=re.MULTILINE)
    assert imagens == [POSTGRES_IMAGE]
