"""Busca com S e tela de detalhes, num aplicativo mínimo que só tem o que elas usam."""
import asyncio
import datetime as dt
import re
import threading
import time

import pytest
from textual.app import App
from textual.binding import Binding
from textual.screen import Screen

from terminal_brasil import detalhes
from terminal_brasil.app import TerminalBrasil
from terminal_brasil.armazenamento import Armazem, Listas
from terminal_brasil.atualizacao import Agenda, Coletor
from terminal_brasil.detalhes import BuscarAtivo, DetalhesTela
from terminal_brasil.ficha import Acervo
from terminal_brasil.fontes.yahoo import Resultado
from terminal_brasil.fontes.yahoo_detalhes import ler
from terminal_brasil.modelo import ErroFonte, Falha
from terminal_brasil.telas import CartoesTela, PainelTela
from tests.conftest import exige
from tests.detalhes_gravados import AGORA, TickerDetalhado, gravados

exige("detalhes.json", modulo=True)

GRANDE, MEDIA, PADRAO_DO_MAC = (201, 48), (142, 44), (80, 24)
PETR4 = Resultado("PETR4.SA", "Petróleo Brasileiro S.A. - Petrobras", "São Paulo", "EQUITY")
AAPL = Resultado("AAPL", "Apple Inc.", "NASDAQ", "EQUITY")


class AppMinimo(App):
    CSS = TerminalBrasil.CSS
    BINDINGS = [Binding("s,S", "buscar"), Binding("c", "cartoes"), Binding("q", "quit")]

    def __init__(self, pasta):
        super().__init__()
        self.hora, self.segundos, self.falhas, self.lidas, self.cartoes = AGORA, 0.0, {}, [], 0
        self.armazem, self.listas = Armazem(pasta), Listas.iniciais()
        self.acervo = Acervo(self.armazem)
        self.agenda, self.coletor = Agenda(), Coletor(None, None, None)
        self.achados = [PETR4, AAPL]
        self.antes_de_ler = lambda: None

    def agora(self):
        return self.hora

    def monotonico(self):
        return self.segundos

    def ler_detalhes(self, parte, simbolo):
        self.antes_de_ler()
        self.lidas.append((parte, simbolo))
        if parte in self.falhas:
            raise ErroFonte(self.falhas[parte])
        return ler(parte, simbolo, self.hora, TickerDetalhado)

    def buscar_ativo(self, texto, avisar):
        self.call_later(avisar, texto, self.achados)

    def listas_mudaram(self, selecionar=0):
        self.selecionado = selecionar

    def redesenhar(self):
        pass

    def on_mount(self):
        self.push_screen(Screen())

    def action_buscar(self):
        detalhes.buscar(self)

    def action_cartoes(self):
        self.cartoes += 1


@pytest.fixture
def app(tmp_path):
    return AppMinimo(tmp_path)


def tela(app) -> str:
    return "\n".join(s.text for s in app.screen._compositor.render_strips())


def descricao(simbolo) -> list[str]:
    return gravados()[simbolo]["info"]["longBusinessSummary"].split()


async def assentar(app, pilot):
    for _ in range(300):
        await pilot.pause()
        if not (isinstance(app.screen, DetalhesTela) and app.screen.lendo):
            await pilot.pause()
            return
        await asyncio.sleep(0.01)
    raise AssertionError("a leitura não terminou")


async def abrir(app, pilot, r=PETR4):
    app.push_screen(DetalhesTela(r.simbolo, r.nome))
    await assentar(app, pilot)


# --- busca ---

@pytest.mark.parametrize("tecla", ["s", "S"])
async def test_s_busca_e_abre_o_ativo_escolhido(app, tecla):
    async with app.run_test(size=MEDIA) as pilot:
        await pilot.press(tecla)
        assert isinstance(app.screen, BuscarAtivo)
        await pilot.press(*"petro", "enter")
        await pilot.pause()
        assert "PETR4.SA" in tela(app) and "Enter abre" in tela(app)
        await pilot.press("enter")
        await assentar(app, pilot)
        assert isinstance(app.screen, DetalhesTela) and "▲ 1,32%" in tela(app)
        assert "Petróleo Brasileiro S.A. - Petrobras" in tela(app)
        await pilot.press("escape")
        await pilot.pause()
        assert len(app.screen_stack) == 2


async def test_escolher_outro_ativo_na_tela_de_detalhes_troca_e_esc_volta_ao_inicio(app):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        await pilot.press("s", *"apple", "enter")
        await pilot.pause()
        await pilot.press("down", "enter")
        await assentar(app, pilot)
        assert "Apple Inc." in tela(app) and "Petróleo" not in tela(app)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, DetalhesTela)


