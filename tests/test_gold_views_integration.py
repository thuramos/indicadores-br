"""Testa a MATEMÁTICA da view mensal com um cenário sintético de resultado conhecido.

Os dados falsos ficam em 1990 (o pipeline real começa em 2010) e somem no rollback.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg
import pytest
from psycopg.rows import dict_row

from pipeline.config import SERIES
from pipeline.gold import atualizar_dim_indicador

pytestmark = pytest.mark.integration

ANO = 1990


def _inserir(conn: psycopg.Connection, serie: int, dia: date, valor: str) -> None:
    conn.execute(
        """INSERT INTO gold.dim_tempo (data_sk, data, ano, semestre, trimestre, mes, nome_mes,
                                       ano_mes, dia, dia_semana, nome_dia_semana, fim_de_semana)
           VALUES (%(sk)s, %(d)s, 0, 0, 0, 0, '', '', 0, 0, '', false)
           ON CONFLICT DO NOTHING""",
        {"sk": int(dia.strftime("%Y%m%d")), "d": dia},
    )
    conn.execute(
        """INSERT INTO gold.fato_indicador (data_sk, indicador_sk, valor)
           SELECT %(sk)s, indicador_sk, %(v)s FROM gold.dim_indicador WHERE serie_codigo = %(s)s""",
        {"sk": int(dia.strftime("%Y%m%d")), "v": Decimal(valor), "s": serie},
    )


@pytest.fixture
def cenario(conn: psycopg.Connection) -> psycopg.Connection:
    """IPCA 1% a.m. o ano todo; Selic 10% (mas 12% no último dia de dez.); dólar 2 e 4 em dez."""
    atualizar_dim_indicador(conn, SERIES)
    for mes in range(1, 13):
        _inserir(conn, 433, date(ANO, mes, 1), "1")
        _inserir(conn, 432, date(ANO, mes, 1), "10")
    _inserir(conn, 432, date(ANO, 12, 31), "12")
    _inserir(conn, 1, date(ANO, 12, 3), "2")
    _inserir(conn, 1, date(ANO, 12, 4), "4")
    return conn


def _linha(conn: psycopg.Connection, mes: date) -> dict[str, Decimal | None]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM gold.vw_indicadores_mensais WHERE mes = %s", (mes,))
        linha = cur.fetchone()
    assert linha is not None
    return linha


def test_ipca_12m_e_composto_e_nao_soma_simples(cenario: psycopg.Connection) -> None:
    dezembro = _linha(cenario, date(ANO, 12, 1))
    # 1,01^12 - 1 = 12,6825%  (somar daria 12%: errado)
    assert dezembro["ipca_12m"] == Decimal("12.6825")


def test_ipca_12m_fica_nulo_sem_12_meses_de_historico(cenario: psycopg.Connection) -> None:
    assert _linha(cenario, date(ANO, 11, 1))["ipca_12m"] is None


def test_selic_do_mes_e_a_do_ultimo_dia(cenario: psycopg.Connection) -> None:
    assert _linha(cenario, date(ANO, 12, 1))["selic_meta"] == Decimal("12")


def test_dolar_medio_e_juro_real(cenario: psycopg.Connection) -> None:
    dezembro = _linha(cenario, date(ANO, 12, 1))
    assert dezembro["dolar_medio"] == Decimal("3")
    # (1,12 / 1,126825 - 1) * 100 = -0,6057%: Selic abaixo da inflação = juro real negativo
    assert dezembro["juro_real"] == Decimal("-0.6057")


def test_mes_sem_dolar_fica_nulo(cenario: psycopg.Connection) -> None:
    assert _linha(cenario, date(ANO, 6, 1))["dolar_medio"] is None


def test_janela_de_12_meses_nao_e_enganada_por_mes_faltando(conn: psycopg.Connection) -> None:
    atualizar_dim_indicador(conn, SERIES)
    # 12 valores de IPCA, mas espalhados por 13 meses (falta março): não há 12m completos.
    for mes in [m for m in range(1, 14) if m != 3]:
        ano, m = (ANO, mes) if mes <= 12 else (ANO + 1, mes - 12)
        _inserir(conn, 433, date(ano, m, 1), "1")
    assert _linha(conn, date(ANO + 1, 1, 1))["ipca_12m"] is None

