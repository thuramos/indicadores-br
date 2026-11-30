"""As três etapas do pipeline. Cada uma cuida da própria transação (commit).

Na Fase 3 cada função vira uma task do Prefect, sem mudar a lógica.
"""

from __future__ import annotations

import logging
from datetime import date
from uuid import UUID

import psycopg
import requests

from pipeline.bronze import gravar_bronze
from pipeline.config import SERIES, Settings
from pipeline.gold import construir_gold
from pipeline.qualidade import exigir_qualidade
from pipeline.sgs_client import buscar_janela, gerar_janelas
from pipeline.silver import consolidar, gravar_silver, ler_bronze

logger = logging.getLogger(__name__)


def etapa_bronze(
    conn: psycopg.Connection, sessao: requests.Session, settings: Settings, run_id: UUID, hoje: date
) -> int:
    """API -> bronze. Um commit por série: falha numa não perde as outras."""
    total = 0
    for serie in SERIES:
        novas = 0
        for inicio, fim in gerar_janelas(settings.data_inicio, hoje):
            resposta = buscar_janela(sessao, serie.codigo, inicio, fim)
            novas += gravar_bronze(conn, resposta, run_id)
        conn.commit()
        logger.info("Bronze | série %d (%s): %d linhas novas", serie.codigo, serie.nome, novas)
        total += novas
    return total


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
