import datetime as dt

import pytest
import requests

from terminal_brasil.fontes import yahoo
from terminal_brasil.modelo import ErroFonte, Falha, variacoes_longas
from tests.conftest import AGORA


@pytest.mark.parametrize("simbolo,preco,variacao", [
    ("PETR4.SA", 41.04, 0.59), ("VALE3.SA", 55.10, 0.29), ("ITUB4.SA", 39.23, 0.95), ("BBAS3.SA", 14.44, -0.41),
    ("WEGE3.SA", 47.09, 0.34), ("EMBJ3.SA", 115.47, 3.42), ("MGLU3.SA", 8.96, 3.23), ("^BVSP", 166987, 0.63)])
def test_precos_batem_com_valores_conhecidos(ticker_gravado, simbolo, preco, variacao):
    l = yahoo.ler_ativo(simbolo, AGORA, ticker_gravado)
    assert round(l.valor, 2) == preco
    assert round(l.variacao, 2) == variacao
    assert l.data == dt.date(2026, 12, 23)


def test_periodo_da_petrobras_bate_com_valores_conhecidos(ticker_gravado):
    pts = yahoo.ler_ativo("PETR4.SA", AGORA, ticker_gravado).periodo(6)
    menor, maior = min(pts, key=lambda p: p[1]), max(pts, key=lambda p: p[1])
    assert pts[0][0] == dt.date(2026, 6, 23)
    assert round(pts[-1][1] / pts[0][1] * 100 - 100, 2) == 4.35
    assert (round(menor[1], 2), menor[0]) == (37.77, dt.date(2026, 7, 6))
    assert (round(maior[1], 2), maior[0]) == (59.68, dt.date(2026, 10, 16))


def test_guarda_moeda_nome_e_hora_do_preco_em_brasilia(ticker_gravado):
    ticker_gravado.ate = "2026-12-28"
    l = yahoo.ler_ativo("AAPL", AGORA, ticker_gravado)
    assert (l.moeda, l.nome, l.tipo) == ("USD", "Apple Inc.", "EQUITY")
    assert l.quando.isoformat() == "2026-12-28T17:07:48-03:00"


def test_dia_sem_preco_e_ignorado_e_nao_vira_zero(ticker_gravado):
    original = ticker_gravado.history

    def com_buraco(self, **k):
        df = original(self, **k)
        df.iloc[-1, 0] = float("nan")
        return df

    ticker_gravado.history = com_buraco
    l = yahoo.ler_ativo("PETR4.SA", AGORA, ticker_gravado)
    assert (round(l.valor, 2), l.data) == (40.80, dt.date(2026, 12, 22))
    assert l.abertura == 40.75  # a abertura é a do mesmo dia do preço


def erros():
    from yfinance.exceptions import YFPricesMissingError, YFRateLimitError
    return [(requests.exceptions.ConnectionError("x"), Falha.SEM_CONEXAO), (requests.exceptions.Timeout("x"), Falha.SEM_CONEXAO),
            (YFRateLimitError(), Falha.LIMITE), (YFPricesMissingError("XPTO3.SA", ""), Falha.SEM_DADOS),
            (KeyError("chart"), Falha.ERRO_API)]


@pytest.mark.parametrize("erro,falha", erros())
def test_cada_erro_vira_a_falha_certa(ticker_gravado, erro, falha):
    ticker_gravado.erro = erro
    with pytest.raises(ErroFonte) as e:
        yahoo.ler_ativo("PETR4.SA", AGORA, ticker_gravado)
    assert e.value.falha is falha


def test_tabela_vazia_e_falha_e_nao_numero(ticker_gravado):
    ticker_gravado.ate = "2000-01-01"
    with pytest.raises(ErroFonte) as e:
        yahoo.ler_ativo("PETR4.SA", AGORA, ticker_gravado)
    assert e.value.falha is Falha.SEM_DADOS


def test_yfinance_nao_esconde_erros_e_usa_requests():
    import yfinance
    import yfinance._http as http
    assert yfinance.config.debug.hide_exceptions is False
    assert http.HAS_CURL_CFFI is False


