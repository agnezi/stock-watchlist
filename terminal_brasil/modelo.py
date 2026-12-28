"""O que o programa sabe: cada leitura com sua data, e o que falhou."""
import calendar
import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from zoneinfo import ZoneInfo

from . import formato

BRASILIA = ZoneInfo("America/Sao_Paulo")
YAHOO, SGS, PTAX, FOCUS = "Yahoo Finance", "BCB SGS", "BCB PTAX", "BCB Focus"
FONTES = (YAHOO, SGS, PTAX, FOCUS)
_PREFIXOS = {"yahoo": YAHOO, "longo": YAHOO, "sgs": SGS, "ptax": PTAX, "focus": FOCUS}

Ponto = tuple[dt.date, float]


def fonte_da(chave: str) -> str:
    return _PREFIXOS[chave.split(":")[0]]


class Falha(Enum):
    SEM_CONEXAO = "sem conexão"
    LIMITE = "limitou as consultas"
    ERRO_API = "respondeu com erro"
    SEM_DADOS = "sem dados"


class ErroFonte(Exception):
    def __init__(self, falha: Falha, detalhe: object = ""):
        super().__init__(f"{falha.value}: {detalhe}")
        self.falha = falha


@dataclass(frozen=True)
class Leitura:
    """Pontos reais devolvidos por uma API, do mais antigo ao mais novo."""

    chave: str
    pontos: tuple[Ponto, ...]
    lido_em: dt.datetime                 # quando o programa leu
    quando: dt.datetime | None = None    # quando a fonte apurou o último valor
    nome: str | None = None
    moeda: str | None = None
    tipo: str | None = None
    compra: float | None = None          # só PTAX
    cortado: bool = False                # só histórico longo: havia preços antigos fora de escala
    abertura: float | None = None        # do último dia de `pontos`
    encerrado: bool | None = None        # o pregão desse dia já tinha acabado? None: não dava para saber

    @property
    def valor(self) -> float | None:
        return self.pontos[-1][1] if self.pontos else None

    @property
    def data(self) -> dt.date | None:
        return self.pontos[-1][0] if self.pontos else None

    @property
    def variacao(self) -> float | None:
        return variacao_entre(self.pontos[-2:])

    def periodo(self, meses: int) -> tuple[Ponto, ...]:
        if not self.pontos:
            return ()
        inicio = _meses_antes(self.data, meses)
        return tuple(p for p in self.pontos if p[0] >= inicio)

    def para_dict(self) -> dict:
        return {
            "chave": self.chave,
            "pontos": [[d.isoformat(), v] for d, v in self.pontos],
            "lido_em": self.lido_em.isoformat(),
            "quando": self.quando.isoformat() if self.quando else None,
            "nome": self.nome, "moeda": self.moeda, "tipo": self.tipo, "compra": self.compra,
            "cortado": self.cortado, "abertura": self.abertura, "encerrado": self.encerrado,
        }

    @classmethod
    def de_dict(cls, d: dict) -> "Leitura":
        def instante(texto):
            return dt.datetime.fromisoformat(texto).astimezone(BRASILIA)

        return cls(
            chave=d["chave"],
            pontos=tuple((dt.date.fromisoformat(q), float(v)) for q, v in d["pontos"]),
            lido_em=instante(d["lido_em"]),
            quando=instante(d["quando"]) if d["quando"] else None,
            nome=d["nome"], moeda=d["moeda"], tipo=d["tipo"], compra=d["compra"],
            cortado=d.get("cortado", False), abertura=d.get("abertura"), encerrado=d.get("encerrado"),
        )


def variacao_entre(pontos: tuple[Ponto, ...]) -> float | None:
    """Variação em % do primeiro ao último ponto; None se não der para calcular."""
    if len(pontos) < 2 or not pontos[0][1]:
        return None
    return (pontos[-1][1] / pontos[0][1] - 1) * 100


def _meses_antes(d: dt.date, meses: int) -> dt.date:
    ano, mes = divmod(d.year * 12 + d.month - 1 - meses, 12)
    return dt.date(ano, mes + 1, min(d.day, calendar.monthrange(ano, mes + 1)[1]))


FIM_B3 = dt.time(18)  # o fim mais tarde do pregão regular, no verão americano
CONFIRMACAO, TOLERANCIA = dt.timedelta(minutes=30), dt.timedelta(minutes=5)


def pregao_encerrado(data: dt.date, quando: dt.datetime | None, fim: dt.datetime | None,
                     agora: dt.datetime) -> bool | None:
    """O último preço, do dia `data`, já é o fechamento? None se não der para saber. Tudo no fuso da bolsa.

    `quando` é a hora do último preço e `fim`, a do fim do pregão, ambas informadas pelo Yahoo. O `fim` não basta:
    no verão americano ele diz 17:00 para a B3, que negocia até perto das 18:00; os preços da B3 chegam com 15 minutos
    de atraso; e o leilão de fechamento ainda muda o preço. Por isso o fechamento só vale depois de meia hora sem
    preço novo e, na B3, nunca antes das 18:30: um papel pouco negociado passa esse tempo parado com o pregão aberto.
    """
    if agora.date() > data:
        return True
    if quando is None or fim is None or not quando.date() == fim.date() == data:
        return None
    if agora < fim:
        return False
    fim_real = max(fim, dt.datetime.combine(data, FIM_B3, agora.tzinfo)) if str(agora.tzinfo) == str(BRASILIA) else fim
    if agora >= max(fim_real, quando) + CONFIRMACAO:
        return True
    return False if quando > fim + TOLERANCIA else None  # ainda há preço novo depois do fim informado


