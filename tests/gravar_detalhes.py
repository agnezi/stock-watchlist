"""Grava em tests/dados/detalhes.json respostas REAIS do Yahoo para a tela de detalhes.

Uso: .venv/bin/python tests/gravar_detalhes.py
O programa nunca lê este arquivo; ele existe só para os testes.
"""
import datetime as dt
import json
import os
import pathlib

os.environ["YF_DISABLE_CURL_CFFI"] = "1"  # ver README
import yfinance as yf  # noqa: E402

DESTINO = pathlib.Path(__file__).parent / "dados" / "detalhes.json"
COMPLETOS = ["PETR4.SA", "MXRF11.SA", "IVVB11.SA", "AAPL", "BTC-USD", "^BVSP", "CMIG4.SA"]
# Casos em que os números do Yahoo pedem cuidado: units, recibos, balanço em outra moeda, preço em centavos.
CURTOS = ["TAEE11.SA", "SANB11.SA", "TSM", "VOD.L", "IVV", "GC=F"]
META = ("symbol", "currency", "shortName", "longName", "instrumentType", "exchangeTimezoneName", "fullExchangeName",
        "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "regularMarketTime")
# Lista fechada: nada de endereço, telefone ou nomes de diretores.
INFO = ("symbol", "quoteType", "currency", "financialCurrency", "exchangeTimezoneName",
        "marketCap", "sharesOutstanding", "impliedSharesOutstanding", "trailingPE", "trailingEps", "priceToBook",
        "bookValue", "beta", "beta3Year", "totalRevenue", "netIncomeToCommon", "profitMargins", "returnOnEquity",
        "totalDebt", "debtToEquity", "mostRecentQuarter", "earningsTimestampStart", "isEarningsDateEstimate",
        "dividendRate", "dividendYield", "trailingAnnualDividendRate", "trailingAnnualDividendYield", "exDividendDate",
        "averageVolume", "totalAssets", "netExpenseRatio", "navPrice", "fundFamily", "category", "fundInceptionDate",
        "circulatingSupply", "maxSupply", "underlyingSymbol", "expireDate", "openInterest",
        "sector", "industry", "country", "fullTimeEmployees", "website", "longBusinessSummary", "description")


def gravar(simbolo: str, completo: bool) -> dict:
    ticker = yf.Ticker(simbolo)
    tabela = ticker.history(period="max", interval="1d", auto_adjust=False, actions=True, timeout=15)
    ultimo = tabela.index[-1].date()
    perto = [dt.date(ultimo.year - anos, ultimo.month, ultimo.day) for anos in (5, 10)]
    v = tabela["Close"].tolist()
    salto = {j for i in range(1, len(v)) if not 0.2 < v[i] / v[i - 1] < 5 for j in (i - 1, i)}
    linhas = []
    for i, (quando, l) in enumerate(tabela.iterrows()):
        idade = (ultimo - quando.date()).days
        if idade <= (400 if completo else 30) or completo and (
                i % 25 == 0 or i in salto or any(abs((quando.date() - p).days) <= 12 for p in perto)):
            linhas.append([quando.isoformat()] + [None if x != x else round(float(x), 6)
                                                  for x in (l.Open, l.High, l.Low, l.Close, l.Volume)])
    meta, info = ticker.history_metadata, ticker.info
    pregao = meta["currentTradingPeriod"]["regular"]
    return {
        "meta": {k: str(meta[k]) if k == "regularMarketTime" else meta[k] for k in META if k in meta}
        | {"currentTradingPeriod": {"regular": {k: pregao[k].isoformat() for k in ("start", "end")}}},
        "historico": linhas,
        "dividendos": [[q.isoformat(), float(d)] for q, d in tabela["Dividends"].items() if d],
        "info": {k: info[k] for k in INFO if k in info},
    }


if __name__ == "__main__":
    yf.config.debug.hide_exceptions = False
    dados = {}
    for simbolo in COMPLETOS + CURTOS:  # um por vez: em paralelo o cache do yfinance trava
        dados[simbolo] = gravar(simbolo, simbolo in COMPLETOS)
        d = dados[simbolo]
        print(simbolo, len(d["historico"]), "linhas,", len(d["dividendos"]), "dividendos,", len(d["info"]), "campos,",
              d["historico"][-1], d["meta"]["regularMarketTime"])
    DESTINO.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