async def test_sem_conexao_a_busca_oferece_os_ja_abertos(app, tmp_path):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        await abrir(app, pilot, AAPL)
    app = AppMinimo(tmp_path)  # reaberto, agora sem internet
    app.falhas = dict.fromkeys(("historico", "ficha"), Falha.SEM_CONEXAO)
    app.achados = ErroFonte(Falha.SEM_CONEXAO)
    app.hora = AGORA + dt.timedelta(days=2)
    async with app.run_test(size=MEDIA) as pilot:
        await pilot.press("s")
        await pilot.pause()
        assert "abertos recentemente" in tela(app) and tela(app).index("AAPL") < tela(app).index("PETR4.SA")
        await pilot.press(*"petro", "enter")
        await pilot.pause()
        assert "sem conexão" in tela(app) and "PETR4.SA" in tela(app)
        await pilot.press("down", "down", "enter")
        await assentar(app, pilot)
        t = tela(app)
    assert "⚠ Yahoo Finance sem conexão · preços lidos em 28/12/2026 às 18:00" in t
    assert "⚠ Yahoo Finance sem conexão · demais dados lidos em 28/12/2026 às 18:00" in t
    assert "41,58" in t and "R$ 568,13 bi" in t


async def test_busca_com_20_recentes_cabe_na_janela_pequena(app):
    h = ler("historico", "TSM", AGORA, TickerDetalhado)
    for i in range(20):
        app.acervo.guardar(f"CODIGO{i}", f"Nome {i}", h)
    async with app.run_test(size=PADRAO_DO_MAC) as pilot:
        await pilot.press("s")
        await pilot.pause()
        t = tela(app)
    assert "Buscar um ativo" in t and "CODIGO19" in t and "Esc cancela" in t


async def test_busca_vazia_ou_sem_resultado(app):
    async with app.run_test(size=PADRAO_DO_MAC) as pilot:
        await pilot.press("s", "enter")
        assert isinstance(app.screen, BuscarAtivo) and "abertos recentemente" not in tela(app)
        app.achados = []
        await pilot.press(*"zzz", "enter")
        await pilot.pause()
        assert "Nada encontrado" in tela(app)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, BuscarAtivo)


# --- tela ---

async def test_tela_grande_mostra_tudo_sem_rolar(app):
    async with app.run_test(size=GRANDE) as pilot:
        await abrir(app, pilot)
        t = tela(app)
    for esperado in (
            "PETR4", "Petrobras", "São Paulo", "ação", "▲ 1,32%", "+0,54", "28/12/2026 às 17:44", "aberto", "pregão de 28/12 até 17:44", "fechamentos e preço atual",
            "Semana", "▲ 0,02%", "▼ 1,33%", "▲ 9,25%", "▲ 34,91%", "▲ 36,73%", "▲ 44,48%", "▲ 181%", "▲ 608%", "03/01/2000",
            "Desde 26/12/2025", "29,64 em 06/01/2026", "59,68 em 16/10/2026", "NEGOCIAÇÃO", "45.522.300", "R$ 568,13 bi",
            "balanço de 30/09/2026", "12,29%", "22/12/2026", "EMPRESA", "Oil & Gas Integrated", "43.199 funcionários",
            "em inglês", *descricao("PETR4.SA")[:3], *descricao("PETR4.SA")[-3:], "Preços lidos às 18:00"):
        assert esperado in t, esperado
    assert "⚠" not in t


async def test_setas_trocam_o_periodo_do_grafico(app):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        vistos = []
        for tecla in ("right", "right", "right", "right", "right", "left"):
            await pilot.press(tecla)
            await pilot.pause()
            vistos.append(re.search(r"Desde (\d\d/\d\d/\d{4})", tela(app)).group(1))
    assert vistos == ["28/12/2021", "03/01/2000", "27/11/2026", "26/06/2026", "26/12/2025", "26/06/2026"]


async def test_precos_fora_de_escala_sao_explicados(app):
    async with app.run_test(size=GRANDE) as pilot:
        await abrir(app, pilot, Resultado("CMIG4.SA", "CEMIG", "São Paulo", "EQUITY"))
        t = tela(app)
    assert "09/05/2006*" in t and "* O Yahoo tem preços anteriores fora de escala" in t


