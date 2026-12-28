# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Painel financeiro de terminal (Textual) com dados do Banco Central (python-bcb) e do Yahoo Finance (yfinance). Código,
testes, textos da tela e README são em português. O README explica o comportamento para quem usa; mantenha-o em dia.

## Comandos

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt    # instalar
    ./terminal-brasil                                                     # abrir
    .venv/bin/python -m pytest                                            # todos os testes, sem internet
    .venv/bin/python -m pytest tests/test_modelo.py -k pregao             # parte deles
    .venv/bin/python -m tests.fotografar PASTA                            # imagens SVG e TXT das telas (PASTA já criada)
    .venv/bin/python -m tests.fotografar_detalhes PASTA                   # idem, da busca e dos detalhes

- `test_tela.py` e `test_detalhes.py` abrem o aplicativo inteiro e são os lentos: rode-os em processos separados.
- Abrir o programa grava em `~/Library/Application Support/terminal-brasil/`, onde ficam as watchlists de quem usa. Para
  experimentar, use `TerminalBrasil(armazem=Armazem(pasta_temporaria))` com `run_test(size=(largura, altura))`.
- Mudou o desenho de uma tela? Confira em 201×48, 142×44 e 80×24. Um número nunca pode sair cortado.

## Regras do produto

- **Nenhum número inventado.** Tudo vem das APIs; o programa só faz contas sobre dados recebidos. O que falta é `None` no
  código e `—` na tela, nunca zero. Um valor da fonte que se sabe errado também vira `—`.
- **Falha não apaga número bom nem avança a data dele.** O último valor continua na tela, com aviso da fonte e a data e
  hora completas da leitura (`lido_em`), inclusive ao abrir sem internet.
- **A tela nunca espera a rede**, e `q` fecha na hora.

## Arquitetura

Cada dado tem uma **chave** com prefixo: `yahoo:PETR4.SA`, `longo:PETR4.SA`, `sgs:432`, `ptax`, `focus:Selic:2027`. O
prefixo define a fonte (`modelo.fonte_da`) e a função que lê (`fontes.ler_chave`). O caminho é sempre o mesmo:

1. `Agenda` (`atualizacao.py`) diz que fontes estão na hora; `TerminalBrasil._consultar` (`app.py`) monta as chaves.
2. `Coletor` lê em segundo plano, com uma thread e uma fila por fonte. Sem conexão ou com limite, ele não insiste no resto
   da rodada, mas devolve a falha de cada chave pulada.
3. O resultado volta como mensagem do Textual: `Leitura` vai para `Estado.aplicar`; `Falha`, para `Estado.falhar`.
4. No fim da rodada, o cache é salvo e as telas são redesenhadas.

As telas (`telas.py`) são feitas de `Bloco`, que chama uma função `(app, largura, altura) -> Text`. Ela só lê o estado;
não consulta nada. `chaves_visiveis()` define o que é lido e o que gera aviso. As chaves `longo:` ficam fora dela de
propósito: são lidas uma vez por dia e fariam a data dos preços parecer antiga.

A **tela de detalhes** segue outro caminho: `fontes/yahoo_detalhes.py` lê duas partes independentes, `Historico` e
`Ficha`; `ficha.py` faz as contas e guarda os últimos 20 ativos (`Acervo`); `detalhes.py` desenha. Ela usa a mesma fila e
a mesma espera do Yahoo que o painel.

Campo novo em `Leitura`: inclua em `para_dict` e leia com `d.get(...)` em `de_dict`, para o cache antigo continuar abrindo.

## Armadilhas das fontes

Yahoo:
- `YF_DISABLE_CURL_CFFI` precisa ser definido antes de importar o yfinance; `fontes/yahoo.py` faz isso.
- Uma consulta por vez: em paralelo, o cache do yfinance falha com "database is locked".
- `hide_exceptions = False`; senão, queda de rede parece tabela vazia. `auto_adjust=False`; senão, o preço vem descontado
  dos dividendos.
- O fim de pregão informado para a B3 (17:00) está errado no verão americano. Só `modelo.pregao_encerrado` decide se já
  há fechamento.
- Ações antigas da B3 têm preços fora de escala; `parte_confiavel` corta o que vem antes do salto. `mesma_escala` detecta
  desdobramento entre a leitura longa e a atual.
- Em `info`, os rendimentos prontos misturam unidades e moedas, e os números das units da B3 vêm errados (ver `ficha.py`).

Banco Central:
- A Selic (432) traz datas futuras, o CDI (4389) vem em ordem invertida e o SGS às vezes devolve um 304 vazio.
- No Focus, use só `baseCalculo == 0`. PTAX e Expectativas acessam a rede já ao serem criados.

## Dados de teste

`tests/dados/` tem respostas reais gravadas, que o programa nunca lê. As do Yahoo (`yahoo*.json`, `detalhes.json`) estão
no `.gitignore` porque os termos dele não permitem redistribuir: não as publique nem copie trechos para os testes. Sem
elas, `conftest.exige` pula os testes que dependem delas; um resultado verde com muitos pulados não cobriu as telas.

Para criá-las: `tests/gravar_dados.py yahoo`, `tests/gravar_dados.py longo` e `tests/gravar_detalhes.py`. Vários testes
conferem valores de dezembro de 2026, então regravar pode exigir novos valores esperados.
