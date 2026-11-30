"""Testes das funções de análise do dashboard."""

from __future__ import annotations

import pandas as pd
import pytest
from analises import (
    correlacao,
    descrever_correlacao,
    fmt_mes,
    fmt_num,
    maximo_na_janela,
    periodos_negativos,
    pico,
    ultimo_valido,
    valor_em,
)


def _df(valores: list[float | None], coluna: str = "x") -> pd.DataFrame:
    meses = pd.date_range("2020-01-01", periods=len(valores), freq="MS")
    return pd.DataFrame({"mes": meses, coluna: valores})


@pytest.mark.parametrize(
    "valor, casas, esperado",
    [(12.3456, 2, "12,35"), (-0.6, 2, "-0,60"), (5432.1, 1, "5.432,1"), (5.0, 0, "5")],
)
def test_fmt_num_usa_padrao_brasileiro(valor: float, casas: int, esperado: str) -> None:
    assert fmt_num(valor, casas) == esperado


def test_fmt_mes() -> None:
    assert fmt_mes(pd.Timestamp("2022-04-01")) == "abr/2022"


def test_ultimo_valido_ignora_nulos_no_fim() -> None:
    mes, valor = ultimo_valido(_df([1.0, 2.0, None]), "x")  # type: ignore[misc]
    assert (mes, valor) == (pd.Timestamp("2020-02-01"), 2.0)


def test_ultimo_valido_sem_dados() -> None:
    assert ultimo_valido(_df([None, None]), "x") is None


def test_valor_em() -> None:
    df = _df([1.0, 2.0])
    assert valor_em(df, "x", pd.Timestamp("2020-02-01")) == 2.0
    assert valor_em(df, "x", pd.Timestamp("2019-01-01")) is None


def test_pico_devolve_mes_e_valor_do_maximo() -> None:
    assert pico(_df([1.0, 9.0, 3.0]), "x") == (pd.Timestamp("2020-02-01"), 9.0)


def test_periodos_negativos_agrupa_meses_contiguos() -> None:
    df = _df([1.0, -1.0, -2.0, 3.0, -1.0, None, -5.0])

    periodos = periodos_negativos(df, "x")

    assert periodos == [
        (pd.Timestamp("2020-02-01"), pd.Timestamp("2020-03-01")),
        (pd.Timestamp("2020-05-01"), pd.Timestamp("2020-05-01")),  # nulo quebra o trecho
        (pd.Timestamp("2020-07-01"), pd.Timestamp("2020-07-01")),
    ]


def test_periodos_negativos_sem_negativos() -> None:
    assert periodos_negativos(_df([1.0, 2.0]), "x") == []


def test_correlacao_perfeita_negativa() -> None:
    df = pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0], "b": [8.0, 6.0, 4.0, 2.0]})
    assert correlacao(df, "a", "b") == pytest.approx(-1.0)


def test_correlacao_com_poucos_pares_e_none() -> None:
    df = pd.DataFrame({"a": [1.0, 2.0, None], "b": [1.0, None, 3.0]})
    assert correlacao(df, "a", "b") is None


@pytest.mark.parametrize(
    "r, esperado",
    [(0.1, "praticamente nula"), (-0.3, "fraca e negativa"), (0.5, "moderada e positiva"),
     (-0.85, "forte e negativa")],
)
def test_descrever_correlacao(r: float, esperado: str) -> None:
    assert descrever_correlacao(r) == esperado


def test_maximo_na_janela_olha_so_os_meses_seguintes() -> None:
    df = _df([99.0, 1.0, 5.0, 3.0, 50.0])  # jan..mai/2020

    resultado = maximo_na_janela(df, "x", pd.Timestamp("2020-01-01"), meses=3)

    # ignora jan (o próprio início) e mai (fora da janela de 3 meses)
    assert resultado == (pd.Timestamp("2020-03-01"), 5.0)


def test_maximo_na_janela_vazia() -> None:
    assert maximo_na_janela(_df([1.0]), "x", pd.Timestamp("2020-01-01"), meses=3) is None