@pytest.mark.parametrize("simbolo, tem, nao_tem", [
    ("^BVSP", ["166.838", "índice", "165.166 a 166.995"], ["DIVIDENDOS", "AVALIAÇÃO", "Volume", "R$"]),
    ("BTC-USD", ["US$", "48.613", "criptomoeda", "Em circulação"], ["DIVIDENDOS", "RESULTADOS", "CCC"]),
    ("IVVB11.SA", ["476,29", "fundo ou unit", "nenhum"], ["RESULTADOS"]),
    ("MXRF11.SA", ["8,84", "fundo imobiliário", "balanço de 30/06/2023", "FUNDO"], ["EMPRESA"]),
    ("TAEE11.SA", ["unit", "por ação e não por unit"], ["39,87 bi", "35,39"])])
async def test_cada_tipo_mostra_so_o_que_faz_sentido(app, simbolo, tem, nao_tem):
    async with app.run_test(size=GRANDE) as pilot:
        await abrir(app, pilot, Resultado(simbolo, "Nome", "", ""))
        t = tela(app)
    for esperado in tem:
        assert esperado in t, esperado
    for ausente in nao_tem:
        assert ausente not in t, ausente


async def test_80x24_cabe_o_essencial_e_rola_ate_o_fim(app):
    async with app.run_test(size=PADRAO_DO_MAC) as pilot:
        await abrir(app, pilot)
        t = tela(app)
        for esperado in ("PETR4", "R$ 41,58", "▲ 1,32%", "28/12/2026 às 17:44", "1 mês", "máximo", "Desde 26/12/2025",
                         "Semana", "10 anos", "03/01/2000", "←→ período", "a adiciona", "s busca", "r atualiza",
                         "PgDn rola", "Esc volta", "q sai"):
            assert esperado in t, esperado
        visto = t
        for _ in range(8):
            await pilot.press("pagedown")
            await pilot.pause(0.05)
            visto += tela(app)
        for esperado in ("Volume médio 3 m.", "Próximo resultado", "Sobre o preço atual", "43.199 funcionários",
                         *descricao("PETR4.SA")[-3:]):
            assert esperado in visto, esperado
        assert visto.index("NEGOCIAÇÃO") < visto.index("EMPRESA")  # os números antes do texto longo
        await pilot.press(*["pageup"] * 8)
        await pilot.pause(0.05)
        assert tela(app) == t


async def test_janela_pequena_demais_avisa(app):
    async with app.run_test(size=(70, 20)) as pilot:
        await abrir(app, pilot)
        assert "Aumente a janela" in tela(app)


async def test_a_adiciona_na_lista_aberta(app):
    async with app.run_test(size=MEDIA, notifications=True) as pilot:
        await abrir(app, pilot, AAPL)
        await pilot.press("a")
        await pilot.pause(0.1)  # o aviso aparece num quadro seguinte
        assert app.listas.atual.ativos[-1].simbolo == "AAPL" and app.selecionado == 7
        assert "AAPL está na lista Principais" in tela(app)
        await pilot.press("a")
        await pilot.pause(0.1)
        assert "já está na lista" in tela(app) and len(app.listas.atual.ativos) == 8


async def test_depois_do_pregao_o_preco_e_o_fechamento(app):
    app.hora = AGORA + dt.timedelta(hours=1)
    async with app.run_test(size=GRANDE) as pilot:
        await abrir(app, pilot)
        t = tela(app)
    assert "aberto" not in t and "até 17:44" not in t and "e preço atual" not in t and "fechamentos" in t


async def test_c_nao_empilha_cartoes_sobre_os_detalhes(app):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        await pilot.press("c")
        assert app.cartoes == 0


# --- falhas ---

async def test_sem_a_ficha_a_tela_continua_util_e_diz_o_que_faltou(app):
    app.falhas = {"ficha": Falha.ERRO_API}
    async with app.run_test(size=GRANDE) as pilot:
        await abrir(app, pilot)
        t = tela(app)
    assert "41,58" in t and "NEGOCIAÇÃO" in t and "DIVIDENDOS" in t and "▲ 36,73%" in t
    assert "⚠ Yahoo Finance respondeu com erro · avaliação e descrição ainda não lidas" in t
    assert "AVALIAÇÃO" not in t and "preços lidos em" not in t


