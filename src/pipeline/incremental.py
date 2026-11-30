"""Carga incremental: decidir a partir de que data buscar cada série.

Watermark (marca d'água) = a última data que já temos no silver.
Lookback = quantos dias voltar a partir dela, para capturar revisões e publicações
atrasadas da fonte. Rebuscar dado que já existe não custa nada: todas as camadas
são idempotentes.
"""

from __future__ import annotations

from datetime import date, timedelta

import psycopg

LOOKBACK_DIAS = 90  # cobre revisões recentes e o atraso de publicação do IPCA (~40 dias)


def calcular_inicio(
    ultima_data: date | None, data_inicio: date, lookback_dias: int = LOOKBACK_DIAS
) -> date:
    """Data a partir da qual buscar uma série.

    - sem dados ainda (None)       -> carga completa desde data_inicio
    - com dados                    -> ultima_data - lookback
    - nunca antes de data_inicio   (se o lookback "passar" do início configurado)
    """
    if ultima_data is None:
        return data_inicio
    return max(ultima_data - timedelta(days=lookback_dias), data_inicio)


def ultimas_datas(conn: psycopg.Connection) -> dict[int, date]:
    """Watermark de cada série: a maior data já aprovada no silver.

    Vem do silver (e não do bronze) de propósito: se a qualidade reprovou numa rodada,
    o silver não avançou, e a próxima rodada busca aquele trecho de novo.
    """
    linhas = conn.execute(
        "SELECT serie_codigo, max(data) FROM silver.indicador_valor GROUP BY serie_codigo"
    ).fetchall()
    return dict(linhas)