def test_busca_devolve_codigo_exato_nome_e_bolsa():
    class Busca:
        def __init__(self, texto, **k):
            self.quotes = [{"symbol": "PBR", "shortname": "Petroleo  Brasileiro", "exchDisp": "NYSE", "quoteType": "EQUITY"},
                           {"symbol": "PETR4.SA", "longname": "Petrobras", "exchDisp": "São Paulo", "quoteType": "EQUITY"},
                           {"index": "sem-codigo"}]
    r = yahoo.buscar("petrobras", Busca)
    assert [(x.simbolo, x.nome, x.bolsa) for x in r] == [("PBR", "Petroleo Brasileiro", "NYSE"), ("PETR4.SA", "Petrobras", "São Paulo")]


def test_busca_sem_internet_avisa():
    def cai(*a, **k):
        raise requests.exceptions.ConnectionError("x")
    with pytest.raises(ErroFonte) as e:
        yahoo.buscar("petrobras", cai)
    assert e.value.falha is Falha.SEM_CONEXAO


def test_hora_de_outro_dia_nao_e_atribuida_ao_preco(ticker_gravado):
    # Preço de 23/12 com horário de 28/12: melhor mostrar só a data do pregão.
    l = yahoo.ler_ativo("PETR4.SA", AGORA, ticker_gravado)
    assert l.data == dt.date(2026, 12, 23) and l.quando is None


# Valores calculados direto da API do Yahoo, sem yfinance e sem este programa.
@pytest.mark.parametrize("simbolo,um,cinco,dez,total,desde", [
    ("PETR4.SA", 35.40, 44.86, 188.20, 598.55, 2000), ("MGLU3.SA", 1.27, -83.78, 143.38, 95.67, 2011),
    ("AAPL", 25.73, 94.25, 1075.52, 266698.09, 1980), ("BTC-USD", -46.23, -7.45, 4997.57, 10176.69, 2014)])
def test_variacoes_longas_batem_com_a_api(ticker_gravado, simbolo, um, cinco, dez, total, desde):
    longo = yahoo.ler_longo(simbolo, AGORA, ticker_gravado)
    v = variacoes_longas(yahoo.ler_ativo(simbolo, AGORA, ticker_gravado), longo)
    assert {k: round(x, 2) for k, x in v.items()} == {1: um, 5: cinco, 10: dez, "total": total}
    assert longo.chave == f"longo:{simbolo}" and longo.pontos[0][0].year == desde


def test_precos_antigos_da_cemig_fora_de_escala_nao_entram_no_total(ticker_gravado):
    longo = yahoo.ler_longo("CMIG4.SA", AGORA, ticker_gravado)
    assert longo.cortado and longo.pontos[0][0] == dt.date(2006, 5, 9)
    assert round(longo.pontos[0][1], 4) == 6.8183
    assert not yahoo.ler_longo("AAPL", AGORA, ticker_gravado).cortado


# Valores lidos direto da API do Yahoo, sem yfinance e sem este programa.
@pytest.mark.parametrize("simbolo,abertura", [
    ("PETR4.SA", 40.26), ("VALE3.SA", 55.11), ("MGLU3.SA", 8.67), ("AAPL", 342.47), ("BTC-USD", 47983.52), ("^BVSP", 165946.0)])
def test_abertura_do_dia_do_preco_bate_com_a_api(ticker_gravado, simbolo, abertura):
    l = yahoo.ler_ativo(simbolo, AGORA, ticker_gravado)
    assert (round(l.abertura, 2), l.data, l.encerrado) == (abertura, dt.date(2026, 12, 23), True)


@pytest.mark.parametrize("vazia", [0.0, float("nan")])
def test_abertura_zerada_ou_vazia_e_ausente(ticker_gravado, vazia):
    original = ticker_gravado.history

    def sem_abertura(self, **k):
        df = original(self, **k)
        df.loc[df.index[-1], "Open"] = vazia
        return df

    ticker_gravado.history = sem_abertura
    l = yahoo.ler_ativo("PETR4.SA", AGORA, ticker_gravado)
    assert l.abertura is None and round(l.valor, 2) == 41.04


@pytest.mark.parametrize("simbolo,hora", [("PETR4.SA", "17:07"), ("AAPL", "17:08"), ("BTC-USD", "17:08")])
def test_com_o_pregao_em_andamento_ainda_nao_ha_fechamento(ticker_gravado, simbolo, hora):
    ticker_gravado.ate = "2026-12-28"
    agora = dt.datetime.fromisoformat(f"2026-12-28 {hora}").replace(tzinfo=AGORA.tzinfo)
    l = yahoo.ler_ativo(simbolo, agora, ticker_gravado)
    assert l.data == dt.date(2026, 12, 28) and l.encerrado is (None if simbolo == "PETR4.SA" else False)
