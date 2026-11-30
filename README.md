# indicadores-br

Pipeline de dados com Selic, IPCA e dólar, puxados da API do Banco Central desde 2010.
Os dados passam por bronze, silver e gold no Postgres, o Prefect roda a carga incremental
todo dia às 20h e um dashboard em Streamlit mostra o resultado.

Para subir tudo: `docker compose up -d --build`.

## Problema

Os dados do BCB são públicos, mas não dá para usar direto. Selic e dólar são diários, o IPCA
é mensal, as datas vêm como texto (`dd/mm/aaaa`) e a API só aceita consultas de até 10 anos.
Além disso, o IPCA "acumulado em 12 meses" que aparece no jornal não vem pronto: é preciso
compor as 12 taxas mensais.

Quis montar uma base que se atualizasse sozinha e respondesse três perguntas:

1. Quando a inflação disparou, quanto e com que rapidez a Selic subiu?
2. Em quais períodos o juro real ficou negativo?
3. Selic e dólar andam juntos?

## Arquitetura

```mermaid
flowchart LR
    API["API SGS / BCB<br/>Selic 432 · IPCA 433 · Dólar 1"]

    subgraph Prefect["Prefect · todo dia às 20h"]
        direction LR
        ING["Ingestão<br/>uma task por série"]
        QA{"Checagens de<br/>qualidade"}
        TRF["Transformação"]
    end

    subgraph PG["Postgres"]
        direction LR
        B[("bronze.sgs_raw<br/>JSON bruto")]
        S[("silver.indicador_valor")]
        G[("gold<br/>fato + dimensões")]
        V["vw_indicadores_mensais"]
    end

    DASH["Dashboard Streamlit"]

    API --> ING --> B --> QA
    QA -- "ok" --> S --> TRF --> G --> V --> DASH
    QA -. "falhou" .-> X["pipeline para"]
```

- **bronze**: a resposta da API como veio, em JSONB. Só recebe inserts; um hash do conteúdo
  impede gravar a mesma resposta duas vezes.
- **silver**: uma linha por série e data, com data e valor tipados. Quando uma data aparece em
  mais de uma carga, fica o valor mais recente.
- **gold**: esquema estrela com `fato_indicador`, `dim_indicador` e `dim_tempo`.
- **vw_indicadores_mensais**: view mensal com IPCA 12 meses, juro real e dólar médio. É ela
  que o dashboard lê.

```
src/pipeline/   código do pipeline (cliente da API, camadas, qualidade, flow do Prefect)
sql/            migrations numeradas
dashboard/      analises.py (cálculos, testados) e app.py (interface)
tests/          testes unitários e de integração
```

## Como rodar

Precisa só de Docker.

```bash
cp .env.example .env    # no Windows: copy .env.example .env
# troque o DB_PASSWORD no .env
docker compose up -d --build
```

Na primeira subida o pipeline faz a carga completa e depois fica esperando o horário agendado.

- Dashboard: http://localhost:8501
- Prefect: http://localhost:4200
- Postgres: `localhost:5434`

Se alguma dessas portas já estiver em uso, dá para trocar no `.env` (`DASHBOARD_PORT`,
`PREFECT_PORT`, `DB_PORT`).

Para rodar o pipeline na hora, sem esperar a agenda:

```bash
docker compose exec pipeline python -m pipeline              # incremental
docker compose exec pipeline python -m pipeline --completa   # desde DATA_INICIO
```

### Sem Docker (desenvolvimento)

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/Mac: source .venv/bin/activate
pip install -e ".[dashboard,dev]"

