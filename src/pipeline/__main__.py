"""Ingestão manual de todas as séries no bronze.

Uso:  python -m pipeline

Na Fase 3 isto vira um flow do Prefect com carga incremental; por enquanto
busca o histórico inteiro desde DATA_INICIO.
"""

from __future__ import annotations

import logging
import sys
from datetime import date
from uuid import uuid4

from pipeline.bronze import gravar_bronze
from pipeline.config import SERIES, carregar_settings
from pipeline.db import aplicar_migrations, conectar
from pipeline.log import configurar_logging
from pipeline.sgs_client import buscar_janela, criar_sessao, gerar_janelas

logger = logging.getLogger("pipeline")


def main() -> int:
    settings = carregar_settings()
    configurar_logging(settings.log_level)
    run_id = uuid4()
    logger.info("Ingestão bronze iniciada | run_id=%s", run_id)

    sessao = criar_sessao()
    total_novas = 0
    with conectar(settings) as conn:
        aplicar_migrations(conn)
        for serie in SERIES:
            novas = 0
            for inicio, fim in gerar_janelas(settings.data_inicio, date.today()):
                resposta = buscar_janela(sessao, serie.codigo, inicio, fim)
                novas += gravar_bronze(conn, resposta, run_id)
            conn.commit()  # uma transação por série: falha numa não perde as outras
            logger.info("Série %d (%s): %d linhas novas no bronze", serie.codigo, serie.nome, novas)
            total_novas += novas

    logger.info("Ingestão concluída | run_id=%s | linhas novas=%d", run_id, total_novas)
    return 0


if __name__ == "__main__":
    sys.exit(main())