async def test_queda_mantem_os_numeros_e_nao_avanca_a_data(app):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        app.falhas = dict.fromkeys(("historico", "ficha"), Falha.SEM_CONEXAO)
        app.hora, app.segundos = AGORA + dt.timedelta(hours=30), 200.0
        await pilot.press("r")
        await assentar(app, pilot)
        t = tela(app)
    assert "⚠ Yahoo Finance sem conexão · preços lidos em 28/12/2026 às 18:00" in t
    assert "⚠ Yahoo Finance sem conexão · demais dados lidos em 28/12/2026 às 18:00" in t
    assert "Preços lidos em 28/12/2026 às 18:00" in t and "41,58" in t and "R$ 568,13 bi" in t
    assert app.lidas[-1] == ("historico", "PETR4.SA")  # sem rede, nem tenta a segunda consulta


async def test_so_a_ficha_falha_e_a_antiga_fica_com_a_data_dela(app):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        app.falhas = {"ficha": Falha.SEM_CONEXAO}
        app.hora, app.segundos = AGORA + dt.timedelta(hours=1), 200.0
        await pilot.press("r")
        await assentar(app, pilot)
        t = tela(app)
    assert "Preços lidos às 19:00 · demais dados às 18:00" in t and "R$ 568,13 bi" in t
    assert "demais dados lidos em 28/12/2026 às 18:00" in t and "sem conexão · preços" not in t


async def test_primeira_leitura_sem_internet_nao_mostra_numero_algum(app):
    app.falhas = dict.fromkeys(("historico", "ficha"), Falha.SEM_CONEXAO)
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        t = tela(app)
    assert "PETR4" in t and "preços ainda não lidos" in t
    assert not re.search(r"\d,\d|\d%|\d\.\d{3}", t)


async def test_codigo_que_o_yahoo_nao_tem(app):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot, Resultado("NAOEXISTE", "Nada", "", ""))
        t = tela(app)
    assert "⚠ Yahoo Finance não tem preços para NAOEXISTE" in t and t.count("⚠") == 1
    assert app.acervo.recentes() == [] and app.lidas == [("historico", "NAOEXISTE")]


async def test_ativo_sem_ficha_no_yahoo_nao_fica_perguntando(app):
    app.falhas = {"ficha": Falha.SEM_DADOS}
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        assert "⚠ Yahoo Finance não tem avaliação nem descrição para PETR4" in tela(app)
        app.hora, app.segundos = app.hora + dt.timedelta(hours=1), 3600.0
        app.screen.tique()
        await assentar(app, pilot)
    assert app.lidas == [("historico", "PETR4.SA"), ("ficha", "PETR4.SA"), ("historico", "PETR4.SA")]


async def test_limite_do_yahoo_e_respeitado_mesmo_insistindo(app):
    app.falhas = dict.fromkeys(("historico", "ficha"), Falha.LIMITE)
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        assert len(app.lidas) == 1 and "limitou as consultas" in tela(app)
        app.segundos = 299.0
        await pilot.press("r", "r")
        await assentar(app, pilot)
        await pilot.press("escape")
        await abrir(app, pilot, AAPL)  # outro ativo também espera
        assert len(app.lidas) == 1 and "limitou as consultas" in tela(app)
        app.falhas, app.segundos = {}, 301.0
        await pilot.press("r")
        await assentar(app, pilot)
        assert "343,64" in tela(app) and "⚠" not in tela(app)


async def test_nao_rele_o_que_acabou_de_ler_e_atualiza_sozinho_depois(app):
    async with app.run_test(size=MEDIA) as pilot:
        await abrir(app, pilot)
        await pilot.press("escape")
        app.hora += dt.timedelta(seconds=60)
        await abrir(app, pilot)
        assert len(app.lidas) == 2
        app.hora, app.segundos = app.hora + dt.timedelta(seconds=121), 121.0
        app.screen.tique()
        await assentar(app, pilot)
        assert app.lidas[2:] == [("historico", "PETR4.SA")]  # a ficha muda pouco: a cada 30 minutos
        app.hora, app.segundos = app.hora + dt.timedelta(minutes=31), 2000.0
        app.screen.tique()
        await assentar(app, pilot)
        assert app.lidas[3:] == [("historico", "PETR4.SA"), ("ficha", "PETR4.SA")]


