"""Quando consultar cada fonte, e a consulta em segundo plano."""
import itertools
import queue
import threading
from collections.abc import Callable, Iterable

from .modelo import FONTES, YAHOO, ErroFonte, Falha

NOVA_TENTATIVA = 60
ESPERA_LIMITE = 300
ESPERA_MAXIMA = 1800


def intervalo(fonte: str) -> int:
    return 120 if fonte == YAHOO else 1800


class Agenda:
    """Decide que fontes estão na hora de ser consultadas. Tempos em segundos."""

    def __init__(self):
        self._proxima = dict.fromkeys(FONTES, 0.0)
        self._em_andamento = dict.fromkeys(FONTES, 0)
        self._limites = dict.fromkeys(FONTES, 0)
        self._fora: set[str] = set()

    def vencidas(self, agora: float) -> list[str]:
        return [f for f in FONTES if not self._em_andamento[f] and agora >= self._proxima[f]]

    def ocupada(self) -> bool:
        return any(self._em_andamento.values())

    def em_andamento(self, fonte: str) -> bool:
        return self._em_andamento[fonte] > 0

    def iniciar(self, fonte: str) -> None:
        self._em_andamento[fonte] += 1

    def limitar(self, fonte: str, agora: float) -> None:
        """A fonte limitou as consultas: a espera dobra a cada vez seguida."""
        self._proxima[fonte] = agora + min(ESPERA_LIMITE * 2 ** self._limites[fonte], ESPERA_MAXIMA)
        self._limites[fonte] += 1

    def limitada_ate(self, fonte: str) -> float:
        return self._proxima[fonte] if self._limites[fonte] else 0.0

    def concluir(self, fonte: str, falhas: set[Falha], agora: float) -> None:
        self._em_andamento[fonte] = max(0, self._em_andamento[fonte] - 1)
        if Falha.LIMITE in falhas:
            self.limitar(fonte, agora)
        else:
            self._limites[fonte] = 0
            self._proxima[fonte] = agora + (
                NOVA_TENTATIVA if falhas & {Falha.SEM_CONEXAO, Falha.ERRO_API} else intervalo(fonte))
        if Falha.SEM_CONEXAO not in falhas:
            self._fora.discard(fonte)
        elif fonte not in self._fora:
            # Acabou de cair: pode ser a internet toda. Confere já as outras fontes,
            # para nenhum número antigo ficar até 30 minutos na tela sem aviso.
            self._fora.add(fonte)
            for outra in set(FONTES) - self._fora:
                self._proxima[outra] = min(self._proxima[outra], agora)


class Coletor:
    """Uma thread por fonte, uma consulta por vez: a tela nunca espera a rede.

    As threads são daemon para o programa fechar na hora, mesmo com uma consulta presa.
    """

    def __init__(self, ler: Callable, ao_chegar: Callable, ao_terminar: Callable):
        self.ler, self.ao_chegar, self.ao_terminar = ler, ao_chegar, ao_terminar
        self._filas: dict[str, queue.PriorityQueue] = {}
        self._ordem = itertools.count()

    def _enfileirar(self, fonte: str, prioridade: int, tarefa: Callable[[], None]) -> None:
        if fonte not in self._filas:
            self._filas[fonte] = queue.PriorityQueue()
            threading.Thread(target=self._trabalhar, args=(self._filas[fonte],), daemon=True).start()
        self._filas[fonte].put((prioridade, next(self._ordem), tarefa))

    @staticmethod
    def _trabalhar(fila: queue.PriorityQueue) -> None:
        while True:
            fila.get()[2]()

    def executar(self, fonte: str, tarefa: Callable[[], None]) -> None:
        """Passa à frente das rodadas (usado pela busca de ativos)."""
        self._enfileirar(fonte, 0, tarefa)

    def pedir(self, fonte: str, chaves: Iterable[str]) -> None:
        falhas: set[Falha] = set()
        corte: list[Falha] = []  # sem rede ou com limite, não insiste no resto da rodada

        def uma(chave: str) -> None:
            try:
                if corte:
                    raise ErroFonte(corte[0])
                resultado = self.ler(chave)
            except ErroFonte as e:
                resultado = e.falha
                falhas.add(e.falha)
                if e.falha in (Falha.SEM_CONEXAO, Falha.LIMITE) and not corte:
                    corte.append(e.falha)
            except Exception:
                resultado = Falha.ERRO_API
                falhas.add(Falha.ERRO_API)
            self.ao_chegar(chave, resultado)

        for chave in chaves:
            self._enfileirar(fonte, 1, lambda c=chave: uma(c))
        self._enfileirar(fonte, 1, lambda: self.ao_terminar(fonte, falhas))
