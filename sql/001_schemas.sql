-- Camadas da arquitetura medalhão
CREATE SCHEMA IF NOT EXISTS bronze;  -- dado bruto, exatamente como veio da fonte
CREATE SCHEMA IF NOT EXISTS silver;  -- limpo, tipado, deduplicado
CREATE SCHEMA IF NOT EXISTS gold;    -- modelo dimensional para consumo
