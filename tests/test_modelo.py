import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from terminal_brasil.modelo import (Estado, Falha, Leitura, mesma_escala, parte_confiavel, pregao_encerrado, resumir_longo,
                                    variacoes_longas)
from tests.conftest import AGORA

D = dt.date
ONTEM = AGORA - dt.timedelta(days=1)


def leitura(chave="yahoo:PETR4.SA", pontos=((D(2026, 12, 22), 40.8), (D(2026, 12, 23), 41.04)), lido_em=AGORA, **k):
    return Leitura(chave=chave, pontos=tuple(pontos), lido_em=lido_em, **k)


def test_variacao_compara_os_dois_ultimos_fechamentos():
    assert leitura().variacao == pytest.approx(0.588, abs=0.001)


def test_sem_fechamento_anterior_nao_ha_variacao():
    assert leitura(pontos=[(D(2026, 12, 23), 41.04)]).variacao is None


def test_leitura_sem_pontos_nao_inventa_valor():
    vazia = leitura(pontos=[])
    assert (vazia.valor, vazia.data, vazia.variacao) == (None, None, None)


def test_periodo_conta_seis_meses_a_partir_do_ultimo_pregao():
    pts = [(D(2026, 6, 22), 1.0), (D(2026, 6, 23), 2.0), (D(2026, 12, 23), 3.0)]
    assert leitura(pontos=pts).periodo(6) == tuple(pts[1:])


def test_periodo_em_mes_mais_curto():
    pts = [(D(2026, 2, 27), 1.0), (D(2026, 2, 28), 2.0), (D(2026, 8, 31), 3.0)]
    assert leitura(pontos=pts).periodo(6) == tuple(pts[1:])


def test_leitura_sobrevive_a_ida_e_volta_do_disco():
    l = leitura(quando=AGORA, nome="Petrobras", moeda="BRL", tipo="EQUITY", compra=5.65)
    assert Leitura.de_dict(l.para_dict()) == l


def test_falha_mantem_o_numero_bom_e_a_data_dele():
    e = Estado()
    e.aplicar(leitura(lido_em=ONTEM))
    e.falhar("yahoo:PETR4.SA", Falha.SEM_CONEXAO)
    assert e.leitura("yahoo:PETR4.SA").valor == 41.04
    assert e.leitura("yahoo:PETR4.SA").lido_em == ONTEM


def test_aviso_diz_a_fonte_e_a_data_completa_dos_numeros():
    e = Estado()
    e.aplicar(leitura("sgs:432"))
    e.falhar("sgs:432", Falha.SEM_CONEXAO)
    assert e.avisos(["sgs:432"]) == ["BCB SGS sem conexão · números lidos em 24/12/2026 às 09:16"]


def test_aviso_usa_a_leitura_mais_antiga_da_fonte():
    e = Estado()
    e.aplicar(leitura("sgs:432", lido_em=AGORA))
    e.aplicar(leitura("sgs:433", lido_em=ONTEM))
    for c in ("sgs:432", "sgs:433"):
        e.falhar(c, Falha.SEM_CONEXAO)
    assert e.avisos(["sgs:432", "sgs:433"]) == ["BCB SGS sem conexão · números lidos em 23/12/2026 às 09:16"]


def test_aviso_sem_nada_salvo():
    e = Estado()
    e.falhar("ptax", Falha.SEM_CONEXAO)
    assert e.avisos(["ptax"]) == ["BCB PTAX sem conexão · sem dados salvos"]


def test_aviso_some_quando_a_fonte_volta():
    e = Estado()
    e.falhar("ptax", Falha.SEM_CONEXAO)
    e.aplicar(leitura("ptax"))
    assert e.avisos(["ptax"]) == []


def test_falha_de_um_ativo_so_diz_qual_e():
    e = Estado()
    e.aplicar(leitura("yahoo:VALE3.SA"))
    e.falhar("yahoo:XPTO3.SA", Falha.SEM_DADOS)
    assert e.avisos(["yahoo:VALE3.SA", "yahoo:XPTO3.SA"]) == ["Yahoo Finance sem dados para XPTO3 · sem dados salvos"]


def test_limite_do_yahoo_nao_e_chamado_de_queda():
    e = Estado()
    e.falhar("yahoo:PETR4.SA", Falha.LIMITE)
    assert e.avisos(["yahoo:PETR4.SA"])[0].startswith("Yahoo Finance limitou as consultas")


def test_so_avisa_sobre_o_que_esta_na_tela():
    e = Estado()
    e.falhar("yahoo:AAPL", Falha.SEM_CONEXAO)
    assert e.avisos(["yahoo:PETR4.SA"]) == []


def dias(inicio, valores):
    return tuple((inicio + dt.timedelta(days=i), v) for i, v in enumerate(valores))


def test_variacao_longa_usa_o_ultimo_pregao_ate_a_data_de_um_ano_atras():
    # 23/12/2025 sem pregão: vale o de 22/12, nunca o de 24/12.
    longo = leitura("longo:X", pontos=[(D(2020, 1, 2), 10.0), (D(2025, 12, 22), 20.0), (D(2025, 12, 24), 99.0)])
    atual = leitura("yahoo:X", pontos=[(D(2026, 12, 23), 30.0)])
    v = variacoes_longas(atual, longo)
    assert v[1] == pytest.approx(50.0)
    assert v["total"] == pytest.approx(200.0)


def test_ativo_novo_nao_tem_variacao_de_anos_que_nao_viveu():
    longo = leitura("longo:X", pontos=dias(D(2026, 11, 19), [100.0, 110.0]))
    v = variacoes_longas(leitura("yahoo:X", pontos=[(D(2026, 12, 23), 150.0)]), longo)
    assert (v[1], v[5], v[10]) == (None, None, None) and v["total"] == pytest.approx(50.0)


