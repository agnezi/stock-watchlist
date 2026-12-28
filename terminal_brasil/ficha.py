"""O que se sabe de um ativo aberto em detalhes: histórico, ficha, contas e o que fica salvo em disco."""
import datetime as dt
import json
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import NamedTuple
from zoneinfo import ZoneInfo

from . import formato as f
from .armazenamento import Armazem
from .modelo import (_FOLGA, BRASILIA, Leitura, Ponto, _meses_antes, fechamento_do_dia, variacao_entre,
                     variacoes_longas)

PERIODOS = (("1 mês", 1), ("6 meses", 6), ("1 ano", 12), ("5 anos", 60), ("máximo", None))
BALANCO_VELHO = dt.timedelta(days=270)
# Bolsas que cotam em centavos: preço e dividendos vêm em centavos; valor de mercado e lucro, na moeda inteira.
MOEDA_INTEIRA = {"GBp": "GBP", "ZAc": "ZAR", "ILA": "ILS"}
COM_DIVIDENDOS = ("EQUITY", "ETF", "MUTUALFUND")
SEM_VOLUME = ("INDEX", "CURRENCY")  # o Yahoo devolve zero ou um número sem unidade definida


@dataclass(frozen=True)
class Historico:
    simbolo: str
    pontos: tuple[Ponto, ...]              # fechamentos, do mais antigo ao mais novo
    lido_em: dt.datetime
    quando: dt.datetime | None = None      # hora do último preço, se for do mesmo dia
    nome: str | None = None
    moeda: str | None = None
    bolsa: str | None = None
    tipo: str | None = None
    cortado: bool = False                  # havia preços antigos fora de escala
    encerrado: bool | None = None          # como em Leitura: o último preço já é o fechamento do dia?
    abertura: float | None = None
    maxima: float | None = None
    minima: float | None = None
    volume: float | None = None
    volume_medio: float | None = None      # dos 3 meses anteriores ao último pregão
    minima_52: float | None = None
    maxima_52: float | None = None
    dividendos: tuple[Ponto, ...] = ()     # pela data ex

    @property
    def valor(self) -> float:
        return self.pontos[-1][1]

    @property
    def data(self) -> dt.date:
        return self.pontos[-1][0]

    @property
    def anterior(self) -> Ponto | None:
        return self.pontos[-2] if len(self.pontos) > 1 else None

    def para_dict(self) -> dict:
        d = {n: getattr(self, n) for n in self.__dataclass_fields__}
        return d | {"pontos": _juntar(self.pontos), "dividendos": _juntar(self.dividendos),
                    "lido_em": self.lido_em.isoformat(), "quando": self.quando.isoformat() if self.quando else None}

    @classmethod
    def de_dict(cls, d: dict) -> "Historico":
        h = cls(**d | {"pontos": _separar(d["pontos"]), "dividendos": _separar(d["dividendos"]),
                       "lido_em": _instante(d["lido_em"]), "quando": _instante(d["quando"]) if d["quando"] else None})
        if not h.pontos:
            raise ValueError("histórico sem preços")
        return h


@dataclass(frozen=True)
class Ficha:
    simbolo: str
    campos: dict
    lido_em: dt.datetime

    def para_dict(self) -> dict:
        return {"simbolo": self.simbolo, "campos": self.campos, "lido_em": self.lido_em.isoformat()}

    @classmethod
    def de_dict(cls, d: dict) -> "Ficha":
        return cls(d["simbolo"], dict(d["campos"]), _instante(d["lido_em"]))

    def data(self, campo: str) -> dt.date | None:
        """Datas do Yahoo são meia-noite em UTC; no horário de Brasília cairiam um dia antes."""
        v = self.campos.get(campo)
        return dt.datetime.fromtimestamp(v, dt.UTC).date() if v else None


def _instante(texto: str) -> dt.datetime:
    return dt.datetime.fromisoformat(texto).astimezone(BRASILIA)


def _juntar(pontos: Sequence[Ponto]) -> str:
    return ";".join(f"{d.isoformat()} {v!r}" for d, v in pontos)


def _separar(texto: str) -> tuple[Ponto, ...]:
    pares = (p.split(" ") for p in texto.split(";") if p)
    return tuple((dt.date.fromisoformat(d), float(v)) for d, v in pares)


