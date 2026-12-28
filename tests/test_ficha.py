"""Contas e textos da tela de detalhes, e a leitura das duas partes (histórico e ficha)."""
import datetime as dt
import json

import pytest
import requests
from yfinance.exceptions import YFRateLimitError

from terminal_brasil.armazenamento import Armazem
from terminal_brasil.ficha import (LIMITE_ATIVOS, Acervo, Ficha, Historico, colunas, dividendos_12m, ralear, resumido,
                                   secoes, sobre, tipo_do_ativo, trecho, variacoes)
from terminal_brasil.fontes.yahoo_detalhes import CAMPOS, ler
from terminal_brasil.modelo import ErroFonte, Falha
from tests.conftest import exige
from tests.detalhes_gravados import AGORA, TickerDetalhado, gravados

exige("detalhes.json", modulo=True)


def historico(simbolo) -> Historico:
    return ler("historico", simbolo, AGORA, TickerDetalhado)


def ficha(simbolo) -> Ficha:
    return ler("ficha", simbolo, AGORA, TickerDetalhado)


def quadro(simbolo) -> dict:
    return {s.titulo: s for s in secoes(historico(simbolo), ficha(simbolo), AGORA)}


# --- leitura ---

def test_historico_traz_o_ultimo_pregao_inteiro():
    h = historico("PETR4.SA")
    assert (h.valor, h.data, h.anterior) == (41.580002, dt.date(2026, 12, 28), (dt.date(2026, 12, 23), 41.040001))
    assert (h.abertura, h.maxima, h.minima, h.volume) == (41.040001, 41.68, 40.91, 45522300)
    assert (h.minima_52, h.maxima_52) == (29.53, 59.79)
    assert h.quando == dt.datetime(2026, 12, 28, 17, 44, 31, tzinfo=AGORA.tzinfo)
    assert (h.nome, h.moeda, h.bolsa) == ("Petróleo Brasileiro S.A. - Petrobras", "BRL", "São Paulo")
    assert h.lido_em == AGORA and not h.cortado


def test_volume_medio_bate_com_a_media_de_3_meses_do_yahoo():
    for simbolo in ("PETR4.SA", "MXRF11.SA", "AAPL"):
        assert historico(simbolo).volume_medio == pytest.approx(gravados()[simbolo]["info"]["averageVolume"], rel=0.02)


def test_hora_do_preco_fica_no_horario_de_brasilia():
    assert historico("AAPL").quando == dt.datetime(2026, 12, 28, 17, 59, 37, tzinfo=AGORA.tzinfo)


def test_historico_fora_de_escala_e_cortado():
    h = historico("CMIG4.SA")
    assert h.cortado and h.pontos[0] == (dt.date(2006, 5, 9), pytest.approx(6.82, abs=0.01))


def test_ficha_guarda_so_os_campos_usados():
    f = ficha("AAPL")
    assert set(f.campos) <= set(CAMPOS) and f.campos["trailingPE"] == 38.26949
    assert not {"companyOfficers", "phone", "address1"} & set(CAMPOS)
    # Campos que o Yahoo devolve em unidades trocadas ou misturando moedas não entram no programa.
    assert not {"dividendYield", "trailingAnnualDividendYield", "trailingAnnualDividendRate"} & set(CAMPOS)


@pytest.mark.parametrize("parte", ["historico", "ficha"])
def test_codigo_sem_dados_e_falha_e_nao_leitura_vazia(parte):
    with pytest.raises(ErroFonte) as e:
        ler(parte, "NAOEXISTE", AGORA, TickerDetalhado)
    assert e.value.falha is Falha.SEM_DADOS


@pytest.mark.parametrize("erro, falha", [
    (YFRateLimitError(), Falha.LIMITE), (requests.exceptions.ConnectionError(), Falha.SEM_CONEXAO),
    (requests.exceptions.HTTPError("401"), Falha.ERRO_API), (KeyError("x"), Falha.ERRO_API)])
