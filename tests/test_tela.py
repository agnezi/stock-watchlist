import asyncio
import datetime as dt
import re
import threading
import time

import pytest

from terminal_brasil.app import TerminalBrasil
from terminal_brasil.armazenamento import Armazem
from terminal_brasil.fontes.yahoo import Resultado
from terminal_brasil.modelo import FONTES, PTAX, SGS, YAHOO, ErroFonte, Falha
from tests.conftest import AGORA

GRANDE, PADRAO_DO_MAC = (142, 44), (80, 24)


@pytest.fixture
def abrir(tmp_path, fontes):
    def _abrir(**k):
        app = TerminalBrasil(ler=k.pop("ler", fontes), armazem=Armazem(tmp_path), agora=lambda: fontes.agora, **k)
        app.segundos = 0.0
        app.monotonico = lambda: app.segundos
        return app
    return _abrir


def tela(app) -> str:
    return "\n".join(s.text for s in app.screen._compositor.render_strips())


async def assentar(app, pilot):
    for _ in range(300):
        await pilot.pause()
        if not app.agenda.ocupada():
            await pilot.pause()
            return
        await asyncio.sleep(0.01)
    raise AssertionError("a atualização não terminou")


async def test_painel_mostra_valores_conhecidos(abrir):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    for esperado in ("TERMINAL BRASIL", "qui 24/12/2026 09:16:21 Brasília", "166.987", "▲ 0,63%", "R$ 5,6568", "▼ 0,12%",
                     "pregão de 23/12", "PETR4", "Petrobras", "41,04", "▲ 0,59%", "Banco do Brasil", "▼ 0,41%", "115,47",
                     "Abertura", "Fechamento", "Desde 23/06 ▲ 4,35%", "mín 37,77 em 06/07", "máx 59,68 em 16/10", "out",
                     "13,75%", "13,65%", "0,36%", "nov/26", "4,82%", "R$ 5,6562", "FOCUS p/ 2027", "12,75%", "5,38%",
                     "R$ 5,55", "0,60%", "Yahoo Finance 09:16", "BCB Focus 09:16", "não é recomendação"):
        assert esperado in t, esperado
    assert "⚠" not in t


async def test_queda_com_o_programa_aberto_mantem_numeros_e_mostra_a_data(abrir, fontes):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        fontes.caidas, fontes.agora = set(FONTES), AGORA + dt.timedelta(hours=30)
        await pilot.press("r")
        await assentar(app, pilot)
        t = tela(app)
    for fonte in FONTES:
        assert f"⚠ {fonte} sem conexão · números lidos em 24/12/2026 às 09:16" in t
    for numero in ("41,04", "166.987", "R$ 5,6568", "13,75%", "12,75%"):
        assert numero in t


async def test_abrir_sem_internet_mostra_os_numeros_salvos_com_a_data(abrir, fontes):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
    fontes.caidas, fontes.agora = set(FONTES), AGORA + dt.timedelta(days=3)
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert "41,04" in t and "13,75%" in t
    assert t.count("números lidos em 24/12/2026 às 09:16") == 4


async def test_abrir_sem_internet_e_sem_nada_salvo_nao_mostra_numero_algum(abrir, fontes):
    fontes.caidas = set(FONTES)
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert t.count("sem dados salvos") == 4 and "—" in t
    assert not re.search(r"\d,\d|\d%|\d\.\d{3}", t)


async def test_queda_de_uma_fonte_so_avisa_so_dela(abrir, fontes):
    fontes.caidas = {SGS}
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert t.count("⚠") == 1 and "⚠ BCB SGS sem conexão" in t
    assert "41,04" in t and "13,75%" not in t


async def test_tenta_de_novo_sozinho_e_o_aviso_some_quando_volta(abrir, fontes):
    fontes.caidas = {PTAX}
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        assert "⚠" in tela(app)
        fontes.caidas, app.segundos = set(), 61.0
        app.tique()
        await assentar(app, pilot)
        t = tela(app)
    assert "⚠" not in t and "R$ 5,6568" in t