# --- contas, sempre sobre preços recebidos ---

def ralear(pontos: tuple[Ponto, ...]) -> tuple[Ponto, ...]:
    """Todos os dias dos últimos 5 anos; antes disso, o primeiro, o menor, o maior e o último de cada mês.

    Guarda também os dias em volta de 10 anos atrás, de onde parte a variação de 10 anos.
    """
    if not pontos:
        return ()
    cinco, dez = (_meses_antes(pontos[-1][0], meses) for meses in (60, 120))
    manter = {i for i, (d, _) in enumerate(pontos) if d >= cinco - _FOLGA or dez - _FOLGA <= d <= dez}
    for _, do_mes in groupby(range(len(pontos)), key=lambda i: pontos[i][0].replace(day=1)):
        indices = list(do_mes)
        manter |= {indices[0], indices[-1], min(indices, key=lambda i: pontos[i][1]), max(indices, key=lambda i: pontos[i][1])}
    return tuple(pontos[i] for i in sorted(manter))


def _base(pontos: tuple[Ponto, ...], alvo: dt.date) -> int | None:
    """Posição do fechamento do dia `alvo` ou do pregão anterior; None se não houver preço perto dali."""
    antes = [i for i, (d, _) in enumerate(pontos) if alvo - _FOLGA <= d <= alvo]
    return antes[-1] if antes else None


def trecho(pontos: tuple[Ponto, ...], meses: int | None) -> tuple[Ponto, ...]:
    """Pontos do período, desde a mesma base usada em `variacoes`. Se o ativo é mais novo, tudo o que há."""
    if meses is None or not pontos:
        return pontos
    alvo = _meses_antes(pontos[-1][0], meses)
    i = _base(pontos, alvo)
    return pontos[i:] if i is not None else tuple(p for p in pontos if p[0] >= alvo)


def variacoes(h: Historico) -> list[tuple[str, float | None]]:
    def desde(alvo: dt.date) -> float | None:
        i = _base(h.pontos, alvo)
        return None if i is None else variacao_entre((h.pontos[i], h.pontos[-1]))

    leitura = Leitura(chave=f"longo:{h.simbolo}", pontos=h.pontos, lido_em=h.lido_em)
    longas = variacoes_longas(leitura, leitura)
    return [("Semana", desde(h.data - dt.timedelta(days=7))), ("Mês", desde(_meses_antes(h.data, 1))),
            ("6 meses", desde(_meses_antes(h.data, 6))), ("No ano", desde(dt.date(h.data.year - 1, 12, 31))),
            ("1 ano", longas[1]), ("5 anos", longas[5]), ("10 anos", longas[10]), ("Total", longas["total"])]


def dividendos_12m(h: Historico) -> tuple[float, float | None, int]:
    """(soma, % sobre o preço atual, quantos). Os campos prontos do Yahoo misturam moedas e projeções."""
    inicio = _meses_antes(h.data, 12)
    pagos = [v for d, v in h.dividendos if inicio < d <= h.data]
    return sum(pagos), sum(pagos) / h.valor * 100 if h.valor else None, len(pagos)


