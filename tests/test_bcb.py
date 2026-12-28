import datetime as dt

import httpx
import pytest

from terminal_brasil.fontes import bcb
from terminal_brasil.modelo import ErroFonte, Falha
from tests.conftest import AGORA

HOJE = AGORA.date()


@pytest.mark.parametrize("codigo,valor,data", [
    (432, 13.75, dt.date(2026, 12, 24)), (4389, 13.65, dt.date(2026, 12, 23)),
    (433, 0.36, dt.date(2026, 11, 1)), (13522, 4.82, dt.date(2026, 11, 1))])
def test_series_batem_com_valores_conhecidos(rede_bcb, codigo, valor, data):
    l = bcb.ler_sgs(codigo, AGORA)
    assert (l.valor, l.data, l.chave, l.lido_em) == (valor, data, f"sgs:{codigo}", AGORA)


def test_selic_descarta_datas_futuras(rede_bcb):
    assert max(d for d, _ in bcb.ler_sgs(432, AGORA).pontos) == HOJE


def test_serie_em_ordem_invertida_e_ordenada(rede_bcb):
    rede_bcb.respostas = [httpx.Response(200, json=[
        {"data": "23/12/2026", "valor": "13.65"}, {"data": "22/12/2026", "valor": "13.40"}])]
    assert bcb.ler_sgs(4389, AGORA).valor == 13.65


def test_ptax_bate_com_valores_conhecidos(rede_bcb):
    l = bcb.ler_ptax(AGORA)
    assert (l.valor, l.compra, l.data) == (5.6568, 5.6562, dt.date(2026, 12, 23))
    assert l.variacao == pytest.approx(-0.118, abs=0.001)
    assert l.quando.strftime("%d/%m %H:%M") == "23/12 13:09"
    assert len(l.pontos) >= 20


@pytest.mark.parametrize("indicador,mediana", [("Selic", 12.75), ("IPCA", 5.3818), ("Câmbio", 5.55), ("PIB Total", 0.60)])
def test_focus_bate_com_valores_conhecidos(rede_bcb, indicador, mediana):
    l = bcb.ler_focus(indicador, 2027, AGORA)
    assert l.valor == pytest.approx(mediana)
    assert l.chave == f"focus:{indicador}:2027"


def test_focus_pede_a_base_de_30_dias(rede_bcb):
    bcb.ler_focus("Selic", 2027, AGORA)
    assert "baseCalculo eq 0" in rede_bcb.pedidos[-1]


def test_304_vazio_do_bcb_e_contornado_com_outra_data(rede_bcb):
    rede_bcb.respostas = [httpx.Response(304)]
    assert bcb.ler_sgs(432, AGORA).valor == 13.75
    assert rede_bcb.pedidos[0] != rede_bcb.pedidos[1]


@pytest.mark.parametrize("ler", [
    lambda: bcb.ler_sgs(432, AGORA), lambda: bcb.ler_ptax(AGORA), lambda: bcb.ler_focus("Selic", 2027, AGORA)])
def test_queda_de_rede_e_sem_conexao(rede_bcb, ler):
    rede_bcb.derrubada = True
    with pytest.raises(ErroFonte) as e:
        ler()
    assert e.value.falha is Falha.SEM_CONEXAO


def test_bcb_respondendo_com_erro_nao_e_chamado_de_queda(rede_bcb):
    rede_bcb.respostas = [httpx.Response(500), httpx.Response(500)]
    with pytest.raises(ErroFonte) as e:
        bcb.ler_sgs(432, AGORA)
    assert e.value.falha is Falha.ERRO_API
