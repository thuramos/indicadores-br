"""Silver -> gold: constrói o star schema (dim_indicador, dim_tempo, fato_indicador).

Aqui o trabalho é SQL puro (INSERT ... SELECT): o dado já está limpo no silver e o banco
faz joins e geração de calendário melhor do que Python.

Tudo é UPSERT: as chaves substitutas (indicador_sk) nunca mudam entre rodadas, e rodar
duas vezes resulta em zero alterações.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

import psycopg

from pipeline.config import Serie

logger = logging.getLogger(__name__)

_SQL_DIM_INDICADOR = """
    INSERT INTO gold.dim_indicador (serie_codigo, nome, unidade, periodicidade)
    VALUES (%(codigo)s, %(nome)s, %(unidade)s, %(periodicidade)s)
    ON CONFLICT (serie_codigo) DO UPDATE
        SET nome = EXCLUDED.nome,
            unidade = EXCLUDED.unidade,
            periodicidade = EXCLUDED.periodicidade
        WHERE (dim_indicador.nome, dim_indicador.unidade, dim_indicador.periodicidade)
              IS DISTINCT FROM (EXCLUDED.nome, EXCLUDED.unidade, EXCLUDED.periodicidade)
"""

# Gera um dia por linha entre a menor e a maior data do silver.
# Se o silver estiver vazio, min/max são NULL e generate_series não gera nada.
_SQL_DIM_TEMPO = """
    INSERT INTO gold.dim_tempo (
        data_sk, data, ano, semestre, trimestre, mes, nome_mes, ano_mes,
        dia, dia_semana, nome_dia_semana, fim_de_semana
    )
    SELECT
        to_char(d, 'YYYYMMDD')::int,
        d,
        extract(year FROM d),
        CASE WHEN extract(month FROM d) <= 6 THEN 1 ELSE 2 END,
        extract(quarter FROM d),
        extract(month FROM d),
        (ARRAY['janeiro','fevereiro','março','abril','maio','junho','julho',
               'agosto','setembro','outubro','novembro','dezembro'])[extract(month FROM d)],
        to_char(d, 'YYYY-MM'),
        extract(day FROM d),
        extract(isodow FROM d),
        (ARRAY['segunda','terça','quarta','quinta','sexta','sábado','domingo'])
            [extract(isodow FROM d)],
        extract(isodow FROM d) >= 6
    FROM generate_series(
        (SELECT min(data) FROM silver.indicador_valor),
        (SELECT max(data) FROM silver.indicador_valor),
        interval '1 day'
    ) AS g(ts)
    CROSS JOIN LATERAL (SELECT ts::date AS d) AS dia
    ON CONFLICT (data_sk) DO NOTHING   -- um dia do calendário nunca muda
"""

# Os JOINs trocam as chaves naturais (serie_codigo, data) pelas substitutas (_sk).
_SQL_FATO = """
    INSERT INTO gold.fato_indicador (data_sk, indicador_sk, valor)
    SELECT t.data_sk, i.indicador_sk, s.valor
    FROM silver.indicador_valor AS s
    JOIN gold.dim_indicador     AS i ON i.serie_codigo = s.serie_codigo
    JOIN gold.dim_tempo         AS t ON t.data = s.data
    ON CONFLICT (indicador_sk, data_sk) DO UPDATE
        SET valor = EXCLUDED.valor, atualizado_em = now()
        WHERE gold.fato_indicador.valor IS DISTINCT FROM EXCLUDED.valor
"""


def atualizar_dim_indicador(conn: psycopg.Connection, series: Iterable[Serie]) -> int:
    params = [
        {"codigo": s.codigo, "nome": s.nome, "unidade": s.unidade, "periodicidade": s.periodicidade}
        for s in series
    ]
    with conn.cursor() as cur:
        cur.executemany(_SQL_DIM_INDICADOR, params)
        return cur.rowcount


def atualizar_dim_tempo(conn: psycopg.Connection) -> int:
    with conn.cursor() as cur:
        cur.execute(_SQL_DIM_TEMPO)
        return cur.rowcount


def atualizar_fato(conn: psycopg.Connection) -> int:
    with conn.cursor() as cur:
        cur.execute(_SQL_FATO)
        return cur.rowcount


def construir_gold(conn: psycopg.Connection, series: Iterable[Serie]) -> dict[str, int]:
    """Atualiza dimensões e depois a fato (a fato depende das chaves das dimensões).

    NÃO faz commit: quem chama faz um commit só no final, então o dashboard nunca
    enxerga o gold pela metade (dimensões novas sem a fato, por exemplo).
    """
    alteracoes = {
        "dim_indicador": atualizar_dim_indicador(conn, series),
        "dim_tempo": atualizar_dim_tempo(conn),
        "fato_indicador": atualizar_fato(conn),
    }
    logger.info("Gold: linhas inseridas/alteradas %s", alteracoes)
    return alteracoes