def test_erros_viram_falhas_conhecidas(erro, falha):
    ticker = type("T", (TickerDetalhado,), {"erro_historico": erro, "erro_info": erro})
    for parte in ("historico", "ficha"):
        with pytest.raises(ErroFonte) as e:
            ler(parte, "PETR4.SA", AGORA, ticker)
        assert e.value.falha is falha


def test_ficha_404_quer_dizer_que_o_yahoo_nao_tem_o_ativo():
    resposta = requests.Response()
    resposta.status_code = 404
    ticker = type("T", (TickerDetalhado,), {"erro_info": requests.exceptions.HTTPError(response=resposta)})
    with pytest.raises(ErroFonte) as e:
        ler("ficha", "PETR4.SA", AGORA, ticker)
    assert e.value.falha is Falha.SEM_DADOS


# --- contas: gabarito tirado da API de gráficos do Yahoo, sem o yfinance ---

def test_variacoes_partem_do_ultimo_fechamento_ate_a_data():
    assert {n: round(v, 2) for n, v in variacoes(historico("PETR4.SA"))} == {
        "Semana": 0.02, "Mês": -1.33, "6 meses": 9.25, "No ano": 34.91, "1 ano": 36.73, "5 anos": 44.48,
        "10 anos": 181.33, "Total": 607.74}


def test_ativo_novo_nao_tem_variacao_antiga_inventada():
    h = historico("TSM")  # gravado só com um mês de preços
    v = dict(variacoes(h))
    assert v["Semana"] is not None and v["1 ano"] is None and v["5 anos"] is None and v["No ano"] is None


def test_trecho_do_grafico_usa_a_mesma_base_da_tabela():
    h = historico("PETR4.SA")
    for meses, inicio, nome in ((1, (2026, 11, 27), "Mês"), (6, (2026, 6, 26), "6 meses"), (12, (2025, 12, 26), "1 ano"),
                                (60, (2021, 12, 28), "5 anos"), (None, (2000, 1, 3), "Total")):
        pontos = trecho(h.pontos, meses)
        assert pontos[0][0] == dt.date(*inicio)
        assert (pontos[-1][1] / pontos[0][1] - 1) * 100 == pytest.approx(dict(variacoes(h))[nome])


def test_dividendos_de_12_meses_somam_os_pagamentos_recebidos():
    soma, rendimento, quantos = dividendos_12m(historico("PETR4.SA"))
    assert (round(soma, 6), round(rendimento, 2), quantos) == (5.109906, 12.29, 5)
    soma, rendimento, quantos = dividendos_12m(historico("MXRF11.SA"))
    assert (round(soma, 6), round(rendimento, 2), quantos) == (1.184536, 13.40, 12)


def test_ralear_guarda_o_que_as_contas_e_os_graficos_usam():
    inicio = dt.date(1996, 1, 1)
    pontos = tuple((inicio + dt.timedelta(days=i), 100 + (i * 7919 % 997) / 10) for i in range(11_320))
    ralos = ralear(pontos)
    assert len(ralos) < 3500
    assert ralos[0] == pontos[0] and ralos[-1] == pontos[-1]
    assert trecho(ralos, 60) == trecho(pontos, 60) and trecho(ralos, 120)[0] == trecho(pontos, 120)[0]
    for medida in (min, max):
        assert medida(v for _, v in ralos) == medida(v for _, v in pontos)


def test_colunas_do_grafico_seguem_o_calendario():
    dia = dt.date(2026, 1, 1)
    # Dez dias seguidos e depois um salto de 90 dias: o salto tem de ocupar o espaço de 90 dias.
    pontos = [(dia + dt.timedelta(days=i), float(i)) for i in range(10)] + [(dia + dt.timedelta(days=99), 50.0)]
    saida = colunas(pontos, 100)
    assert len(saida) == 100 and saida[0] == pontos[0] and saida[-1] == pontos[-1]
    assert saida[50] == pontos[9]


def test_colunas_preservam_minima_e_maxima():
    pontos = trecho(historico("PETR4.SA").pontos, 12)
    valores = [v for _, v in colunas(pontos, 40)]
    assert min(valores) == min(v for _, v in pontos) and max(valores) == max(v for _, v in pontos)


