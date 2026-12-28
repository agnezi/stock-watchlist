"""Respostas reais do Yahoo gravadas em 28/12/2026, servidas no lugar da internet para a tela de detalhes."""
import datetime as dt
import functools
import json
from zoneinfo import ZoneInfo

import pandas as pd

from tests.conftest import DADOS

AGORA = dt.datetime(2026, 12, 28, 18, 0, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))


@functools.cache
def gravados() -> dict:
    return json.loads((DADOS / "detalhes.json").read_text(encoding="utf-8"))


class TickerDetalhado:
    """Imita yfinance.Ticker com os dados gravados; `erro_historico` e `erro_info` simulam falhas."""

    erro_historico = erro_info = None

    def __init__(self, simbolo):
        self.dados = gravados().get(simbolo)

    def history(self, **opcoes):
        assert opcoes["auto_adjust"] is False, "preço ajustado não é o preço negociado"
        assert opcoes["actions"] is True and opcoes["period"] == "max"
        if self.erro_historico:
            raise self.erro_historico
        if self.dados is None:
            return pd.DataFrame()
        linhas = {q: valores for q, *valores in self.dados["historico"]}
        dividendos = dict(self.dados["dividendos"])
        dias = sorted(linhas.keys() | dividendos.keys(), key=dt.datetime.fromisoformat)
        fuso = self.dados["meta"]["exchangeTimezoneName"]
        tabela = pd.DataFrame([linhas.get(q, [None] * 5) for q in dias], dtype=float,
                              columns=["Open", "High", "Low", "Close", "Volume"],
                              index=pd.to_datetime(dias, utc=True).tz_convert(fuso))
        tabela["Dividends"] = [dividendos.get(q, 0.0) for q in dias]
        return tabela

    @property
    def history_metadata(self):
        if self.dados is None:
            return {}
        meta = self.dados["meta"]
        pregao = {k: pd.Timestamp(q) for k, q in meta["currentTradingPeriod"]["regular"].items()}
        return meta | {"regularMarketTime": pd.Timestamp(meta["regularMarketTime"]),
                       "currentTradingPeriod": {"regular": pregao}}

    @property
    def info(self):
        if self.erro_info:
            raise self.erro_info
        # Para um código sem ficha, o yfinance devolve só este campo vazio.
        return dict(self.dados["info"]) if self.dados else {"trailingPegRatio": None}
