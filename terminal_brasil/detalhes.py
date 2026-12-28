"""Busca de um ativo e a tela só dele."""
import datetime as dt
import math
import textwrap

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Container, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.message import Message

from . import formato as f
from .atualizacao import NOVA_TENTATIVA, intervalo
from .ficha import PERIODOS, Ficha, Guardado, Historico, Secao, colunas, secoes, sobre, tipo_do_ativo, trecho, variacoes
from .fontes.yahoo import Resultado
from .graficos import Area, numero_grande
from .modelo import YAHOO, ErroFonte, Falha, variacao_entre
from .telas import (ALERTA, AMBAR, AMBAR_ESCURO, APAGADO, CINZA, LARGURA_COMPLETA, SELECAO, TEXTO, AdicionarAtivo, Bloco,
                    TelaBase, caber, cor_sinal, empilhar, juntar, lados, linha_de_teclas, linhas_da_area, pequena, pintar,
                    texto_variacao, titulo)

VALIDADE = {"historico": dt.timedelta(minutes=2), "ficha": dt.timedelta(minutes=30)}
LARGURA_NUMEROS, LARGURA_TEXTO = 46, 120
ALTURA_NUMERO_GRANDE = 40  # altura da janela a partir da qual o preço aparece em letras grandes
MIN_GRAFICO = 12


def buscar(app) -> None:
    """Abre a busca; o ativo escolhido toma o lugar do que estiver aberto em detalhes."""
    def escolheu(r: Resultado | None) -> None:
        if r is None:
            return
        nova = DetalhesTela(r.simbolo, r.nome)
        if isinstance(app.screen, DetalhesTela):
            app.switch_screen(nova)
        else:
            app.push_screen(nova)
    app.push_screen(BuscarAtivo(), escolheu)


class BuscarAtivo(AdicionarAtivo):
    """A mesma busca de `AdicionarAtivo`, que começa pelos últimos abertos: eles funcionam até sem internet."""

    ACAO = "abre"

    def titulo(self) -> str:
        return "Buscar um ativo"

    def on_mount(self, evento) -> None:
        evento.prevent_default()  # a classe de origem começa com a lista vazia
        self.recentes = [Resultado(s, nome, "", "") for s, nome in self.app.acervo.recentes()]
        self.listar(self.recentes)
        if self.recentes:
            self.dica("↓ abertos recentemente   Enter busca no Yahoo Finance   Esc cancela")

    def falhou(self, motivo: str) -> None:
        self.listar(self.recentes)
        if self.recentes:
            self.dica(f"{motivo} ↓ escolhe um dos abertos recentemente.")
        else:
            super().falhou(motivo)


class ParteChegou(Message):
    def __init__(self, parte: str, resultado: Historico | Ficha | Falha, erro_disco: OSError | None = None):
        super().__init__()
        self.parte, self.resultado, self.erro_disco = parte, resultado, erro_disco


class LeituraTerminou(Message):
    def __init__(self, falhas: set[Falha]):
        super().__init__()
        self.falhas = falhas