def test_resumido():
    assert [resumido(v) for v in (568127782912, 45522300, 1804685148160, 99999, 0, None, -5906999808)] == [
        "568,13 bi", "45,52 mi", "1,80 tri", "99.999", "0", "—", "-5,91 bi"]


# --- seções ---

def test_acao_brasileira():
    q = quadro("PETR4.SA")
    assert list(q) == ["NEGOCIAÇÃO", "AVALIAÇÃO", "RESULTADOS", "DIVIDENDOS"]
    assert dict(q["NEGOCIAÇÃO"].linhas) == {
        "Abertura": "41,04", "Fechamento": "aberto", "Fechamento de 23/12": "41,04", "Mín. e máx. do dia": "40,91 a 41,68",
        "Mín. e máx. 52 sem.": "29,53 a 59,79", "Volume": "45.522.300", "Volume médio 3 m.": "53.282.077"}
    assert dict(q["AVALIAÇÃO"].linhas) == {
        "Valor de mercado": "R$ 568,13 bi", "P/L": "3,78", "P/VP": "1,06", "Lucro por ação": "R$ 11,01", "Beta": "-0,19"}
    assert q["NEGOCIAÇÃO"].nota == "pregão de 28/12 até 17:44"  # mínima, máxima e volume ainda são parciais
    assert dict(q["RESULTADOS"].linhas) == {
        "Receita": "R$ 589,94 bi", "Lucro líquido": "R$ 140,42 bi", "Margem líquida": "23,80%", "ROE": "30,24%",
        "Dívida total": "R$ 362,51 bi", "Dívida/patrimônio": "71,69%", "Próximo resultado": "—"}
    assert q["RESULTADOS"].nota == "balanço de 30/09/2026" and not q["RESULTADOS"].alerta
    linhas = q["DIVIDENDOS"].linhas
    assert linhas[:3] == [("Soma de 12 meses", "R$ 5,11"), ("Sobre o preço atual", "12,29%"), ("22/12/2026", "R$ 1,1873")]
    assert q["DIVIDENDOS"].nota == "pela data ex"


def test_fechamento_do_dia_segue_a_mesma_regra_da_tabela():
    def negociacao(simbolo, lido, visto=None):
        h = ler("historico", simbolo, lido, TickerDetalhado)
        s = secoes(h, None, visto or lido)[0]
        return dict(s.linhas)["Fechamento"], s.nota

    assert negociacao("PETR4.SA", AGORA) == ("aberto", "pregão de 28/12 até 17:44")
    assert negociacao("PETR4.SA", AGORA + dt.timedelta(hours=1)) == ("41,58", "pregão de 28/12")
    assert negociacao("PETR4.SA", AGORA, AGORA + dt.timedelta(hours=2)) == ("—", "pregão de 28/12 até 17:44")
    assert negociacao("AAPL", AGORA) == ("—", "pregão de 28/12 até 17:59")  # acabou agora: falta o leilão
    assert negociacao("VOD.L", AGORA) == ("127,05", "pregão de 24/12")
    assert negociacao("BTC-USD", AGORA)[0] == "aberto"


def test_volume_medio_de_3_meses_so_com_3_meses_de_historico():
    assert historico("TSM").volume_medio is None  # gravado só com um mês de preços


def test_fundo_imobiliario_com_balanco_velho_avisa():
    q = quadro("MXRF11.SA")
    assert q["RESULTADOS"].nota == "balanço de 30/06/2023" and q["RESULTADOS"].alerta
    assert (q["AVALIAÇÃO"].nota, q["AVALIAÇÃO"].alerta) == (q["RESULTADOS"].nota, True)  # P/VP e P/L saem dele
    assert ("Dívida total", "—") in q["RESULTADOS"].linhas
    assert ("01/12/2026", "R$ 0,0950") in q["DIVIDENDOS"].linhas


