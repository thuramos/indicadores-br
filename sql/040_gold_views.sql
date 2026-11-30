-- Camada semântica: a DEFINIÇÃO de cada indicador derivado mora aqui, num lugar só.
-- Dashboard, notebook ou BI leem esta view e enxergam o mesmo número.
--
-- Uma linha por mês. Convenções:
--   selic_meta   = meta Selic vigente no ÚLTIMO dia com dado no mês (% a.a.)
--   ipca_mes     = variação do IPCA no mês (% a.m.)
--   ipca_12m     = IPCA acumulado em 12 meses (juros compostos), só se os 12 meses existem
--   dolar_medio  = média da PTAX de venda nos dias úteis do mês (R$/US$)
--   juro_real    = (1 + selic_meta) / (1 + ipca_12m) - 1  (aprox. ex-post, em %)
CREATE OR REPLACE VIEW gold.vw_indicadores_mensais AS
WITH base AS (
    SELECT date_trunc('month', t.data)::date AS mes, t.data, i.serie_codigo, f.valor
    FROM gold.fato_indicador f
    JOIN gold.dim_tempo      t USING (data_sk)
    JOIN gold.dim_indicador  i USING (indicador_sk)
),
mensal AS (
    SELECT
        mes,
        (array_agg(valor ORDER BY data DESC) FILTER (WHERE serie_codigo = 432))[1] AS selic_meta,
        max(valor) FILTER (WHERE serie_codigo = 433)                              AS ipca_mes,
        avg(valor) FILTER (WHERE serie_codigo = 1)                                AS dolar_medio
    FROM base
    GROUP BY mes
),
acumulado AS (
    SELECT
        *,
        -- Produto de (1 + x) nos últimos 12 meses = exp(soma de ln(1 + x)).
        -- RANGE por intervalo (e não ROWS) não se engana se faltar um mês no meio.
        CASE WHEN count(ipca_mes) OVER doze_meses = 12
             THEN (exp(sum(ln(1 + ipca_mes / 100)) OVER doze_meses) - 1) * 100
        END AS ipca_12m
    FROM mensal
    WINDOW doze_meses AS (ORDER BY mes RANGE BETWEEN INTERVAL '11 months' PRECEDING AND CURRENT ROW)
)
SELECT
    mes,
    selic_meta,
    ipca_mes,
    round(ipca_12m, 4)                                                   AS ipca_12m,
    round(dolar_medio, 4)                                                AS dolar_medio,
    round(((1 + selic_meta / 100) / (1 + ipca_12m / 100) - 1) * 100, 4)  AS juro_real
FROM acumulado;
