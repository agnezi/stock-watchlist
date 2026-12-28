"""Grava respostas REAIS das APIs em tests/dados, para os testes rodarem sem internet.

Uso: .venv/bin/python tests/gravar_dados.py bcb|yahoo|longo
O programa nunca lê estes arquivos; eles existem só para os testes.
"""
import datetime as dt
import json
import pathlib
import sys

PASTA = pathlib.Path(__file__).parent / "dados"
SIMBOLOS = ["PETR4.SA", "VALE3.SA", "ITUB4.SA", "BBAS3.SA", "WEGE3.SA", "EMBJ3.SA", "MGLU3.SA",
            "^BVSP", "BZ=F", "GC=F", "BTC-USD", "AAPL", "DIVO11.SA", "IVVB11.SA", "IVV", "QQQ"]


def gravar_bcb() -> None:
    import httpx
    import bcb.http
    from bcb import PTAX, Expectativas, sgs

    indice, atual = [], {"nome": ""}

    class Gravador(httpx.HTTPTransport):
        def handle_request(self, request):
            resposta = super().handle_request(request)
            resposta.read()
            url = str(request.url)
            nome = atual["nome"]
            if "metadata" in url:
                nome += "_metadata.xml"
            elif url.split("?")[0].endswith("/odata/"):
                nome += "_raiz.json"
            else:
                nome += ".json"
            (PASTA / nome).write_bytes(resposta.content)
            indice.append({"url": url, "status": resposta.status_code, "arquivo": nome})
            return resposta

    bcb.http._CLIENT = httpx.Client(transport=Gravador(), timeout=20, follow_redirects=True)
    ini, fim = dt.date(2025, 12, 1), dt.date(2026, 12, 23)
    for codigo, ate in ((432, dt.date(2027, 1, 31)), (4389, fim), (433, fim), (13522, fim)):
        atual["nome"] = f"sgs_{codigo}"
        sgs.get(codigo, start=ini, end=ate, timeout=20)
    atual["nome"] = "ptax"
    ep = PTAX(timeout=20).get_endpoint("CotacaoDolarPeriodo")
    ep.query().parameters(dataInicial=dt.date(2026, 11, 10), dataFinalCotacao=fim).collect()
    atual["nome"] = "focus"
    ep = Expectativas(timeout=20).get_endpoint("ExpectativasMercadoAnuais")
    for ind, slug in (("Selic", "selic"), ("IPCA", "ipca"), ("Câmbio", "cambio"), ("PIB Total", "pib")):
        atual["nome"] = f"focus_{slug}"
        # Sem filtrar baseCalculo: guarda as duas linhas por data que a API devolve.
        ep.query().filter(ep.Indicador == ind, ep.DataReferencia == "2027").orderby(ep.Data.desc()).limit(6).collect()
    for i in indice:
        print(i["status"], i["arquivo"], i["url"][:130])


def gravar_yahoo() -> None:
    import os
    os.environ["YF_DISABLE_CURL_CFFI"] = "1"  # ver terminal_brasil/fontes/yahoo.py
    import yfinance as yf

    yf.config.debug.hide_exceptions = False

    def um(s):
        t = yf.Ticker(s)
        df = t.history(start="2026-06-01", interval="1d", auto_adjust=False, actions=False, timeout=15)
        m = t.history_metadata
        meta = {k: m.get(k) for k in ("symbol", "currency", "shortName", "longName", "instrumentType", "exchangeTimezoneName")}
        q = m.get("regularMarketTime")
        meta["regularMarketTime"] = q.isoformat() if hasattr(q, "isoformat") else q
        pregao = m["currentTradingPeriod"]["regular"]
        meta["currentTradingPeriod"] = {"regular": {k: pregao[k].isoformat() for k in ("start", "end")}}
        coluna = {nome: [[d.isoformat(), None if v != v else float(v)] for d, v in df[nome].items()] for nome in ("Close", "Open")}
        return s, {"meta": meta, "fechamentos": coluna["Close"], "aberturas": coluna["Open"]}

    dados = dict(um(s) for s in SIMBOLOS)  # um por vez: em paralelo o cache do yfinance trava
    (PASTA / "yahoo.json").write_text(json.dumps(dados, ensure_ascii=False, indent=0), encoding="utf-8")
    for s, d in dados.items():
        ate = [c for q, c in d["fechamentos"] if q[:10] <= "2026-12-23" and c is not None]
        print(s, len(d["fechamentos"]), "ultimo", d["fechamentos"][-1], "| 23/12:", round(ate[-1], 4), f"{ate[-1]/ate[-2]*100-100:+.2f}%", d["meta"]["currency"], d["meta"]["regularMarketTime"])


def gravar_longo() -> None:
    """Histórico completo, raleado: guarda o começo, os arredores de 1, 5 e 10 anos atrás e um dia a cada 25."""
    import os
    os.environ["YF_DISABLE_CURL_CFFI"] = "1"
    import yfinance as yf

    yf.config.debug.hide_exceptions = False
    perto = [dt.date(ano, 12, 24) for ano in (2026, 2025, 2021, 2016)]
    dados = {}
    for s in SIMBOLOS + ["CMIG4.SA"]:  # a CMIG4 tem preços antigos fora de escala
        t = yf.Ticker(s)
        serie = t.history(period="max", interval="1d", auto_adjust=False, actions=False, timeout=15)["Close"].dropna()
        v = serie.tolist()
        salto = {j for i in range(1, len(v)) if not 0.2 < v[i] / v[i - 1] < 5 for j in (i - 1, i)}
        dados[s] = [[d.isoformat(), float(c)] for i, (d, c) in enumerate(serie.items())
                    if i % 25 == 0 or i in salto or any(abs((d.date() - p).days) <= 25 for p in perto)]
        print(s, len(serie), "->", len(dados[s]), dados[s][0])
    (PASTA / "yahoo_longo.json").write_text(json.dumps(dados), encoding="utf-8")


if __name__ == "__main__":
    {"bcb": gravar_bcb, "yahoo": gravar_yahoo, "longo": gravar_longo}[sys.argv[1]]()
