"""Configuração central do logging. Os módulos só fazem logging.getLogger(__name__)."""

import logging

FORMATO = "%(asctime)s %(levelname)-8s %(name)s | %(message)s"


def configurar_logging(nivel: str = "INFO") -> None:
    logging.basicConfig(level=nivel.upper(), format=FORMATO, force=True)
    # urllib3 loga cada retry em DEBUG; deixamos em WARNING para não poluir.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
