import pytest

from terminal_brasil import graficos as g


def test_minigrafico_vai_do_menor_ao_maior():
    assert g.minigrafico([1, 2, 3], 10) == "▁▅█"


def test_minigrafico_sem_dados_fica_vazio():
    assert g.minigrafico([], 10) == ""


def test_minigrafico_parado_fica_reto():
    assert g.minigrafico([5, 5, 5], 10) == "▄▄▄"


def test_minigrafico_longo_cabe_na_largura():
    assert len(g.minigrafico(list(range(365)), 20)) == 20


def test_reamostrar_mantem_maximo_minimo_e_ultimo_valor():
    v = [10.0] * 125
    v[40], v[77], v[-1] = 99.0, 1.0, 12.0
    escolhidos = [v[i] for i in g.reamostrar(v, 30)]
    assert len(escolhidos) == 30
    assert max(escolhidos) == 99.0 and min(escolhidos) == 1.0 and escolhidos[-1] == 12.0


def test_reamostrar_estica_quando_ha_poucos_pontos():
    assert g.reamostrar([1.0, 2.0], 4) == [0, 0, 1, 1]


def test_area_tem_o_tamanho_pedido_e_o_maximo_toca_o_topo():
    a = g.Area([1.0, 5.0, 3.0], largura=6, altura=4)
    assert len(a.linhas) == 4 and all(len(l) == 6 for l in a.linhas)
    assert a.linhas[0][2:4] == "██"
    assert all(c != " " for c in a.linhas[-1])


def test_area_sabe_em_que_linha_esta_o_preco_atual():
    a = g.Area([1.0, 5.0, 5.0], largura=3, altura=4)
    assert a.linha_de(5.0) == 0
    assert a.linha_de(1.0) == 3


def test_eixo_da_area_decresce_e_fica_dentro_da_escala():
    a = g.Area([10.0, 20.0], largura=4, altura=8)
    eixo = [a.valor_da_linha(i) for i in range(8)]
    assert eixo == sorted(eixo, reverse=True)
    assert 9 < eixo[-1] < eixo[0] < 20


def test_area_com_preco_parado_nao_quebra():
    assert len(g.Area([7.0, 7.0], largura=4, altura=3).linhas) == 3


@pytest.mark.parametrize("texto", ["13,75%", "R$ 5,6568", "166.987", "-0,32%", "—"])
def test_numero_grande_tem_quatro_linhas_iguais(texto):
    linhas = g.numero_grande(texto)
    assert len(linhas) == 4 and len({len(l) for l in linhas}) == 1
    assert len(linhas[0]) == g.largura_grande(texto)
    assert any(l.strip() for l in linhas)


def test_cada_algarismo_grande_e_diferente():
    assert len({tuple(g.numero_grande(d)) for d in "0123456789"}) == 10


def test_setas_tambem_tem_versao_grande():
    assert g.numero_grande("▲") != g.numero_grande("▼")
    assert g.largura_grande("▲ 0,63%") == len(g.numero_grande("▲ 0,63%")[0])


def test_versao_estreita_cabe_em_menos_colunas_e_distingue_os_algarismos():
    assert g.largura_grande("740,88", estreita=True) == len(g.numero_grande("740,88", estreita=True)[0]) == 27
    assert len({tuple(g.numero_grande(d, estreita=True)) for d in "0123456789"}) == 10