def test_buraco_grande_no_historico_nao_e_preenchido_com_outra_data():
    longo = leitura("longo:X", pontos=[(D(2020, 1, 2), 10.0), (D(2025, 11, 1), 20.0)])
    assert variacoes_longas(leitura("yahoo:X", pontos=[(D(2026, 12, 23), 30.0)]), longo)[1] is None


def test_desdobramento_depois_da_leitura_invalida_o_historico_longo():
    atual = leitura("yahoo:X", pontos=dias(D(2026, 12, 21), [10.0, 10.1, 10.2]))
    assert mesma_escala(atual, leitura("longo:X", pontos=dias(D(2026, 12, 21), [10.0, 10.1, 9.0])))  # último dia ainda mudava
    assert not mesma_escala(atual, leitura("longo:X", pontos=dias(D(2026, 12, 21), [20.0, 20.2, 20.4])))


def test_resumir_guarda_so_o_necessario_para_os_proximos_dias():
    todos = dias(D(2010, 1, 1), [1.0 + i for i in range(6200)])
    resumo = resumir_longo(todos)
    assert resumo[0] == todos[0] and resumo[-1] == todos[-1] and len(resumo) < 100
    atual = leitura("yahoo:X", pontos=[(todos[-1][0] + dt.timedelta(days=5), 9999.0)])
    completo, curto = leitura("longo:X", pontos=todos), leitura("longo:X", pontos=resumo)
    assert variacoes_longas(atual, curto) == variacoes_longas(atual, completo)


def test_historico_antes_de_um_salto_impossivel_e_descartado():
    pts = dias(D(2006, 5, 5), [28000.0, 28460.0, 6.8, 6.9])
    assert parte_confiavel(pts) == pts[2:]


def test_erro_de_um_dia_so_tambem_corta_o_que_veio_antes():
    pts = dias(D(2003, 8, 1), [7204.0, 70472.0, 7209.0, 7300.0])
    assert parte_confiavel(pts) == pts[2:]


def test_queda_forte_de_verdade_continua_no_historico():
    pts = dias(D(2000, 9, 28), [0.9554, 0.4598, 0.45])  # Apple, 29/09/2000
    assert parte_confiavel(pts) == pts


def test_leitura_antiga_do_disco_sem_o_campo_cortado_continua_valendo():
    d = leitura().para_dict()
    for campo in ("cortado", "abertura", "encerrado"):
        del d[campo]
    assert Leitura.de_dict(d) == leitura()


@pytest.mark.parametrize("fuso,data,quando,fim,agora,esperado", [
    # B3 no verão americano: o Yahoo informa fim às 17:00, mas o preço ainda mudava às 17:43.
    ("America/Sao_Paulo", D(2026, 12, 28), "16:43", "17:00", "28 16:58", False),
    ("America/Sao_Paulo", D(2026, 12, 28), "16:58", "17:00", "28 17:13", None),
    ("America/Sao_Paulo", D(2026, 12, 28), "17:43", "17:00", "28 17:58", False),
    ("America/Sao_Paulo", D(2026, 12, 28), "18:06", "17:00", "28 18:21", False),
    ("America/Sao_Paulo", D(2026, 12, 28), "18:06", "17:00", "28 18:36", True),
    # Papel da B3 pouco negociado: meia hora sem negócio antes das 18:30 não quer dizer que fechou.
    ("America/Sao_Paulo", D(2026, 12, 28), "16:50", "17:00", "28 17:31", None),
    ("America/Sao_Paulo", D(2026, 12, 28), "17:07", "17:00", "28 17:50", False),
    ("America/Sao_Paulo", D(2026, 12, 28), "16:50", "17:00", "28 18:31", True),
    # Bolsa dos EUA: o preço chega sem atraso, e a confirmação espera o leilão de fechamento.
    ("America/New_York", D(2026, 12, 28), "15:58", "16:00", "28 15:58", False),
    ("America/New_York", D(2026, 12, 28), "16:00", "16:00", "28 16:10", None),
    ("America/New_York", D(2026, 12, 28), "16:00", "16:00", "28 16:30", True),
    # Outro dia na bolsa: fim de semana, feriado, antes da abertura seguinte.
    ("America/New_York", D(2026, 12, 28), "16:00", "16:00", "29 08:00", True),
    # Criptomoeda não para: o dia vira à meia-noite UTC.
    ("UTC", D(2026, 12, 28), "20:54", "23:59", "28 20:54", False),
    ("UTC", D(2026, 12, 28), "23:59", "23:59", "29 00:01", True),
    # Sem os horários não dá para saber no próprio dia, mas dá no dia seguinte.
    ("America/New_York", D(2026, 12, 28), None, "16:00", "28 20:00", None),
    ("America/New_York", D(2026, 12, 28), "16:00", None, "28 20:00", None),
    ("America/New_York", D(2026, 12, 28), None, None, "29 08:00", True),
])
def test_so_diz_que_o_pregao_encerrou_quando_da_para_saber(fuso, data, quando, fim, agora, esperado):
    def instante(texto):
        return texto and dt.datetime.fromisoformat(f"2026-12-{texto}").replace(tzinfo=ZoneInfo(fuso))
    no_dia = [instante(t and f"28 {t}") for t in (quando, fim)]
    assert pregao_encerrado(data, *no_dia, instante(agora)) is esperado


def test_abertura_e_encerramento_vao_e_voltam_do_disco():
    l = Leitura("yahoo:X", dias(D(2026, 12, 23), [41.04]), AGORA, abertura=40.26, encerrado=True)
    assert Leitura.de_dict(l.para_dict()) == l