def colunas(pontos: Sequence[Ponto], largura: int) -> list[Ponto]:
    """Um preço real por coluna, com as colunas espaçadas pelo calendário e sem perder mínima nem máxima."""
    if not pontos or largura <= 0:
        return []
    menor, maior = min(pontos, key=lambda p: p[1]), max(pontos, key=lambda p: p[1])
    inicio, dias = pontos[0][0].toordinal(), max(1, (pontos[-1][0] - pontos[0][0]).days)
    faixas: list[list[Ponto]] = [[] for _ in range(largura)]
    for p in pontos:
        faixas[(p[0].toordinal() - inicio) * (largura - 1) // dias].append(p)
    saida, ultimo = [], pontos[0]
    for i, faixa in enumerate(faixas):
        ultimo = faixa[-1] if faixa else ultimo
        extremo = next((p for p in (maior, menor) if p in faixa), None) if 0 < i < largura - 1 else None
        saida.append(extremo or (pontos[0] if i == 0 else ultimo))
    return saida


def resumido(v: float | None) -> str:
    if f.ausente(v):
        return f.VAZIO
    for tamanho, nome in ((1e12, "tri"), (1e9, "bi"), (1e6, "mi")):
        if abs(v) >= tamanho:
            return f"{f.numero(v / tamanho)} {nome}"
    return f.numero(v, 0)


# --- o que mostrar para cada tipo de ativo ---

class Secao(NamedTuple):
    titulo: str
    linhas: list[tuple[str, str]]
    nota: str = ""
    alerta: bool = False  # a nota merece destaque
    aviso: str = ""


def _data(d: dt.date | None) -> str:
    return f"{f.data_curta(d)}/{d.year}" if d else f.VAZIO


def _dinheiro(v: float | None, moeda: str | None) -> str:
    return f"{f.MOEDAS.get(moeda, moeda)} {resumido(v)}" if moeda and not f.ausente(v) else resumido(v)


def _final_11(simbolo: str) -> bool:
    return simbolo.endswith("11.SA")


def _unit(simbolo: str, campos: dict) -> bool:
    """Units têm menos papéis do que ações; em fundos os dois números do Yahoo são iguais."""
    total, papeis = campos.get("impliedSharesOutstanding"), campos.get("sharesOutstanding")
    return bool(_final_11(simbolo) and total and papeis and total / papeis > 1.05)


def tipo_do_ativo(h: Historico, ficha: Ficha | None) -> str:
    campos = ficha.campos if ficha else {}
    if h.tipo == "EQUITY" and h.simbolo.endswith(".SA"):
        # O Yahoo chama de EQUITY tudo o que é da B3: ações, units, fundos imobiliários e ETFs.
        if str(campos.get("industry", "")).startswith("REIT"):
            return "fundo imobiliário"
        if _unit(h.simbolo, campos):
            return "unit"
        if _final_11(h.simbolo):
            return "fundo ou unit"
    return {"EQUITY": "ação", "ETF": "ETF", "MUTUALFUND": "fundo", "INDEX": "índice", "CRYPTOCURRENCY": "criptomoeda",
            "CURRENCY": "câmbio", "FUTURE": "contrato futuro"}.get(h.tipo, h.tipo or "")


def _negociacao(h: Historico, agora: dt.datetime) -> Secao:
    casas = f.casas_preco(h.valor)

    def faixa(menor: float | None, maior: float | None) -> str:
        return f.VAZIO if f.ausente(menor) or f.ausente(maior) else f"{f.numero(menor, casas)} a {f.numero(maior, casas)}"

    def volume(v: float | None) -> str:
        if h.tipo == "CRYPTOCURRENCY":  # em cripto o volume é em dinheiro, não em unidades
            return _dinheiro(v, h.moeda)
        return f.numero(v, 0) if f.ausente(v) or v < 1e10 else resumido(v)

    data, valor = h.anterior or (None, None)
    linhas = [("Abertura", f.numero(h.abertura, casas)), ("Fechamento", fechamento_do_dia(h, agora)),
              (f"Fechamento de {f.data_curta(data)}", f.numero(valor, casas)),
              ("Mín. e máx. do dia", faixa(h.minima, h.maxima)), ("Mín. e máx. 52 sem.", faixa(h.minima_52, h.maxima_52))]
    if h.tipo not in SEM_VOLUME:
        linhas += [("Volume", volume(h.volume)), ("Volume médio 3 m.", volume(h.volume_medio))]
    # Com o pregão em andamento, mínima, máxima e volume só valem até a hora do último preço.
    parcial = "" if h.encerrado else f" até {f.hora(h.quando)}" if h.quando else ", parcial"
    return Secao("NEGOCIAÇÃO", linhas, f"pregão de {f.data_curta(h.data)}{parcial}")


def _avaliacao(h: Historico, ficha: Ficha) -> Secao:
    c = ficha.campos
    moeda = MOEDA_INTEIRA.get(h.moeda, h.moeda)
    if h.tipo in ("ETF", "MUTUALFUND"):
        return Secao("FUNDO", [
            ("Patrimônio", _dinheiro(c.get("totalAssets"), moeda)), ("Cota patrimonial", f.dinheiro(c.get("navPrice"), h.moeda)),
            ("P/L da carteira", f.numero(c.get("trailingPE"))), ("Taxa anual", f.pct(c.get("netExpenseRatio"))),
            ("Beta 3 anos", f.numero(c.get("beta3Year")))])
    if h.tipo == "CRYPTOCURRENCY":
        return Secao("MERCADO", [
            ("Valor de mercado", _dinheiro(c.get("marketCap"), moeda)), ("Em circulação", resumido(c.get("circulatingSupply"))),
            ("Oferta máxima", resumido(c.get("maxSupply")))])
    if h.tipo == "FUTURE":
        return Secao("CONTRATO", [
            ("Contrato", c.get("underlyingSymbol") or f.VAZIO), ("Vencimento", _data(ficha.data("expireDate"))),
            ("Contratos em aberto", f.numero(c.get("openInterest"), 0))])
    valores = {"marketCap": c.get("marketCap"), "trailingPE": c.get("trailingPE"), "trailingEps": c.get("trailingEps"),
               "priceToBook": c.get("priceToBook")}
    aviso, (nota, velho) = "", _balanco(h, ficha)
    if _unit(h.simbolo, c):
        # Na TAEE11, o Yahoo multiplica o preço da unit pelo número de ações: dá o triplo do valor real.
        valores |= dict.fromkeys(("marketCap", "trailingPE", "trailingEps"))
        aviso = "O Yahoo faz a conta por ação e não por unit, por isso — em valor de mercado, P/L e lucro."
    balanco = c.get("financialCurrency")
    if balanco and moeda and balanco != moeda:
        # No TSM, por exemplo, o P/VP do Yahoo vem 8 vezes maior que o real.
        valores["priceToBook"] = None
        aviso = (aviso + f" Balanço em {balanco} e cotação em {moeda}: P/VP não mostrado.").strip()
    return Secao("AVALIAÇÃO", [
        ("Valor de mercado", _dinheiro(valores["marketCap"], moeda)), ("P/L", f.numero(valores["trailingPE"])),
        ("P/VP", f.numero(valores["priceToBook"])), ("Lucro por ação", f.dinheiro(valores["trailingEps"], moeda, 2)),
        ("Beta", f.numero(c.get("beta")))], nota if velho else "", velho, aviso)


def _balanco(h: Historico, ficha: Ficha) -> tuple[str, bool]:
    """(de quando é o balanço usado nas contas do Yahoo, está velho?)"""
    data = ficha.data("mostRecentQuarter")
    return (f"balanço de {_data(data)}", h.data - data > BALANCO_VELHO) if data else ("", False)


def _resultados(h: Historico, ficha: Ficha) -> Secao:
    c, moeda = ficha.campos, ficha.campos.get("financialCurrency")

    def fracao(campo: str) -> str:
        v = c.get(campo)
        return f.pct(None if v is None else v * 100)

    proximo = f.VAZIO
    if quando := c.get("earningsTimestampStart"):
        fuso = ZoneInfo(c.get("exchangeTimezoneName") or "UTC")
        dia = dt.datetime.fromtimestamp(quando, fuso).date()
        if dia >= h.lido_em.date():
            proximo = _data(dia) + (" (estimado)" if c.get("isEarningsDateEstimate") else "")
    return Secao("RESULTADOS", [
        ("Receita", _dinheiro(c.get("totalRevenue"), moeda)), ("Lucro líquido", _dinheiro(c.get("netIncomeToCommon"), moeda)),
        ("Margem líquida", fracao("profitMargins")), ("ROE", fracao("returnOnEquity")),
        ("Dívida total", _dinheiro(c.get("totalDebt"), moeda)), ("Dívida/patrimônio", f.pct(c.get("debtToEquity"))),
        ("Próximo resultado", proximo)], *_balanco(h, ficha))


def _dividendos(h: Historico) -> Secao:
    soma, rendimento, quantos = dividendos_12m(h)
    linhas = [("Soma de 12 meses", f.dinheiro(soma, h.moeda) if quantos else "nenhum")]
    if quantos:
        linhas.append(("Sobre o preço atual", f.pct(rendimento)))
    linhas += [(_data(d), f.dinheiro(v, h.moeda, 4)) for d, v in reversed(h.dividendos[-6:])]
    return Secao("DIVIDENDOS", linhas, "pela data ex")


def secoes(h: Historico, ficha: Ficha | None, agora: dt.datetime) -> list[Secao]:
    """Só as seções que fazem sentido para o tipo do ativo e que têm algum número."""
    saida = [_negociacao(h, agora)]
    if ficha:
        extras = [_avaliacao(h, ficha)] + ([_resultados(h, ficha)] if h.tipo == "EQUITY" else [])
        saida += [s for s in extras if any(v != f.VAZIO for _, v in s.linhas)]
    return saida + ([_dividendos(h)] if h.tipo in COM_DIVIDENDOS else [])


def sobre(h: Historico | None, ficha: Ficha | None) -> tuple[str, list[str], str]:
    """(título, fatos curtos, descrição em inglês como veio do Yahoo)."""
    c = ficha.campos if ficha else {}
    fatos = [c.get(k) for k in ("sector", "industry", "country")]
    if c.get("fullTimeEmployees"):
        fatos.append(f"{f.numero(c['fullTimeEmployees'], 0)} funcionários")
    fatos += [c.get("fundFamily"), c.get("category")]
    if ficha and (inicio := ficha.data("fundInceptionDate")):
        fatos.append(f"desde {_data(inicio)}")
    if site := c.get("website"):
        fatos.append(site.split("://")[-1].rstrip("/"))
    # A descrição das criptomoedas termina com um preço de outra hora, que confundiria.
    texto = f.limpar_nome(c.get("longBusinessSummary") or c.get("description")).split(" The last known price")[0]
    tipo = h.tipo if h else None
    fundo = tipo in ("ETF", "MUTUALFUND") or str(c.get("industry", "")).startswith("REIT")
    titulo = "FUNDO" if fundo else "EMPRESA" if tipo == "EQUITY" and c.get("sector") else "SOBRE"
    return titulo, [x for x in fatos if x], texto


# --- em disco ---

LIMITE_ATIVOS = 20


@dataclass(frozen=True)
class Guardado:
    nome: str
    historico: Historico | None = None
    ficha: Ficha | None = None


class Acervo:
    """Últimos ativos abertos em detalhes. É escrito pela fila do Yahoo e lido pela tela, daí a trava."""

    def __init__(self, armazem: Armazem):
        self.armazem = armazem
        self.arquivo = armazem.pasta / "detalhes.json"
        self._trava = threading.Lock()
        self._itens = self._carregar()  # do mais antigo ao mais recente

    def _carregar(self) -> dict[str, Guardado]:
        try:
            return {d["simbolo"]: Guardado(
                d["nome"], Historico.de_dict(d["historico"]) if d["historico"] else None,
                Ficha.de_dict(d["ficha"]) if d["ficha"] else None) for d in json.loads(self.arquivo.read_text(encoding="utf-8"))}
        except (OSError, ValueError, KeyError, TypeError):
            return {}  # são cópias do que o Yahoo devolve: basta ler de novo

    def obter(self, simbolo: str) -> Guardado | None:
        return self._itens.get(simbolo)

    def recentes(self) -> list[tuple[str, str]]:
        with self._trava:
            return [(s, g.nome) for s, g in reversed(self._itens.items())]

    def abrir(self, simbolo: str) -> None:
        """Passa a ser o mais recente; vai para o disco na próxima gravação."""
        with self._trava:
            if g := self._itens.pop(simbolo, None):
                self._itens[simbolo] = g

    def guardar(self, simbolo: str, nome: str, parte: Historico | Ficha) -> None:
        """Troca só a parte lida: a outra continua como estava, com a data dela."""
        with self._trava:
            antes = self._itens.pop(simbolo, None) or Guardado(nome)
            novo = {"historico": antes.historico, "ficha": antes.ficha,
                    "historico" if isinstance(parte, Historico) else "ficha": parte}
            self._itens[simbolo] = Guardado(nome, **novo)
            while len(self._itens) > LIMITE_ATIVOS:
                del self._itens[next(iter(self._itens))]
            itens = list(self._itens.items())
        self.armazem._gravar(self.arquivo, [
            {"simbolo": s, "nome": g.nome, "historico": g.historico.para_dict() if g.historico else None,
             "ficha": g.ficha.para_dict() if g.ficha else None} for s, g in itens])
