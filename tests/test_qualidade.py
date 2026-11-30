"""Testes unitários das checagens de qualidade."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from pipeline.qualidade import ErroQualidade, exigir_qualidade, verificar
from pipeline.silver import RegistroSilver

HOJE = date(2026, 11, 30)
FAIXAS = {433: (Decimal("-3"), Decimal("5"))}


def _reg(data: date, valor: str, serie: int = 433) -> RegistroSilver:
    return RegistroSilver(serie, data, Decimal(valor), bronze_id=1)


def test_dados_bons_passam() -> None:
    assert verificar([_reg(date(2024, 1, 1), "0.42")], HOJE, FAIXAS) == []


def test_data_no_futuro_reprova() -> None:
    [problema] = verificar([_reg(date(2026, 12, 1), "0.42")], HOJE, FAIXAS)
    assert "futuro" in problema


def test_data_de_hoje_e_permitida() -> None:
    assert verificar([_reg(HOJE, "0.42")], HOJE, FAIXAS) == []


def test_duplicata_reprova() -> None:
    d = date(2024, 1, 1)
    [problema] = verificar([_reg(d, "0.42"), _reg(d, "0.43")], HOJE, FAIXAS)
    assert "2 vezes" in problema


@pytest.mark.parametrize("valor", ["-3.01", "5.01", "42"])
def test_valor_fora_da_faixa_reprova(valor: str) -> None:
    [problema] = verificar([_reg(date(2024, 1, 1), valor)], HOJE, FAIXAS)
    assert "fora da faixa" in problema


@pytest.mark.parametrize("valor", ["-3", "5"])
def test_limites_da_faixa_sao_inclusivos(valor: str) -> None:
    assert verificar([_reg(date(2024, 1, 1), valor)], HOJE, FAIXAS) == []


def test_serie_do_catalogo_sem_registros_reprova() -> None:
    [problema] = verificar([], HOJE, FAIXAS)
    assert "nenhum registro" in problema


def test_exigir_qualidade_levanta_erro_com_todos_os_problemas() -> None:
    registros = [_reg(date(2027, 1, 1), "99")]  # futuro E fora da faixa

    with pytest.raises(ErroQualidade) as erro:
        exigir_qualidade(registros, HOJE, FAIXAS)

    assert len(erro.value.problemas) == 2
