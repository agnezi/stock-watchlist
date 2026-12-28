from terminal_brasil import telas
from terminal_brasil.graficos import Area


def test_celulas_cheias_sao_pintadas_no_fundo_para_nao_criar_listras():
    linhas = telas.linhas_da_area(Area([1.0, 9.0], 4, 3), "#ffb020", set())
    assert all("█" not in l.plain for l in linhas)
    assert any("on #ffb020" in str(s.style) for l in linhas for s in l.spans)


def test_lista_longa_mostra_sempre_o_ativo_selecionado():
    for selecionado in range(30):
        visiveis = telas.janela(30, selecionado, 12)
        assert selecionado in visiveis and len(visiveis) == 12
    assert list(telas.janela(3, 2, 12)) == [0, 1, 2]


def test_numero_do_cartao_usa_a_maior_letra_que_cabe():
    assert [len(telas.numero_que_cabe("740,88", w, 16)) for w in (40, 27, 26)] == [4, 4, 1]
    assert telas.numero_que_cabe("740,88", 40, 16)[0].cell_len > telas.numero_que_cabe("740,88", 27, 16)[0].cell_len
    assert telas.numero_que_cabe("740,88", 40, 8)[0].plain == "740,88"
