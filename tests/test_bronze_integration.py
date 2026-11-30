"""Testes de integração do bronze: precisam do Postgres (docker compose up -d db)."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from uuid import uuid4

import psycopg
import pytest

from pipeline.bronze import gravar_bronze
from pipeline.sgs_client import RespostaSGS

pytestmark = pytest.mark.integration

SERIE_TESTE = 999_999  # código que não existe no SGS, para não misturar com dado real


def _resposta(registros: list[dict[str, str]]) -> RespostaSGS:
    corpo = json.dumps(registros).encode()
    return RespostaSGS(
        serie_codigo=SERIE_TESTE,
        data_inicial=date(2024, 1, 1),
        data_final=date(2024, 3, 31),
        url="https://teste/local",
        status_http=200,
        corpo=corpo,
        registros=registros,
    )


def _contar(conn: psycopg.Connection) -> int:
    linha = conn.execute(
        "SELECT count(*) FROM bronze.sgs_raw WHERE serie_codigo = %s", (SERIE_TESTE,)
    ).fetchone()
    assert linha is not None
    return linha[0]


def test_gravar_duas_vezes_o_mesmo_conteudo_nao_duplica(conn: psycopg.Connection) -> None:
    resposta = _resposta([{"data": "01/01/2024", "valor": "0.42"}])

    assert gravar_bronze(conn, resposta, uuid4()) is True
    assert gravar_bronze(conn, resposta, uuid4()) is False  # segunda rodada: nada novo
    assert _contar(conn) == 1


def test_valor_revisado_pela_fonte_entra_como_nova_versao(conn: psycopg.Connection) -> None:
    original = _resposta([{"data": "01/01/2024", "valor": "0.42"}])
    revisado = _resposta([{"data": "01/01/2024", "valor": "0.43"}])

    assert gravar_bronze(conn, original, uuid4()) is True
    assert gravar_bronze(conn, revisado, uuid4()) is True
    assert _contar(conn) == 2


def test_janela_vazia_nao_grava(conn: psycopg.Connection) -> None:
    assert gravar_bronze(conn, _resposta([]), uuid4()) is False
    assert _contar(conn) == 0


def test_payload_e_hash_sao_gravados_sem_transformacao(conn: psycopg.Connection) -> None:
    registros = [{"data": "01/02/2024", "valor": "0.83"}]
    resposta = _resposta(registros)

    gravar_bronze(conn, resposta, uuid4())

    linha = conn.execute(
        "SELECT payload, payload_sha256 FROM bronze.sgs_raw WHERE serie_codigo = %s",
        (SERIE_TESTE,),
    ).fetchone()
    assert linha is not None
    payload, sha = linha
    assert payload == registros  # valor continua string "0.83", não virou número
    assert sha == hashlib.sha256(resposta.corpo).hexdigest()
