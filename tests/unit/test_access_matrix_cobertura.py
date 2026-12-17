from shield.access_matrix import NEGADO, PERMITIDO, PROBES, ProbeResult
from shield.db import LOGIN_ROLES


def test_todo_usuario_tem_ao_menos_uma_acao_negada() -> None:
    negados = {p.user for p in PROBES if p.expected == NEGADO}
    assert negados == set(LOGIN_ROLES)


def test_ia_nunca_tem_acao_permitida_fora_da_gold() -> None:
    for probe in PROBES:
        if probe.user == "app_ai" and probe.expected == PERMITIDO:
            # só leitura de view Gold, nada de outro schema
            assert all(
                s.startswith("SELECT")
                and "gold_analytics.vw_" in s
                and "raw_" not in s
                and "silver" not in s
                for s in probe.statements
            ), probe.description


def test_resultado_com_erro_nunca_conta_como_ok() -> None:
    erro = ProbeResult("app_ai", "x", NEGADO, "ERRO", "tabela inexistente")
    assert not erro.ok
    assert ProbeResult("app_etl", "x", PERMITIDO, PERMITIDO, "").ok