async def test_disco_cheio_avisa_e_mantem_os_numeros_na_tela(app, monkeypatch):
    def cheio(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(app.armazem, "_gravar", cheio)
    async with app.run_test(size=MEDIA, notifications=True) as pilot:
        await abrir(app, pilot)
        await pilot.pause(0.1)
        t = tela(app)
    assert "Não consegui salvar" in t and "R$ 568,13 bi" in t


# --- a rede nunca segura a tela ---

async def test_leitura_presa_nao_trava_a_tela_nem_repete_consultas(app):
    solta = threading.Event()
    app.antes_de_ler = lambda: solta.wait(10)
    async with app.run_test(size=MEDIA) as pilot:
        app.push_screen(DetalhesTela(PETR4.simbolo, PETR4.nome))
        await pilot.pause()
        inicio = time.monotonic()
        await pilot.press("r", "right", "r", "left")
        assert "lendo" in tela(app) and time.monotonic() - inicio < 2
        await pilot.press("escape")
        await abrir_sem_esperar(app, pilot)
        assert "Apple" in tela(app)
        solta.set()
        await assentar(app, pilot)
        t = tela(app)
    assert "343,64" in t and "41,58" not in t  # a resposta atrasada da Petrobras não entra na tela da Apple
    assert len(app.lidas) == 4


async def abrir_sem_esperar(app, pilot):
    app.push_screen(DetalhesTela(AAPL.simbolo, AAPL.nome))
    await pilot.pause()


async def test_q_fecha_com_leitura_presa(app):
    solta = threading.Event()
    app.antes_de_ler = lambda: solta.wait(10)
    inicio = time.monotonic()
    async with app.run_test(size=MEDIA) as pilot:
        app.push_screen(DetalhesTela(PETR4.simbolo, PETR4.nome))
        await pilot.pause()
        await pilot.press("q")
    assert time.monotonic() - inicio < 3
    solta.set()


# --- no programa de verdade ---

@pytest.fixture
def programa(tmp_path, fontes):
    lidas = []

    def ler_detalhes(parte, simbolo):
        lidas.append((parte, simbolo))
        return ler(parte, simbolo, AGORA, TickerDetalhado)
    app = TerminalBrasil(ler=fontes, buscar=lambda texto: [PETR4, AAPL], armazem=Armazem(tmp_path),
                         agora=lambda: fontes.agora, ler_detalhes=ler_detalhes)
    app.lidas = lidas
    return app


async def pronto(app, pilot):
    for _ in range(300):
        await pilot.pause()
        if not app.agenda.ocupada() and not getattr(app.screen, "lendo", False):
            return await pilot.pause()
        await asyncio.sleep(0.01)
    raise AssertionError("a atualização não terminou")


@pytest.mark.parametrize("antes, tecla, volta", [([], "s", PainelTela), ([], "S", PainelTela), (["c"], "s", CartoesTela)])
async def test_s_no_painel_e_nos_cartoes_e_esc_volta_para_onde_estava(programa, tmp_path, antes, tecla, volta):
    async with programa.run_test(size=MEDIA) as pilot:
        await pronto(programa, pilot)
        await pilot.press(*antes, tecla, *"apple", "enter")
        await pronto(programa, pilot)
        await pilot.press("down", "enter")
        await pronto(programa, pilot)
        assert isinstance(programa.screen, DetalhesTela) and "343,64" in tela(programa)
        assert programa.lidas == [("historico", "AAPL"), ("ficha", "AAPL")]
        await pilot.press("escape")
        await pronto(programa, pilot)
        assert isinstance(programa.screen, volta)
    assert (tmp_path / "detalhes.json").exists()


async def test_a_nos_detalhes_poe_o_ativo_na_tabela_do_painel(programa):
    async with programa.run_test(size=MEDIA) as pilot:
        await pronto(programa, pilot)
        await pilot.press("s", *"apple", "enter")
        await pronto(programa, pilot)
        await pilot.press("down", "enter")
        await pronto(programa, pilot)
        await pilot.press("a", "escape")
        await pronto(programa, pilot)
        assert "AAPL" in tela(programa) and programa.ativo().simbolo == "AAPL"
    assert Armazem(programa.armazem.pasta).carregar_listas().atual.ativos[-1].simbolo == "AAPL"


@pytest.mark.parametrize("tamanho, tem_nota", [((80, 24), False), ((124, 44), True), ((142, 44), True)])
async def test_rodape_mostra_a_busca_sem_cortar_nada(programa, tamanho, tem_nota):
    async with programa.run_test(size=tamanho) as pilot:
        await pronto(programa, pilot)
        for tela_atual, nota in ((PainelTela, tem_nota), (CartoesTela, True)):
            assert isinstance(programa.screen, tela_atual)
            linha = tela(programa).splitlines()[-1]
            assert "s busca" in linha and "r atualiza" in linha and "q sai" in linha
            assert ("não é recomendação" in linha) is nota
            for tecla, _ in tela_atual.TECLAS:
                assert tecla in linha, tecla
            await pilot.press("c")
            await pilot.pause()
