"""Testes unitários da transformação silver: funções puras, sem banco."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from pipeline.silver import LoteBronze, consolidar, parsear_data, parsear_valor

# --------------------------------------------------------------------------- parsear_data


def test_parsear_data_formato_brasileiro() -> None:
    assert parsear_data("31/01/2024") == date(2024, 1, 31)


def test_parsear_data_nao_confunde_dia_e_mes() -> None:
    assert parsear_data("01/02/2024") == date(2024, 2, 1)  # 1º de fevereiro, não 2 de janeiro


@pytest.mark.parametrize("texto", ["2024-01-31", "31/13/2024", "", "30/02/2024"])
def test_parsear_data_invalida_levanta_erro(texto: str) -> None:
    with pytest.raises(ValueError):
        parsear_data(texto)


# --------------------------------------------------------------------------- parsear_valor


@pytest.mark.parametrize(
    "texto, esperado",
    [("0.42", Decimal("0.42")), ("-0.68", Decimal("-0.68")), ("5.4321", Decimal("5.4321"))],
)
def test_parsear_valor_preserva_numero_exato(texto: str, esperado: Decimal) -> None:
    assert parsear_valor(texto) == esperado


@pytest.mark.parametrize("texto", ["", "abc", "0,42", "NaN", "Infinity"])
def test_parsear_valor_invalido_levanta_erro(texto: str) -> None:
    with pytest.raises(ValueError):
        parsear_valor(texto)


# --------------------------------------------------------------------------- consolidar


def test_consolidar_tipa_os_registros() -> None:
    lote = LoteBronze(1, 433, [{"data": "01/01/2024", "valor": "0.42"}])

    [registro] = consolidar([lote])

    assert registro.serie_codigo == 433
    assert registro.data == date(2024, 1, 1)
    assert registro.valor == Decimal("0.42")
    assert registro.bronze_id == 1


def test_versao_mais_recente_vence_independente_da_ordem_de_entrada() -> None:
    antigo = LoteBronze(10, 433, [{"data": "01/01/2024", "valor": "0.42"}])
    revisado = LoteBronze(20, 433, [{"data": "01/01/2024", "valor": "0.43"}])

    for ordem in ([antigo, revisado], [revisado, antigo]):
        [registro] = consolidar(ordem)
        assert registro.valor == Decimal("0.43")
        assert registro.bronze_id == 20


def test_janelas_sobrepostas_nao_duplicam() -> None:
    # Duas rodadas em dias diferentes: a segunda janela contém a primeira + 1 dia novo.
    ontem = LoteBronze(1, 1, [{"data": "01/03/2024", "valor": "4.97"}])
    hoje = LoteBronze(
        2, 1, [{"data": "01/03/2024", "valor": "4.97"}, {"data": "04/03/2024", "valor": "4.95"}]
    )

    registros = consolidar([ontem, hoje])

    assert [(r.data, r.valor) for r in registros] == [
        (date(2024, 3, 1), Decimal("4.97")),
        (date(2024, 3, 4), Decimal("4.95")),
    ]


def test_series_diferentes_na_mesma_data_ficam_separadas() -> None:
    lotes = [
        LoteBronze(1, 432, [{"data": "01/01/2024", "valor": "11.75"}]),
        LoteBronze(2, 433, [{"data": "01/01/2024", "valor": "0.42"}]),
    ]

    assert len(consolidar(lotes)) == 2


def test_registro_invalido_aponta_o_bronze_id_no_erro() -> None:
    lote = LoteBronze(77, 433, [{"data": "01/01/2024", "valor": "x"}])

    with pytest.raises(ValueError, match="bronze_id=77"):
        consolidar([lote])


def test_sem_lotes_devolve_lista_vazia() -> None:
    assert consolidar([]) == []