async def test_setas_trocam_de_ativo_e_dao_a_volta(abrir):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("down")
        assert "VALE3 Vale  R$ 55,10" in tela(app)
        await pilot.press("up", "up")
        assert "MGLU3 Magazine Luiza  R$ 8,96" in tela(app)


async def test_criar_lista_adicionar_ativo_e_encontrar_tudo_ao_reabrir(abrir):
    achados = [Resultado("AAPL", "Apple Inc.", "NASDAQ", "EQUITY"), Resultado("BTC-USD", "Bitcoin USD", "CCC", "CRYPTOCURRENCY")]
    app = abrir(buscar=lambda texto: achados)
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("w", "n", *"Mundo", "enter")
        await pilot.pause()
        assert "MUNDO" in tela(app) and "Lista vazia" in tela(app)
        for vezes in (0, 1):
            await pilot.press("a", *"busca", "enter")
            await pilot.pause(0.1)
            await pilot.press(*["down"] * vezes, "enter")
            await assentar(app, pilot)
        t = tela(app)
        assert "US$ 342,43" in t and "Apple Inc." in t and "BTC-USD" in t
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        assert "MUNDO" in tela(app) and "Apple Inc." in tela(app)
        await pilot.press("right")
        assert "PRINCIPAIS" in tela(app)


async def test_mercados_com_datas_diferentes_nao_viram_um_pregao_so(abrir, fontes, tmp_path):
    listas = Armazem(tmp_path).carregar_listas()
    listas.criar("Mundo")
    listas.adicionar("PETR4.SA", "Petrobras")
    listas.adicionar("BTC-USD", "Bitcoin")
    Armazem(tmp_path).salvar_listas(listas)
    fontes.ticker.ate, fontes.agora = "2026-12-27", AGORA + dt.timedelta(days=3)
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert "último preço de cada mercado" in t and "pregão de" not in t
    assert "23/12" in t and "27/12" in t


async def test_remover_pede_confirmacao(abrir):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("x")
        assert "Remover PETR4" in tela(app)
        await pilot.press("n")
        assert len(app.listas.atual.ativos) == 7
        await pilot.press("x", "s")
        await pilot.pause()
        assert [a.simbolo for a in app.listas.atual.ativos][0] == "VALE3.SA"
        assert "VALE3 Vale  R$ 55,10" in tela(app)


async def test_renomear_e_apagar_lista(abrir):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("w", "n", *"Temp", "enter")
        await pilot.press("w", "r", *["backspace"] * 4, *"Outra", "enter")
        await pilot.pause()
        assert [l.nome for l in app.listas.listas] == ["Principais", "Outra"]
        await pilot.press("escape", "w", "d", "s")
        await pilot.pause()
        assert [l.nome for l in app.listas.listas] == ["Principais"]


async def test_busca_sem_internet_avisa_e_nao_adiciona(abrir):
    def cai(texto):
        raise ErroFonte(Falha.SEM_CONEXAO)
    app = abrir(buscar=cai)
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("a", *"petro", "enter")
        await pilot.pause(0.1)
        assert "sem conexão" in tela(app)
        await pilot.press("escape")
        assert len(app.listas.atual.ativos) == 7


async def test_cartoes_e_volta_ao_painel(abrir, fontes):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("c")
        await pilot.pause()
        t = tela(app)
        for esperado in ("Selic", "inflação, 12 meses", "dólar", "24/12", "nov/26", "DIVO11 R$", "IVVB11 R$", "IVV US$",
                         "QQQ US$", "23/12  ▲ 0,34%", "23/12  ▲ 0,55%", "23/12  ▲ 0,79%", "23/12  ▲ 1,21%", "▀▀▀▀"):
            assert esperado in t, esperado
        assert "Ibovespa" not in t
        linhas = t.split("\n")
        assert any(all(n in l for n in ("Selic", "inflação", "dólar")) for l in linhas)
        assert any(all(n in l for n in ("DIVO11", "IVVB11", "IVV US$", "QQQ")) for l in linhas)
        fontes.caidas = {YAHOO}
        await pilot.press("r")
        await assentar(app, pilot)
        assert "⚠ Yahoo Finance sem conexão · números lidos em 24/12/2026 às 09:16" in tela(app)
        await pilot.press("c")
        await pilot.pause()
        assert "PRINCIPAIS" in tela(app)
        assert "Ibovespa" in tela(app)


