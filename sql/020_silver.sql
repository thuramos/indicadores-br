-- Uma linha por (série, data): o valor VIGENTE, já tipado.
-- Se a fonte revisou um valor, aqui fica só a versão mais recente (o histórico está no bronze).
CREATE TABLE IF NOT EXISTS silver.indicador_valor (
    serie_codigo   INTEGER     NOT NULL,
    data           DATE        NOT NULL,
    valor          NUMERIC     NOT NULL,   -- NUMERIC sem precisão fixa: guarda exatamente o que veio
    bronze_id      BIGINT      NOT NULL REFERENCES bronze.sgs_raw (id),  -- linhagem: de qual resposta veio
    atualizado_em  TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (serie_codigo, data)       -- impossível ter duplicata
);
