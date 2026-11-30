"""Testes unitários do cliente SGS: sem internet, sem banco."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import requests

from pipeline.sgs_client import buscar_janela, gerar_janelas

FIXTURES = Path(__file__).parent / "fixtures"


# --------------------------------------------------------------------------- gerar_janelas


def test_periodo_menor_que_limite_gera_uma_janela() -> None:
    assert gerar_janelas(date(2024, 1, 1), date(2024, 6, 30)) == [
        (date(2024, 1, 1), date(2024, 6, 30))
    ]


def test_divide_periodo_longo_em_janelas_de_10_anos() -> None:
    assert gerar_janelas(date(2010, 1, 1), date(2024, 12, 31)) == [
        (date(2010, 1, 1), date(2019, 12, 31)),
        (date(2020, 1, 1), date(2024, 12, 31)),
    ]


def test_exatamente_10_anos_cabe_em_uma_janela() -> None:
    assert gerar_janelas(date(2010, 1, 1), date(2019, 12, 31)) == [
        (date(2010, 1, 1), date(2019, 12, 31))
    ]


def test_um_unico_dia() -> None:
    d = date(2024, 5, 10)
    assert gerar_janelas(d, d) == [(d, d)]


def test_inicio_depois_do_fim_gera_lista_vazia() -> None:
    assert gerar_janelas(date(2024, 1, 2), date(2024, 1, 1)) == []


@pytest.mark.parametrize(
    "inicio, fim, max_anos",
    [
        (date(1990, 3, 15), date(2026, 11, 30), 10),
        (date(2012, 2, 29), date(2040, 1, 1), 10),  # começa em dia bissexto
        (date(2000, 1, 1), date(2003, 7, 1), 1),
    ],
)
def test_janelas_contiguas_sem_buracos_e_dentro_do_limite(
    inicio: date, fim: date, max_anos: int
) -> None:
    janelas = gerar_janelas(inicio, fim, max_anos)

    assert janelas[0][0] == inicio
    assert janelas[-1][1] == fim
    for (_, fim_anterior), (inicio_seguinte, _) in zip(janelas, janelas[1:], strict=False):
        assert inicio_seguinte == fim_anterior + timedelta(days=1)
    for ini, f in janelas:
        assert ini <= f
        assert (f - ini).days < 366 * max_anos  # nunca passa de max_anos


# --------------------------------------------------------------------------- buscar_janela


class FakeResponse:
    """Imita só o pedaço de requests.Response que buscar_janela usa."""

    def __init__(self, status_code: int, content: bytes, url: str = "https://fake/url") -> None:
        self.status_code = status_code
        self.content = content
        self.url = url

    def json(self) -> object:
        return json.loads(self.content)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Error", response=self)  # type: ignore[arg-type]


class FakeSession:
    def __init__(self, resposta: FakeResponse) -> None:
        self.resposta = resposta
        self.chamadas: list[dict[str, object]] = []

    def get(
        self, url: str, params: dict | None = None, timeout: float | None = None
    ) -> FakeResponse:
        self.chamadas.append({"url": url, "params": params, "timeout": timeout})
        return self.resposta


def test_resposta_200_vira_resposta_sgs_com_bytes_intactos() -> None:
    corpo = (FIXTURES / "sgs_433_2024T1.json").read_bytes()
    sessao = FakeSession(FakeResponse(200, corpo))

    r = buscar_janela(sessao, 433, date(2024, 1, 1), date(2024, 3, 31))  # type: ignore[arg-type]

    assert r.serie_codigo == 433
    assert r.status_http == 200
    assert r.corpo == corpo
    assert r.registros[0] == {"data": "01/01/2024", "valor": "0.42"}
    assert len(r.registros) == 3


def test_monta_parametros_no_formato_da_api_e_usa_timeout() -> None:
    sessao = FakeSession(FakeResponse(200, b"[]"))

    buscar_janela(sessao, 432, date(2024, 1, 5), date(2024, 2, 9))  # type: ignore[arg-type]

    chamada = sessao.chamadas[0]
    assert "bcdata.sgs.432" in str(chamada["url"])
    assert chamada["params"] == {
        "formato": "json",
        "dataInicial": "05/01/2024",
        "dataFinal": "09/02/2024",
    }
    assert chamada["timeout"] is not None


def test_404_significa_janela_sem_dados_e_nao_erro() -> None:
    corpo = b'{"erro":{"statusCode":404,"detail":"Value(s) not found"}}'
    sessao = FakeSession(FakeResponse(404, corpo))

    r = buscar_janela(sessao, 433, date(2030, 1, 1), date(2030, 1, 31))  # type: ignore[arg-type]

    assert r.registros == []
    assert r.status_http == 404


@pytest.mark.parametrize("status", [406, 500])
def test_outros_erros_http_estouram(status: int) -> None:
    sessao = FakeSession(FakeResponse(status, b'{"error":"x"}'))

    with pytest.raises(requests.HTTPError):
        buscar_janela(sessao, 1, date(2000, 1, 1), date(2024, 1, 1))  # type: ignore[arg-type]
