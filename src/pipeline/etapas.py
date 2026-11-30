"""As etapas do pipeline. Cada uma cuida da própria transação (commit).

Não sabem nada de Prefect: o flows.py só as embrulha em tasks. Assim a lógica
continua testável e executável sem orquestrador.
"""

from __future__ import annotations

import logging
from datetime import date
from uuid import UUID

import psycopg
import requests

from pipeline.bronze import gravar_bronze
from pipeline.config import SERIES, Serie
from pipeline.gold import construir_gold
from pipeline.qualidade import exigir_qualidade
from pipeline.sgs_client import buscar_periodo, gerar_janelas
from pipeline.silver import consolidar, gravar_silver, ler_bronze

logger = logging.getLogger(__name__)


def etapa_bronze_serie(
    conn: psycopg.Connection,
    sessao: requests.Session,
    serie: Serie,
    inicio: date,
    fim: date,
    run_id: UUID,
) -> int:
    """API -> bronze para UMA série no período [inicio, fim]. Um commit no final."""
    novas = 0
    for ini, f in gerar_janelas(inicio, fim):
        for resposta in buscar_periodo(sessao, serie.codigo, ini, f):
            novas += gravar_bronze(conn, resposta, run_id)
    conn.commit()
    logger.info(
        "Bronze | série %d (%s) | %s a %s | %d linhas novas",
        serie.codigo, serie.nome, inicio, fim, novas,
    )
    return novas


def etapa_silver(conn: psycopg.Connection, hoje: date) -> int:
    """Bronze -> silver. Se a qualidade reprovar, levanta ErroQualidade e NADA é gravado."""
    registros = consolidar(ler_bronze(conn))
    exigir_qualidade(registros, hoje, {s.codigo: s.faixa for s in SERIES})
    alteradas = gravar_silver(conn, registros)
    conn.commit()
    return alteradas


def etapa_gold(conn: psycopg.Connection) -> dict[str, int]:
    """Silver -> gold, numa transação só (tudo ou nada)."""
    alteracoes = construir_gold(conn, SERIES)
    conn.commit()
    return alteracoes
