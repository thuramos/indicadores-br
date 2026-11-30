"""Integração silver/gold: precisa do Postgres. Tudo é desfeito com ROLLBACK no final."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest

from pipeline.bronze import gravar_bronze
from pipeline.config import SERIES
from pipeline.gold import construir_gold
from pipeline.sgs_client import RespostaSGS
from pipeline.silver import RegistroSilver, gravar_silver

pytestmark = pytest.mark.integration

SERIE_TESTE = 999_999


def _bronze_id(conn: psycopg.Connection) -> int:
    """Cria uma linha no bronze (o silver exige bronze_id válido) e devolve o id."""
    registros = [{"data": "01/01/2024", "valor": "0.42"}]
    corpo = json.dumps(registros).encode()
    resposta = RespostaSGS(
        SERIE_TESTE, date(2024, 1, 1), date(2024, 1, 31), "https://teste", 200, corpo, registros
    )
    gravar_bronze(conn, resposta, uuid4())
    linha = conn.execute(
        "SELECT id FROM bronze.sgs_raw WHERE serie_codigo = %s", (SERIE_TESTE,)
    ).fetchone()
    assert linha is not None
    return linha[0]


def _valor_silver(conn: psycopg.Connection) -> Decimal:
    linha = conn.execute(
        "SELECT valor FROM silver.indicador_valor WHERE serie_codigo = %s", (SERIE_TESTE,)
    ).fetchone()
    assert linha is not None
    return linha[0]


def test_silver_gravar_duas_vezes_nao_altera_nada(conn: psycopg.Connection) -> None:
    registro = RegistroSilver(SERIE_TESTE, date(2024, 1, 1), Decimal("0.42"), _bronze_id(conn))

    assert gravar_silver(conn, [registro]) == 1
    assert gravar_silver(conn, [registro]) == 0  # idempotente


def test_silver_valor_revisado_substitui_o_antigo(conn: psycopg.Connection) -> None:
    bronze_id = _bronze_id(conn)
    gravar_silver(conn, [RegistroSilver(SERIE_TESTE, date(2024, 1, 1), Decimal("0.42"), bronze_id)])

    alteradas = gravar_silver(
        conn, [RegistroSilver(SERIE_TESTE, date(2024, 1, 1), Decimal("0.43"), bronze_id)]
    )

    assert alteradas == 1
    assert _valor_silver(conn) == Decimal("0.43")


def test_gold_construir_duas_vezes_nao_altera_nada(conn: psycopg.Connection) -> None:
    construir_gold(conn, SERIES)

    segunda = construir_gold(conn, SERIES)

    assert segunda == {"dim_indicador": 0, "dim_tempo": 0, "fato_indicador": 0}


def test_gold_fato_tem_uma_linha_por_valor_do_silver(conn: psycopg.Connection) -> None:
    construir_gold(conn, SERIES)

    codigos = [s.codigo for s in SERIES]
    [(n_silver,)] = conn.execute(
        "SELECT count(*) FROM silver.indicador_valor WHERE serie_codigo = ANY(%s)", (codigos,)
    ).fetchall()
    [(n_fato,)] = conn.execute("SELECT count(*) FROM gold.fato_indicador").fetchall()

    assert n_fato == n_silver  # nenhum valor perdido no JOIN com as dimensões
