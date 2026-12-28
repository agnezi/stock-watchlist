"""As duas consultas da tela de detalhes: o histórico completo e a ficha do ativo no Yahoo Finance."""
import datetime as dt

import requests
import yfinance as yf

from ..ficha import Ficha, Historico, ralear
from ..formato import limpar_nome
from ..modelo import ErroFonte, Falha, _meses_antes, parte_confiavel
from .yahoo import _com_fechamento, _consultar, _erro, _hora_e_pregao, _pontos

# Só o que a tela usa. Ficam de fora os rendimentos prontos (dividendYield e parecidos): uns vêm em %, outros em
# fração, e em recibos de ações estrangeiras misturam moedas. O programa soma os dividendos recebidos.
CAMPOS = (
    "exchangeTimezoneName", "marketCap", "sharesOutstanding", "impliedSharesOutstanding",
    "trailingPE", "trailingEps", "priceToBook", "beta", "beta3Year", "financialCurrency", "totalRevenue",
    "netIncomeToCommon", "profitMargins", "returnOnEquity", "totalDebt", "debtToEquity", "mostRecentQuarter",
    "earningsTimestampStart", "isEarningsDateEstimate", "totalAssets", "netExpenseRatio", "navPrice", "fundFamily",
    "category", "fundInceptionDate", "circulatingSupply", "maxSupply", "underlyingSymbol", "expireDate", "openInterest",
    "sector", "industry", "country", "fullTimeEmployees", "website", "longBusinessSummary", "description",
)


def _numero(v) -> float | None:
    return None if v is None or v != v else float(v)


def _preco(v) -> float | None:
    """O Yahoo às vezes manda zero no lugar de um preço que não tem."""
    return _numero(v) or None


def ler_historico(simbolo: str, agora: dt.datetime, criar_ticker=yf.Ticker) -> Historico:
    tudo, meta = _consultar(simbolo, criar_ticker, actions=True, period="max")
    tabela = _com_fechamento(tudo, simbolo)
    todos, ultimo = _pontos(tabela), tabela.iloc[-1]
    pontos, tres_meses = parte_confiavel(todos), _meses_antes(todos[-1][0], 3)
    volumes = [float(v) for q, v in tabela["Volume"].iloc[:-1].items() if v == v and q.date() >= tres_meses]
    quando, encerrado = _hora_e_pregao(tabela, meta, agora)
    return Historico(
        simbolo=simbolo, pontos=ralear(pontos), lido_em=agora, quando=quando, encerrado=encerrado,
        nome=limpar_nome(meta.get("longName") or meta.get("shortName")) or None, moeda=meta.get("currency"),
        bolsa=meta.get("fullExchangeName"), tipo=meta.get("instrumentType"), cortado=len(pontos) < len(todos),
        abertura=_preco(ultimo["Open"]), maxima=_preco(ultimo["High"]), minima=_preco(ultimo["Low"]),
        volume=_numero(ultimo["Volume"]),
        volume_medio=sum(volumes) / len(volumes) if volumes and todos[0][0] <= tres_meses else None,
        minima_52=_preco(meta.get("fiftyTwoWeekLow")), maxima_52=_preco(meta.get("fiftyTwoWeekHigh")),
        # Da tabela inteira: um dividendo pode cair num dia sem fechamento.
        dividendos=tuple((q.date(), float(v)) for q, v in tudo["Dividends"].items() if v == v and v > 0),
    )


def ler_ficha(simbolo: str, agora: dt.datetime, criar_ticker=yf.Ticker) -> Ficha:
    try:
        info = criar_ticker(simbolo).info or {}
    except Exception as e:
        if isinstance(e, requests.exceptions.HTTPError) and e.response is not None and e.response.status_code == 404:
            raise ErroFonte(Falha.SEM_DADOS, simbolo) from e
        raise _erro(e) from e
    if not info.get("symbol") or not info.get("quoteType"):  # para código desconhecido vem quase vazio, sem erro
        raise ErroFonte(Falha.SEM_DADOS, simbolo)
    # Só valores simples e números de verdade: o Yahoo às vezes manda "Infinity" como texto.
    campos = {k: v for k in CAMPOS if (v := info.get(k)) is not None and v == v}
    textos = {"exchangeTimezoneName", "financialCurrency", "fundFamily", "category", "underlyingSymbol", "sector",
              "industry", "country", "website", "longBusinessSummary", "description"}
    return Ficha(simbolo, {k: v for k, v in campos.items() if isinstance(v, str) == (k in textos)}, agora)


def ler(parte: str, simbolo: str, agora: dt.datetime, criar_ticker=yf.Ticker) -> Historico | Ficha:
    return {"historico": ler_historico, "ficha": ler_ficha}[parte](simbolo, agora, criar_ticker)
