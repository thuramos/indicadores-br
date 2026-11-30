"""Dashboard: três perguntas sobre Selic, inflação e dólar, lendo SÓ a camada gold.

Rodar local:   streamlit run dashboard/app.py
"""

from __future__ import annotations

import altair as alt
import pandas as pd
import psycopg
import streamlit as st
from analises import (
    correlacao,
    descrever_correlacao,
    fmt_mes,
    fmt_num,
    maximo_na_janela,
    periodos_negativos,
    pico,
    ultimo_valido,
    valor_em,
)

from pipeline.config import carregar_settings
from pipeline.db import conectar

# Paleta (skill dataviz): categóricos 1 e 2; divergente azul <-> vermelho; sequencial azul.
AZUL, LARANJA, VERMELHO = "#257de0", "#f47230", "#ec4647"
SEQ_CLARO, SEQ_ESCURO = "#84b9f3", "#0e3d7e"
CINZA = "#8c8c8c"
SELIC, IPCA = "Selic meta (% a.a.)", "IPCA 12 meses (%)"

st.set_page_config(page_title="Indicadores BR", page_icon="📈", layout="wide")


# --------------------------------------------------------------------------- dados


@st.cache_data(ttl=600)  # 10 min: o dado muda 1x por dia, não precisa ir ao banco a cada clique
def carregar() -> tuple[pd.DataFrame, pd.Timestamp | None]:
    with conectar(carregar_settings()) as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM gold.vw_indicadores_mensais ORDER BY mes")
        colunas = [c.name for c in cur.description]  # type: ignore[union-attr]
        df = pd.DataFrame(cur.fetchall(), columns=colunas)
        cur.execute(
            "SELECT max(t.data) FROM gold.fato_indicador f JOIN gold.dim_tempo t USING (data_sk)"
        )
        ultima_data = cur.fetchone()[0]  # type: ignore[index]
    df["mes"] = pd.to_datetime(df["mes"])
    for coluna in colunas[1:]:
        df[coluna] = df[coluna].astype(float)  # Decimal -> float só para desenhar
    df["mes_txt"] = df["mes"].map(fmt_mes)
    return df, (pd.Timestamp(ultima_data) if ultima_data else None)


def carregar_ou_parar() -> tuple[pd.DataFrame, pd.Timestamp | None]:
    try:
        df, ultima_data = carregar()
    except psycopg.errors.UndefinedTable:
        df = pd.DataFrame()
        ultima_data = None
    except psycopg.OperationalError as erro:
        st.error(f"Não consegui conectar ao banco: {erro}")
        st.stop()
    if df.empty:
        st.info("Ainda não há dados no gold. O pipeline roda na subida do docker compose; "
                "aguarde alguns segundos e recarregue a página.")
        st.stop()
    return df, ultima_data


# --------------------------------------------------------------------------- gráficos


def grafico_selic_ipca(df: pd.DataFrame) -> alt.LayerChart:
    """Duas séries na MESMA unidade (%): um eixo só, legenda + rótulo no fim de cada linha."""
    longo = (
        df.rename(columns={"selic_meta": SELIC, "ipca_12m": IPCA})
        .melt(id_vars=["mes"], value_vars=[SELIC, IPCA], var_name="serie", value_name="valor")
        .dropna()
    )
    cor = alt.Color(
        "serie:N",
        scale=alt.Scale(domain=[SELIC, IPCA], range=[AZUL, LARANJA]),
        legend=alt.Legend(orient="top", title=None),
    )
    x = alt.X("mes:T", title=None, axis=alt.Axis(format="%Y", grid=False))
    linhas = alt.Chart(longo).mark_line(strokeWidth=2).encode(
        x=x, y=alt.Y("valor:Q", title="%"), color=cor
    )

    # Crosshair: um seletor invisível acha o mês mais próximo do cursor.
    hover = alt.selection_point(fields=["mes"], nearest=True, on="pointerover", empty=False)
    seletor = alt.Chart(df).mark_rule(opacity=0).encode(x="mes:T").add_params(hover)
    regua = (
        alt.Chart(df)
        .mark_rule(color=CINZA, strokeWidth=1)
        .encode(
            x="mes:T",
            tooltip=[
                alt.Tooltip("mes_txt:N", title="Mês"),
                alt.Tooltip("selic_meta:Q", title=SELIC, format=".2f"),
                alt.Tooltip("ipca_12m:Q", title=IPCA, format=".2f"),
            ],
        )
        .transform_filter(hover)
    )
    pontos = linhas.mark_point(size=60, filled=True).transform_filter(hover)

    fim = longo.loc[longo.groupby("serie")["mes"].idxmax()]
    rotulos = alt.Chart(fim).mark_text(align="left", dx=6, color=CINZA).encode(
        x="mes:T", y="valor:Q", text=alt.Text("valor:Q", format=".1f")
    )
    return alt.layer(linhas, seletor, regua, pontos, rotulos).properties(height=340)


