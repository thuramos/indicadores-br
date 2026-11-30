"""Fixtures compartilhadas."""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
import pytest

from pipeline.config import carregar_settings
from pipeline.db import aplicar_migrations, conectar


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    """Conexão com o Postgres do docker compose.

    Tudo que o teste escreve é desfeito com ROLLBACK no final: o banco fica limpo.
    Se o banco não estiver no ar, o teste é PULADO (não falha).
    """
    try:
        conexao = conectar(carregar_settings())
    except (psycopg.OperationalError, RuntimeError) as erro:
        pytest.skip(f"Postgres indisponível ({erro}). Rode: docker compose up -d db")
    aplicar_migrations(conexao)
    try:
        yield conexao
    finally:
        conexao.rollback()
        conexao.close()
