# indicadores-br

Pipeline de dados ponta a ponta com indicadores econômicos brasileiros do Banco Central:
**Selic, IPCA e dólar**, de 2010 até hoje, em arquitetura medalhão (bronze → silver → gold)
no Postgres, orquestrado pelo Prefect com carga incremental diária, checagens de qualidade
e um dashboard em Streamlit. Tudo sobe com um único `docker compose up`.

## O problema

Os dados do Banco Central são públicos, mas pouco práticos para análise:

- cada série vem numa periodicidade (Selic e dólar diárias, IPCA mensal) e com datas em texto
  (`dd/mm/aaaa`);
- a API limita cada consulta a 10 anos e às vezes devolve respostas inválidas;
- perguntas simples exigem cálculo: o IPCA "dos últimos 12 meses" é um **produto composto**
  de 12 taxas, não uma soma.

O projeto transforma isso numa base confiável, atualizada sozinha todo dia, e responde
três perguntas:

1. Quando a inflação disparou, quanto e com que rapidez a Selic subiu?
2. Em quais períodos o juro real (Selic descontada a inflação) ficou negativo?
3. A Selic e o dólar andam juntos?

## Arquitetura

```mermaid
flowchart LR
    API["API SGS / BCB<br/>Selic 432 · IPCA 433 · Dólar 1"]

    subgraph Prefect["Prefect · agenda diária 20h (Brasília)"]
        direction LR
        ING["Ingestão<br/>1 task por série, em paralelo<br/>janelas ≤ 10 anos · retries"]
        QA{"Portão de<br/>qualidade"}
        TRF["Transformação"]
    end

    subgraph PG["Postgres"]
        direction LR
        B[("bronze.sgs_raw<br/>JSON bruto, append-only")]
        S[("silver.indicador_valor<br/>tipado e deduplicado")]
        G[("gold · esquema estrela<br/>dim_indicador · dim_tempo<br/>fato_indicador")]
        V["gold.vw_indicadores_mensais<br/>IPCA 12m · juro real · dólar médio"]
    end

    DASH["Dashboard Streamlit"]

    API --> ING --> B --> QA
    QA -- "passou" --> S --> TRF --> G --> V --> DASH
    QA -. "falhou: para tudo,<br/>silver não é tocada" .-> X["ErroQualidade"]
```

| Camada | O que guarda | Regra principal |
|---|---|---|
| **Bronze** | a resposta da API exatamente como veio (JSONB) + metadados da execução | só insere; o hash SHA-256 do conteúdo impede duplicar a mesma resposta |
| **Silver** | uma linha por (série, data), com data e valor tipados (`NUMERIC`) | se uma data aparece em várias cargas, vence a mais recente |
| **Gold** | esquema estrela: `fato_indicador` + `dim_indicador` + `dim_tempo` | granularidade: um valor por indicador por dia, com chaves substitutas |
| **View** | `vw_indicadores_mensais`: uma linha por mês, pronta para consumo | regras de negócio (IPCA 12m, juro real) num lugar só |

### Estrutura do repositório

```
src/pipeline/
  sgs_client.py    cliente da API: janelas de 10 anos, 404/304, divisão de janela
  bronze.py        grava a resposta bruta (idempotente por hash)
  silver.py        parse + consolidação (funções puras) e UPSERT
  qualidade.py     checagens: datas futuras, duplicatas, faixas, séries vazias
  gold.py          dimensões e fato do esquema estrela
  incremental.py   watermark por série + lookback
  etapas.py        cada etapa do pipeline, com sua transação
  flows.py         flow e tasks do Prefect
  __main__.py      CLI: rodar uma vez, carga completa ou servir com agenda
sql/               migrations numeradas (schemas, bronze, silver, gold, views)
dashboard/
  analises.py      cálculos do dashboard (funções puras, testadas)
  app.py           só a interface
tests/             86 testes (unitários + integração com Postgres)
```

## Como rodar

**Pré-requisito:** Docker com Docker Compose.

```bash
cp .env.example .env        # no Windows: copy .env.example .env
# edite o .env e troque DB_PASSWORD

docker compose up -d --build
```

Na primeira subida, o pipeline faz a carga completa e depois fica aguardando a agenda
diária. Enquanto a carga não termina, o dashboard avisa que ainda não há dados.

