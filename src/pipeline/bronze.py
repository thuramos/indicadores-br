"""Gravação no bronze: a resposta da API, sem transformação, + metadados de ingestão."""

from __future__ import annotations

import logging
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from pipeline.sgs_client import RespostaSGS

logger = logging.getLogger(__name__)


def gravar_bronze(conn: psycopg.Connection, resposta: RespostaSGS, run_id: UUID) -> bool:
    """Insere a resposta em bronze.sgs_raw.

    Retorna True se inseriu uma linha nova; False se o conteúdo já existia
    (rodada repetida) ou se a janela veio vazia.

    NÃO faz commit: quem chama decide o tamanho da transação.
    """
    if not resposta.registros:
        logger.info(
            "SGS %d | %s a %s | janela vazia, nada a gravar",
            resposta.serie_codigo, resposta.data_inicial, resposta.data_final,
        )
        return False

    params = {
        "serie_codigo": resposta.serie_codigo,
        "data_inicial": resposta.data_inicial,
        "data_final": resposta.data_final,
        "url": resposta.url,
        "status_http": resposta.status_http,
        "payload": Jsonb(resposta.registros),  # diz ao psycopg: "mande isto como JSONB"
        "payload_sha256": resposta.sha256,
        "run_id": run_id,
    }
    with conn.cursor() as cur:
        cur.execute(_SQL_INSERT, params)
        inseriu = cur.rowcount == 1  # 1 = linha nova; 0 = ON CONFLICT pulou

    if not inseriu:
        logger.debug(
            "SGS %d | %s a %s | conteúdo idêntico já existe no bronze, pulando",
            resposta.serie_codigo, resposta.data_inicial, resposta.data_final,
        )
    return inseriu


# Placeholders %(nome)s: o psycopg envia os valores SEPARADOS do SQL.
# Isso evita SQL injection e cuida dos tipos (date, UUID, JSONB) sozinho.
_SQL_INSERT = """
    INSERT INTO bronze.sgs_raw (
        serie_codigo, data_inicial, data_final, url, status_http,
        payload, payload_sha256, run_id
    ) VALUES (
        %(serie_codigo)s, %(data_inicial)s, %(data_final)s, %(url)s, %(status_http)s,
        %(payload)s, %(payload_sha256)s, %(run_id)s
    )
    ON CONFLICT ON CONSTRAINT uq_sgs_raw_conteudo DO NOTHING
"""
