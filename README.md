<img width="1425" height="947" alt="image" src="https://github.com/user-attachments/assets/0f2bb6de-741e-4b87-827b-25d5c7d294b6" />


# Terminal Brasil

Painel financeiro no terminal, com dados do Banco Central (python-bcb) e do Yahoo Finance (yfinance).

## Instalar

Feito e testado no macOS, com Python 3.15.

    git clone https://github.com/agnezi/stock-watchlist.git
    cd stock-watchlist
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt

## Abrir

    ./terminal-brasil

O painel completo precisa de uma janela de cerca de 124 × 44 caracteres; com 142 ou mais de largura, nada fica apertado.
Em janelas menores, o bloco Brasil desce e a tela rola com Page Up e Page Down.

| Tecla | Ação |
|---|---|
| ↑ ↓ | troca de ativo |
| ← → | troca de watchlist |
| s | busca um ativo e abre a tela só dele |
| a | adiciona um ativo à watchlist (busca por nome ou código) |
| x | remove o ativo selecionado |
| w | cria, renomeia ou apaga watchlists |
| c | alterna entre painel e cartões |
| r / q | atualiza / sai |

## De onde vêm os números

- **BCB SGS:** Selic meta (432), CDI (4389), IPCA do mês (433) e em 12 meses (13522).
- **BCB PTAX:** dólar de compra e venda. **BCB Focus:** mediana das projeções para o ano seguinte.
- **Yahoo Finance:** Ibovespa, Brent e ouro (contratos futuros), Bitcoin, os quatro ETFs dos cartões (DIVO11, IVVB11,
  IVV e QQQ) e os ativos das watchlists. As cotações podem chegar com atraso; a hora mostrada é a informada pelo Yahoo.

O programa só calcula variações, mínima e máxima, sempre sobre preços recebidos (sem ajuste por dividendos). Na tela de
detalhes, também a soma dos dividendos de 12 meses, quanto ela representa do preço e o volume médio de 3 meses.
O que a fonte não devolve aparece como `—`.

Nos cartões, os gráficos mostram os últimos 12 meses (Selic e inflação) ou os últimos 20 pregões (dólar e ETFs).

### Abertura e fechamento

São os do pregão mostrado em "Data". Durante o pregão, a coluna Fechamento diz `aberto`: o preço atual não é um
fechamento. Depois do fim do pregão, o programa espera meia hora sem preço novo antes de mostrar o fechamento, porque o
leilão final ainda muda o valor, os preços da B3 chegam com 15 minutos de atraso e, no verão americano, a B3 negocia
até perto das 18:00 embora o Yahoo informe 17:00. Por isso, na B3, ele só aparece depois das 18:30. Enquanto não dá para
saber, aparece `—`. Criptomoedas não param de negociar; o dia delas vira à meia-noite UTC (21:00 em Brasília).

### Variação em 1, 5 e 10 anos e total

Compara o preço atual com o fechamento de 1, 5 e 10 anos atrás (ou o do pregão anterior, se a data caiu em dia sem
pregão) e com o primeiro preço que o Yahoo tem, cujo ano aparece em "Desde". Desdobramentos são descontados; dividendos
não entram na conta. `—` cinza quer dizer que não há preço daquela época; `—` amarelo, que o histórico não pôde ser lido.

O histórico longo é lido uma vez por dia para cada ativo. As colunas aparecem na tabela quando a janela é larga (cerca de
165 colunas); nas menores, ficam acima do gráfico do ativo selecionado.

Algumas ações da B3 têm, no Yahoo, preços antigos que não foram convertidos para a escala atual (a CMIG4 "cai" de
28.460 para 6,82 em 09/05/2006). O programa descarta tudo antes de um salto de 5 vezes ou mais em um único pregão,
conta o total dali em diante e marca o ano com um asterisco, como em `2006*`.

## Detalhes de um ativo

