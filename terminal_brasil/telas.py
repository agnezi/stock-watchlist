"""O que aparece na tela: painel, cartões e janelas de watchlist."""
from itertools import groupby

from rich.cells import cell_len
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Grid, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widget import Widget
from textual.widgets import Input, Label, OptionList
from textual.widgets.option_list import Option

from . import formato as f
from .fontes import bcb, yahoo
from .graficos import Area, largura_grande, minigrafico, numero_grande
from .modelo import (ANOS, FOCUS, FONTES, PTAX, SGS, YAHOO, ErroFonte, Leitura, fechamento_do_dia, fonte_da,
                     variacao_entre, variacoes_longas)

AMBAR, AMBAR_ESCURO, TEXTO, APAGADO, CINZA = "#ffb020", "#b07414", "#f2efe6", "#8c8a80", "#a8a396"
VERDE, VERMELHO, ALERTA, GRADE = "#3fb68b", "#f07060", "#ffd75f", "#55534c"
SELECAO = f"bold #141414 on {AMBAR}"

CH_SELIC, CH_CDI = f"sgs:{bcb.SELIC}", f"sgs:{bcb.CDI}"
CH_IPCA_MES, CH_IPCA_12M = f"sgs:{bcb.IPCA_MES}", f"sgs:{bcb.IPCA_12M}"
CH_IBOV = f"yahoo:{yahoo.IBOVESPA}"
TOPO = (
    (CH_IBOV, "Ibovespa", "pontos"), ("ptax", "Dólar PTAX", "venda"),
    (f"yahoo:{yahoo.BRENT}", "Petróleo", "Brent, futuro"), (f"yahoo:{yahoo.OURO}", "Ouro", "onça, futuro"),
    (f"yahoo:{yahoo.BITCOIN}", "Bitcoin", ""),
)
LARGURA_COMPLETA, LARGURA_MINIMA, ALTURA_MINIMA = 124, 80, 24
MAX_LINHAS, MIN_NOME, MAX_NOME = 12, 12, 28
COLUNAS_PREGAO = (("Abertura", 9), ("Fechamento", 10))
COLUNAS_LONGAS = (("1 ano", 9), ("5 anos", 9), ("10 anos", 10), ("Total", 12), ("Desde", 5))
ALTURA_BRASIL = 23


# --- peças de texto -------------------------------------------------------------------------------

def juntar(*partes: tuple[str, str]) -> Text:
    return Text.assemble(*partes, no_wrap=True, overflow="crop")


def lados(esquerda: Text, direita: Text, largura: int) -> Text:
    esquerda = esquerda.copy()
    esquerda.truncate(max(0, largura - direita.cell_len - 1), overflow="ellipsis")
    return Text("", no_wrap=True, overflow="crop").append_text(esquerda).append(
        " " * max(0, largura - esquerda.cell_len - direita.cell_len)).append_text(direita)


def empilhar(linhas: list[Text]) -> Text:
    return Text("\n", no_wrap=True, overflow="crop").join(linhas)


def caber(texto: str, largura: int) -> str:
    if cell_len(texto) > largura:
        texto = texto[: max(0, largura - 1)] + "…"
    return texto + " " * (largura - cell_len(texto))


def cor_sinal(sinal: int | None) -> str:
    return {1: VERDE, -1: VERMELHO}.get(sinal, APAGADO)


def texto_variacao(v: float | None) -> tuple[str, str]:
    texto, sinal = f.variacao(v)
    return texto, cor_sinal(sinal)


def preco(l: Leitura | None) -> str:
    """Preço na moeda do ativo; índices são pontos e não têm moeda."""
    if l is None:
        return f.VAZIO
    if l.chave == "ptax":
        return f.dinheiro(l.valor, "BRL", 4)
    return f.dinheiro(l.valor, None if l.tipo == "INDEX" else l.moeda)


def valores(l: Leitura | None, ultimos: int | None = None, meses: int | None = None) -> list[float]:
    if l is None:
        return []
    pontos = l.periodo(meses) if meses else l.pontos[-ultimos:]
    return [v for _, v in pontos]


# --- blocos do painel -----------------------------------------------------------------------------

def titulo(app, w: int, h: int) -> Text:
    return lados(juntar(("TERMINAL BRASIL", f"bold {AMBAR}")), juntar((f.relogio(app.agora()), CINZA)), w)


