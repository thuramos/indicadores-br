"""Funções puras usadas pelo dashboard: recebem DataFrame, devolvem números/texto.

Sem Streamlit e sem banco aqui, então dá para testar tudo com pytest
(tests/test_analises.py).
"""

from __future__ import annotations

import math

import pandas as pd

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def fmt_num(valor: float, casas: int = 2) -> str:
    """12.3456 -> '12,35' (vírgula decimal, como se escreve no Brasil)."""
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_mes(mes: pd.Timestamp) -> str:
    """Timestamp('2022-04-01') -> 'abr/2022'."""
    return f"{MESES[mes.month - 1]}/{mes.year}"


def ultimo_valido(df: pd.DataFrame, coluna: str) -> tuple[pd.Timestamp, float] | None:
    """Último mês com valor não nulo na coluna (o IPCA do mês corrente ainda não saiu)."""
    validos = df.dropna(subset=[coluna])
    if validos.empty:
        return None
    linha = validos.iloc[-1]
    return linha["mes"], float(linha[coluna])


def valor_em(df: pd.DataFrame, coluna: str, mes: pd.Timestamp) -> float | None:
    """Valor da coluna num mês específico, ou None se não houver."""
    linha = df.loc[df["mes"] == mes, coluna].dropna()
    return None if linha.empty else float(linha.iloc[0])


def pico(df: pd.DataFrame, coluna: str) -> tuple[pd.Timestamp, float] | None:
    """Mês e valor do máximo da coluna. Empate: o primeiro."""
    validos = df.dropna(subset=[coluna])
    if validos.empty:
        return None
    linha = validos.loc[validos[coluna].idxmax()]
    return linha["mes"], float(linha[coluna])


def periodos_negativos(df: pd.DataFrame, coluna: str) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Trechos contíguos de meses com valor < 0, como (primeiro mês, último mês).

    Nulo interrompe o trecho (não sabemos o sinal). df precisa estar ordenado por mês.
    """
    negativo = df[coluna].lt(0).fillna(False)  # NaN < 0 é False
    # Cada vez que o sinal muda, começa um bloco novo: cumsum numera os blocos.
    bloco = negativo.ne(negativo.shift()).cumsum()
    return [
        (trecho["mes"].iloc[0], trecho["mes"].iloc[-1])
        for _, trecho in df[negativo].groupby(bloco[negativo])
    ]


def correlacao(df: pd.DataFrame, x: str, y: str) -> float | None:
    """Correlação de Pearson entre duas colunas (pares completos). None se < 3 pares."""
    pares = df[[x, y]].dropna()
    if len(pares) < 3:
        return None
    r = float(pares[x].corr(pares[y]))
    return None if math.isnan(r) else r


def descrever_correlacao(r: float) -> str:
    """Leitura em português do coeficiente, por faixas usuais."""
    intensidade = abs(r)
    if intensidade < 0.2:
        forca = "praticamente nula"
    elif intensidade < 0.4:
        forca = "fraca"
    elif intensidade < 0.7:
        forca = "moderada"
    else:
        forca = "forte"
    if forca == "praticamente nula":
        return forca
    return f"{forca} e {'positiva' if r > 0 else 'negativa'}"


def maximo_na_janela(
    df: pd.DataFrame, coluna: str, inicio: pd.Timestamp, meses: int
) -> tuple[pd.Timestamp, float] | None:
    """Máximo da coluna entre `inicio` (exclusivo) e `inicio + meses` (inclusivo)."""
    fim = inicio + pd.DateOffset(months=meses)
    return pico(df[(df["mes"] > inicio) & (df["mes"] <= fim)], coluna)
