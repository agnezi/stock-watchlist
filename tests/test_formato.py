import datetime as dt

import pytest

from terminal_brasil import formato as f
from tests.conftest import AGORA


@pytest.mark.parametrize("valor,casas,texto", [
    (166987.0, 0, "166.987"), (5.6568, 4, "5,6568"), (3657.6, 2, "3.657,60"), (-0.32, 2, "-0,32"), (0.0, 2, "0,00")])
def test_numero_em_portugues(valor, casas, texto):
    assert f.numero(valor, casas) == texto


@pytest.mark.parametrize("ausente", [None, float("nan")])
def test_valor_ausente_vira_travessao_e_nunca_zero(ausente):
    assert f.numero(ausente, 2) == "—"
    assert f.pct(ausente) == "—"
    assert f.dinheiro(ausente, "BRL") == "—"
    assert f.variacao(ausente) == ("—", None)


def test_variacao_tem_seta_e_sinal():
    assert f.variacao(0.634) == ("▲ 0,63%", 1)
    assert f.variacao(-0.118) == ("▼ 0,12%", -1)


def test_variacao_que_arredonda_para_zero_nao_tem_seta():
    assert f.variacao(-0.001) == ("0,00%", 0)


def test_dinheiro_mostra_a_moeda_do_ativo():
    assert f.dinheiro(41.04, "BRL") == "R$ 41,04"
    assert f.dinheiro(344.39, "USD") == "US$ 344,39"
    assert f.dinheiro(10.5, "SEK") == "SEK 10,50"
    assert f.dinheiro(166987.0, None) == "166.987"


@pytest.mark.parametrize("valor,casas", [(48213.0, 0), (3657.6, 2), (41.04, 2), (0.1234, 4), (0.00001234, 8)])
def test_casas_decimais_acompanham_o_tamanho_do_preco(valor, casas):
    assert f.casas_preco(valor) == casas


def test_datas_em_portugues_mesmo_com_o_mac_em_ingles():
    assert f.relogio(AGORA) == "qui 24/12/2026 09:16:21 Brasília"
    assert f.data_hora(AGORA) == "24/12/2026 às 09:16"
    assert f.data_curta(dt.date(2026, 12, 23)) == "23/12"
    assert f.mes_ano(dt.date(2026, 11, 1)) == "nov/26"


def test_limpar_nome_e_codigo_curto():
    assert f.limpar_nome("PETROBRAS   PN  EDJ N2") == "PETROBRAS PN EDJ N2"
    assert f.codigo_curto("PETR4.SA") == "PETR4"
    assert f.codigo_curto("BTC-USD") == "BTC-USD"


@pytest.mark.parametrize("valor,texto,sinal", [
    (45.123, "▲ 45,12%", 1), (-83.777, "▼ 83,78%", -1), (99.999, "▲ 100%", 1), (266698.09, "▲ 266.698%", 1), (None, "—", None)])
def test_variacao_longa_dispensa_centavos_acima_de_100(valor, texto, sinal):
    assert f.variacao_longa(valor) == (texto, sinal)