class DetalhesTela(TelaBase):
    TECLAS = (("←→", "período"), ("a", "adiciona"), ("s", "busca"), ("r", "atualiza"), ("PgDn", "rola"),
              ("Esc", "volta"), ("q", "sai"))
    BINDINGS = [
        Binding("left", "periodo(-1)"), Binding("right", "periodo(1)"), Binding("a", "adicionar"),
        Binding("s,S", "app.buscar"), Binding("r", "reler"), Binding("pagedown", "rolar(1)"), Binding("pageup", "rolar(-1)"),
        Binding("down", "linha(1)"), Binding("up", "linha(-1)"), Binding("escape", "voltar"),
        Binding("c", "nada"),  # senão o atalho do aplicativo empilharia os cartões por cima
    ]
    CSS = """
    DetalhesTela #corpo { scrollbar-gutter: stable; }
    DetalhesTela #cabecalho { padding: 0 1; margin: 1 0; }
    DetalhesTela #variacoes { padding: 0 1; margin-bottom: 1; background: #141414; }
    DetalhesTela #lado { layout: horizontal; height: auto; }
    DetalhesTela #principal { width: 1fr; height: auto; margin-right: 1; }
    DetalhesTela #linha-do-tempo, DetalhesTela #sobre, DetalhesTela #sobre-embaixo, DetalhesTela #numeros {
        padding: 0 1; background: #141414; }
    DetalhesTela #sobre, DetalhesTela #sobre-embaixo { margin-top: 1; }
    DetalhesTela #sobre-embaixo { display: none; }
    DetalhesTela #numeros { width: 46; }
    DetalhesTela.estreita #cabecalho { margin: 0 0 1 0; }
    DetalhesTela.estreita #lado { layout: vertical; }
    DetalhesTela.estreita #sobre { display: none; }
    DetalhesTela.estreita #sobre-embaixo { display: block; }
    DetalhesTela.estreita #principal { width: 100%; margin-right: 0; }
    DetalhesTela.estreita #numeros { width: 100%; margin-top: 1; }
    """

    def __init__(self, simbolo: str, nome: str):
        super().__init__()
        self.simbolo, self.nome = simbolo, nome
        self.periodo = 2
        self.lendo = False
        self.proxima = 0.0
        self.falhas: dict[str, Falha] = {}

    def compose(self) -> ComposeResult:
        yield Bloco(titulo, id="titulo")
        yield Bloco(self.desenhar_avisos, id="avisos")
        with VerticalScroll(id="corpo", can_focus=False):
            yield Bloco(self.desenhar_cabecalho, id="cabecalho")
            with Container(id="lado"):
                with Vertical(id="principal"):
                    yield Bloco(self.desenhar_variacoes, id="variacoes")
                    yield Bloco(self.desenhar_grafico, id="linha-do-tempo")
                    yield Bloco(self.desenhar_sobre, id="sobre")
                yield Bloco(self.desenhar_numeros, id="numeros")
            yield Bloco(self.desenhar_sobre, id="sobre-embaixo")  # em janela estreita, depois dos números
        yield Bloco(self.desenhar_rodape, id="rodape")
        yield Bloco(pequena, id="pequena")

    # --- leitura ---

    @property
    def guardado(self) -> Guardado:
        return self.app.acervo.obter(self.simbolo) or Guardado(self.nome)

    def on_mount(self) -> None:
        self.app.acervo.abrir(self.simbolo)
        self.set_interval(1, self.tique)
        self.tique()

    def tique(self) -> None:
        if self.lendo or self.app.monotonico() < self.proxima:
            return
        agora = self.app.agora()
        vencidas = [p for p, validade in VALIDADE.items()
                    if self.falhas.get(p) is not Falha.SEM_DADOS
                    and ((lida := getattr(self.guardado, p)) is None or p in self.falhas or agora - lida.lido_em >= validade)]
        if vencidas:
            self.ler(vencidas)

    def ler(self, partes: list[str]) -> None:
        """Pede as partes à fila do Yahoo: uma consulta por vez, e nenhuma enquanto ele estiver limitando."""
        if self.lendo:
            return
        app, simbolo, nome = self.app, self.simbolo, self.nome
        if app.monotonico() < (espera := app.agenda.limitada_ate(YAHOO)):
            self.proxima = espera
            self.falhas = dict.fromkeys(partes, Falha.LIMITE)
            self.atualizar()
            return
        self.lendo = True

        def tarefa() -> None:
            falhas: set[Falha] = set()
            for parte in partes:
                erro_disco = None
                try:
                    if falhas - {Falha.ERRO_API}:  # sem rede, com limite ou sem o ativo, a segunda consulta não adianta
                        raise ErroFonte(next(iter(falhas)))
                    resultado = app.ler_detalhes(parte, simbolo)
                    app.acervo.guardar(simbolo, nome, resultado)
                except ErroFonte as e:
                    resultado = e.falha
                except OSError as e:
                    erro_disco = e
                except Exception:
                    resultado = Falha.ERRO_API
                if isinstance(resultado, Falha):
                    falhas.add(resultado)
                self.post_message(ParteChegou(parte, resultado, erro_disco))
            if Falha.LIMITE in falhas:  # vale também se esta tela já fechou
                app.agenda.limitar(YAHOO, app.monotonico())
            self.post_message(LeituraTerminou(falhas))
        app.coletor.executar(YAHOO, tarefa)
        self.atualizar()

    def on_parte_chegou(self, m: ParteChegou) -> None:
        if isinstance(m.resultado, Falha):
            self.falhas[m.parte] = m.resultado
        else:
            self.falhas.pop(m.parte, None)
        if m.erro_disco:
            self.app.notify(f"Não consegui salvar em {self.app.armazem.pasta}: {m.erro_disco.strerror}", severity="error")
        self.atualizar()

    def on_leitura_terminou(self, m: LeituraTerminou) -> None:
        self.lendo = False
        espera = NOVA_TENTATIVA if m.falhas - {Falha.SEM_DADOS} else intervalo(YAHOO)
        self.proxima = max(self.app.monotonico() + espera, self.app.agenda.limitada_ate(YAHOO))
        self.atualizar()

    # --- teclas ---

    def action_reler(self) -> None:
        falta = self.app.agenda.limitada_ate(YAHOO) - self.app.monotonico()
        if falta > 0:
            self.app.notify(f"O Yahoo limitou as consultas. Nova tentativa em {math.ceil(falta / 60)} min.", severity="warning")
        self.ler(list(VALIDADE))

    def action_periodo(self, passo: int) -> None:
        self.periodo = (self.periodo + passo) % len(PERIODOS)
        self.atualizar()

    def action_rolar(self, sentido: int) -> None:
        corpo = self.query_one("#corpo")
        corpo.scroll_page_down(animate=False) if sentido > 0 else corpo.scroll_page_up(animate=False)

    def action_linha(self, sentido: int) -> None:
        self.query_one("#corpo").scroll_relative(y=2 * sentido, animate=False)

    def action_adicionar(self) -> None:
        listas = self.app.listas
        try:
            listas.adicionar(self.simbolo, self.nome)
        except ValueError as e:
            self.app.notify(str(e), severity="warning")
        else:
            self.app.listas_mudaram(selecionar=len(listas.atual.ativos) - 1)
            self.app.notify(f"{f.codigo_curto(self.simbolo)} está na lista {listas.atual.nome}.")

    def action_voltar(self) -> None:
        self.app.pop_screen()
        self.app.redesenhar()

    def action_nada(self) -> None:
        pass

    # --- medidas ---

    def atualizar(self) -> None:
        try:
            self._medir_e_desenhar()
        except NoMatches:
            pass  # a tela está abrindo ou fechando e não tem todos os blocos

    def _medir_e_desenhar(self) -> None:
        larga, util = not self.has_class("estreita"), self.size.width - 1  # 1 é a barra de rolagem
        principal = util - LARGURA_NUMEROS - 1 if larga else util
        quantos = len(self.avisos())
        barra = self.query_one("#avisos")
        barra.display = quantos > 0 and not self.has_class("minuscula")
        barra.styles.height = quantos

        def medir(bloco: str, desenhar, largura: int) -> int:
            altura = desenhar(self.app, largura - 2, 0).plain.count("\n") + 1
            self.query_one(bloco).styles.height = altura
            return altura

        cabecalho = medir("#cabecalho", self.desenhar_cabecalho, util) + (2 if larga else 1)
        outros = medir("#variacoes", self.desenhar_variacoes, principal) + 1
        texto = medir("#sobre" if larga else "#sobre-embaixo", self.desenhar_sobre, principal) + 1
        numeros = medir("#numeros", self.desenhar_numeros, LARGURA_NUMEROS if larga else util)
        livre = self.size.height - 1 - quantos - (3 if larga else 2) - cabecalho
        if larga:
            total = max(livre, numeros, outros + texto + MIN_GRAFICO)
            self.query_one("#numeros").styles.height = total
            grafico = total - outros - texto
        else:
            grafico = max(MIN_GRAFICO, min(18, livre - outros))
        self.query_one("#linha-do-tempo").styles.height = grafico
        for bloco in self.query(Bloco):
            bloco.refresh()

    # --- desenhos: cada um devolve o texto de um bloco para a largura dada ---

    def avisos(self) -> list[str]:
        saida, g, codigo = [], self.guardado, f.codigo_curto(self.simbolo)
        for parte, falta, lidos, nunca in (
                ("historico", "preços ainda não lidos", "preços lidos", "preços"),
                ("ficha", "avaliação e descrição ainda não lidas", "demais dados lidos", "avaliação nem descrição")):
            if falha := self.falhas.get(parte):
                lida = getattr(g, parte)
                if falha is Falha.SEM_DADOS and lida is None:
                    saida.append(f"{YAHOO} não tem {nunca} para {codigo}")
                else:
                    saida.append(f"{YAHOO} {falha.value} · {f'{lidos} em {f.data_hora(lida.lido_em)}' if lida else falta}")
        # Se nem preço existe, a outra falta é a mesma notícia.
        return saida[:1] if self.falhas.get("historico") is Falha.SEM_DADOS and g.historico is None else saida

    def desenhar_avisos(self, app, w: int, h: int) -> Text:
        curto = w < LARGURA_COMPLETA
        return empilhar([juntar((caber(f" ⚠ {a.replace(YAHOO, 'Yahoo') if curto else a}", w), f"bold {ALERTA}"))
                         for a in self.avisos()])

    def _vazio(self) -> str:
        return "lendo…" if self.lendo else "sem dados"

    def desenhar_cabecalho(self, app, w: int, h: int) -> Text:
        g = self.guardado
        hist, ficha = g.historico, g.ficha
        nome = juntar((f.codigo_curto(self.simbolo), f"bold {AMBAR}"), (f"  {hist and hist.nome or self.nome}", f"bold {TEXTO}"))
        if hist is None:
            return empilhar([nome, juntar((self._vazio(), APAGADO))])
        # Em cripto e câmbio não há bolsa: o Yahoo põe ali um código interno.
        bolsa = "" if hist.tipo in ("CRYPTOCURRENCY", "CURRENCY") else hist.bolsa
        linhas = [lados(nome, juntar((" · ".join(x for x in (bolsa, tipo_do_ativo(hist, ficha)) if x), CINZA)), w)]
        moeda = None if hist.tipo == "INDEX" else hist.moeda
        casas = f.casas_preco(hist.valor)
        variou = variacao_entre(hist.pontos[-2:])
        texto, cor = texto_variacao(variou)
        no_dia = [(texto, f"bold {cor}")]
        if hist.anterior and variou is not None:
            diferenca = hist.valor - hist.anterior[1]
            no_dia.append((f" no dia ({'+' if diferenca > 0 else ''}{f.numero(diferenca, casas)})", CINZA))
        dia = f"{f.data_curta(hist.data)}/{hist.data.year}"
        hora = f.data_hora(hist.quando) if hist.quando else f"{'fechamento' if hist.encerrado else 'preço'} de {dia}"
        origem = juntar((hora, ALERTA if "historico" in self.falhas else CINZA),
                        (f" · {YAHOO}" if w >= LARGURA_COMPLETA - 4 else "", APAGADO))
        if w < LARGURA_COMPLETA - 4 or app.size.height < ALTURA_NUMERO_GRANDE:
            preco = juntar((f.dinheiro(hist.valor, moeda), f"bold {TEXTO}"), ("  ", ""), *no_dia)
            return empilhar(linhas + [lados(preco, origem, w)])
        grande = [pintar(t, TEXTO) for t in numero_grande(f.numero(hist.valor, casas))]
        simbolo = f"{f.MOEDAS.get(moeda, moeda)} " if moeda else ""
        ao_lado = [Text(""), juntar(*no_dia), Text(""), origem]
        linhas.append(Text(""))
        for i, (numero, lado) in enumerate(zip(grande, ao_lado)):
            linhas.append(juntar((simbolo if i == 3 else " " * len(simbolo), CINZA)).append_text(numero).append("   ").append_text(lado))
        return empilhar(linhas)

    def desenhar_variacoes(self, app, w: int, h: int) -> Text:
        hist = self.guardado.historico
        if hist is None:
            return Text("")
        celulas = [(nome, *f.variacao_longa(v)) for nome, v in variacoes(hist)]
        inicio = hist.pontos[0][0]
        celulas = [(nome, texto, cor_sinal(sinal)) for nome, texto, sinal in celulas] + [
            ("Desde", f"{f.data_curta(inicio)}/{inicio.year}{'*' if hist.cortado else ''}", CINZA)]
        por_linha = 9 if w >= 99 else 5
        largura, linhas = w // por_linha, []
        for i in range(0, len(celulas), por_linha):
            grupo = celulas[i:i + por_linha]
            linhas += [juntar(*((caber(nome, largura), APAGADO) for nome, _, _ in grupo)),
                       juntar(*((caber(texto, largura), cor) for _, texto, cor in grupo))]
        if hist.cortado:
            linhas.append(juntar((caber("* O Yahoo tem preços anteriores fora de escala; o total conta daqui.", w).rstrip(), APAGADO)))
        return empilhar(linhas)

    def desenhar_grafico(self, app, w: int, h: int) -> Text:
        hist = self.guardado.historico
        abas = [(f" {nome} ", SELECAO if i == self.periodo else CINZA) for i, (nome, _) in enumerate(PERIODOS)]
        if hist is None:
            return juntar((self._vazio(), APAGADO))
        pontos = trecho(hist.pontos, PERIODOS[self.periodo][1])
        menor, maior = min(pontos, key=lambda p: p[1]), max(pontos, key=lambda p: p[1])
        casas = f.casas_preco(hist.valor)

        def dia(d: dt.date) -> str:
            return f"{f.data_curta(d)}/{d.year}"

        texto, sinal = f.variacao_longa(variacao_entre(pontos))
        linhas = [lados(juntar(*abas), juntar(("fechamentos" if hist.encerrado else "fechamentos e preço atual", APAGADO)), w),
                  juntar((f"Desde {dia(pontos[0][0])} ", CINZA), (texto, cor_sinal(sinal)),
                         (f"  mín {f.numero(menor[1], casas)} em {dia(menor[0])}"
                          f"  máx {f.numero(maior[1], casas)} em {dia(maior[0])}", CINZA))]
        w_eixo = 11
        altura, largura = h - len(linhas) - 1, w - w_eixo
        if altura < 3 or largura < 10:
            return empilhar(linhas)
        mostrados = colunas(pontos, largura)
        area = Area([v for _, v in mostrados], largura, altura)
        grade, atual = set(range(0, altura, max(3, altura // 4))), area.linha_de(hist.valor)
        for i, linha in enumerate(linhas_da_area(area, AMBAR_ESCURO, grade)):
            if i == atual:
                linha.append(" ").append(f"{f.numero(hist.valor, casas):>{w_eixo - 2}} ", SELECAO)
            elif i in grade:
                linha.append(f" {f.numero(area.valor_da_linha(i), casas):>{w_eixo - 2}} ", CINZA)
            linhas.append(linha)
        return empilhar(linhas + [juntar((marcas_do_tempo(pontos[0][0], pontos[-1][0], largura), CINZA))])

    def desenhar_numeros(self, app, w: int, h: int) -> Text:
        g = self.guardado
        if g.historico is None:
            return Text("")
        blocos = [desenhar_secao(s, w if w < 70 else (w - 4) // 2) for s in secoes(g.historico, g.ficha, app.agora())]
        if g.ficha is None:
            blocos.append([juntar(("Avaliação e descrição: " + self._vazio(), ALERTA if "ficha" in self.falhas else APAGADO))])
        if w < 70:
            return empilhar([linha for b in blocos for linha in [*b, Text("")]][:-1])
        esquerda, direita, meia = [], [], (w - 4) // 2
        for b in blocos:  # cada seção vai para a coluna mais curta
            coluna = direita if len(direita) < len(esquerda) else esquerda
            coluna += [Text("")] * bool(coluna) + b
        linhas = []
        for i in range(max(len(esquerda), len(direita))):
            a, b = (c[i] if i < len(c) else Text("") for c in (esquerda, direita))
            linhas.append(Text("", no_wrap=True, overflow="crop").append_text(a).append(" " * (meia + 4 - a.cell_len)).append_text(b))
        return empilhar(linhas)

    def desenhar_sobre(self, app, w: int, h: int) -> Text:
        g = self.guardado
        nome, fatos, texto = sobre(g.historico, g.ficha)
        if g.ficha is None:
            return juntar((nome, f"bold {AMBAR}"), (f"  {self._vazio()}", APAGADO))
        linhas = [juntar((nome, f"bold {AMBAR}"), ("  texto do Yahoo Finance, em inglês" if texto else "", APAGADO))]
        if not fatos and not texto:
            linhas.append(juntar(("O Yahoo não traz descrição deste ativo.", APAGADO)))
        largura = min(w, LARGURA_TEXTO)
        linhas += [juntar((t, TEXTO)) for t in textwrap.wrap(" · ".join(fatos), largura)]
        linhas += [juntar((t, CINZA)) for t in textwrap.wrap(texto, largura)]
        return empilhar(linhas)

    def desenhar_rodape(self, app, w: int, h: int) -> Text:
        def quando(q: dt.datetime) -> str:
            return f"às {f.hora(q)}" if q.date() == app.agora().date() else f"em {f.data_hora(q)}"

        g, partes = self.guardado, []
        if g.historico:
            partes.append(f"Preços lidos {quando(g.historico.lido_em)}")
        if g.ficha:
            partes.append(f"demais dados {quando(g.ficha.lido_em)}")
        lido = " · ".join(partes) + ("  atualizando…" if self.lendo else "")
        return empilhar([juntar((lido, APAGADO)), linha_de_teclas(self, w)])


def desenhar_secao(s: Secao, w: int) -> list[Text]:
    linhas = [lados(juntar((s.titulo, f"bold {AMBAR}")), juntar((s.nota, ALERTA if s.alerta else APAGADO)), w)]
    linhas += [lados(juntar((rotulo, CINZA)), juntar((valor, f"bold {TEXTO}")), w) for rotulo, valor in s.linhas]
    return linhas + [juntar((t, ALERTA)) for t in textwrap.wrap(s.aviso, w)]


def marcas_do_tempo(inicio: dt.date, fim: dt.date, largura: int) -> str:
    """Datas embaixo do gráfico: dias, meses ou anos, conforme o período, sem encostar uma na outra."""
    dias, texto = max(1, (fim - inicio).days), ""
    anterior = inicio
    for i in range(1, dias + 1):
        d = inicio + dt.timedelta(days=i)
        if dias <= 62:
            marca = f.data_curta(d) if d.weekday() == 0 else ""
        elif dias <= 800:
            marca = f.mes(d) if d.month != anterior.month else ""
        else:
            marca = str(d.year) if d.year != anterior.year else ""
        anterior = d
        coluna = i * (largura - 1) // dias
        if marca and (not texto or coluna >= len(texto) + 2) and coluna + len(marca) <= largura:
            texto = texto.ljust(coluna) + marca
    return texto
