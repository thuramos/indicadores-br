"""Execução manual do pipeline completo: API -> bronze -> silver -> gold.

Uso:  python -m pipeline

Na Fase 3 isto vira um flow do Prefect com carga incremental; por enquanto
busca o histórico inteiro desde DATA_INICIO.
"""

from __future__ import annotations

import logging
import sys
from datetime import date
from uuid import uuid4

from pipeline.config import carregar_settings
from pipeline.db import aplicar_migrations, conectar
from pipeline.etapas import etapa_bronze, etapa_gold, etapa_silver
from pipeline.log import configurar_logging
from pipeline.sgs_client import criar_sessao

logger = logging.getLogger("pipeline")


def main() -> int:
    settings = carregar_settings()
    configurar_logging(settings.log_level)
    run_id = uuid4()
    hoje = date.today()  # uma data só para a rodada inteira (evita virar o dia no meio)
    logger.info("Pipeline iniciado | run_id=%s", run_id)

    with conectar(settings) as conn:
        aplicar_migrations(conn)
        novas_bronze = etapa_bronze(conn, criar_sessao(), settings, run_id, hoje)
        alteradas_silver = etapa_silver(conn, hoje)
        alteracoes_gold = etapa_gold(conn)

    logger.info(
        "Pipeline concluído | run_id=%s | bronze novas=%d | silver alteradas=%d | gold=%s",
        run_id, novas_bronze, alteradas_silver, alteracoes_gold,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
