"""Ponto de entrada do pipeline.

    python -m pipeline              # roda UMA vez, incremental
    python -m pipeline --completa   # roda uma vez buscando o histórico inteiro (backfill)
    python -m pipeline --servir     # fica no ar e roda todo dia no horário agendado
"""

from __future__ import annotations

import argparse
import sys

from prefect.schedules import Cron

from pipeline.flows import pipeline_indicadores

# Todo dia às 20h de Brasília: depois da PTAX do dia (dólar) ser publicada.
AGENDA = Cron("0 20 * * *", timezone="America/Sao_Paulo")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline", description=__doc__)
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--completa", action="store_true", help="carga completa (backfill)")
    modo.add_argument("--servir", action="store_true", help="agendar execução diária")
    args = parser.parse_args(argv)

    if args.servir:
        # serve() registra o deployment no servidor Prefect e fica escutando:
        # na hora agendada, executa o flow neste mesmo processo.
        pipeline_indicadores.serve(name="diario", schedules=[AGENDA])
    else:
        pipeline_indicadores(carga_completa=args.completa)
    return 0


if __name__ == "__main__":
    sys.exit(main())