def avisos(app, w: int, h: int) -> Text:
    return empilhar([juntar((caber(f" ⚠ {a}", w), f"bold {ALERTA}")) for a in app.avisos()])


def _origem(app, chave: str, l: Leitura | None) -> tuple[str, str]:
    cor = ALERTA if chave in app.estado.falhas else APAGADO
    if l is None:
        return ("sem dados" if chave in app.estado.falhas else "lendo…"), cor
    q = l.quando
    nome = "BCB" if chave == "ptax" else "Yahoo"
    return f"{nome} {f.data_curta(q)} {f.hora(q)}" if q else f"{nome} {f.data_curta(l.data)}", cor


def topo(app, w: int, h: int) -> Text:
    itens = [(chave, nome, unidade, app.estado.leitura(chave)) for chave, nome, unidade in TOPO]
    if w < LARGURA_COMPLETA - 2:
        return empilhar([
            lados(juntar((caber(nome, 12), f"bold {AMBAR}"), (caber(preco(l), 15), f"bold {TEXTO}"),
                         texto_variacao(l.variacao if l else None)), juntar(_origem(app, chave, l)), w)
            for chave, nome, _, l in itens])
    coluna = w // len(itens)
    linhas = [Text(no_wrap=True, overflow="crop") for _ in range(4)]
    for chave, nome, unidade, l in itens:
        celulas = (juntar((nome, f"bold {AMBAR}"), (f" {unidade}", APAGADO)), juntar((preco(l), f"bold {TEXTO}")),
                   juntar(texto_variacao(l.variacao if l else None)), juntar(_origem(app, chave, l)))
        for linha, celula in zip(linhas, celulas):
            celula.truncate(coluna - 1, overflow="ellipsis")
            linha.append_text(celula).append(" " * (coluna - celula.cell_len))
    return empilhar(linhas)