async def test_janela_padrao_do_mac(abrir, fontes):
    app = abrir()
    async with app.run_test(size=PADRAO_DO_MAC) as pilot:
        await assentar(app, pilot)
        t = tela(app)
        assert "166.987" in t and "MGLU3" in t and "sai" in t
        await pilot.press("pagedown", "pagedown", "pagedown")
        await pilot.pause(0.4)
        assert "FOCUS p/ 2027" in tela(app)
        await pilot.press("c")
        await pilot.pause()
        assert "13,75%" in tela(app)


async def test_janela_pequena_demais_pede_para_aumentar(abrir):
    app = abrir()
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        assert "Aumente a janela" in tela(app)


async def test_q_fecha_na_hora_mesmo_com_a_rede_travada(abrir):
    preso = threading.Event()
    app = abrir(ler=lambda chave: preso.wait(20))
    inicio = time.monotonic()
    async with app.run_test(size=GRANDE) as pilot:
        await pilot.pause()
        await pilot.press("q")
    assert time.monotonic() - inicio < 3
    preso.set()


async def test_queda_e_percebida_sozinha_em_todas_as_fontes(abrir, fontes):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        fontes.caidas, app.segundos = set(FONTES), 121.0  # só o Yahoo está na hora de ser consultado
        for _ in range(2):
            app.tique()
            await assentar(app, pilot)
        t = tela(app)
    for fonte in FONTES:
        assert f"⚠ {fonte} sem conexão · números lidos em 24/12/2026 às 09:16" in t


async def test_mexer_em_lista_menor_com_o_ultimo_ativo_selecionado(abrir):
    app = abrir()
    app.listas.criar("Curta")
    app.listas.adicionar("AAPL", "Apple")
    app.listas.trocar(1)
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("up", "w", "down", "r")  # MGLU3 selecionada; renomeando a lista Curta
        app.redesenhar()
        await pilot.pause()
        assert app.listas.atual.nome == "Principais"
        await pilot.press("escape", "escape")
        await pilot.pause()
        assert app.listas.atual.nome == "Principais" and app.ativo().simbolo == "MGLU3.SA"
        await pilot.press("w", "down", "d", "s", "escape")
        await pilot.pause()
        assert [l.nome for l in app.listas.listas] == ["Principais"]
        assert "MGLU3 Magazine Luiza  R$ 8,96" in tela(app)


LARGA = (215, 44)


async def test_janela_larga_mostra_1_5_10_anos_e_total(abrir):
    app = abrir()
    app.listas.adicionar("AAPL", "Apple Inc.")
    async with app.run_test(size=LARGA) as pilot:
        await assentar(app, pilot)
        linhas = tela(app).split("\n")
    cabeca = next(l for l in linhas if "Código" in l)
    assert re.search(r"Abertura Fechamento +1 ano +5 anos +10 anos +Total +Desde", cabeca)
    petr, aapl = (next(l for l in linhas if l.lstrip().startswith(c)) for c in ("PETR4", "AAPL"))
    assert re.search(r"▲ 35,40% +▲ 44,86% +▲ 188% +▲ 599% +2000", petr)
    assert re.search(r"▲ 25,73% +▲ 94,25% +▲ 1.076% +▲ 266.698% +1980", aapl)


