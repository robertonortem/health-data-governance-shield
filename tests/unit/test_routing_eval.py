"""Portão de regressão do roteador. Os números oficiais estão em docs/AVALIACAO_ROTEADOR.md."""

from shield.config import PROJECT_ROOT
from shield.routing_eval import avaliar

EVALS = PROJECT_ROOT / "tests" / "evals"


def test_conjunto_de_desenvolvimento() -> None:
    m = avaliar(EVALS / "routing_eval.yaml")
    assert len(m.casos) >= 90
    assert m.acuracia >= 0.95


def test_conjunto_cego_nao_regride() -> None:
    # Medido às cegas na primeira vez: 83,2% de acerto e 15,8% de rota errada.
    m = avaliar(EVALS / "routing_holdout.yaml")
    assert len(m.casos) >= 90
    assert m.acuracia >= 0.80
    assert m.taxa_rota_errada <= 0.16
