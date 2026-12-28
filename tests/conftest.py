"""Respostas reais gravadas (tests/dados) servidas no lugar da internet."""
import datetime as dt
import json
import pathlib
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import pytest

DADOS = pathlib.Path(__file__).parent / "dados"
BRT = ZoneInfo("America/Sao_Paulo")
AGORA = dt.datetime(2026, 12, 24, 9, 16, 21, tzinfo=BRT)


def exige(*arquivos: str, modulo: bool = False) -> None:
    """Pula o teste (ou o arquivo inteiro) sem as respostas do Yahoo, que não podem ser publicadas; ver README."""
    if faltam := [a for a in arquivos if not (DADOS / a).exists()]:
        pytest.skip(f"falta tests/dados/{faltam[0]}", allow_module_level=modulo)


class RedeBCB:
    """Faz o papel do servidor do BCB: devolve os arquivos gravados ou simula falhas."""

    def __init__(self):
        self.derrubada = False
        self.respostas = []  # respostas forçadas, consumidas na ordem
        self.pedidos = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = unquote(str(request.url))
        self.pedidos.append(url)
        if self.derrubada:
            raise httpx.ConnectError("[Errno 61] Connection refused", request=request)
        if self.respostas:
            return self.respostas.pop(0)
        return httpx.Response(200, content=(DADOS / self.arquivo(url)).read_bytes())

    @staticmethod
    def arquivo(url: str) -> str:
        if "bcdata.sgs." in url:
            return f"sgs_{url.split('bcdata.sgs.')[1].split('/')[0]}.json"
        base = "ptax" if "/PTAX/" in url else "focus"
        if "metadata" in url:
            return f"{base}_metadata.xml"
        if url.split("?")[0].endswith("/odata/"):
            return f"{base}_raiz.json"
        if base == "ptax":
            return "ptax.json"
        for nome, slug in (("Selic", "selic"), ("IPCA", "ipca"), ("Câmbio", "cambio"), ("PIB Total", "pib")):
            if f"'{nome}'" in url.replace("+", " "):
                return f"focus_{slug}.json"
        raise AssertionError(f"pedido inesperado: {url}")


@pytest.fixture
def rede_bcb(monkeypatch):
    import bcb.http
    from bcb import sgs

    rede = RedeBCB()
    monkeypatch.setattr(bcb.http, "_CLIENT", httpx.Client(transport=httpx.MockTransport(rede)))
    monkeypatch.setattr(sgs._get_sgs_response.retry, "sleep", lambda s: None)
    return rede


class TickerGravado:
    """Imita yfinance.Ticker com fechamentos reais gravados, cortados em `ate`."""

    ate = "2026-12-23"
    erro = None

    def __init__(self, simbolo):
        self.simbolo = simbolo
        self.dados = json.loads((DADOS / "yahoo.json").read_text(encoding="utf-8")).get(
            simbolo, {"meta": {"exchangeTimezoneName": "America/Sao_Paulo"}, "fechamentos": []})

    def history(self, **opcoes):
        assert opcoes["auto_adjust"] is False, "preço ajustado não é o preço negociado"
        if self.erro:
            raise self.erro
        dados, aberturas = self.dados["fechamentos"], dict(self.dados.get("aberturas", []))
        if opcoes.get("period") == "max":
            dados = json.loads((DADOS / "yahoo_longo.json").read_text(encoding="utf-8"))[self.simbolo]
        linhas = [(q, c) for q, c in dados if q[:10] <= self.ate]
        fuso = self.dados["meta"]["exchangeTimezoneName"]
        indice = pd.to_datetime([q for q, _ in linhas], utc=True).tz_convert(fuso) if linhas else []
        return pd.DataFrame({"Close": [c for _, c in linhas], "Open": [aberturas.get(q) for q, _ in linhas]},
                            index=indice, dtype=float)

    @property
    def history_metadata(self):
        meta = dict(self.dados["meta"])
        if "regularMarketTime" in meta:
            meta["regularMarketTime"] = pd.Timestamp(meta["regularMarketTime"])
        if "currentTradingPeriod" in meta:
            meta["currentTradingPeriod"] = {nome: {k: pd.Timestamp(q) for k, q in periodo.items()}
                                            for nome, periodo in meta["currentTradingPeriod"].items()}
        return meta


@pytest.fixture
def ticker_gravado():
    exige("yahoo.json", "yahoo_longo.json")
    return type("Ticker", (TickerGravado,), {})


class FontesGravadas:
    """Lê pelas fontes de verdade do programa, com a internet trocada pelos dados gravados."""

    def __init__(self, ticker):
        self.ticker, self.caidas, self.agora, self.lidas = ticker, set(), AGORA, []

    def __call__(self, chave):
        from terminal_brasil.fontes import ler_chave
        from terminal_brasil.modelo import ErroFonte, Falha, fonte_da

        self.lidas.append(chave)
        if fonte_da(chave) in self.caidas:
            raise ErroFonte(Falha.SEM_CONEXAO)
        return ler_chave(chave, self.agora, self.ticker)


@pytest.fixture
def fontes(rede_bcb, ticker_gravado):
    return FontesGravadas(ticker_gravado)
