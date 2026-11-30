-- Uma linha por RESPOSTA da API (uma janela de datas de uma série).
-- Append-only: nunca fazemos UPDATE/DELETE aqui. O bronze é o "extrato" do que a fonte disse.
CREATE TABLE IF NOT EXISTS bronze.sgs_raw (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    serie_codigo    INTEGER     NOT NULL,
    data_inicial    DATE        NOT NULL,   -- janela pedida à API
    data_final      DATE        NOT NULL,
    url             TEXT        NOT NULL,   -- URL efetivamente chamada (rastreabilidade)
    status_http     SMALLINT    NOT NULL,
    payload         JSONB       NOT NULL,   -- lista [{"data": "dd/mm/aaaa", "valor": "1.23"}], valores ainda como texto
    payload_sha256  CHAR(64)    NOT NULL,   -- hash dos bytes da resposta
    run_id          UUID        NOT NULL,   -- qual execução do pipeline trouxe isso
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Idempotência: a mesma janela com o mesmo conteúdo só entra uma vez.
    -- Se a fonte REVISAR um valor, o hash muda e a nova versão entra (histórico preservado).
    CONSTRAINT uq_sgs_raw_conteudo UNIQUE (serie_codigo, data_inicial, data_final, payload_sha256)
);

CREATE INDEX IF NOT EXISTS ix_sgs_raw_serie_ingested
    ON bronze.sgs_raw (serie_codigo, ingested_at);
