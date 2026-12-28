"""Gera imagens SVG da busca e da tela de detalhes com os dados gravados. Uso: python -m tests.fotografar_detalhes PASTA"""
import asyncio
import datetime as dt
import pathlib
import sys
import tempfile

from terminal_brasil.fontes.yahoo import Resultado
from terminal_brasil.modelo import Falha
from tests.test_detalhes import AppMinimo, abrir, assentar, tela

FOTOS = (("petr4_201x48", "PETR4.SA", (201, 48), [], {}), ("petr4_142x44", "PETR4.SA", (142, 44), [], {}),
         ("petr4_80x24", "PETR4.SA", (80, 24), [], {}), ("petr4_80x24_rolada", "PETR4.SA", (80, 24), ["pagedown"], {}),
         ("petr4_80x24_fim", "PETR4.SA", (80, 24), ["pagedown"] * 5, {}),
         ("queda_142x44", "AAPL", (142, 44), ["right", "right", "r"], {"historico": Falha.SEM_CONEXAO}),
         ("sem_ficha_201x48", "PETR4.SA", (201, 48), [], {"ficha": Falha.ERRO_API}),
         ("mxrf11_142x44", "MXRF11.SA", (142, 44), ["left"], {}), ("btc_201x48", "BTC-USD", (201, 48), ["right"], {}),
         ("cmig4_142x44", "CMIG4.SA", (142, 44), ["right", "right"], {}), ("taee11_142x44", "TAEE11.SA", (142, 44), [], {}),
         ("busca_142x44", "PETR4.SA", (142, 44), ["s"], {}), ("busca_80x24", "AAPL", (80, 24), ["s", "p", "enter"], {}))


async def main(destino: pathlib.Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    for nome, simbolo, tamanho, teclas, falhas in FOTOS:
        app = AppMinimo(tempfile.mkdtemp())
        so_depois = "r" in teclas
        app.falhas = {} if so_depois else falhas
        async with app.run_test(size=tamanho) as pilot:
            await abrir(app, pilot, Resultado(simbolo, simbolo, "", ""))
            if so_depois:
                app.falhas, app.hora = falhas, app.hora + dt.timedelta(hours=16)
            for tecla in teclas:
                await pilot.press(tecla)
                await pilot.pause(0.05)
            await assentar(app, pilot)
            await pilot.pause(0.1)
            (destino / f"{nome}.svg").write_text(app.export_screenshot(), encoding="utf-8")
            (destino / f"{nome}.txt").write_text(tela(app), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(pathlib.Path(sys.argv[1])))
