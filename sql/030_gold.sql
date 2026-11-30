-- Modelo dimensional (star schema): uma fato no centro, dimensões em volta.

-- Dimensão indicador: o "quê". Uma linha por série do catálogo.
CREATE TABLE IF NOT EXISTS gold.dim_indicador (
    indicador_sk   SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,  -- chave substituta (interna)
    serie_codigo   INTEGER  NOT NULL UNIQUE,                           -- chave natural (da fonte)
    nome           TEXT     NOT NULL,
    unidade        TEXT     NOT NULL,
    periodicidade  TEXT     NOT NULL,
    fonte          TEXT     NOT NULL DEFAULT 'BCB/SGS'
);

-- Dimensão tempo: o "quando". Uma linha por dia do calendário, com atributos prontos para filtrar.
CREATE TABLE IF NOT EXISTS gold.dim_tempo (
    data_sk          INTEGER  PRIMARY KEY,   -- AAAAMMDD, ex.: 20240131 (legível e ordenável)
    data             DATE     NOT NULL UNIQUE,
    ano              SMALLINT NOT NULL,
    semestre         SMALLINT NOT NULL,
    trimestre        SMALLINT NOT NULL,
    mes              SMALLINT NOT NULL,
    nome_mes         TEXT     NOT NULL,
    ano_mes          TEXT     NOT NULL,      -- '2024-01', útil para agrupar no dashboard
    dia              SMALLINT NOT NULL,
    dia_semana       SMALLINT NOT NULL,      -- ISO: 1 = segunda ... 7 = domingo
    nome_dia_semana  TEXT     NOT NULL,
    fim_de_semana    BOOLEAN  NOT NULL
);

-- Fato: o número. GRÃO = um valor de um indicador em uma data.
CREATE TABLE IF NOT EXISTS gold.fato_indicador (
    data_sk        INTEGER     NOT NULL REFERENCES gold.dim_tempo (data_sk),
    indicador_sk   SMALLINT    NOT NULL REFERENCES gold.dim_indicador (indicador_sk),
    valor          NUMERIC     NOT NULL,
    atualizado_em  TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (indicador_sk, data_sk)
);
