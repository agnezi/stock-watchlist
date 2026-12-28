"""O aplicativo: junta fontes, disco e telas."""
import datetime as dt
import time

from textual.app import App
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.message import Message

from . import detalhes, telas
from .armazenamento import Armazem, Ativo
from .atualizacao import Agenda, Coletor
from .ficha import Acervo
from .fontes import bcb, ler_chave, yahoo, yahoo_detalhes
from .modelo import BRASILIA, FONTES, YAHOO, ErroFonte, Estado, Falha, Leitura, fonte_da, mesma_escala


class Chegou(Message):
    def __init__(self, chave: str, resultado: Leitura | Falha):
        super().__init__()
        self.chave, self.resultado = chave, resultado


class RodadaTerminou(Message):
    def __init__(self, fonte: str, falhas: set[Falha]):
        super().__init__()
        self.fonte, self.falhas = fonte, falhas


class BuscaTerminou(Message):
    def __init__(self, avisar, texto: str, resposta):
        super().__init__()
        self.avisar, self.texto, self.resposta = avisar, texto, resposta


class TerminalBrasil(App):
    TITLE = "Terminal Brasil"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [Binding("c", "cartoes"), Binding("r", "atualizar"), Binding("q", "quit")]
    CSS = """
    Screen { background: #0a0a0a; color: #f2efe6; }
    #titulo { height: 1; padding: 0 1; }
    #avisos { background: #5a1e14; }
    #rodape { height: 2; padding: 0 1; }
    #rodape { margin-top: 1; }
    .estreita #rodape { margin-top: 0; }
    #pequena { display: none; height: 1fr; content-align: center middle; }
    #corpo { height: 1fr; scrollbar-size-vertical: 1; scrollbar-color: #55534c; scrollbar-background: #0a0a0a; }
    #topo { height: 4; margin: 1 0; padding: 0 1; background: #141414; }
    #meio { layout: horizontal; height: 1fr; min-height: 29; }
    #esquerda { width: 1fr; height: 1fr; margin-right: 1; }
    .painel { background: #141414; padding: 1 1 0 1; }
    #tabela { margin-bottom: 1; }
    #grafico { height: 1fr; min-height: 14; }
    #brasil { width: 43; height: 1fr; }
    #cartoes { grid-size: 12 2; grid-gutter: 1 2; height: 1fr; padding: 1; }
    .cartao { column-span: 3; height: 1fr; border: round #ffb020; background: #111111; padding: 0 2; }
    .economia { column-span: 4; }

    .estreita #topo { height: 5; margin: 0 0 1 0; background: #0a0a0a; }
    .estreita #meio { layout: vertical; height: auto; }
    .estreita #esquerda { width: 100%; height: auto; margin-right: 0; }
    .estreita #tabela { padding: 0 1; }
    .estreita #grafico { height: 18; }
    .estreita #brasil { width: 100%; height: 24; margin-top: 1; }
    .estreita #cartoes { grid-gutter: 0 1; padding: 0; }
    .estreita .cartao { padding: 0 1; }
    .minuscula #titulo, .minuscula #corpo, .minuscula #cartoes, .minuscula #rodape { display: none; }
    .minuscula #pequena { display: block; }

    ModalScreen { align: center middle; background: #000000 60%; }
    .caixa { width: 62; height: auto; max-height: 90%; padding: 1 2; background: #1c1c1a; border: round #ffb020; }
    .larga { width: 76; }
    .caixa .titulo { color: #ffb020; text-style: bold; }
    .caixa .dica { color: #a8a396; margin-top: 1; width: 100%; }
    .caixa OptionList { height: auto; max-height: 36vh; background: #1c1c1a; border: none; margin-top: 1; }
    .caixa OptionList > .option-list--option-highlighted { background: #4a3408; color: #f2efe6; text-style: bold; }
    .caixa Input { margin-top: 1; background: #0a0a0a; border: tall #55534c; }
    .caixa Input:focus { border: tall #ffb020; }
    """

    def __init__(self, ler=None, buscar=None, armazem: Armazem | None = None, agora=None, ler_detalhes=None):
        super().__init__()
        self.agora = agora or (lambda: dt.datetime.now(BRASILIA))
        self.monotonico = time.time  # time.monotonic para enquanto o Mac dorme
        self.armazem = armazem or Armazem()
        self.listas = self.armazem.carregar_listas()
        self.estado = Estado(self.armazem.carregar_cache())
        self.acervo = Acervo(self.armazem)
        self.selecionado = 0
        self.agenda = Agenda()
        self._buscar = buscar or yahoo.buscar
        self.ler_detalhes = ler_detalhes or (lambda parte, simbolo: yahoo_detalhes.ler(parte, simbolo, self.agora()))
        # post_message pode ser chamado de outras threads.
        self.coletor = Coletor(ler or (lambda chave: ler_chave(chave, self.agora())),
                               lambda chave, r: self.post_message(Chegou(chave, r)),
                               lambda fonte, falhas: self.post_message(RodadaTerminou(fonte, falhas)))
        self._longos_pedidos: set[str] = set()
        self._avisou_disco = False

    # --- o que mostrar ---

    def ativo(self) -> Ativo | None:
        ativos = self.listas.atual.ativos
        return ativos[min(self.selecionado, len(ativos) - 1)] if ativos else None

    def ano_focus(self) -> int:
        return self.agora().year + 1

    def _chaves_fixas(self) -> list[str]:
        return ([c for c, _, _ in telas.TOPO] + [f"yahoo:{s}" for s in yahoo.ETFS]
                + [f"sgs:{s}" for s in (bcb.SELIC, bcb.CDI, bcb.IPCA_MES, bcb.IPCA_12M)]
                + [f"focus:{i}:{self.ano_focus()}" for i in bcb.FOCUS_INDICADORES])

    def chaves_visiveis(self) -> list[str]:
        return list(dict.fromkeys(self._chaves_fixas() + [f"yahoo:{a.simbolo}" for a in self.listas.atual.ativos]))

    def longo(self, simbolo: str) -> Leitura | None:
        """Histórico longo, só se estiver na mesma escala do preço atual."""
        longo, atual = self.estado.leitura(f"longo:{simbolo}"), self.estado.leitura(f"yahoo:{simbolo}")
        return longo if longo and (atual is None or mesma_escala(atual, longo)) else None

    def _longos_que_faltam(self) -> list[str]:
        """O histórico longo muda pouco: basta uma leitura por dia para cada ativo da lista aberta."""
        hoje = self.agora().date()
        return [c for a in self.listas.atual.ativos if (c := f"longo:{a.simbolo}") not in self._longos_pedidos
                and ((l := self.longo(a.simbolo)) is None or l.lido_em.date() != hoje)]

    def avisos(self) -> list[str]:
        avisos = self.estado.avisos(self.chaves_visiveis())
        # O histórico longo pode falhar sozinho, e um limite ali atrasa também os próximos preços.
        falhas = [self.estado.falhas[c] for a in self.listas.atual.ativos if (c := f"longo:{a.simbolo}") in self.estado.falhas]
        precos = [c for c in self.chaves_visiveis() if c.startswith("yahoo:")]
        if falhas and not any(c in self.estado.falhas for c in precos):
            lidos = [l.lido_em for c in precos if (l := self.estado.leitura(c))]
            quando = f" · preços lidos em {telas.f.data_hora(min(lidos))}" if lidos else ""
            avisos.append(f"{YAHOO} {falhas[0].value} no histórico longo{quando}")
        return avisos

    def redesenhar(self) -> None:
        for tela in self.screen_stack:
            if isinstance(tela, telas.TelaBase) and tela.is_mounted:
                try:
                    tela.atualizar()
                except NoMatches:
                    pass  # a tela está fechando e já não tem os blocos

    # --- atualização ---

    def on_mount(self) -> None:
        self.push_screen(telas.PainelTela())
        self.set_interval(1, self.tique)
        self.tique()

    def tique(self) -> None:
        for fonte in self.agenda.vencidas(self.monotonico()):
            self._consultar(fonte)
        for bloco in self.screen.query("#titulo"):
            bloco.refresh()

    def _consultar(self, fonte: str, chaves: list[str] | None = None) -> None:
        self.agenda.iniciar(fonte)
        chaves = chaves or [c for c in self.chaves_visiveis() if fonte_da(c) == fonte]
        if fonte == YAHOO:
            longos = self._longos_que_faltam()
            self._longos_pedidos.update(longos)
            chaves = list(dict.fromkeys(chaves + longos))  # primeiro os preços
        self.coletor.pedir(fonte, chaves)

    def on_chegou(self, m: Chegou) -> None:
        self._longos_pedidos.discard(m.chave)
        if isinstance(m.resultado, Falha):
            self.estado.falhar(m.chave, m.resultado)
        else:
            self.estado.aplicar(m.resultado)
        self.redesenhar()

    def on_rodada_terminou(self, m: RodadaTerminou) -> None:
        self.agenda.concluir(m.fonte, m.falhas, self.monotonico())
        self._salvar_cache()
        self.redesenhar()

    def _salvar_cache(self) -> None:
        manter = set(self._chaves_fixas()) | {
            f"{tipo}:{a.simbolo}" for l in self.listas.listas for a in l.ativos for tipo in ("yahoo", "longo")}
        self._gravar(self.armazem.salvar_cache, {c: l for c, l in self.estado.leituras.items() if c in manter})

    def _gravar(self, salvar, dados) -> None:
        try:
            salvar(dados)
        except OSError as e:
            if not self._avisou_disco:
                self._avisou_disco = True
                self.notify(f"Não consegui salvar em {self.armazem.pasta}: {e.strerror}", severity="error", timeout=15)

    def buscar_ativo(self, texto: str, avisar) -> None:
        def tarefa() -> None:
            try:
                resposta = self._buscar(texto)
            except ErroFonte as e:
                resposta = e
            except Exception as e:
                resposta = ErroFonte(Falha.ERRO_API, e)
            self.post_message(BuscaTerminou(avisar, texto, resposta))
        self.coletor.executar(YAHOO, tarefa)

    def on_busca_terminou(self, m: BuscaTerminou) -> None:
        m.avisar(m.texto, m.resposta)

    # --- teclas ---

    def action_atualizar(self) -> None:
        for fonte in FONTES:
            if not self.agenda.em_andamento(fonte):
                self._consultar(fonte)
        self.redesenhar()

    def action_buscar(self) -> None:
        detalhes.buscar(self)

    def action_cartoes(self) -> None:
        if isinstance(self.screen, telas.CartoesTela):
            self.pop_screen()
            self.redesenhar()
        else:
            self.push_screen(telas.CartoesTela())

    def action_mover(self, passo: int) -> None:
        if ativos := self.listas.atual.ativos:
            self.selecionado = (self.selecionado + passo) % len(ativos)
            self.redesenhar()

    def action_trocar_lista(self, passo: int) -> None:
        self.listas.trocar(passo)
        self.listas_mudaram()

    def listas_mudaram(self, selecionar: int = 0) -> None:
        """Salva as listas e busca só o que ainda não foi lido nos últimos 2 minutos."""
        self.selecionado = min(selecionar, max(0, len(self.listas.atual.ativos) - 1))
        self._gravar(self.armazem.salvar_listas, self.listas)
        limite = self.agora() - dt.timedelta(minutes=2)
        faltam = [c for a in self.listas.atual.ativos
                  if (l := self.estado.leitura(c := f"yahoo:{a.simbolo}")) is None or l.lido_em < limite]
        if faltam := faltam + self._longos_que_faltam():
            self._consultar(YAHOO, faltam)
        self.redesenhar()

    def action_gerenciar_listas(self) -> None:
        self.push_screen(telas.GerenciarListas())

    def action_adicionar(self) -> None:
        def escolheu(r: yahoo.Resultado | None) -> None:
            if r is None:
                return
            try:
                self.listas.adicionar(r.simbolo, r.nome)
            except ValueError as e:
                self.notify(str(e), severity="warning")
            else:
                self.listas_mudaram(selecionar=len(self.listas.atual.ativos) - 1)
        self.push_screen(telas.AdicionarAtivo(), escolheu)

    def action_remover(self) -> None:
        ativo = self.ativo()
        if ativo is None:
            return

        def respondeu(sim: bool | None) -> None:
            if sim:
                self.listas.remover(ativo.simbolo)
                self.listas_mudaram(selecionar=self.selecionado)
        codigo = telas.f.codigo_curto(ativo.simbolo)
        self.push_screen(telas.Confirmar(f"Remover {codigo} ({ativo.nome}) da lista {self.listas.atual.nome}?"), respondeu)


def main() -> None:
    TerminalBrasil().run()
