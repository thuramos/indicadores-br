"""Bronze -> silver: tipar, deduplicar (versão mais recente vence) e gravar.

Organização do módulo:
  - funções PURAS (parsear_data, parsear_valor, consolidar): sem banco, testadas em
    tests/test_silver.py em milissegundos;
  - funções de I/O (ler_bronze, gravar_silver): finas, só leem/escrevem.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import psycopg

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoteBronze:
    """Uma linha do bronze: uma resposta da API, com os registros ainda como texto."""

    bronze_id: int
    serie_codigo: int
    registros: list[dict[str, str]]


@dataclass(frozen=True)
class RegistroSilver:
    """Um valor tipado de uma série numa data."""

    serie_codigo: int
    data: date
    valor: Decimal
    bronze_id: int


# --------------------------------------------------------------------------- funções puras


def parsear_data(texto: str) -> date:
    """'31/01/2024' -> date(2024, 1, 31). Formato inválido levanta ValueError."""
    return datetime.strptime(texto, "%d/%m/%Y").date()


def parsear_valor(texto: str) -> Decimal:
    """'0.42' -> Decimal('0.42'). Vazio, lixo, NaN ou infinito levantam ValueError.

    Decimal e não float: float é aproximado (0.1 + 0.2 != 0.3); Decimal guarda
    exatamente o número que a fonte publicou.
    """
    try:
        valor = Decimal(texto)
    except InvalidOperation:
        raise ValueError(f"Valor não numérico: {texto!r}") from None
    # Pegadinha: Decimal("NaN") e Decimal("Infinity") são aceitos sem erro.
    if not valor.is_finite():
        raise ValueError(f"Valor não finito: {texto!r}")
    return valor


def consolidar(lotes: Iterable[LoteBronze]) -> list[RegistroSilver]:
    """Transforma lotes do bronze em registros silver, um por (série, data).

    Quando a mesma (série, data) aparece em vários lotes (revisão da fonte ou
    janelas sobrepostas de rodadas diferentes), vence o lote mais recente,
    ou seja, o de maior bronze_id (o id é sequencial: maior = gravado depois).

    Ordenamos aqui dentro para o resultado NÃO depender da ordem de entrada.
    """
    vigentes: dict[tuple[int, date], RegistroSilver] = {}
    for lote in sorted(lotes, key=lambda lote: lote.bronze_id):
        for item in lote.registros:
            try:
                registro = RegistroSilver(
                    serie_codigo=lote.serie_codigo,
                    data=parsear_data(item["data"]),
                    valor=parsear_valor(item["valor"]),
                    bronze_id=lote.bronze_id,
                )
            except (KeyError, ValueError) as erro:
                # Contexto no erro: sem isso, achar o registro ruim entre milhares é um pesadelo.
                raise ValueError(
                    f"Registro inválido no bronze_id={lote.bronze_id} "
                    f"(série {lote.serie_codigo}): {item!r} -> {erro}"
                ) from erro
            # Lotes vêm em ordem crescente: a última escrita no dicionário é a mais recente.
            vigentes[(registro.serie_codigo, registro.data)] = registro
    return sorted(vigentes.values(), key=lambda r: (r.serie_codigo, r.data))


# --------------------------------------------------------------------------- I/O


def ler_bronze(conn: psycopg.Connection) -> Iterator[LoteBronze]:
    """Lê todas as respostas do bronze. O psycopg já devolve o JSONB como list/dict."""
    with conn.cursor() as cur:
        cur.execute("SELECT id, serie_codigo, payload FROM bronze.sgs_raw")
        for bronze_id, serie_codigo, payload in cur:
            yield LoteBronze(bronze_id, serie_codigo, payload)


_SQL_UPSERT = """
    INSERT INTO silver.indicador_valor (serie_codigo, data, valor, bronze_id)
    VALUES (%(serie_codigo)s, %(data)s, %(valor)s, %(bronze_id)s)
    ON CONFLICT (serie_codigo, data) DO UPDATE
        SET valor = EXCLUDED.valor,
            bronze_id = EXCLUDED.bronze_id,
            atualizado_em = now()
        -- Só atualiza se o VALOR mudou. Sem este WHERE, toda rodada reescreveria
        -- todas as linhas (mesmo resultado, mas trabalho inútil e atualizado_em mentiroso).
        WHERE silver.indicador_valor.valor IS DISTINCT FROM EXCLUDED.valor
"""


def gravar_silver(conn: psycopg.Connection, registros: list[RegistroSilver]) -> int:
    """UPSERT no silver. Devolve quantas linhas foram inseridas ou alteradas.

    Rodar de novo com os mesmos registros devolve 0 (idempotente).
    NÃO faz commit: quem chama decide a transação.
    """
    if not registros:
        return 0
    params = [
        {"serie_codigo": r.serie_codigo, "data": r.data, "valor": r.valor, "bronze_id": r.bronze_id}
        for r in registros
    ]
    with conn.cursor() as cur:
        # executemany no psycopg 3 envia tudo em "pipeline" (sem ida e volta por linha)
        # e rowcount soma as linhas afetadas de todas as execuções.
        cur.executemany(_SQL_UPSERT, params)
        alteradas = cur.rowcount
    logger.info(
        "Silver: %d registros consolidados, %d inseridos/alterados", len(registros), alteradas
    )
    return alteradas
