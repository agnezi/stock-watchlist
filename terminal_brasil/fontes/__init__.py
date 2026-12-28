"""De onde vem cada número. A chave identifica a fonte: yahoo:PETR4.SA, sgs:432, ptax, focus:Selic:2027."""
import datetime as dt

from ..modelo import Leitura
from . import bcb, yahoo


def ler_chave(chave: str, agora: dt.datetime, criar_ticker=yahoo.yf.Ticker) -> Leitura:
    fonte, _, resto = chave.partition(":")
    if fonte == "yahoo":
        return yahoo.ler_ativo(resto, agora, criar_ticker)
    if fonte == "longo":
        return yahoo.ler_longo(resto, agora, criar_ticker)
    if fonte == "sgs":
        return bcb.ler_sgs(int(resto), agora)
    if fonte == "ptax":
        return bcb.ler_ptax(agora)
    indicador, _, ano = resto.rpartition(":")
    return bcb.ler_focus(indicador, int(ano), agora)