@pytest.mark.parametrize("tamanho", [GRANDE, PADRAO_DO_MAC])
async def test_janela_menor_mostra_as_variacoes_no_grafico(abrir, tamanho):
    app = abrir()
    async with app.run_test(size=tamanho) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert "1 ano ▲ 35,40%  5 anos ▲ 44,86%  10 anos ▲ 188%  total ▲ 599% (2000)" in t
    assert "10 anos  " not in t


async def test_historico_longo_e_lido_uma_vez_por_dia(abrir, fontes):
    app = abrir()
    async with app.run_test(size=LARGA) as pilot:
        await assentar(app, pilot)
        assert fontes.lidas.count("longo:PETR4.SA") == 1
        app.segundos = 121.0
        app.tique()
        await assentar(app, pilot)
        assert fontes.lidas.count("yahoo:PETR4.SA") == 2 and fontes.lidas.count("longo:PETR4.SA") == 1
        fontes.agora, app.segundos = AGORA + dt.timedelta(days=1), 242.0
        app.tique()
        await assentar(app, pilot)
        assert fontes.lidas.count("longo:PETR4.SA") == 2


async def test_sem_internet_as_variacoes_longas_salvas_continuam(abrir, fontes):
    app = abrir()
    async with app.run_test(size=LARGA) as pilot:
        await assentar(app, pilot)
    fontes.caidas, fontes.agora = set(FONTES), AGORA + dt.timedelta(days=1)
    app = abrir()
    async with app.run_test(size=LARGA) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert "▲ 35,40%" in t and "▲ 599%" in t
    assert t.count("⚠") == 4 and "⚠ Yahoo Finance sem conexão · números lidos em 24/12/2026 às 09:16" in t


async def test_limite_so_no_historico_longo_tambem_avisa(abrir, fontes):
    def ler(chave):
        if chave.startswith("longo:"):
            raise ErroFonte(Falha.LIMITE)
        return fontes(chave)
    app = abrir(ler=ler)
    async with app.run_test(size=LARGA) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert "41,04" in t and t.count("⚠") == 1
    assert "⚠ Yahoo Finance limitou as consultas no histórico longo · preços lidos em 24/12/2026 às 09:16" in t


CARTOES_80 = ("13,75%", "4,82%", "R$ 5,6568", "DIVO11 R$", "119,54", "IVVB11 R$", "470,50", "IVV US$", "737,15",
              "QQQ US$", "677,26", "23/12  ▲ 0,34%", "23/12  ▲ 1,21%")


@pytest.mark.parametrize("caidas", [set(), set(FONTES)])
async def test_os_sete_cartoes_cabem_na_janela_padrao_do_mac(abrir, fontes, caidas):
    app = abrir()
    async with app.run_test(size=PADRAO_DO_MAC) as pilot:
        await assentar(app, pilot)
        fontes.caidas = caidas
        await pilot.press("c", "r")
        await assentar(app, pilot)
        t = tela(app)
    for esperado in CARTOES_80:
        assert esperado in t, esperado
    assert t.count("⚠") == len(caidas)


async def test_cartoes_sem_internet_e_sem_nada_salvo_nao_mostram_numero(abrir, fontes):
    fontes.caidas = set(FONTES)
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press("c")
        await pilot.pause()
        t = tela(app)
    assert "DIVO11" in t and "QQQ" in t
    assert not re.search(r"\d,\d|\d%", t)


async def test_etfs_dos_cartoes_ficam_salvos_para_abrir_sem_internet(abrir, tmp_path):
    app = abrir()
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
    salvos = Armazem(tmp_path).carregar_cache()
    assert {c: round(salvos[c].valor, 2) for c in ("yahoo:DIVO11.SA", "yahoo:IVVB11.SA", "yahoo:IVV", "yahoo:QQQ")} == {
        "yahoo:DIVO11.SA": 119.54, "yahoo:IVVB11.SA": 470.50, "yahoo:IVV": 737.15, "yahoo:QQQ": 677.26}


