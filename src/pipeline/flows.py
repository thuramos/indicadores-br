"""Orquestração com Prefect: o pipeline como um flow de tasks.

flow  = o pipeline inteiro (aparece na UI com histórico, duração, status e logs)
task  = uma etapa (tem retry próprio e aparece separada na UI)

As tasks são embrulhos finos sobre pipeline.etapas: a lógica não depende do Prefect.
"""

from __future__ import annotations

import logging
from datetime import date
from uuid import UUID, uuid4

from prefect import flow, task
from prefect.cache_policies import NO_CACHE
from prefect.runtime import flow_run

from pipeline.config import SERIES, Serie, carregar_settings
from pipeline.db import aplicar_migrations, conectar
from pipeline.etapas import etapa_bronze_serie, etapa_gold, etapa_silver
from pipeline.incremental import calcular_inicio, ultimas_datas
from pipeline.log import configurar_logging
from pipeline.sgs_client import criar_sessao

logger = logging.getLogger("pipeline.flows")

# Tasks com efeito colateral (gravam no banco) NUNCA devem ser cacheadas:
# um cache faria o Prefect "pular" a gravação achando que já sabe o resultado.
_SEM_CACHE = {"cache_policy": NO_CACHE}


@task(
    task_run_name="bronze-{serie.codigo}",
    retries=2,                 # 2ª camada de retry: a task inteira, minutos depois
    retry_delay_seconds=60,    # (a 1ª camada é o retry HTTP da sessão, em segundos)
    **_SEM_CACHE,
)
def ingerir_serie(serie: Serie, inicio: date, fim: date, run_id: UUID) -> int:
    # Cada task abre a própria conexão e sessão: tasks rodam em threads paralelas,
    # e conexão/sessão compartilhadas entre threads são fonte clássica de bug.
    with conectar(carregar_settings()) as conn:
        return etapa_bronze_serie(conn, criar_sessao(), serie, inicio, fim, run_id)


@task(**_SEM_CACHE)  # sem retry: se a qualidade reprova, tentar de novo dá o mesmo resultado
def transformar_silver(hoje: date) -> int:
    with conectar(carregar_settings()) as conn:
        return etapa_silver(conn, hoje)


@task(**_SEM_CACHE)
def transformar_gold() -> dict[str, int]:
    with conectar(carregar_settings()) as conn:
        return etapa_gold(conn)


def _run_id() -> UUID:
    """O id da execução no Prefect vira o run_id do bronze: dá para ir da linha
    no banco até a execução na UI. Fora do Prefect (testes), gera um novo."""
    return UUID(flow_run.id) if flow_run.id else uuid4()


@flow(name="indicadores-br", timeout_seconds=30 * 60)
def pipeline_indicadores(carga_completa: bool = False) -> dict[str, object]:
    """API -> bronze -> silver -> gold.

    carga_completa=False (padrão): incremental, a partir da watermark de cada série.
    carga_completa=True: backfill desde DATA_INICIO (ex.: depois de mudar DATA_INICIO).
    """
    settings = carregar_settings()
    configurar_logging(settings.log_level)
    hoje = date.today()  # uma data só para a rodada inteira
    run_id = _run_id()

    with conectar(settings) as conn:
        aplicar_migrations(conn)
        watermarks = {} if carga_completa else ultimas_datas(conn)

    # .submit() dispara as séries EM PARALELO (são independentes entre si).
    futuros = []
    for serie in SERIES:
        inicio = calcular_inicio(watermarks.get(serie.codigo), settings.data_inicio)
        logger.info(
            "Série %d: watermark=%s -> buscar de %s a %s",
            serie.codigo, watermarks.get(serie.codigo), inicio, hoje,
        )
        futuros.append(ingerir_serie.submit(serie, inicio, hoje, run_id))

    # .result() espera cada uma; se alguma falhou (após os retries), levanta o erro
    # aqui e o flow para ANTES do silver: não transformamos dado incompleto.
    novas_bronze = sum(f.result() for f in futuros)

    alteradas_silver = transformar_silver(hoje)
    alteracoes_gold = transformar_gold()

    resumo: dict[str, object] = {
        "run_id": str(run_id),
        "carga_completa": carga_completa,
        "bronze_novas": novas_bronze,
        "silver_alteradas": alteradas_silver,
        "gold": alteracoes_gold,
    }
    logger.info("Pipeline concluído: %s", resumo)
    return resumo