`s`, no painel ou nos cartões, abre a busca: digite o nome ou o código, Enter, e escolha. A lista já começa com os
últimos ativos abertos, que funcionam até sem internet. Na tela do ativo:

| Tecla | Ação |
|---|---|
| ← → | período do gráfico: 1 mês, 6 meses, 1 ano, 5 anos ou máximo |
| a | adiciona à watchlist aberta |
| s | busca outro ativo |
| r | atualiza |
| Page Up / Page Down, ↑ ↓ | rola |
| Esc | volta para onde você estava |

Só aparecem as seções que fazem sentido para o tipo do ativo. De onde vem cada coisa:

- **Preços, variações, negociação e dividendos:** histórico diário do Yahoo. As variações partem do último fechamento até
  a data, como na tabela do painel. "Pregão de 28/12 até 17:44" quer dizer que mínima, máxima e volume do dia ainda são
  parciais.
- **Dividendos:** o programa soma os que o Yahoo listou nos últimos 12 meses e divide pelo preço atual. As datas são as
  "ex", não as de pagamento. Os rendimentos prontos do Yahoo não são usados, porque às vezes misturam moedas ou projeções.
- **Avaliação, resultados e descrição:** ficha do ativo no Yahoo, com a data do balanço (em amarelo se tiver mais de 9
  meses). Setor, país e descrição vêm em inglês e são mostrados assim.

Alguns números do Yahoo estão errados e o programa mostra `—` no lugar, com o motivo: valor de mercado, P/L e lucro das
units da B3 (ele multiplica o preço da unit pelo número de ações) e P/VP quando o balanço está em moeda diferente da
cotação. Ele também chama de ação tudo o que é da B3; quando não dá para distinguir, aparece "fundo ou unit".

Os preços são relidos a cada 2 minutos e a ficha, a cada 30.

## Sem conexão

Os últimos números lidos continuam na tela, com um aviso por fonte dizendo a data e a hora da leitura. O programa tenta
de novo a cada minuto. Em condições normais, o Yahoo é consultado a cada 2 minutos e o BCB a cada 30.

## Onde ficam os dados

`~/Library/Application Support/terminal-brasil/`: `watchlists.json` (suas listas), `cache.json` (últimos números lidos) e
`detalhes.json` (os 20 últimos ativos abertos em detalhes).

## Manutenção

    .venv/bin/python -m pytest                        # testes, sem internet
    .venv/bin/python tests/gravar_dados.py longo      # (ou yahoo, bcb) regrava os dados reais usados nos testes
    .venv/bin/python tests/gravar_detalhes.py         # idem, para a tela de detalhes

- As respostas gravadas do Yahoo não estão no repositório, porque os termos dele não permitem redistribuir. Sem elas, os
  testes que as usam são pulados. Os dois programas `gravar` criam as suas, mas parte dos testes confere valores de
  dezembro de 2026 e pode falhar com dados de outro dia.
- Se o ambiente parar de abrir após uma atualização do Python, apague a pasta `.venv` e rode
  `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
- O yfinance roda com `YF_DISABLE_CURL_CFFI=1`, sua opção oficial de rede alternativa (`requests`). Em
  algumas redes, o componente padrão (curl_cffi) pode não conectar ao Yahoo. O yfinance avisa que a alternativa pode ser
  limitada pelo Yahoo com mais frequência; se acontecer, o programa mostra na tela.

## Dados e licença

- O código está sob a licença Apache 2.0 (arquivo `LICENSE`).
- **Yahoo Finance:** os dados são para uso pessoal e não podem ser redistribuídos. O yfinance não é um produto do Yahoo;
  leia os termos do Yahoo antes de usar.
- **Banco Central:** os dados vêm das APIs abertas do BCB. O [Portal de Dados Abertos](https://dadosabertos.bcb.gov.br)
  publica séries como a Selic, a PTAX e o Focus sob a licença ODbL.
- Este projeto não tem ligação com o Yahoo nem com o Banco Central, e nada aqui é recomendação de investimento.