def test_fundo_sem_dividendos_e_sem_balanco():
    q = quadro("IVVB11.SA")
    assert list(q) == ["NEGOCIAÇÃO", "AVALIAÇÃO", "DIVIDENDOS"]
    assert dict(q["AVALIAÇÃO"].linhas)["P/L"] == "24,51" and dict(q["AVALIAÇÃO"].linhas)["Valor de mercado"] == "—"
    assert q["DIVIDENDOS"].linhas == [("Soma de 12 meses", "nenhum")]


def test_etf_americano():
    q = quadro("IVV")
    assert dict(q["FUNDO"].linhas) == {"Patrimônio": "US$ 853,38 bi", "Cota patrimonial": "US$ 742,60",
                                       "P/L da carteira": "22,39", "Taxa anual": "0,03%", "Beta 3 anos": "0,97"}
    assert "RESULTADOS" not in q and "DIVIDENDOS" in q


def test_criptomoeda_tem_volume_em_dolares_e_nada_de_empresa():
    q = quadro("BTC-USD")
    assert list(q) == ["NEGOCIAÇÃO", "MERCADO"]
    assert dict(q["NEGOCIAÇÃO"].linhas)["Volume"] == "US$ 21,64 bi"
    assert dict(q["MERCADO"].linhas) == {"Valor de mercado": "US$ 978,04 bi", "Em circulação": "20,13 mi",
                                         "Oferta máxima": "21,00 mi"}


def test_indice_nao_mostra_volume_zero():
    q = quadro("^BVSP")
    assert list(q) == ["NEGOCIAÇÃO"] and not any("olume" in rotulo for rotulo, _ in q["NEGOCIAÇÃO"].linhas)


def test_futuro_mostra_o_contrato():
    q = quadro("GC=F")
    assert dict(q["CONTRATO"].linhas) == {"Contrato": "GCG27.CMX", "Vencimento": "24/02/2027",
                                          "Contratos em aberto": "264.173"}


@pytest.mark.parametrize("simbolo", ["TAEE11.SA", "SANB11.SA"])
def test_unit_nao_mostra_numeros_que_o_yahoo_calcula_por_acao(simbolo):
    a = quadro(simbolo)["AVALIAÇÃO"]
    linhas = dict(a.linhas)
    assert linhas["Valor de mercado"] == linhas["P/L"] == linhas["Lucro por ação"] == "—"
    assert linhas["P/VP"] != "—" and "unit" in a.aviso


def test_balanco_em_outra_moeda_e_dito_e_nao_se_mistura():
    q = quadro("TSM")
    assert dict(q["AVALIAÇÃO"].linhas)["P/VP"] == "—" and "TWD" in q["AVALIAÇÃO"].aviso
    assert dict(q["AVALIAÇÃO"].linhas)["Valor de mercado"] == "US$ 1,80 tri"
    assert dict(q["RESULTADOS"].linhas)["Receita"] == "TWD 4,94 tri"


def test_preco_em_centavos_de_libra():
    q = quadro("VOD.L")
    a, r, d = (dict(q[n].linhas) for n in ("AVALIAÇÃO", "RESULTADOS", "DIVIDENDOS"))
    assert (a["Valor de mercado"], a["Lucro por ação"], a["P/L"]) == ("£ 29,44 bi", "£ -0,22", "—")
    assert r["Lucro líquido"] == "€ -5,91 bi" and d["19/11/2026"].startswith("GBp 1,9")


def test_sem_ficha_ficam_so_as_secoes_do_historico():
    h = historico("PETR4.SA")
    assert [s.titulo for s in secoes(h, None, AGORA)] == ["NEGOCIAÇÃO", "DIVIDENDOS"]


def test_proximo_resultado_so_se_ainda_nao_passou():
    assert dict(quadro("AAPL")["RESULTADOS"].linhas)["Próximo resultado"] == "28/01/2027 (estimado)"
    assert dict(quadro("PETR4.SA")["RESULTADOS"].linhas)["Próximo resultado"] == "—"  # o Yahoo só tem uma de 2025


