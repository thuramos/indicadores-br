"""Cliente da API SGS (Sistema Gerenciador de Séries Temporais) do Banco Central.

Comportamento REAL da API (testado em 30/11/2026):
  GET https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados
      ?formato=json&dataInicial=dd/mm/aaaa&dataFinal=dd/mm/aaaa
  - 200 -> [{"data": "01/01/2024", "valor": "0.42"}, ...]   (valor é STRING)
  - 404 -> {"erro": {..., "detail": "...Value(s) not found"}}  = janela sem dados (não é falha!)
  - 406 -> janela maior que 10 anos numa série diária (é bug nosso, deve estourar)
  - 304 -> corpo VAZIO, mesmo sem requisição condicional. Bug do servidor, preso a
           certos intervalos de datas (ex.: série 1, 01/09/2026 a 30/11/2026). Persiste
           com cache-buster e Cache-Control: no-cache; mudando o intervalo, some.
           Contorno: buscar_periodo divide a janela ao meio e tenta de novo.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import date, timedelta

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

URL_BASE = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
MAX_ANOS_POR_JANELA = 10
TIMEOUT_SEGUNDOS = 30
MAX_DIVISOES_304 = 4  # até 2^4 = 16 pedaços antes de desistir


class RespostaNaoModificada(Exception):
    """A API devolveu 304 com corpo vazio (bug do servidor; ver docstring do módulo)."""


@dataclass(frozen=True)
class RespostaSGS:
    """Uma resposta da API para UMA janela de UMA série, sem nenhuma transformação."""

    serie_codigo: int
    data_inicial: date
    data_final: date
    url: str
    status_http: int
    corpo: bytes                      # bytes exatamente como chegaram (base do hash)
    registros: list[dict[str, str]]   # corpo já decodificado; [] se a janela não tem dados

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.corpo).hexdigest()


def criar_sessao(tentativas: int = 5) -> requests.Session:
    """Sessão HTTP com retry + backoff exponencial para erros transitórios.

    backoff_factor=1 -> espera ~1s, 2s, 4s, 8s... entre tentativas.
    404/406 NÃO estão na lista: não adianta tentar de novo.
    """
    retry = Retry(
        total=tentativas,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    sessao = requests.Session()
    sessao.mount("https://", HTTPAdapter(max_retries=retry))
    sessao.headers["Accept"] = "application/json"
    return sessao


def gerar_janelas(
    inicio: date, fim: date, max_anos: int = MAX_ANOS_POR_JANELA
) -> list[tuple[date, date]]:
    """Divide [inicio, fim] (inclusivo) em janelas de no máximo `max_anos` anos.

    Exemplo:
        gerar_janelas(date(2010, 1, 1), date(2024, 12, 31))
        -> [(2010-01-01, 2019-12-31), (2020-01-01, 2024-12-31)]

    Regras (os testes em tests/test_sgs_client.py verificam todas):
      - janelas contíguas: o início de uma é o dia seguinte ao fim da anterior
      - sem sobreposição e sem buracos; a última termina exatamente em `fim`
      - inicio == fim -> uma janela de um dia
      - inicio > fim  -> lista vazia
    """
    janelas: list[tuple[date, date]] = []
    atual = inicio
    # Se inicio > fim, o while nem executa e devolvemos [] (caso do TODO 1).
    while atual <= fim:
        # "atual + 10 anos - 1 dia": 01/01/2010 -> 31/12/2019 (10 anos cheios).
        # min(...) corta a última janela para não passar de `fim`.
        fim_janela = min(_somar_anos(atual, max_anos) - timedelta(days=1), fim)
        janelas.append((atual, fim_janela))
        atual = fim_janela + timedelta(days=1)  # próxima janela começa no dia seguinte
    return janelas


def _somar_anos(d: date, anos: int) -> date:
    """Soma anos a uma data. 29/02 vira 28/02 quando o ano de destino não é bissexto."""
    try:
        return d.replace(year=d.year + anos)
    except ValueError:
        return d.replace(year=d.year + anos, day=28)


def buscar_janela(sessao: requests.Session, codigo: int, inicio: date, fim: date) -> RespostaSGS:
    """Busca UMA janela de uma série e devolve a resposta crua num RespostaSGS.

    Recebe a sessão como parâmetro (injeção de dependência): nos testes passamos
    uma sessão falsa e não precisamos de internet.
    """
    url = URL_BASE.format(codigo=codigo)
    params = {
        "formato": "json",
        "dataInicial": inicio.strftime("%d/%m/%Y"),  # a API exige dd/mm/aaaa
        "dataFinal": fim.strftime("%d/%m/%Y"),
    }
    # requests monta a query string (?formato=json&...) e faz o escape por nós.
    resposta = sessao.get(url, params=params, timeout=TIMEOUT_SEGUNDOS)

    # Regra explícita: só 200 é sucesso. NÃO confie só em raise_for_status(): ele
    # ignora tudo abaixo de 400, e foi assim que um 304 vazio virou JSONDecodeError.
    if resposta.status_code == 404:
        registros: list[dict[str, str]] = []  # janela sem dados: resultado válido, não falha
    elif resposta.status_code == 304:
        raise RespostaNaoModificada(f"SGS {codigo} | {inicio} a {fim} | HTTP 304 sem corpo")
    else:
        resposta.raise_for_status()  # 406, 500... viram exceção e param o pipeline
        if resposta.status_code != 200:
            raise requests.HTTPError(f"Status inesperado {resposta.status_code} da série {codigo}")
        registros = resposta.json()
        if not isinstance(registros, list):
            raise ValueError(f"Resposta inesperada da série {codigo}: esperava lista JSON")

    logger.info(
        "SGS %d | %s a %s | HTTP %d | %d registros",
        codigo, inicio, fim, resposta.status_code, len(registros),
    )
    return RespostaSGS(
        serie_codigo=codigo,
        data_inicial=inicio,
        data_final=fim,
        url=resposta.url,  # URL final, já com os parâmetros: dá para reproduzir a chamada
        status_http=resposta.status_code,
        corpo=resposta.content,
        registros=registros,
    )


def buscar_periodo(
    sessao: requests.Session,
    codigo: int,
    inicio: date,
    fim: date,
    divisoes_restantes: int = MAX_DIVISOES_304,
) -> list[RespostaSGS]:
    """Busca [inicio, fim]; se a API devolver 304 vazio, divide ao meio e tenta as metades.

    As metades cobrem EXATAMENTE o mesmo período (sem buraco, sem sobreposição),
    então nenhum dia se perde. Recursivo: uma metade com 304 é dividida de novo,
    até `divisoes_restantes` chegar a zero (aí o erro sobe e a task do Prefect falha).
    """
    try:
        return [buscar_janela(sessao, codigo, inicio, fim)]
    except RespostaNaoModificada:
        if divisoes_restantes == 0 or inicio == fim:
            raise
        meio = inicio + (fim - inicio) // 2
        logger.warning(
            "SGS %d | %s a %s | HTTP 304 vazio (bug da API); dividindo em %s|%s",
            codigo, inicio, fim, meio, meio + timedelta(days=1),
        )
        return [
            *buscar_periodo(sessao, codigo, inicio, meio, divisoes_restantes - 1),
            *buscar_periodo(sessao, codigo, meio + timedelta(days=1), fim, divisoes_restantes - 1),
        ]
