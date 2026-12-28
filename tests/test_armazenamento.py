import datetime as dt

import pytest

from terminal_brasil.armazenamento import Armazem, Listas
from terminal_brasil.modelo import Leitura
from tests.conftest import AGORA


def test_primeira_vez_traz_a_lista_principais_com_os_sete_papeis():
    l = Listas.iniciais()
    assert l.atual.nome == "Principais"
    assert [a.simbolo for a in l.atual.ativos] == [
        "PETR4.SA", "VALE3.SA", "ITUB4.SA", "BBAS3.SA", "WEGE3.SA", "EMBJ3.SA", "MGLU3.SA"]


def test_criar_lista_ja_abre_a_nova():
    l = Listas.iniciais()
    l.criar("  Cripto ")
    assert l.atual.nome == "Cripto" and l.atual.ativos == []


@pytest.mark.parametrize("nome", ["", "   ", "principais"])
def test_nome_vazio_ou_repetido_e_recusado(nome):
    with pytest.raises(ValueError):
        Listas.iniciais().criar(nome)


def test_renomear_e_apagar():
    l = Listas.iniciais()
    l.criar("Cripto")
    l.renomear("Moedas")
    assert [x.nome for x in l.listas] == ["Principais", "Moedas"]
    l.apagar()
    assert l.atual.nome == "Principais"


def test_a_unica_lista_nao_pode_ser_apagada():
    with pytest.raises(ValueError):
        Listas.iniciais().apagar()


def test_adicionar_guarda_o_codigo_exato_e_recusa_repetido():
    l = Listas.iniciais()
    l.criar("Mistura")
    l.adicionar("BTC-USD", "Bitcoin")
    assert [a.simbolo for a in l.atual.ativos] == ["BTC-USD"]
    with pytest.raises(ValueError):
        l.adicionar("BTC-USD", "Bitcoin")


def test_remover_ativo():
    l = Listas.iniciais()
    l.remover("VALE3.SA")
    assert "VALE3.SA" not in [a.simbolo for a in l.atual.ativos]


def test_trocar_de_lista_da_a_volta():
    l = Listas.iniciais()
    l.criar("Cripto")
    l.trocar(1)
    assert l.atual.nome == "Principais"
    l.trocar(-1)
    assert l.atual.nome == "Cripto"


def test_listas_continuam_la_ao_reabrir(tmp_path):
    a = Armazem(tmp_path)
    l = a.carregar_listas()
    l.criar("Cripto")
    l.adicionar("BTC-USD", "Bitcoin")
    a.salvar_listas(l)
    assert Armazem(tmp_path).carregar_listas() == l


def test_arquivo_de_listas_corrompido_e_guardado_e_nao_apagado(tmp_path):
    (tmp_path / "watchlists.json").write_text("{quebrado", encoding="utf-8")
    l = Armazem(tmp_path).carregar_listas()
    assert l.atual.nome == "Principais"
    copias = list(tmp_path.glob("watchlists.json.corrompido*"))
    assert [c.read_text(encoding="utf-8") for c in copias] == ["{quebrado"]


def test_cache_guarda_numeros_com_a_hora_da_leitura(tmp_path):
    l = Leitura(chave="sgs:432", pontos=((dt.date(2026, 12, 24), 13.75),), lido_em=AGORA)
    Armazem(tmp_path).salvar_cache({"sgs:432": l})
    assert Armazem(tmp_path).carregar_cache() == {"sgs:432": l}


def test_cache_corrompido_ou_ausente_vira_vazio(tmp_path):
    assert Armazem(tmp_path).carregar_cache() == {}
    (tmp_path / "cache.json").write_text("[1,", encoding="utf-8")
    assert Armazem(tmp_path).carregar_cache() == {}


def test_gravacao_interrompida_preserva_o_arquivo_antigo(tmp_path, monkeypatch):
    a = Armazem(tmp_path)
    a.salvar_listas(Listas.iniciais())
    antes = (tmp_path / "watchlists.json").read_text(encoding="utf-8")
    monkeypatch.setattr("os.replace", lambda *x: (_ for _ in ()).throw(OSError("queda de energia")))
    novas = Listas.iniciais()
    novas.criar("Cripto")
    with pytest.raises(OSError):
        a.salvar_listas(novas)
    assert (tmp_path / "watchlists.json").read_text(encoding="utf-8") == antes


def test_apagar_ou_renomear_outra_lista_nao_troca_a_que_esta_aberta():
    l = Listas.iniciais()
    l.criar("A")
    l.criar("B")
    l.renomear("Z", 0)
    l.apagar(1)
    assert [x.nome for x in l.listas] == ["Z", "B"] and l.atual.nome == "B"
