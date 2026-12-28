import datetime as dt
from types import SimpleNamespace

from terminal_brasil import telas
from terminal_brasil.modelo import Estado, Leitura
from tests.conftest import AGORA


def test_historico_cortado_tem_asterisco_no_ano():
    estado = Estado()
    estado.aplicar(Leitura("yahoo:X", ((dt.date(2026, 12, 23), 12.0),), AGORA))
    for cortado, ano in ((False, "2006"), (True, "2006*")):
        longo = Leitura("longo:X", ((dt.date(2006, 5, 9), 6.0),), AGORA, cortado=cortado)
        app = SimpleNamespace(estado=estado, longo=lambda s: longo)
        assert [t for t, _ in telas.celulas_longas(app, "X")] == ["—", "—", "—", "▲ 100%", ano]


def do_pregao(minutos_depois=0, **campos):
    estado = Estado()
    estado.aplicar(Leitura("yahoo:X", ((dt.date(2026, 12, 24), 41.04),), AGORA, **campos))
    app = SimpleNamespace(estado=estado, agora=lambda: AGORA + dt.timedelta(minutes=minutos_depois))
    return [t for t, _ in telas.celulas_do_pregao(app, "X")]


def test_fechamento_so_aparece_com_o_pregao_encerrado():
    assert do_pregao(abertura=40.26, encerrado=True) == ["40,26", "41,04"]
    assert do_pregao(abertura=40.26, encerrado=False) == ["40,26", "aberto"]
    assert do_pregao(abertura=40.26, encerrado=None) == ["40,26", "—"]
    assert do_pregao() == ["—", "—"]


def test_aberto_perde_a_validade_quando_a_leitura_fica_velha():
    assert do_pregao(minutos_depois=45, abertura=40.26, encerrado=False) == ["40,26", "aberto"]
    assert do_pregao(minutos_depois=90, abertura=40.26, encerrado=False) == ["40,26", "—"]


def test_sem_leitura_abertura_e_fechamento_ficam_vazios():
    app = SimpleNamespace(estado=Estado(), agora=lambda: AGORA)
    assert [t for t, _ in telas.celulas_do_pregao(app, "X")] == ["—", "—"]
