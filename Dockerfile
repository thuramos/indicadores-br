# Uma imagem para o pipeline E o dashboard; o docker-compose escolhe o comando de cada um.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    SQL_DIR=/app/sql \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

WORKDIR /app

# 1) Só as DEPENDÊNCIAS, a partir do pyproject (com um pacote vazio de fachada).
#    Esta camada fica em cache: mudar o código NÃO reinstala Prefect/Streamlit/pandas.
COPY pyproject.toml ./
RUN mkdir -p src/pipeline && touch src/pipeline/__init__.py \
    && pip install ".[dashboard]"

# 2) Agora o código de verdade (camada barata, refeita a cada mudança).
COPY src ./src
RUN pip install --no-deps .
COPY sql ./sql
COPY dashboard ./dashboard

# Não rodar como root dentro do container.
RUN useradd --create-home app
USER app