def grafico_juro_real(df: pd.DataFrame) -> alt.LayerChart:
    """Polaridade (acima/abaixo de zero): par divergente azul/vermelho com linha no zero."""
    dados = df.dropna(subset=["juro_real"]).assign(
        sinal=lambda d: d["juro_real"].ge(0).map({True: "Positivo", False: "Negativo"})
    )
    barras = alt.Chart(dados).mark_bar(width={"band": 0.8}).encode(
        x=alt.X("mes:T", title=None, axis=alt.Axis(format="%Y", grid=False)),
        y=alt.Y("juro_real:Q", title="Juro real (% a.a.)"),
        color=alt.Color(
            "sinal:N",
            scale=alt.Scale(domain=["Positivo", "Negativo"], range=[AZUL, VERMELHO]),
            legend=alt.Legend(orient="top", title=None),
        ),
        tooltip=[
            alt.Tooltip("mes_txt:N", title="Mês"),
            alt.Tooltip("juro_real:Q", title="Juro real (%)", format=".2f"),
            alt.Tooltip("selic_meta:Q", title=SELIC, format=".2f"),
            alt.Tooltip("ipca_12m:Q", title=IPCA, format=".2f"),
        ],
    )
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=CINZA).encode(y="y:Q")
    return alt.layer(barras, zero).properties(height=300)


def grafico_dolar_selic(df: pd.DataFrame) -> alt.Chart:
    """Dispersão em vez de eixo duplo: cada ponto é um mês; a cor (sequencial) é o ano."""
    dados = df.dropna(subset=["selic_meta", "dolar_medio"]).assign(ano=lambda d: d["mes"].dt.year)
    return (
        alt.Chart(dados)
        .mark_circle(size=70, opacity=0.85)
        .encode(
            x=alt.X("selic_meta:Q", title=SELIC, scale=alt.Scale(zero=False)),
            y=alt.Y("dolar_medio:Q", title="Dólar médio do mês (R$)", scale=alt.Scale(zero=False)),
            color=alt.Color(
                "ano:Q",
                scale=alt.Scale(range=[SEQ_CLARO, SEQ_ESCURO]),
                legend=alt.Legend(title="Ano", format="d", orient="right"),
            ),
            tooltip=[
                alt.Tooltip("mes_txt:N", title="Mês"),
                alt.Tooltip("selic_meta:Q", title=SELIC, format=".2f"),
                alt.Tooltip("dolar_medio:Q", title="Dólar (R$)", format=".4f"),
            ],
        )
        .properties(height=360)
    )


# --------------------------------------------------------------------------- página


def kpis(df: pd.DataFrame) -> None:
    colunas = st.columns(4)
    itens = [
        ("Selic meta", "selic_meta", "% a.a.", "normal"),
        ("IPCA 12 meses", "ipca_12m", "%", "inverse"),  # inflação subir é ruim: delta vermelho
        ("Juro real", "juro_real", "% a.a.", "normal"),
        ("Dólar (média do mês)", "dolar_medio", "R$", "inverse"),
    ]
    for coluna_st, (rotulo, coluna, unidade, cor_delta) in zip(colunas, itens, strict=True):
        ultimo = ultimo_valido(df, coluna)
        if ultimo is None:
            coluna_st.metric(rotulo, "—")
            continue
        mes, valor = ultimo
        ano_antes = valor_em(df, coluna, mes - pd.DateOffset(years=1))
        casas = 4 if coluna == "dolar_medio" else 2
        delta = None
        if ano_antes is not None:
            sufixo = " R$" if coluna == "dolar_medio" else " p.p."
            delta = f"{fmt_num(valor - ano_antes, casas)}{sufixo} em 12 meses"
        texto = f"R$ {fmt_num(valor, casas)}" if unidade == "R$" else f"{fmt_num(valor)}{unidade}"
        coluna_st.metric(
            f"{rotulo} · {fmt_mes(mes)}", texto, delta=delta, delta_color=cor_delta, border=True
        )