| Serviço | Endereço |
|---|---|
| Dashboard | http://localhost:8501 |
| Prefect UI (execuções e agenda) | http://localhost:4200 |
| Postgres (DBeaver, psql) | `localhost:5434` |

Se alguma porta já estiver em uso, mude `DASHBOARD_PORT`, `PREFECT_PORT` ou `DB_PORT` no `.env`.

Comandos úteis:

```bash
docker compose logs -f pipeline                              # acompanhar o pipeline
docker compose exec pipeline python -m pipeline              # rodar agora (incremental)
docker compose exec pipeline python -m pipeline --completa   # recarregar desde DATA_INICIO
docker compose down -v                                       # derrubar e apagar os dados
```

### Desenvolvimento local e testes

Requer Python 3.12 ou mais recente.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dashboard,dev]"

docker compose up -d db          # só o banco
python -m pipeline               # roda o pipeline uma vez
streamlit run dashboard/app.py   # dashboard local

pytest                           # 86 testes
ruff check .
```

Os testes de integração usam o Postgres do compose. Cada teste roda dentro de uma transação
desfeita no final, sem deixar sujeira no banco. Se o banco estiver desligado, esses testes são
pulados e os unitários rodam normalmente.

## Decisões de design

**Bronze guarda o JSON bruto, append-only.** Se uma regra de transformação estiver errada,
dá para reprocessar a silver sem chamar a API de novo, e fica registrado o que a fonte disse
e quando. A restrição `UNIQUE` no hash do conteúdo, com `ON CONFLICT DO NOTHING`, torna a
ingestão idempotente: rodar duas vezes não duplica nada.
*Descartado:* gravar direto em tabela tipada, que perde o histórico e a capacidade de reprocessar.

**Idempotência testada explicitamente em todas as camadas.** A silver e o gold usam UPSERT com
`WHERE ... IS DISTINCT FROM`, então uma reexecução sem dados novos altera **0 linhas**, e não
apenas "reescreve igual". Há testes que rodam cada etapa duas vezes e verificam isso.

**`NUMERIC`/`Decimal` em vez de `float`.** São taxas de juros e de inflação. `float` introduz
erros de arredondamento (`0.1 + 0.2 != 0.3`) que se acumulam em cálculos compostos.

**Portão de qualidade antes de gravar a silver.** As checagens rodam sobre os registros já
consolidados: datas futuras, duplicatas, valores fora da faixa plausível de cada série e séries
vazias. Se algo falha, o pipeline para com `ErroQualidade` e a silver fica intacta.
*Descartado:* checar depois de gravar, quando o dado ruim já teria chegado ao dashboard.

**Carga incremental com watermark e lookback.** Cada série começa na sua última data na silver
menos 90 dias. O lookback captura revisões que o BCB faz em valores recentes. A idempotência
garante que reler dados já carregados não causa efeito.
*Descartado:* buscar só "de ontem para cá", que perderia revisões, e buscar tudo sempre, que
seria lento e desnecessário.

**Esquema estrela no gold.** Uma tabela fato, magra, com dimensões descritivas. A `dim_tempo`
(ano, trimestre, mês, dia da semana em português) evita repetir lógica de datas em cada consulta.

**Regras de negócio numa view SQL, e não no dashboard.** O IPCA 12 meses e o juro real ficam
em `gold.vw_indicadores_mensais`. Qualquer consumidor lê o mesmo número, e a regra tem teste
próprio. Dois detalhes importantes:
- o acumulado é composto via `exp(sum(ln(1 + x)))`, porque SQL não tem um "produto" agregado;
- a janela usa `RANGE INTERVAL '11 months'` e não `ROWS 11`. Se faltar um mês, "as 11 linhas
  anteriores" pegariam o mês errado. Com mês faltando, o valor fica nulo em vez de errado.

**Prefect.** Uma task por série, em paralelo, com retries. A transformação só roda depois
que todas as séries chegam. O `flow_run.id` do Prefect vira o `run_id` gravado na bronze,
o que permite rastrear qual execução trouxe cada dado.
*Descartado:* Airflow, que traz mais infraestrutura (scheduler, workers, metadados) do que
três séries diárias justificam, e cron puro, que não oferece retries, histórico nem UI.

**Uma imagem Docker para pipeline e dashboard.** O compose só muda o comando. As dependências
são instaladas antes de copiar o código, então alterar uma linha de Python não reinstala
Prefect e Streamlit. Os serviços sobem em ordem via `healthcheck` + `depends_on`, e o
container não roda como root.

## Resultados

Carga de 2010-01-01 a 2026-11-30:

| Série | Registros na silver | Período |
|---|---|---|
| Selic meta (432) | 6.178 | 2010-01-01 → 2026-11-30 |
| Dólar PTAX venda (1) | 4.246 | 2010-01-04 → 2026-11-30 (dias úteis) |
| IPCA mensal (433) | 202 | jan/2010 → out/2026 |

Respostas às três perguntas, calculadas a partir dos dados:

1. **Inflação × Selic.** O IPCA 12 meses chegou ao pico de **12,13% em abr/2022**, com a Selic
   a 11,75%. Em 4 meses ela subiu para **13,75% (ago/2022)** e ficou nesse patamar até o fim da
   janela de 12 meses analisada.
2. **Juro real negativo.** Foram **20 meses** com juro real abaixo de zero: de jul/2020 a jan/2022,
   e de novo em abr/2022. Em out/2026 o juro real ex-post está em **8,72%** (Selic 13,75%,
   IPCA 12m 4,63%).
3. **Selic × dólar.** A correlação é **0,02, praticamente nula**. O gráfico, colorido por ano,
   mostra o motivo: o dólar mudou de patamar ao longo do tempo por fatores que dominam a relação
   com o nível do juro. Correlação zero entre níveis não prova que o juro não afeta o câmbio. Uma
   análise causal exigiria variações, defasagens e controles, o que está fora do escopo de um
   dashboard exploratório.

**Idempotência comprovada:** depois da carga completa, uma execução disparada pelo Prefect
alterou **0 linhas** na silver e **0 linhas** no gold.

## Aprendizados

- **A API mente às vezes.** Para certos intervalos de datas, o BCB devolvia `304 Not Modified`
  com corpo vazio, mesmo com parâmetro anti-cache na URL. O `raise_for_status()` não pega
  isso, porque 304 não é erro, e o código quebrava no `json()`. A solução foi tratar cada status
  explicitamente e, no 304, dividir a janela ao meio recursivamente, com limite de profundidade.
  O caso tem teste próprio. Lição: não confiar que "sem exceção" significa "deu certo".
- **Um número certo pode sustentar uma conclusão errada.** A primeira versão da pergunta 1
  comparava o pico do IPCA (2022) com o pico da Selic, que aconteceu em outro ciclo, anos
  depois. Os números estavam corretos, mas a comparação não fazia sentido. A versão final
  compara a Selic *no* pico da inflação com o máximo dela nos 12 meses seguintes.
- **Idempotência precisa de teste, não de promessa.** Escrever "o pipeline é idempotente" é
  fácil. Por isso cada camada tem um teste que roda a etapa duas vezes e exige `rowcount == 0`
  na segunda. Sem o `IS DISTINCT FROM`, o UPSERT "funcionaria", mas reescreveria todas as linhas
  a cada execução.
- **Testes errados também acontecem.** Em dois casos, a expectativa do teste estava errada
  (o ponto médio de uma data e a quantidade de chamadas numa recursão), não o código. Entender
  *por que* o teste falhou antes de "consertar" evitou introduzir um bug.
- **Agendamento precisa de servidor.** Sem `PREFECT_API_URL`, o Prefect sobe um servidor
  temporário que executa, mas não agenda. Por isso o compose inclui o `prefect-server`.

## Possíveis evoluções

- Incluir séries do IBGE (SIDRA), como desemprego e PIB, reaproveitando bronze e silver.
- Alertas (e-mail ou Slack) quando o portão de qualidade falhar.
- CI no GitHub Actions rodando `ruff` e `pytest` contra um Postgres de serviço.
- Testes de qualidade declarativos (Great Expectations ou dbt tests) se o número de séries crescer.

## Fonte dos dados

[Sistema Gerenciador de Séries Temporais (SGS)](https://www3.bcb.gov.br/sgspub/) do Banco Central
do Brasil. Os dados são públicos. Este projeto não tem vínculo com o BCB.
