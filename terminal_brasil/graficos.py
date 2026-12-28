"""Desenhos feitos de caracteres. Cada coluna mostra um valor real, nunca uma média."""
from collections.abc import Sequence

BLOCOS = "▁▂▃▄▅▆▇█"


def reamostrar(valores: Sequence[float], largura: int) -> list[int]:
    """Índice do valor mostrado em cada coluna, preservando máximo, mínimo e último."""
    n = len(valores)
    if n == 0 or largura <= 0:
        return []
    if n <= largura:
        return [i * n // largura for i in range(largura)]
    maior, menor = valores.index(max(valores)), valores.index(min(valores))
    indices = []
    for c in range(largura):
        faixa = range(c * n // largura, (c + 1) * n // largura)
        if c == largura - 1:
            indices.append(n - 1)
        else:
            indices.append(maior if maior in faixa else menor if menor in faixa else faixa[-1])
    return indices


def minigrafico(valores: Sequence[float], largura: int) -> str:
    if len(valores) > largura:
        valores = [valores[i] for i in reamostrar(valores, largura)]
    if not valores:
        return ""
    menor, maior = min(valores), max(valores)
    if menor == maior:
        return BLOCOS[3] * len(valores)
    return "".join(BLOCOS[int((v - menor) / (maior - menor) * 7 + 0.5)] for v in valores)


class Area:
    """Gráfico de área com `altura` linhas e resolução de 1/8 de linha."""

    def __init__(self, valores: Sequence[float], largura: int, altura: int):
        self.altura = altura
        self.indices = reamostrar(valores, largura)
        menor, self.maximo = min(valores), max(valores)
        folga = (self.maximo - menor) * 0.04 or abs(self.maximo) * 0.01 or 1.0
        self.minimo = menor - folga
        niveis = [self._nivel(valores[i]) for i in self.indices]
        self.linhas = [
            "".join(self._celula(n - 8 * (altura - 1 - linha)) for n in niveis) for linha in range(altura)
        ]

    def _nivel(self, v: float) -> int:
        return max(1, round((v - self.minimo) / (self.maximo - self.minimo) * self.altura * 8))

    @staticmethod
    def _celula(oitavos: int) -> str:
        return " " if oitavos <= 0 else BLOCOS[min(oitavos, 8) - 1]

    def linha_de(self, v: float) -> int:
        return self.altura - 1 - (self._nivel(v) - 1) // 8

    def valor_da_linha(self, linha: int) -> float:
        return self.minimo + (self.altura - linha - 0.5) / self.altura * (self.maximo - self.minimo)


# Letras de 7 pontos de altura (a vírgula desce ao oitavo); dois pontos por linha do terminal.
_FONTE = {
    "0": ".####. ##..## ##..## ##..## ##..## ##..## .####.",
    "1": "..##.. .###.. ..##.. ..##.. ..##.. ..##.. ######",
    "2": ".####. ##..## ....## ...##. ..##.. .##... ######",
    "3": ".####. ##..## ....## ..###. ....## ##..## .####.",
    "4": "...##. ..###. .#.##. ##.##. ###### ...##. ...##.",
    "5": "###### ##.... #####. ....## ....## ##..## .####.",
    "6": ".####. ##.... ##.... #####. ##..## ##..## .####.",
    "7": "###### ....## ...##. ...##. ..##.. ..##.. ..##..",
    "8": ".####. ##..## ##..## .####. ##..## ##..## .####.",
    "9": ".####. ##..## ##..## .##### ....## ....## .####.",
    "%": "##...## ##..##. ...##.. ...##.. ..##... .##..## ##...##",
    "R": "#####. ##..## ##..## #####. ##.##. ##..## ##..##",
    "$": "..##.. .##### ##.... .####. ....## #####. ..##..",
    "U": "##..## ##..## ##..## ##..## ##..## ##..## .####.",
    "S": ".####. ##..## ##.... .####. ....## ##..## .####.",
    "-": "..... ..... ..... ##### ..... ..... .....",
    "—": "........ ........ ........ ######## ........ ........ ........",
    ".": ".. .. .. .. .. ## ##",
    ",": "... ... ... ... ... .## .## ##.",
    " ": "... ... ... ... ... ... ...",
    "▲": "........ ...##... ..####.. ..####.. .######. .######. ########",
    "▼": "........ ######## .######. .######. ..####.. ..####.. ...##...",
}

# Só para números, quando os de cima não cabem.
_FONTE_ESTREITA = {
    "0": ".##. #..# #..# #..# #..# #..# .##.",
    "1": "..#. .##. ..#. ..#. ..#. ..#. .###",
    "2": ".##. #..# ...# ..#. .#.. #... ####",
    "3": ".##. #..# ...# .##. ...# #..# .##.",
    "4": "#..# #..# #..# #### ...# ...# ...#",
    "5": "#### #... ###. ...# ...# #..# .##.",
    "6": ".##. #... #... ###. #..# #..# .##.",
    "7": "#### ...# ...# ..#. ..#. .#.. .#..",
    "8": ".##. #..# #..# .##. #..# #..# .##.",
    "9": ".##. #..# #..# .### ...# ...# .##.",
    "%": "##..# ##..# ...#. ..#.. .#... #..## #..##",
    "-": "... ... ... ### ... ... ...",
    "—": ".... .... .... #### .... .... ....",
    ".": ". . . . . . #",
    ",": ".. .. .. .. .. .. .# #.",
}


def numero_grande(texto: str, estreita: bool = False) -> list[str]:
    fonte = _FONTE_ESTREITA if estreita else _FONTE
    linhas = [""] * 4
    for i, letra in enumerate(texto):
        pontos = fonte[letra].split()
        pontos += ["." * len(pontos[0])] * (8 - len(pontos))
        for l in range(4):
            cima, baixo = pontos[2 * l], pontos[2 * l + 1]
            linhas[l] += " " * (i > 0) + "".join(
                {"##": "█", "#.": "▀", ".#": "▄", "..": " "}[a + b] for a, b in zip(cima, baixo))
    return linhas


def largura_grande(texto: str, estreita: bool = False) -> int:
    fonte = _FONTE_ESTREITA if estreita else _FONTE
    return sum(len(fonte[l].split()[0]) for l in texto) + len(texto) - 1
