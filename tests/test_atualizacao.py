import threading

import pytest

from terminal_brasil.atualizacao import Agenda, Coletor
from terminal_brasil.modelo import FOCUS, PTAX, SGS, YAHOO, ErroFonte, Falha


def test_na_abertura_todas_as_fontes_estao_vencidas():
    assert set(Agenda().vencidas(0)) == {YAHOO, SGS, PTAX, FOCUS}


def test_yahoo_a_cada_2_minutos_e_bcb_a_cada_30():
    a = Agenda()
    for f in (YAHOO, SGS):
        a.iniciar(f)
        a.concluir(f, set(), 0)
    assert YAHOO not in a.vencidas(119) and YAHOO in a.vencidas(120)
    assert SGS not in a.vencidas(1799) and SGS in a.vencidas(1800)


@pytest.mark.parametrize("falha", [Falha.SEM_CONEXAO, Falha.ERRO_API])
def test_depois_de_falhar_tenta_de_novo_em_um_minuto(falha):
    a = Agenda()
    a.concluir(SGS, {falha}, 0)
    assert SGS not in a.vencidas(59) and SGS in a.vencidas(60)


def test_limite_do_yahoo_espera_cada_vez_mais():
    a = Agenda()
    a.concluir(YAHOO, {Falha.LIMITE}, 0)
    assert YAHOO not in a.vencidas(299) and YAHOO in a.vencidas(300)
    a.concluir(YAHOO, {Falha.LIMITE}, 300)
    assert YAHOO not in a.vencidas(899) and YAHOO in a.vencidas(900)
    a.concluir(YAHOO, set(), 900)
    a.concluir(YAHOO, {Falha.LIMITE}, 1000)
    assert YAHOO in a.vencidas(1300)


def test_ativo_sem_dados_nao_acelera_as_consultas():
    a = Agenda()
    a.concluir(YAHOO, {Falha.SEM_DADOS}, 0)
    assert YAHOO not in a.vencidas(119)


def test_fonte_em_andamento_nao_e_pedida_de_novo():
    a = Agenda()
    a.iniciar(YAHOO)
    assert YAHOO not in a.vencidas(10_000)


class Coleta:
    def __init__(self, ler):
        self.itens, self.fim = [], threading.Event()
        self.coletor = Coletor(ler, lambda chave, r: self.itens.append((chave, r)), lambda fonte, falhas: self._fim(falhas))
        self.falhas = None

    def _fim(self, falhas):
        self.falhas = falhas
        self.fim.set()

    def rodar(self, fonte, chaves):
        self.coletor.pedir(fonte, chaves)
        assert self.fim.wait(3)
        return dict(self.itens)


def test_coletor_entrega_cada_leitura():
    c = Coleta(lambda chave: f"leitura de {chave}")
    assert c.rodar(SGS, ["sgs:432", "sgs:433"]) == {"sgs:432": "leitura de sgs:432", "sgs:433": "leitura de sgs:433"}
    assert c.falhas == set()


def test_uma_serie_com_erro_nao_derruba_as_outras():
    def ler(chave):
        if chave == "sgs:432":
            raise ErroFonte(Falha.ERRO_API)
        return "ok"
    r = Coleta(ler).rodar(SGS, ["sgs:432", "sgs:433"])
    assert r == {"sgs:432": Falha.ERRO_API, "sgs:433": "ok"}


@pytest.mark.parametrize("falha", [Falha.SEM_CONEXAO, Falha.LIMITE])
def test_sem_conexao_ou_limite_encerra_a_rodada_na_hora(falha):
    tentativas = []

    def ler(chave):
        tentativas.append(chave)
        raise ErroFonte(falha)
    r = Coleta(ler).rodar(YAHOO, ["yahoo:A", "yahoo:B", "yahoo:C"])
    assert tentativas == ["yahoo:A"]
    assert r == {"yahoo:A": falha, "yahoo:B": falha, "yahoo:C": falha}


def test_erro_inesperado_no_codigo_nao_mata_a_atualizacao():
    def ler(chave):
        raise RuntimeError("defeito")
    c = Coleta(ler)
    assert c.rodar(SGS, ["sgs:432"]) == {"sgs:432": Falha.ERRO_API}
    c.fim.clear()
    c.coletor.ler = lambda chave: "ok"
    assert c.rodar(SGS, ["sgs:432"]) == {"sgs:432": "ok"}


def test_busca_passa_na_frente_da_rodada_em_andamento():
    ordem, liberar, comecou, fim = [], threading.Event(), threading.Event(), threading.Event()

    def ler(chave):
        comecou.set()
        liberar.wait(3)
        ordem.append(chave)
        return "ok"
    c = Coletor(ler, lambda *a: None, lambda *a: fim.set())
    c.pedir(YAHOO, ["yahoo:A", "yahoo:B", "yahoo:C"])
    assert comecou.wait(3)
    c.executar(YAHOO, lambda: ordem.append("busca"))
    liberar.set()
    assert fim.wait(3)
    assert ordem == ["yahoo:A", "busca", "yahoo:B", "yahoo:C"]


def test_primeira_queda_manda_conferir_as_outras_fontes_uma_vez_so():
    a = Agenda()
    for f in (YAHOO, SGS, PTAX, FOCUS):
        a.concluir(f, set(), 0)
    a.concluir(YAHOO, {Falha.SEM_CONEXAO}, 120)
    assert set(a.vencidas(120)) == {SGS, PTAX, FOCUS}
    for f in (SGS, PTAX, FOCUS):
        a.concluir(f, set(), 120)
    a.concluir(YAHOO, {Falha.SEM_CONEXAO}, 180)  # continua fora: não insiste nas que estão bem
    assert a.vencidas(180) == []


def test_limite_fora_da_rodada_tambem_segura_a_fonte():
    agenda = Agenda()
    assert agenda.limitada_ate(YAHOO) == 0.0
    agenda.limitar(YAHOO, 1000.0)
    assert agenda.limitada_ate(YAHOO) == 1300.0
    assert YAHOO not in agenda.vencidas(1299.0) and YAHOO in agenda.vencidas(1300.0)
    agenda.limitar(YAHOO, 1300.0)  # insistiu e continuou limitado: espera o dobro
    assert agenda.limitada_ate(YAHOO) == 1900.0
    agenda.iniciar(YAHOO)
    agenda.concluir(YAHOO, set(), 1900.0)
    assert agenda.limitada_ate(YAHOO) == 0.0
