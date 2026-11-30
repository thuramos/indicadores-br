"""Configuração lida de variáveis de ambiente + catálogo das séries."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from dotenv import load_dotenv


@dataclass(frozen=True)
class Serie:
    codigo: int
    nome: str
    unidade: str
    periodicidade: str  # "diaria" | "mensal"
    # Faixa plausível (inclusiva) usada pela checagem de qualidade. Folgada de propósito:
    # o objetivo é pegar dado absurdo (ex.: dólar 4200 por vírgula errada), não prever o futuro.
    faixa: tuple[Decimal, Decimal]


# Catálogo das séries do SGS. Para adicionar uma série, basta incluir aqui.
SERIES: tuple[Serie, ...] = (
    Serie(432, "Meta Selic", "% a.a.", "diaria", (Decimal("0"), Decimal("40"))),
    Serie(433, "IPCA - variação mensal", "% a.m.", "mensal", (Decimal("-3"), Decimal("5"))),
    Serie(1, "Dólar americano (venda)", "R$/US$", "diaria", (Decimal("1"), Decimal("15"))),
)


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    data_inicio: date
    log_level: str


def _obrigatoria(nome: str) -> str:
    valor = os.getenv(nome)
    if not valor:
        raise RuntimeError(f"Variável de ambiente obrigatória ausente: {nome} (veja .env.example)")
    return valor


def carregar_settings() -> Settings:
    """Lê o .env (se existir) e as variáveis de ambiente.

    load_dotenv NÃO sobrescreve variáveis já definidas: no Docker, o que o
    compose injeta tem prioridade sobre o arquivo.
    """
    load_dotenv()
    return Settings(
        db_host=_obrigatoria("DB_HOST"),
        db_port=int(os.getenv("DB_PORT", "5432")),
        db_name=_obrigatoria("DB_NAME"),
        db_user=_obrigatoria("DB_USER"),
        db_password=_obrigatoria("DB_PASSWORD"),
        data_inicio=date.fromisoformat(os.getenv("DATA_INICIO", "2010-01-01")),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
