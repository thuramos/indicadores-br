"""Testes da lógica incremental."""

from __future__ import annotations

from datetime import date

import psycopg
import pytest

from pipeline.incremental import calcular_inicio, ultimas_datas

INICIO_CONFIG = date(2010, 1, 1)


def test_sem_dados_faz_carga_completa() -> None:
    assert calcular_inicio(None, INICIO_CONFIG) == INICIO_CONFIG


def test_com_dados_volta_o_lookback_a_partir_da_watermark() -> None:
    assert calcular_inicio(date(2026, 11, 30), INICIO_CONFIG, lookback_dias=90) == date(2026, 9, 1)


def test_lookback_nunca_passa_do_inicio_configurado() -> None:
    assert calcular_inicio(date(2010, 2, 1), INICIO_CONFIG, lookback_dias=90) == INICIO_CONFIG


def test_lookback_zero_busca_a_partir_da_propria_watermark() -> None:
    assert calcular_inicio(date(2024, 5, 10), INICIO_CONFIG, lookback_dias=0) == date(2024, 5, 10)


@pytest.mark.integration
def test_ultimas_datas_le_a_maior_data_de_cada_serie(conn: psycopg.Connection) -> None:
    # Séries falsas (999998/999999) para não depender do dado real. Tudo some no rollback.
    linha = conn.execute(
        """INSERT INTO bronze.sgs_raw (serie_codigo, data_inicial, data_final, url,
                                       status_http, payload, payload_sha256, run_id)
           VALUES (999999, '2024-01-01', '2024-12-31', 'x', 200, '[]', repeat('0', 64),
                   gen_random_uuid())
           RETURNING id"""
    ).fetchone()
    assert linha is not None
    conn.execute(
        """INSERT INTO silver.indicador_valor (serie_codigo, data, valor, bronze_id) VALUES
           (999999, '2024-03-01', 5, %(b)s),
           (999999, '2024-03-04', 5, %(b)s),
           (999998, '2024-02-01', 0.8, %(b)s)""",
        {"b": linha[0]},
    )

    watermarks = ultimas_datas(conn)

    assert watermarks[999999] == date(2024, 3, 4)
    assert watermarks[999998] == date(2024, 2, 1)
