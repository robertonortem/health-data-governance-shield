from pathlib import Path

import pytest
from pydantic import SecretStr

from shield.config import PROJECT_ROOT, Settings
from shield.setup_env import gerar_env


def test_env_gerado_e_aceito_pela_configuracao(tmp_path: Path) -> None:
    destino = gerar_env(PROJECT_ROOT / ".env.example", tmp_path / ".env")
    texto = destino.read_text(encoding="utf-8")
    assert "troque-esta-senha" not in texto
    assert "gere-com" not in texto
    settings = Settings(_env_file=destino)  # type: ignore[call-arg]
    assert isinstance(settings.hmac_key, SecretStr)
    assert len(settings.chave_hmac()) == 32


def test_dois_envs_nunca_tem_os_mesmos_segredos(tmp_path: Path) -> None:
    a = gerar_env(PROJECT_ROOT / ".env.example", tmp_path / "a.env").read_text(encoding="utf-8")
    b = gerar_env(PROJECT_ROOT / ".env.example", tmp_path / "b.env").read_text(encoding="utf-8")
    assert a != b


def test_nao_sobrescreve_env_existente(tmp_path: Path) -> None:
    destino = tmp_path / ".env"
    destino.write_text("SHIELD_HMAC_KEY=minha-chave\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        gerar_env(PROJECT_ROOT / ".env.example", destino)
    assert destino.read_text(encoding="utf-8") == "SHIELD_HMAC_KEY=minha-chave\n"