@pytest.mark.parametrize("teclas", [[], ["c"]])
async def test_numeros_que_chegam_ao_sair_nao_derrubam_o_programa(abrir, teclas):
    app = abrir()

    async def chegando():
        while True:
            app.redesenhar()  # o que o app faz a cada leitura
            await asyncio.sleep(0)

    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        await pilot.press(*teclas)
        leituras = asyncio.create_task(chegando())
    await asyncio.sleep(0.05)
    assert not leituras.done(), leituras.exception()
    leituras.cancel()


async def test_falha_mais_longa_que_o_cartao_termina_em_reticencias(abrir, fontes):
    app = abrir()
    async with app.run_test(size=PADRAO_DO_MAC) as pilot:
        await assentar(app, pilot)
        app.estado.falhas["yahoo:IVV"] = Falha.LIMITE
        await pilot.press("c")
        await pilot.pause()
        assert "limitou as con…" in tela(app)


def linha_de(t: str, codigo: str) -> str:
    return next(l for l in t.split("\n") if l.lstrip().startswith(codigo))


@pytest.mark.parametrize("tamanho", [PADRAO_DO_MAC, GRANDE, LARGA])
async def test_tabela_mostra_abertura_e_fechamento_em_qualquer_janela(abrir, tamanho):
    app = abrir()
    app.listas.adicionar("BTC-USD", "Bitcoin USD com um nome bem comprido")
    async with app.run_test(size=tamanho) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert "Abertura Fechamento" in t and "pregões" not in t
    assert re.search(r"R\$ 41,04 +▲ 0,59% 23/12 +40,26 +41,04\b", linha_de(t, "PETR4"))
    assert re.search(r"US\$ 46.999 +▼ 2,05% 23/12 +47.984 +46.999\b", linha_de(t, "BTC-USD"))


async def test_com_o_pregao_em_andamento_a_tabela_diz_aberto(abrir, fontes):
    fontes.ticker.ate, fontes.agora = "2026-12-28", dt.datetime(2026, 12, 28, 17, 8, tzinfo=AGORA.tzinfo)
    app = abrir()
    app.listas.criar("Mundo")
    app.listas.adicionar("AAPL", "Apple Inc.")
    async with app.run_test(size=GRANDE) as pilot:
        await assentar(app, pilot)
        assert re.search(r"US\$ 344,39 +▼ 0,37% 28/12 +346,89 +aberto", linha_de(tela(app), "AAPL"))
        fontes.caidas, fontes.agora = {YAHOO}, fontes.agora + dt.timedelta(hours=5)
        await pilot.press("r")
        await assentar(app, pilot)
        t = tela(app)
    assert re.search(r"US\$ 344,39 +▼ 0,37% 28/12 +346,89 +—", linha_de(t, "AAPL"))
    assert "⚠ Yahoo Finance sem conexão · números lidos em 28/12/2026 às 17:08" in t


async def test_variacoes_longas_cabem_na_tabela_com_166_colunas(abrir):
    app = abrir()
    async with app.run_test(size=(166, 44)) as pilot:
        await assentar(app, pilot)
        t = tela(app)
    assert re.search(r"40,26 +41,04 +▲ 35,40% +▲ 44,86% +▲ 188% +▲ 599% +2000", linha_de(t, "PETR4"))


@pytest.mark.parametrize("falha,prefixo", [(Falha.SEM_CONEXAO, "yahoo:"), (Falha.LIMITE, "longo:")])
async def test_variacoes_longas_voltam_depois_de_uma_queda(abrir, fontes, falha, prefixo):
    fora = [True]

    def ler(chave):
        if fora[0] and chave.startswith(prefixo):
            raise ErroFonte(falha)
        return fontes(chave)
    app = abrir(ler=ler)
    async with app.run_test(size=LARGA) as pilot:
        await assentar(app, pilot)
        fora[0] = False
        app.segundos += 3600
        app.tique()
        await assentar(app, pilot)
        t = tela(app)
    assert app._longos_que_faltam() == [] and "…  " not in t and "⚠" not in t
    assert all(app.longo(a.simbolo) for a in app.listas.atual.ativos)
