"""Conexão com o Postgres e aplicação do DDL em sql/."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import psycopg

from pipeline.config import Settings

logger = logging.getLogger(__name__)

PASTA_SQL = Path(os.getenv("SQL_DIR", Path(__file__).resolve().parents[2] / "sql"))


def conectar(settings: Settings) -> psycopg.Connection:
    return psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password,
        connect_timeout=5,
    )


def aplicar_migrations(conn: psycopg.Connection, pasta: Path = PASTA_SQL) -> list[str]:
    """Executa os .sql em ordem alfabética (001_, 010_, ...).

    Todo o DDL usa IF NOT EXISTS, então rodar isto N vezes é seguro (idempotente).
    """
    arquivos = sorted(pasta.glob("*.sql"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum .sql encontrado em {pasta}")
    for arquivo in arquivos:
        conn.execute(arquivo.read_text(encoding="utf-8"))
        logger.debug("DDL aplicado: %s", arquivo.name)
    conn.commit()
    logger.info("Migrations aplicadas: %d arquivos", len(arquivos))
    return [a.name for a in arquivos]
