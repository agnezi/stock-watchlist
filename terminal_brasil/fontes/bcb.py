"""Banco Central: SGS, PTAX e Focus, pela biblioteca python-bcb."""
import datetime as dt

import httpx
from bcb import PTAX, Expectativas, sgs
from bcb.exceptions import BCBError

from ..modelo import BRASILIA, ErroFonte, Falha, Leitura

TEMPO_LIMITE = 10
SELIC, CDI, IPCA_MES, IPCA_12M = 432, 4389, 433, 13522
FOCUS_INDICADORES = ("Selic", "IPCA", "Câmbio", "PIB Total")


def _erro(e: Exception) -> ErroFonte:
    causa: BaseException | None = e
    while causa:
        if isinstance(causa, httpx.TransportError):
            return ErroFonte(Falha.SEM_CONEXAO, e)
        causa = causa.__cause__ or causa.__context__
    return ErroFonte(Falha.ERRO_API, e)


def _tabela(consulta):
    """Executa a consulta e troca qualquer erro por ErroFonte."""
    try:
        tabela = consulta()
    except (BCBError, httpx.HTTPError, ValueError, KeyError) as e:
        raise _erro(e) from e
    if tabela.empty:
        raise ErroFonte(Falha.SEM_DADOS)
    return tabela


def ler_sgs(codigo: int, agora: dt.datetime) -> Leitura:
    hoje = agora.date()

    def consultar(dias: int):
        return _tabela(lambda: sgs.get(codigo, start=hoje - dt.timedelta(days=dias), end=hoje, timeout=TEMPO_LIMITE))

    try:
        tabela = consultar(400)
    except ErroFonte as e:
        if e.falha is not Falha.ERRO_API:
            raise
        # O BCB às vezes devolve um 304 vazio para um período; outra data inicial resolve.
        tabela = consultar(401)
    serie = tabela.iloc[:, 0].dropna().sort_index()
    # A meta da Selic vem preenchida até a próxima reunião do Copom: corta o futuro.
    pontos = tuple((q.date(), float(v)) for q, v in serie.items() if q.date() <= hoje)
    if not pontos:
        raise ErroFonte(Falha.SEM_DADOS)
    return Leitura(chave=f"sgs:{codigo}", pontos=pontos, lido_em=agora)


def ler_ptax(agora: dt.datetime) -> Leitura:
    hoje = agora.date()

    def consultar():
        ep = PTAX(timeout=TEMPO_LIMITE).get_endpoint("CotacaoDolarPeriodo")
        return ep.query().parameters(dataInicial=hoje - dt.timedelta(days=45), dataFinalCotacao=hoje).collect()

    t = _tabela(consultar).sort_values("dataHoraCotacao")
    ultima = t.iloc[-1]
    return Leitura(
        chave="ptax", lido_em=agora, moeda="BRL", compra=float(ultima.cotacaoCompra),
        pontos=tuple((q.date(), float(v)) for q, v in zip(t.dataHoraCotacao, t.cotacaoVenda)),
        quando=ultima.dataHoraCotacao.to_pydatetime(warn=False).replace(tzinfo=BRASILIA),
    )


def ler_focus(indicador: str, ano: int, agora: dt.datetime) -> Leitura:
    """Mediana do Focus para o ano, na base de 30 dias (baseCalculo 0)."""

    def consultar():
        ep = Expectativas(timeout=TEMPO_LIMITE).get_endpoint("ExpectativasMercadoAnuais")
        q = ep.query().filter(ep.Indicador == indicador, ep.DataReferencia == str(ano), ep.baseCalculo == 0)
        return q.orderby(ep.Data.desc()).limit(1).collect()

    t = _tabela(consultar)
    t = t[t.baseCalculo == 0].dropna(subset=["Mediana"])
    if t.empty:
        raise ErroFonte(Falha.SEM_DADOS)
    linha = t.sort_values("Data").iloc[-1]
    return Leitura(chave=f"focus:{indicador}:{ano}", pontos=((linha.Data.date(), float(linha.Mediana)),), lido_em=agora)