def main() -> None:
    df_total, ultima_data = carregar_ou_parar()

    st.title("Indicadores econômicos do Brasil")
    atualizado = f"Dados até {ultima_data:%d/%m/%Y}. " if ultima_data is not None else ""
    st.caption(
        f"{atualizado}Fonte: Banco Central do Brasil (SGS): séries 432 (meta Selic), "
        "433 (IPCA) e 1 (dólar PTAX venda). Pipeline: bronze → silver → gold."
    )

    anos = sorted(df_total["mes"].dt.year.unique())
    inicio, fim = st.select_slider(
        "Período", options=anos, value=(anos[0], anos[-1]), label_visibility="collapsed"
    )
    df = df_total[df_total["mes"].dt.year.between(inicio, fim)].reset_index(drop=True)

    kpis(df)

    # ---- Pergunta 1
    st.subheader("1. A Selic acompanha a inflação?")
    st.altair_chart(grafico_selic_ipca(df), width="stretch")
    # Compara a Selic NO pico da inflação com o máximo dela nos 12 meses seguintes.
    # (Comparar o pico da Selic no período todo misturaria ciclos de alta diferentes.)
    pico_ipca = pico(df, "ipca_12m")
    selic_no_pico = valor_em(df, "selic_meta", pico_ipca[0]) if pico_ipca else None
    depois = maximo_na_janela(df, "selic_meta", pico_ipca[0], 12) if pico_ipca else None
    if pico_ipca and selic_no_pico is not None and depois:
        st.markdown(
            f"O IPCA em 12 meses atingiu o pico do período em {fmt_mes(pico_ipca[0])}: "
            f"**{fmt_num(pico_ipca[1])}%**. Naquele mês a Selic estava em "
            f"**{fmt_num(selic_no_pico)}%**; nos 12 meses seguintes chegou a "
            f"**{fmt_num(depois[1])}%** ({fmt_mes(depois[0])}). O Banco Central sobe os juros "
            "para conter a inflação, e o efeito leva meses: por isso a Selic continua subindo "
            "mesmo depois que o IPCA começa a cair."
        )

    # ---- Pergunta 2
    st.subheader("2. Quando o juro real ficou negativo?")
    st.altair_chart(grafico_juro_real(df), width="stretch")
    negativos = periodos_negativos(df, "juro_real")
    if negativos:
        trechos = "; ".join(
            fmt_mes(a) if a == b else f"{fmt_mes(a)} a {fmt_mes(b)}" for a, b in negativos
        )
        total = int(df["juro_real"].lt(0).sum())
        st.markdown(
            f"Juro real negativo em **{total} meses**: {trechos}. Nesses meses, quem deixou o "
            "dinheiro rendendo a Selic **perdeu poder de compra**."
        )
    else:
        st.markdown("Sem meses de juro real negativo no período selecionado.")
    st.caption(
        "Juro real = (1 + Selic meta) / (1 + IPCA 12 meses) − 1. É uma aproximação ex-post: "
        "compara a taxa vigente com a inflação já ocorrida, e não com a inflação esperada."
    )

    # ---- Pergunta 3
    st.subheader("3. O dólar responde à Selic?")
    st.altair_chart(grafico_dolar_selic(df), width="stretch")
    r = correlacao(df, "selic_meta", "dolar_medio")
    if r is not None:
        st.markdown(
            f"Correlação entre Selic e dólar no período: **{fmt_num(r)}** "
            f"({descrever_correlacao(r)}). A teoria diz que juro alto atrai capital "
            "estrangeiro e segura o dólar (correlação negativa), mas câmbio depende de muito "
            "mais: cenário externo, risco fiscal, commodities. Repare nas cores: os pontos se "
            "agrupam mais por **época** do que pela Selic. O dólar mudou de patamar ao longo "
            "dos anos, e isso domina a relação com o juro. **Correlação não é causalidade.** "
            "Encurte o período acima e veja como a relação muda dentro de cada fase."
        )

    with st.expander("Ver os dados (tabela mensal da camada gold)"):
        tabela = df.drop(columns=["mes_txt"]).copy()
        tabela["mes"] = tabela["mes"].dt.strftime("%Y-%m")
        st.dataframe(tabela.iloc[::-1], hide_index=True, width="stretch")


main()
