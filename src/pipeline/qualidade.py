"""Checagens de qualidade de dados, rodadas ANTES de gravar no silver (quality gate).

Se alguma falhar, o pipeline para: melhor não atualizar nada do que publicar dado errado
no dashboard. Cada checagem é uma função pura que devolve uma lista de problemas
(lista vazia = passou), o que torna fácil testar e adicionar novas.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal

from pipeline.silver import RegistroSilver

logger = logging.getLogger(__name__)

Faixas = Mapping[int, tuple[Decimal, Decimal]]  # serie_codigo -> (mínimo, máximo)


class ErroQualidade(Exception):
    """Os dados não passaram nas checagens de qualidade."""

    def __init__(self, problemas: list[str]) -> None:
        self.problemas = problemas
        super().__init__(f"{len(problemas)} problema(s) de qualidade; primeiro: {problemas[0]}")


def checar_datas_futuras(registros: list[RegistroSilver], hoje: date) -> list[str]:
    return [
        f"Série {r.serie_codigo}: data no futuro {r.data} (hoje é {hoje})"
        for r in registros
        if r.data > hoje
    ]


def checar_duplicatas(registros: list[RegistroSilver]) -> list[str]:
    contagem = Counter((r.serie_codigo, r.data) for r in registros)
    return [
        f"Série {serie}: data {data} aparece {n} vezes"
        for (serie, data), n in contagem.items()
        if n > 1
    ]


def checar_faixas(registros: list[RegistroSilver], faixas: Faixas) -> list[str]:
    problemas = []
    for r in registros:
        if r.serie_codigo not in faixas:
            continue  # série sem faixa definida: não há o que comparar
        minimo, maximo = faixas[r.serie_codigo]
        if not minimo <= r.valor <= maximo:
            problemas.append(
                f"Série {r.serie_codigo}: valor {r.valor} em {r.data} "
                f"fora da faixa [{minimo}, {maximo}]"
            )
    return problemas


def checar_series_vazias(registros: list[RegistroSilver], esperadas: Iterable[int]) -> list[str]:
    presentes = {r.serie_codigo for r in registros}
    return [f"Série {codigo}: nenhum registro" for codigo in esperadas if codigo not in presentes]


def verificar(registros: list[RegistroSilver], hoje: date, faixas: Faixas) -> list[str]:
    """Roda todas as checagens e devolve a lista consolidada de problemas."""
    return [
        *checar_datas_futuras(registros, hoje),
        *checar_duplicatas(registros),
        *checar_faixas(registros, faixas),
        *checar_series_vazias(registros, faixas.keys()),
    ]


def exigir_qualidade(registros: list[RegistroSilver], hoje: date, faixas: Faixas) -> None:
    """Levanta ErroQualidade se houver qualquer problema; loga cada um antes."""
    problemas = verificar(registros, hoje, faixas)
    if problemas:
        for problema in problemas[:20]:  # não inunda o log se forem milhares
            logger.error("Qualidade: %s", problema)
        raise ErroQualidade(problemas)
    logger.info("Qualidade: %d registros aprovados em todas as checagens", len(registros))
