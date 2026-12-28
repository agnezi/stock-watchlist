"""Yahoo Finance, pela biblioteca yfinance."""
import datetime as dt
import logging
import os
from dataclasses import dataclass

# Em algumas redes, o componente padrão do yfinance (curl_cffi) pode não conectar ao Yahoo.
# Esta opção oficial dele usa o requests no lugar.
os.environ.setdefault("YF_DISABLE_CURL_CFFI", "1")

import pandas as pd  # noqa: E402
import requests  # noqa: E402
import yfinance as yf  # noqa: E402
from yfinance.exceptions import YFRateLimitError, YFTickerMissingError  # noqa: E402

from ..formato import limpar_nome  # noqa: E402
from ..modelo import BRASILIA, ErroFonte, Falha, Leitura, Ponto, parte_confiavel, pregao_encerrado, resumir_longo  # noqa: E402

TEMPO_LIMITE = 10
IBOVESPA, BRENT, OURO, BITCOIN = "^BVSP", "BZ=F", "GC=F", "BTC-USD"
ETFS = ("DIVO11.SA", "IVVB11.SA", "IVV", "QQQ")  # os da tela de cartões

yf.config.debug.hide_exceptions = False  # sem isto, uma queda de rede parece "tabela vazia"
logging.getLogger("yfinance").setLevel(logging.CRITICAL + 1)  # mensagens soltas estragariam a tela


@dataclass(frozen=True)
class Resultado:
    simbolo: str
    nome: str
    bolsa: str
    tipo: str


def _erro(e: Exception) -> ErroFonte:
    if isinstance(e, YFRateLimitError):
        return ErroFonte(Falha.LIMITE, e)
    if isinstance(e, YFTickerMissingError):
        return ErroFonte(Falha.SEM_DADOS, e)
    if isinstance(e, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
        return ErroFonte(Falha.SEM_CONEXAO, e)
    return ErroFonte(Falha.ERRO_API, e)


def _consultar(simbolo: str, criar_ticker, actions: bool = False, **periodo) -> tuple[pd.DataFrame, dict]:
    """Os dias como o Yahoo devolve, com o que ele informa sobre o ativo."""
    try:
        ticker = criar_ticker(simbolo)
        # auto_adjust=False: preço negociado de verdade, sem descontar dividendos.
        tabela = ticker.history(interval="1d", auto_adjust=False, actions=actions, timeout=TEMPO_LIMITE, **periodo)
        meta = ticker.history_metadata or {}
    except Exception as e:  # o yfinance deixa escapar erros de vários tipos
        raise _erro(e) from e
    return tabela, meta


def _com_fechamento(tabela: pd.DataFrame, simbolo: str) -> pd.DataFrame:
    if tabela.empty or (tabela := tabela.dropna(subset=["Close"])).empty:
        raise ErroFonte(Falha.SEM_DADOS, simbolo)
    return tabela


def _historico(simbolo: str, criar_ticker, **periodo) -> tuple[pd.DataFrame, dict]:
    """Só os dias que têm fechamento."""
    tabela, meta = _consultar(simbolo, criar_ticker, **periodo)
    return _com_fechamento(tabela, simbolo), meta


def _hora_e_pregao(tabela: pd.DataFrame, meta: dict, agora: dt.datetime) -> tuple[dt.datetime | None, bool | None]:
    """Hora do último preço, em Brasília, e se o pregão dele já acabou."""
    data, quando = tabela.index[-1].date(), meta.get("regularMarketTime")
    # O horário só vale se for do mesmo dia (no fuso da bolsa) do último preço.
    if not hasattr(quando, "to_pydatetime") or quando.date() != data:
        quando = None
    fim = ((meta.get("currentTradingPeriod") or {}).get("regular") or {}).get("end")
    fim = fim if hasattr(fim, "to_pydatetime") else None
    encerrado = pregao_encerrado(data, quando, fim, agora.astimezone(tabela.index.tz))
    return quando.to_pydatetime(warn=False).astimezone(BRASILIA) if quando is not None else None, encerrado


def _pontos(tabela: pd.DataFrame) -> tuple[Ponto, ...]:
    return tuple((q.date(), float(v)) for q, v in tabela["Close"].items())


def ler_longo(simbolo: str, agora: dt.datetime, criar_ticker=yf.Ticker) -> Leitura:
    """Histórico desde o primeiro pregão confiável, resumido ao que as variações longas usam."""
    pontos = _pontos(_historico(simbolo, criar_ticker, period="max")[0])
    bons = parte_confiavel(pontos)
    return Leitura(chave=f"longo:{simbolo}", pontos=resumir_longo(bons), lido_em=agora, cortado=len(bons) < len(pontos))


def ler_ativo(simbolo: str, agora: dt.datetime, criar_ticker=yf.Ticker) -> Leitura:
    tabela, meta = _historico(simbolo, criar_ticker, start=(agora.date() - dt.timedelta(days=200)).isoformat())
    abertura = float(tabela["Open"].iloc[-1])
    quando, encerrado = _hora_e_pregao(tabela, meta, agora)
    return Leitura(
        chave=f"yahoo:{simbolo}", pontos=_pontos(tabela), lido_em=agora, quando=quando,
        nome=limpar_nome(meta.get("longName") or meta.get("shortName")) or None,
        moeda=meta.get("currency"), tipo=meta.get("instrumentType"),
        abertura=abertura if abertura > 0 else None,  # o Yahoo às vezes manda zero ou vazio
        encerrado=encerrado,
    )


def buscar(texto: str, criar_busca=yf.Search) -> list[Resultado]:
    try:
        achados = criar_busca(texto, max_results=12, news_count=0, lists_count=0, timeout=TEMPO_LIMITE).quotes
    except Exception as e:
        raise _erro(e) from e
    return [
        Resultado(a["symbol"], limpar_nome(a.get("longname") or a.get("shortname")) or a["symbol"],
                  a.get("exchDisp") or "", a.get("quoteType") or "")
        for a in achados if a.get("symbol")
    ]
