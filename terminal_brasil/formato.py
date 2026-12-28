"""Números e datas em português, sem depender do idioma do computador."""
import datetime as dt
import math

VAZIO = "—"
DIAS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
MOEDAS = {"BRL": "R$", "USD": "US$", "EUR": "€", "GBP": "£", "JPY": "¥"}


def ausente(v) -> bool:
    return v is None or math.isnan(v)


def numero(v: float | None, casas: int = 2) -> str:
    if ausente(v):
        return VAZIO
    return f"{v:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def pct(v: float | None, casas: int = 2) -> str:
    return VAZIO if ausente(v) else numero(v, casas) + "%"


def variacao(v: float | None, casas: int = 2) -> tuple[str, int | None]:
    """Texto com seta e o sinal (1, -1, 0), ou None quando não há dado."""
    if ausente(v):
        return VAZIO, None
    if round(v, casas) == 0:
        return pct(0.0, casas), 0
    return ("▲ " if v > 0 else "▼ ") + pct(abs(v), casas), 1 if v > 0 else -1


def variacao_longa(v: float | None) -> tuple[str, int | None]:
    """Como `variacao`, sem casas decimais a partir de 100%."""
    return variacao(v, 0 if not ausente(v) and round(abs(v), 2) >= 100 else 2)


def casas_preco(v: float | None) -> int:
    if ausente(v):
        return 2
    v = abs(v)
    return 0 if v >= 10_000 else 2 if v >= 1 or v == 0 else 4 if v >= 0.01 else 8


def dinheiro(v: float | None, moeda: str | None, casas: int | None = None) -> str:
    if ausente(v):
        return VAZIO
    texto = numero(v, casas_preco(v) if casas is None else casas)
    return f"{MOEDAS.get(moeda, moeda)} {texto}" if moeda else texto


def data_curta(d: dt.date | None) -> str:
    return f"{d.day:02}/{d.month:02}" if d else VAZIO


def mes(d: dt.date) -> str:
    return MESES[d.month - 1]


def mes_ano(d: dt.date | None) -> str:
    return f"{mes(d)}/{d.year % 100:02}" if d else VAZIO


def hora(q: dt.datetime) -> str:
    return f"{q.hour:02}:{q.minute:02}"


def data_hora(q: dt.datetime) -> str:
    return f"{data_curta(q)}/{q.year} às {hora(q)}"


def relogio(q: dt.datetime) -> str:
    return f"{DIAS[q.weekday()]} {data_curta(q)}/{q.year} {hora(q)}:{q.second:02} Brasília"


def limpar_nome(nome: str | None) -> str:
    return " ".join((nome or "").split())


def codigo_curto(simbolo: str) -> str:
    return simbolo.removesuffix(".SA")