@pytest.mark.parametrize("simbolo, tipo", [
    ("PETR4.SA", "ação"), ("MXRF11.SA", "fundo imobiliário"), ("IVVB11.SA", "fundo ou unit"), ("TAEE11.SA", "unit"),
    ("AAPL", "ação"), ("IVV", "ETF"), ("BTC-USD", "criptomoeda"), ("^BVSP", "índice"), ("GC=F", "contrato futuro")])
def test_tipo_do_ativo(simbolo, tipo):
    assert tipo_do_ativo(historico(simbolo), ficha(simbolo)) == tipo


def test_sobre_a_empresa():
    titulo, fatos, texto = sobre(historico("AAPL"), ficha("AAPL"))
    assert titulo == "EMPRESA" and texto == gravados()["AAPL"]["info"]["longBusinessSummary"]
    assert fatos == ["Technology", "Consumer Electronics", "United States", "167.000 funcionários", "www.apple.com"]
    titulo, fatos, texto = sobre(historico("IVV"), ficha("IVV"))
    assert titulo == "FUNDO" and fatos == ["iShares", "Large Blend", "desde 15/05/2000"]


def test_sobre_cripto_nao_repete_preco_de_outra_hora():
    _, _, texto = sobre(historico("BTC-USD"), ficha("BTC-USD"))
    inteiro = gravados()["BTC-USD"]["info"]["description"]
    assert "last known price" in inteiro and "last known price" not in texto and inteiro.startswith(texto) and texto


def test_sobre_sem_nada_a_dizer():
    assert sobre(historico("^BVSP"), ficha("^BVSP")) == ("SOBRE", [], "")


# --- o que fica guardado em disco ---

def test_acervo_reabre_com_as_mesmas_leituras(tmp_path):
    acervo = Acervo(Armazem(tmp_path))
    acervo.guardar("PETR4.SA", "Petrobras", historico("PETR4.SA"))
    acervo.guardar("PETR4.SA", "Petrobras", ficha("PETR4.SA"))
    novo = Acervo(Armazem(tmp_path))
    g = novo.obter("PETR4.SA")
    assert (g.historico, g.ficha) == (acervo.obter("PETR4.SA").historico, ficha("PETR4.SA"))
    assert g.historico.valor == 41.580002 and secoes(g.historico, g.ficha, AGORA) == secoes(historico("PETR4.SA"), g.ficha, AGORA)
    assert novo.obter("AAPL") is None


def test_acervo_guarda_os_20_ultimos_abertos(tmp_path):
    acervo, h = Acervo(Armazem(tmp_path)), historico("TSM")
    for i in range(LIMITE_ATIVOS):
        acervo.guardar(f"A{i}", f"Ativo {i}", h)
    acervo.abrir("A0")  # voltou a ser usado: quem sai é o A1
    acervo.guardar("NOVO", "Novo", h)
    assert LIMITE_ATIVOS == 20 and len(acervo.recentes()) == 20
    assert [s for s, _ in acervo.recentes()[:2]] == ["NOVO", "A0"] and acervo.obter("A1") is None
    assert [s for s, _ in Acervo(Armazem(tmp_path)).recentes()] == [s for s, _ in acervo.recentes()]


@pytest.mark.parametrize("conteudo", ["{quebrado", "[1, 2]", '[{"simbolo": "X"}]', '{"a": 1}', "null"])
def test_acervo_estragado_comeca_vazio(tmp_path, conteudo):
    (tmp_path / "detalhes.json").write_text(conteudo, encoding="utf-8")
    assert Acervo(Armazem(tmp_path)).recentes() == []


def test_acervo_e_pequeno_no_disco(tmp_path):
    acervo = Acervo(Armazem(tmp_path))
    acervo.guardar("AAPL", "Apple", historico("AAPL"))
    acervo.guardar("AAPL", "Apple", ficha("AAPL"))
    assert (tmp_path / "detalhes.json").stat().st_size < 60_000
    json.loads((tmp_path / "detalhes.json").read_text(encoding="utf-8"))