docker compose up -d db         # o banco continua no Docker
python -m pipeline
streamlit run dashboard/app.py
pytest
```

Os testes de integração usam o Postgres do compose e desfazem tudo o que gravam no final. Se o
banco não estiver de pé, eles são pulados.

## Decisões de design

**Guardar o JSON bruto na bronze.** Se eu errar uma regra de transformação, reprocesso a partir
da bronze sem chamar a API de novo. Gravar direto numa tabela tipada seria mais simples, mas
perderia essa possibilidade.

**Idempotência.** Rodar o pipeline duas vezes não pode duplicar nem reescrever nada. Na bronze,
isso vem da constraint `UNIQUE` no hash com `ON CONFLICT DO NOTHING`. Na silver e no gold, o
UPSERT só atualiza quando o valor mudou (`WHERE ... IS DISTINCT FROM`). Há testes que rodam cada
etapa duas vezes e esperam 0 linhas alteradas na segunda.

**`NUMERIC` em vez de `float`.** São taxas que entram em contas compostas, e erro de
arredondamento de ponto flutuante se acumula.

**Checar qualidade antes de gravar a silver.** Verifico datas no futuro, datas duplicadas,
valores fora de uma faixa plausível para cada série e séries vazias. Se algo falha, o pipeline
para e a silver não é alterada. Checar depois de gravar significaria que o dado ruim já poderia
ter chegado ao dashboard.

**Carga incremental com 90 dias de margem.** Cada série recomeça da última data que já está na
silver, menos 90 dias, porque o BCB às vezes revisa valores recentes. Como tudo é idempotente,
reler esses dias não tem efeito colateral.

**Regras de negócio numa view.** O IPCA 12 meses e o juro real ficam em SQL, não no dashboard,
para qualquer consumidor ver o mesmo número. Duas coisas que precisei acertar:
- o acumulado é `exp(sum(ln(1 + x)))`, porque o SQL não tem uma função de produto;
- a janela é `RANGE INTERVAL '11 months'` e não `ROWS 11`. Se faltar um mês, `ROWS` pegaria o
  mês errado sem avisar. Com `RANGE`, o valor fica nulo.

**Prefect em vez de Airflow ou cron.** Para três séries diárias, o Airflow seria infraestrutura
demais. O cron não teria retry, histórico nem interface. No Prefect cada série é uma task com 2
retries, as três rodam em paralelo, e o id da execução fica gravado na bronze.

**Uma imagem Docker para pipeline e dashboard.** Muda só o comando de cada serviço. As
dependências são instaladas antes de copiar o código, então mudar o código não reinstala tudo
no build.

## Resultados

Dados de 2010-01-01 a 2026-11-30: 6.178 registros de Selic, 4.246 de dólar (só dias úteis)
e 202 de IPCA (jan/2010 a out/2026).

1. O IPCA 12 meses chegou a 12,13% em abril de 2022, com a Selic em 11,75%. Quatro meses
   depois a Selic estava em 13,75% e ficou nesse nível pelo resto do ano seguinte.
2. O juro real ficou negativo em 20 meses: de julho de 2020 a janeiro de 2022, e de novo em
   abril de 2022. Em outubro de 2026 estava em 8,72%.
3. A correlação entre Selic e dólar deu 0,02, ou seja, nenhuma relação linear entre os níveis.
   No gráfico dá para ver que o dólar mudou de patamar ao longo dos anos por outros motivos.
   Isso não quer dizer que o juro não afeta o câmbio; para testar isso eu teria que olhar
   variações, defasagens e outros fatores.

Depois da carga completa, rodei o pipeline de novo pelo Prefect: 0 linhas alteradas na silver
e no gold.

## Aprendizados

**A API devolvia 304 sem conteúdo.** Para alguns intervalos de datas, o BCB respondia
`304 Not Modified` com corpo vazio, mesmo numa requisição nova. Como 304 não é erro, o
`raise_for_status()` não acusava nada e o código quebrava ao ler o JSON. Passei a tratar cada
status explicitamente e, no caso do 304, a dividir a janela ao meio até a consulta funcionar.

**Tirei uma conclusão errada com números certos.** A primeira versão da pergunta 1 comparava
o pico do IPCA, em 2022, com o pico da Selic, que foi em outro ciclo, anos depois. Os dois
números estavam corretos, mas a comparação não fazia sentido. Troquei por "Selic no pico da
inflação" contra "máximo da Selic nos 12 meses seguintes".

**Nem todo teste que falha aponta um bug no código.** Duas vezes o erro estava na expectativa
que eu escrevi no teste (o ponto médio entre duas datas e o número de chamadas numa recursão).
Entender a falha antes de mexer no código me poupou de introduzir um bug.

**O Prefect só agenda com servidor.** Sem `PREFECT_API_URL` configurado, o Prefect sobe um
servidor temporário que executa o flow mas não guarda agenda. Por isso o compose tem um
serviço `prefect-server`.

## Fonte

[SGS, Banco Central do Brasil](https://www3.bcb.gov.br/sgspub/).