def janela(total: int, selecionado: int, maximo: int) -> range:
    """Linhas visíveis de uma lista longa, sempre com a selecionada dentro."""
    inicio = max(0, min(selecionado - maximo // 2, total - maximo))
    return range(inicio, min(total, inicio + maximo))


def _largura(colunas: tuple[tuple[str, int], ...]) -> int:
    return sum(largura + 1 for _, largura in colunas)


def medidas_tabela(app, w: int) -> tuple[bool, int, int, int, bool]:
    """(tudo em reais?, código, nome, preço, cabem as variações longas?)

    O nome do ativo encolhe até MIN_NOME antes de as variações longas saírem da tabela.
    """
    ativos = app.listas.atual.ativos
    lidos = [app.estado.leitura(f"yahoo:{a.simbolo}") for a in ativos]
    so_reais = all(l is None or l.moeda in ("BRL", None) for l in lidos)
    w_cod = max([6] + [min(9, len(f.codigo_curto(a.simbolo))) for a in ativos])
    w_preco = 9 if so_reais else 13
    livre = w - (w_cod + 1 + 1 + w_preco + 1 + 9 + 1 + 5 + _largura(COLUNAS_PREGAO))
    longas = livre - _largura(COLUNAS_LONGAS) >= MIN_NOME
    nome = min(MAX_NOME, max([MIN_NOME] + [cell_len(a.nome) for a in ativos]))
    return so_reais, w_cod, max(0, min(nome, livre - _largura(COLUNAS_LONGAS) * longas)), w_preco, longas


def celulas_do_pregao(app, simbolo: str) -> list[tuple[str, str]]:
    """Textos e cores da abertura e do fechamento do dia mostrado em "Data"."""
    l = app.estado.leitura(f"yahoo:{simbolo}")
    if l is None:
        return [(f.VAZIO, APAGADO)] * len(COLUNAS_PREGAO)
    return [(f.numero(l.abertura, f.casas_preco(l.valor)), APAGADO if l.abertura is None else TEXTO),
            (fechamento_do_dia(l, app.agora()), TEXTO if l.encerrado else APAGADO)]


def celulas_longas(app, simbolo: str) -> list[tuple[str, str]]:
    """Textos e cores de 1, 5 e 10 anos, total e ano do primeiro preço."""
    atual, longo = app.estado.leitura(f"yahoo:{simbolo}"), app.longo(simbolo)
    if atual is None or longo is None:
        falhou = f"longo:{simbolo}" in app.estado.falhas
        return [(f.VAZIO, ALERTA) if falhou else ("…", APAGADO)] * len(COLUNAS_LONGAS)
    variacoes = variacoes_longas(atual, longo)
    textos = [f.variacao_longa(variacoes[k]) for k in (*ANOS, "total")]
    return [(texto, cor_sinal(sinal)) for texto, sinal in textos] + [
        (f"{longo.pontos[0][0].year}{'*' if longo.cortado else ''}", APAGADO)]


def altura_tabela(app) -> int:
    n = len(app.listas.atual.ativos)
    return 2 + max(1, min(n, MAX_LINHAS)) + (n > MAX_LINHAS)


def tabela(app, w: int, h: int) -> Text:
    lista = app.listas.atual
    lidos = [app.estado.leitura(f"yahoo:{a.simbolo}") for a in lista.ativos]
    datas = {l.data for l in lidos if l}
    origem = "Yahoo Finance"
    if datas:
        origem += f" · pregão de {f.data_curta(datas.pop())}" if len(datas) == 1 else " · último preço de cada mercado"
    quantas = f"  lista {app.listas.indice + 1} de {len(app.listas.listas)}" if len(app.listas.listas) > 1 else ""
    cabeca = lados(juntar((lista.nome.upper(), f"bold {AMBAR}"), (quantas, APAGADO)), juntar((origem, CINZA)), w)
    if not lista.ativos:
        return empilhar([cabeca, Text(""), juntar(("Lista vazia. Pressione ", APAGADO), ("a", f"bold {AMBAR}"),
                                                  (" para adicionar um ativo.", APAGADO))])
    so_reais, w_cod, w_nome, w_preco, longas = medidas_tabela(app, w)
    colunas = COLUNAS_PREGAO + (COLUNAS_LONGAS if longas else ())
    linhas = [cabeca, juntar((f"{caber('Código', w_cod)} {caber('Empresa' if so_reais else 'Ativo', w_nome)} "
                              f"{('R$' if so_reais else 'Preço'):>{w_preco}} {'No dia':>9} {'Data':>5}"
                              + "".join(f" {nome:>{largura}}" for nome, largura in colunas), APAGADO))]
    visiveis = janela(len(lista.ativos), app.selecionado, MAX_LINHAS)
    for i in visiveis:
        ativo, l = lista.ativos[i], lidos[i]
        texto_var, cor_var = texto_variacao(l.variacao if l else None)
        texto_preco = f.VAZIO if l is None else f.numero(l.valor, f.casas_preco(l.valor)) if so_reais else preco(l)
        falhou = f"yahoo:{ativo.simbolo}" in app.estado.falhas
        partes = [(caber(f.codigo_curto(ativo.simbolo), w_cod) + " ", f"bold {TEXTO}"),
                  (caber(ativo.nome, w_nome) + " ", TEXTO), (f"{texto_preco:>{w_preco}} ", f"bold {TEXTO}"),
                  (f"{texto_var:>9} ", cor_var),
                  (f"{f.data_curta(l.data) if l else f.VAZIO:>5}", ALERTA if falhou else APAGADO)]
        celulas = celulas_do_pregao(app, ativo.simbolo) + (celulas_longas(app, ativo.simbolo) if longas else [])
        partes += [(f" {texto:>{largura}}", cor) for (texto, cor), (_, largura) in zip(celulas, colunas)]
        if i == app.selecionado:
            partes = [("".join(t for t, _ in partes), SELECAO)]
        linhas.append(juntar(*partes))
    if len(lista.ativos) > MAX_LINHAS:
        linhas.append(juntar((f"{visiveis[0] + 1} a {visiveis[-1] + 1} de {len(lista.ativos)} ativos", APAGADO)))
    return empilhar(linhas)


def pintar(celulas: str, cor: str) -> Text:
    """Células cheias viram fundo colorido: assim não sobra vão entre as linhas do terminal."""
    estilos = {"█": f"on {cor}", " ": "", "·": GRADE}
    return juntar(*((" " * len(t) if t[0] == "█" else t, estilo)
                    for estilo, g in groupby(celulas, key=lambda c: estilos.get(c, cor)) if (t := "".join(g))))


def linhas_da_area(area: Area, cor: str, grade: set[int]) -> list[Text]:
    saida = []
    for i, celulas in enumerate(area.linhas):
        if i in grade:
            celulas = "".join("·" if c == " " and x % 2 == 0 else c for x, c in enumerate(celulas))
        saida.append(pintar(celulas, cor))
    return saida


def grafico(app, w: int, h: int) -> Text:
    ativo = app.ativo()
    if ativo is None:
        return Text("")
    chave = f"yahoo:{ativo.simbolo}"
    l = app.estado.leitura(chave)
    nome = juntar((f.codigo_curto(ativo.simbolo), f"bold {AMBAR}"), (f" {ativo.nome}  ", f"bold {TEXTO}"))
    if l is None:
        return empilhar([nome, juntar(_origem(app, chave, l))])
    pontos = l.periodo(6)
    menor, maior = min(pontos, key=lambda p: p[1]), max(pontos, key=lambda p: p[1])
    casas = f.casas_preco(l.valor)
    nome.append(preco(l), f"bold {TEXTO}").append("  ").append(*texto_variacao(l.variacao))
    apurado = f" {f.data_curta(l.quando)} {f.hora(l.quando)}" if l.quando else ""
    cor_origem = ALERTA if chave in app.estado.falhas else CINZA
    linhas = [
        lados(nome, juntar((f"{'Yahoo Finance' if w > 90 else 'Yahoo'}{apurado}", cor_origem)), w),
        juntar((f"Desde {f.data_curta(pontos[0][0])} ", CINZA), texto_variacao(variacao_entre(pontos)),
               (f"   mín {f.numero(menor[1], casas)} em {f.data_curta(menor[0])}"
                f"   máx {f.numero(maior[1], casas)} em {f.data_curta(maior[0])}", CINZA)),
    ]
    if not medidas_tabela(app, w)[-1]:  # sem espaço na tabela, as variações longas vêm aqui
        *variacoes, (desde, _) = celulas_longas(app, ativo.simbolo)
        nomes = [f"{nome} " for nome, _ in COLUNAS_LONGAS[:3]] + ["total "]
        partes = [p for nome, v in zip(nomes, variacoes) for p in ((nome, CINZA), v, ("  ", ""))][:-1]
        linhas.append(juntar(*partes, (f" ({desde})" if desde[0].isdigit() else "", APAGADO)))
    altura, w_eixo = h - len(linhas) - 1, 11
    if altura < 3:
        return empilhar(linhas)
    area = Area([v for _, v in pontos], w - w_eixo, altura)
    grade, atual = set(range(0, altura, max(3, altura // 4))), area.linha_de(l.valor)
    for i, linha in enumerate(linhas_da_area(area, AMBAR_ESCURO, grade)):
        if i == atual:
            linha.append(" ").append(f"{f.numero(l.valor, casas):>{w_eixo - 2}} ", SELECAO)
        elif i in grade:
            linha.append(f" {f.numero(area.valor_da_linha(i), casas):>{w_eixo - 2}} ", CINZA)
        linhas.append(linha)
    meses, anterior = "", pontos[area.indices[0]][0].month
    for coluna, i in enumerate(area.indices):
        dia = pontos[i][0]
        if dia.month != anterior:
            anterior = dia.month
            if coluna > len(meses) and coluna + 3 <= w - w_eixo:
                meses = meses.ljust(coluna) + f.mes(dia)
    linhas.append(juntar((meses, CINZA)))
    return empilhar(linhas)


def brasil(app, w: int, h: int) -> Text:
    ler = app.estado.leitura
    ano = app.ano_focus()

    def secao(nome: str, unidade: str, fonte: str) -> Text:
        return lados(juntar((nome, f"bold {TEXTO}"), (unidade, f"bold {TEXTO}")), juntar((fonte, CINZA)), w)

    def item(rotulo: str, chave: str, valor: str, data: str) -> Text:
        cor = ALERTA if chave in app.estado.falhas else APAGADO
        return lados(juntar((rotulo, CINZA)), juntar((valor, f"bold {TEXTO}"), (f"{data:>8}", cor)), w)

    def pct(rotulo: str, chave: str, data=f.data_curta) -> Text:
        l = ler(chave)
        return item(rotulo, chave, f.pct(l.valor if l else None), data(l.data if l else None))

    def serie(rotulo: str, vals: list[float], largura: int) -> Text:
        return lados(juntar((rotulo, CINZA)), juntar((minigrafico(vals, largura), AMBAR)), w)

    ptax, focus_dolar = ler("ptax"), ler(f"focus:Câmbio:{ano}")
    dia_ptax = f.data_curta(ptax.data if ptax else None)
    return empilhar([
        juntar(("BRASIL", f"bold {AMBAR}")), Text(""),
        secao("JUROS", " ao ano", SGS), pct("Selic meta", CH_SELIC), pct("CDI", CH_CDI),
        serie("Selic, 12 meses", valores(ler(CH_SELIC), meses=12), 20), Text(""),
        secao("INFLAÇÃO", "", SGS), pct("IPCA mês", CH_IPCA_MES, f.mes_ano), pct("IPCA 12 m", CH_IPCA_12M, f.mes_ano),
        serie("últimos 12 meses", valores(ler(CH_IPCA_12M), ultimos=12), 12), Text(""),
        secao("DÓLAR", "", PTAX), item("Venda", "ptax", preco(ptax), dia_ptax),
        item("Compra", "ptax", f.dinheiro(ptax.compra if ptax else None, "BRL", 4), dia_ptax),
        serie("últimos 20 dias", valores(ptax, ultimos=20), 20), Text(""),
        secao("FOCUS", f" p/ {ano}", "BCB, mediana"), pct("Selic (fim)", f"focus:Selic:{ano}"),
        pct("IPCA (ano)", f"focus:IPCA:{ano}"),
        item("Dólar (fim)", f"focus:Câmbio:{ano}", f.dinheiro(focus_dolar.valor if focus_dolar else None, "BRL", 2),
             f.data_curta(focus_dolar.data if focus_dolar else None)),
        pct("PIB (ano)", f"focus:PIB Total:{ano}"),
    ])


def rodape(app, w: int, h: int) -> Text:
    curtos = {YAHOO: "Yahoo", SGS: "SGS", PTAX: "PTAX", FOCUS: "Focus"} if w < LARGURA_COMPLETA - 2 else {}
    partes = []
    for fonte in FONTES:
        lidas = [l.lido_em for c in app.chaves_visiveis() if fonte_da(c) == fonte and (l := app.estado.leitura(c))]
        quando = f.VAZIO
        if lidas:
            q = min(lidas)
            quando = f.hora(q) if q.date() == app.agora().date() else f"{f.data_curta(q)} {f.hora(q)}"
        partes.append(f"{curtos.get(fonte, fonte)} {quando}")
    lido = "Lido às: " + " · ".join(partes) + ("  atualizando…" if app.agenda.ocupada() else "")
    return empilhar([juntar((lido, APAGADO)), linha_de_teclas(app.screen, w)])


def linha_de_teclas(tela, w: int) -> Text:
    """As teclas da tela e, se couber, a nota: aperta o espaço e junta as setas antes de cortar qualquer coisa."""
    nota = juntar(("Só acompanhamento, não é recomendação", APAGADO))
    normais = getattr(tela, "TECLAS", ())
    curtas = getattr(tela, "TECLAS_CURTAS", ()) or normais
    for teclas, espaco, com_nota in ((normais, "  ", True), (normais, " ", True), (normais, "  ", False),
                                     (normais, " ", False), (curtas, " ", False)):
        texto = juntar(*(p for i, (tecla, acao) in enumerate(teclas)
                         for p in ((espaco * (i > 0) + tecla, f"bold {AMBAR}"), (f" {acao}", CINZA))))
        if texto.cell_len + (nota.cell_len + 1) * com_nota <= w:
            return lados(texto, nota, w) if com_nota else texto
    return texto


def pequena(app, w: int, h: int) -> Text:
    return juntar((f"Aumente a janela para pelo menos {LARGURA_MINIMA}×{ALTURA_MINIMA}.", f"bold {AMBAR}"))


# --- cartões --------------------------------------------------------------------------------------

ALTURA_NUMERO_GRANDE = 11  # altura do cartão a partir da qual sobra espaço para ele


def numero_que_cabe(texto: str, w: int, h: int) -> list[Text]:
    """O número na maior letra que couber inteira; se nenhuma couber, em texto simples."""
    if h >= ALTURA_NUMERO_GRANDE:
        for estreita in (False, True):
            if largura_grande(texto, estreita) <= w:
                return [pintar(t, TEXTO) for t in numero_grande(texto, estreita)]
    return [juntar((texto, f"bold {TEXTO}"))]


def cartao(nome: str, chave: str, meses: int | None = None, ultimos: int | None = None):
    etf = chave.startswith("yahoo:")

    def desenhar(app, w: int, h: int) -> Text:
        l = app.estado.leitura(chave)
        rotulo = nome
        if etf or chave == "ptax":
            texto = preco(l)
            # A moeda vai para o título quando o número grande não cabe com ela; nos ETFs, sempre, para ficarem iguais.
            if etf or (h >= ALTURA_NUMERO_GRANDE and largura_grande(texto) > w):
                moeda, _, texto = texto.rpartition(" ")
                rotulo = f"{nome} {moeda}".rstrip()
        else:
            texto = f.pct(l.valor if l else None)
        data = (f.mes_ano if chave == CH_IPCA_12M else f.data_curta)(l.data if l else None)
        variou, cor = texto_variacao(l.variacao if l else None) if etf else ("", APAGADO)
        falha = app.estado.falhas.get(chave)
        numero = numero_que_cabe(texto, w, h)
        linhas = [juntar((rotulo, f"bold {AMBAR}"))] + [Text("")] * (len(numero) > 1) + numero
        linhas += [juntar((data, APAGADO), (f"  {variou}", f"bold {cor}")), juntar((caber(falha.value, w) if falha else "", ALERTA))]
        sobra = h - len(linhas)
        if l and sobra >= 2:
            linhas += linhas_da_area(Area(valores(l, ultimos, meses), w, sobra), AMBAR, set())
        return empilhar(linhas)
    return desenhar


# --- telas ----------------------------------------------------------------------------------------

class Bloco(Widget):
    """Pedaço da tela desenhado por uma função (app, largura, altura) -> Text."""

    can_focus = False

    def __init__(self, desenhar, **k):
        super().__init__(**k)
        self._desenhar = desenhar

    def render(self) -> Text:
        return self._desenhar(self.app, self.content_size.width, self.content_size.height)


class TelaBase(Screen):
    TECLAS: tuple[tuple[str, str], ...] = ()
    TECLAS_CURTAS: tuple[tuple[str, str], ...] = ()  # para quando TECLAS não couber

    def compose(self) -> ComposeResult:
        yield Bloco(titulo, id="titulo")
        yield Bloco(avisos, id="avisos")
        yield from self.corpo()
        yield Bloco(rodape, id="rodape")
        yield Bloco(pequena, id="pequena")

    def corpo(self) -> ComposeResult:
        yield from ()

    def on_mount(self) -> None:
        self.atualizar()

    def on_resize(self, evento) -> None:
        self.set_class(evento.size.width < LARGURA_COMPLETA, "estreita")
        self.set_class(evento.size.width < LARGURA_MINIMA or evento.size.height < ALTURA_MINIMA, "minuscula")
        self.atualizar()

    def atualizar(self) -> None:
        quantos = len(self.app.avisos())
        barra = self.query_one("#avisos")
        barra.display = quantos > 0 and not self.has_class("minuscula")
        barra.styles.height = quantos
        for bloco in self.query(Bloco):
            bloco.refresh()


class PainelTela(TelaBase):
    TECLAS = (("↑↓", "ativo"), ("←→", "lista"), ("s", "busca"), ("a", "adiciona"), ("x", "remove"), ("w", "listas"),
              ("c", "cartões"), ("r", "atualiza"), ("q", "sai"))
    TECLAS_CURTAS = (("↑↓←→", "navega"), *TECLAS[2:])
    BINDINGS = [
        Binding("up", "app.mover(-1)"), Binding("down", "app.mover(1)"), Binding("left", "app.trocar_lista(-1)"),
        Binding("right", "app.trocar_lista(1)"), Binding("a", "app.adicionar"), Binding("x", "app.remover"),
        Binding("s,S", "app.buscar"), Binding("w", "app.gerenciar_listas"), Binding("pagedown", "rolar(1)"), Binding("pageup", "rolar(-1)"),
    ]

    def corpo(self) -> ComposeResult:
        with VerticalScroll(id="corpo", can_focus=False):
            yield Bloco(topo, id="topo")
            with Container(id="meio"):
                with Vertical(id="esquerda"):
                    yield Bloco(tabela, id="tabela", classes="painel")
                    yield Bloco(grafico, id="grafico", classes="painel")
                yield Bloco(brasil, id="brasil", classes="painel")

    def atualizar(self) -> None:
        margem = 0 if self.has_class("estreita") else 1  # margem interna de cima
        self.query_one("#tabela").styles.height = altura_tabela(self.app) + margem
        super().atualizar()

    def action_rolar(self, sentido: int) -> None:
        corpo = self.query_one("#corpo")
        corpo.scroll_page_down() if sentido > 0 else corpo.scroll_page_up()


class CartoesTela(TelaBase):
    TECLAS = (("s", "busca"), ("c", "painel"), ("r", "atualiza"), ("q", "sai"))
    BINDINGS = [Binding("s,S", "app.buscar")]

    def corpo(self) -> ComposeResult:
        with Grid(id="cartoes"):
            yield Bloco(cartao("Selic", CH_SELIC, meses=12), classes="cartao economia")
            yield Bloco(cartao("inflação, 12 meses", CH_IPCA_12M, ultimos=12), classes="cartao economia")
            yield Bloco(cartao("dólar", "ptax", ultimos=20), classes="cartao economia")
            for simbolo in yahoo.ETFS:
                yield Bloco(cartao(f.codigo_curto(simbolo), f"yahoo:{simbolo}", ultimos=20), classes="cartao")


class Confirmar(ModalScreen[bool]):
    BINDINGS = [Binding("s,enter", "responder(True)"), Binding("n,escape", "responder(False)")]

    def __init__(self, pergunta: str):
        super().__init__()
        self.pergunta = pergunta

    def compose(self) -> ComposeResult:
        with Vertical(classes="caixa"):
            yield Label(self.pergunta, markup=False)
            yield Label("s sim   n não", classes="dica", markup=False)

    def action_responder(self, resposta: bool) -> None:
        self.dismiss(resposta)


class PedirNome(ModalScreen[bool]):
    """Pede um nome e só fecha quando `aceitar(nome)` não reclamar com ValueError."""

    BINDINGS = [Binding("escape", "cancelar")]

    def __init__(self, texto: str, aceitar, inicial: str = ""):
        super().__init__()
        self.texto, self.aceitar, self.inicial = texto, aceitar, inicial

    def compose(self) -> ComposeResult:
        with Vertical(classes="caixa"):
            yield Label(self.texto, markup=False)
            yield Input(self.inicial, max_length=30, select_on_focus=False)
            yield Label("Enter confirma   Esc cancela", classes="dica", markup=False)

    def on_input_submitted(self, evento: Input.Submitted) -> None:
        try:
            self.aceitar(evento.value)
        except ValueError as e:
            self.query_one(".dica", Label).update(str(e))
        else:
            self.dismiss(True)

    def action_cancelar(self) -> None:
        self.dismiss(False)


class GerenciarListas(ModalScreen[None]):
    BINDINGS = [Binding("n", "criar"), Binding("r", "renomear"), Binding("d", "apagar"), Binding("escape,w", "fechar")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="caixa"):
            yield Label("Watchlists", classes="titulo")
            yield OptionList()
            yield Label("Enter abre   n nova   r renomeia   d apaga   Esc fecha", classes="dica", markup=False)

    def on_mount(self) -> None:
        self.preencher()

    def preencher(self) -> None:
        opcoes, listas = self.query_one(OptionList), self.app.listas
        opcoes.clear_options()
        opcoes.add_options([Option(juntar((f"{l.nome}  ", TEXTO), (f"{len(l.ativos)} ativos", APAGADO)))
                            for l in listas.listas])
        opcoes.highlighted = listas.indice

    def _marcada(self) -> int:
        marcada = self.query_one(OptionList).highlighted
        return self.app.listas.indice if marcada is None else marcada

    def _abrir_lista(self) -> None:
        self.dismiss(None)
        self.app.listas_mudaram()

    def on_option_list_option_selected(self, evento: OptionList.OptionSelected) -> None:
        self.app.listas.indice = evento.option_index
        self._abrir_lista()

    def _mudou(self, aberta: object) -> None:
        """Salva e redesenha; se a lista aberta continua a mesma, mantém o ativo selecionado."""
        mesma = self.app.listas.atual is aberta
        self.app.listas_mudaram(selecionar=self.app.selecionado if mesma else 0)
        self.preencher()

    def action_criar(self) -> None:
        def criou(sim: bool | None) -> None:
            if sim:
                self._abrir_lista()
        self.app.push_screen(PedirNome("Nome da nova lista", self.app.listas.criar), criou)

    def action_renomear(self) -> None:
        listas, i = self.app.listas, self._marcada()
        self.app.push_screen(PedirNome("Novo nome", lambda nome: listas.renomear(nome, i), listas.listas[i].nome),
                             lambda sim: self._mudou(listas.atual) if sim else None)

    def action_apagar(self) -> None:
        listas, i = self.app.listas, self._marcada()
        alvo, aberta = listas.listas[i], listas.atual

        def apagar(sim: bool | None) -> None:
            if sim:
                try:
                    listas.apagar(i)
                except ValueError as e:
                    self.query_one(".dica", Label).update(str(e))
                else:
                    self._mudou(aberta)
        self.app.push_screen(Confirmar(f"Apagar a lista {alvo.nome} ({len(alvo.ativos)} ativos)?"), apagar)

    def action_fechar(self) -> None:
        self.dismiss(None)


class AdicionarAtivo(ModalScreen[yahoo.Resultado | None]):
    BINDINGS = [Binding("escape", "cancelar"), Binding("down", "descer")]
    ACAO = "adiciona"

    def __init__(self):
        super().__init__()
        self.achados: list[yahoo.Resultado] = []
        self.pedido = ""

    def titulo(self) -> str:
        return f"Adicionar à lista {self.app.listas.atual.nome}"

    def compose(self) -> ComposeResult:
        with Vertical(classes="caixa larga"):
            yield Label(self.titulo(), classes="titulo", markup=False)
            yield Input(placeholder="Nome ou código: petrobras, MXRF11, AAPL, bitcoin")
            yield OptionList()
            yield Label("Enter busca no Yahoo Finance   Esc cancela", classes="dica", markup=False)

    def on_mount(self) -> None:
        self.listar([])

    def dica(self, texto: str) -> None:
        self.query_one(".dica", Label).update(texto)

    def listar(self, achados: list[yahoo.Resultado]) -> None:
        self.achados = achados
        opcoes = self.query_one(OptionList)
        opcoes.clear_options()
        opcoes.display = bool(achados)
        opcoes.add_options([Option(juntar((caber(r.simbolo, 12), f"bold {AMBAR}"), (caber(r.nome, 40), TEXTO),
                                          (f" {r.bolsa}", APAGADO))) for r in achados])
        opcoes.highlighted = 0 if achados else None

    def on_input_submitted(self, evento: Input.Submitted) -> None:
        texto = evento.value.strip()
        if texto:
            self.pedido = texto
            self.dica("Buscando…")
            self.app.buscar_ativo(texto, self.chegou)

    def chegou(self, texto: str, resposta: list[yahoo.Resultado] | ErroFonte) -> None:
        if not self.is_attached or texto != self.pedido:
            return
        if isinstance(resposta, ErroFonte):
            self.falhou(f"Yahoo Finance {resposta.falha.value}.")
            return
        self.listar(resposta)
        if resposta:
            self.query_one(OptionList).focus()
            self.dica(f"↑↓ escolhe   Enter {self.ACAO}   Esc cancela")
        else:
            self.dica("Nada encontrado. Tente o código, como PETR4 ou AAPL.")

    def falhou(self, motivo: str) -> None:
        self.dica(f"{motivo} Tente de novo em instantes.")

    def on_option_list_option_selected(self, evento: OptionList.OptionSelected) -> None:
        self.dismiss(self.achados[evento.option_index])

    def action_descer(self) -> None:
        if self.achados:
            self.query_one(OptionList).focus()

    def action_cancelar(self) -> None:
        self.dismiss(None)
