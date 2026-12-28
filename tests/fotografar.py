"""Gera imagens SVG das telas com os dados gravados. Uso: python -m tests.fotografar PASTA"""
import asyncio
import pathlib
import sys
import tempfile

import bcb.http
import httpx
from bcb import sgs

from terminal_brasil.app import TerminalBrasil
from terminal_brasil.armazenamento import Armazem
from terminal_brasil.modelo import FONTES
from tests.conftest import FontesGravadas, RedeBCB, TickerGravado
from tests.test_tela import assentar, tela


async def main(destino: pathlib.Path) -> None:
    bcb.http._CLIENT = httpx.Client(transport=httpx.MockTransport(RedeBCB()))
    sgs._get_sgs_response.retry.sleep = lambda s: None
    for nome, tamanho, teclas, caidas in (
            ("painel", (142, 44), [], set()), ("painel201x48", (201, 48), [], set()),
            ("queda", (142, 44), ["down", "r"], {"BCB SGS", "Yahoo Finance"}),
            ("cartoes", (142, 44), ["c"], set()), ("cartoes201x48", (201, 48), ["c"], set()),
            ("cartoes80x24", (80, 24), ["c"], set()), ("cartoes80x24queda", (80, 24), ["c", "r"], set(FONTES)),
            ("cartoes124x44", (124, 44), ["c"], set()),
            ("mac80x24", (80, 24), [], set()), ("listas", (142, 44), ["w"], set())):
        fontes = FontesGravadas(TickerGravado)
        app = TerminalBrasil(ler=fontes, armazem=Armazem(tempfile.mkdtemp()), agora=lambda: fontes.agora)
        async with app.run_test(size=tamanho) as pilot:
            await assentar(app, pilot)
            fontes.caidas = caidas
            await pilot.press(*teclas)
            await assentar(app, pilot)
            await pilot.pause(0.2)
            (destino / f"{nome}.svg").write_text(app.export_screenshot(), encoding="utf-8")
            (destino / f"{nome}.txt").write_text(tela(app), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(pathlib.Path(sys.argv[1])))