VALIDADE_ABERTO = dt.timedelta(hours=1)  # uma leitura mais velha não diz mais se o pregão continua


def fechamento_do_dia(leitura, agora: dt.datetime) -> str:
    """O último preço, se já for o fechamento; "aberto" com o pregão em andamento; — se não der para saber."""
    if leitura.encerrado:
        return formato.numero(leitura.valor, formato.casas_preco(leitura.valor))
    if leitura.encerrado is False and agora - leitura.lido_em <= VALIDADE_ABERTO:
        return "aberto"
    return formato.VAZIO


# --- histórico longo: variação em 1, 5 e 10 anos e desde o início ---

ANOS = (1, 5, 10)
_FOLGA = dt.timedelta(days=10)  # feriados para trás; dias sem reler o histórico para a frente


def parte_confiavel(pontos: tuple[Ponto, ...]) -> tuple[Ponto, ...]:
    """Descarta o que vem antes de um salto de 5 vezes ou mais em um único pregão.

    No histórico antigo do Yahoo há ações da B3 com preços que não foram convertidos para a escala
    atual (CMIG4 vai de 28.460 a 6,82 em 09/05/2006). Comparar através do salto daria um número falso.
    """
    inicio = 0
    for i in range(1, len(pontos)):
        antes, depois = pontos[i - 1][1], pontos[i][1]
        if antes <= 0 or not 0.2 < depois / antes < 5:
            inicio = i
    return pontos[inicio:]


def resumir_longo(pontos: tuple[Ponto, ...]) -> tuple[Ponto, ...]:
    """Fica com o primeiro ponto e os dias em volta de hoje e de 1, 5 e 10 anos atrás."""
    if not pontos:
        return ()
    alvos = [_meses_antes(pontos[-1][0], 12 * anos) for anos in (0, *ANOS)]
    return tuple(p for i, p in enumerate(pontos) if i == 0 or any(abs(p[0] - a) <= _FOLGA for a in alvos))


def variacoes_longas(atual: Leitura, longo: Leitura) -> dict[int | str, float | None]:
    """Do preço de N anos atrás (ou do primeiro que existe) até o atual, sem contar dividendos."""
    saida: dict[int | str, float | None] = {}
    for anos in ANOS:
        alvo = _meses_antes(atual.data, 12 * anos)
        antes = [p for p in longo.pontos if alvo - _FOLGA <= p[0] <= alvo]
        saida[anos] = variacao_entre((antes[-1], atual.pontos[-1])) if antes else None
    saida["total"] = variacao_entre((longo.pontos[0], atual.pontos[-1]))
    return saida


def mesma_escala(atual: Leitura, longo: Leitura) -> bool:
    """Falso se houve desdobramento ou grupamento entre as duas leituras: os preços não se comparam.

    Ignora o último dia de cada uma, que pode ter sido lido com o pregão aberto.
    """
    antigos = dict(longo.pontos[:-1])
    return all(abs(v / antigos[d] - 1) < 0.01 for d, v in atual.pontos[:-1] if antigos.get(d))


@dataclass
class Estado:
    """Últimas leituras boas e falhas em aberto. Falha nunca apaga leitura."""

    leituras: dict[str, Leitura] = field(default_factory=dict)
    falhas: dict[str, Falha] = field(default_factory=dict)

    def leitura(self, chave: str) -> Leitura | None:
        return self.leituras.get(chave)

    def aplicar(self, leitura: Leitura) -> None:
        self.leituras[leitura.chave] = leitura
        self.falhas.pop(leitura.chave, None)

    def falhar(self, chave: str, falha: Falha) -> None:
        self.falhas[chave] = falha

    def avisos(self, chaves: Iterable[str]) -> list[str]:
        """Um aviso por fonte e tipo de falha, com a data da leitura mais antiga afetada."""
        grupos: dict[tuple[str, Falha], list[str]] = {}
        for chave in dict.fromkeys(chaves):
            if chave in self.falhas:
                grupos.setdefault((fonte_da(chave), self.falhas[chave]), []).append(chave)
        return [self._aviso(fonte, falha, afetadas) for (fonte, falha), afetadas in grupos.items()]

    def _aviso(self, fonte: str, falha: Falha, chaves: list[str]) -> str:
        texto = f"{fonte} {falha.value}"
        if falha is Falha.SEM_DADOS:
            nomes = [formato.codigo_curto(c.split(":", 1)[-1]) for c in chaves]
            texto += " para " + ", ".join(nomes[:3]) + (f" e mais {len(nomes) - 3}" if len(nomes) > 3 else "")
        lidas = [self.leituras[c].lido_em for c in chaves if c in self.leituras]
        if not lidas:
            return f"{texto} · sem dados salvos"
        return f"{texto} · números lidos em {formato.data_hora(min(lidas))}"
