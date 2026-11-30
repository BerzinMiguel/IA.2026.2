# IA 2026.2 — Previsão de fechamento e recomendação de investimento

Protótipo acadêmico que, a cada pregão, prevê o **fechamento da ação** em t+1 e
t+2 com **dois modelos independentes** — um **Multistep** (mínimos quadrados) e
um **SVR univariado** (kernel RBF) —, compara o desempenho dos dois no conjunto
de teste e usa o de menor erro para gerar a recomendação: **aplicar**,
**aplicar mais**, **manter** ou **retirar**, conforme a posição do usuário.

A **persistência** ("o preço em t+h é o de hoje") entra como critério de aceite:
um modelo que não a supera não justifica existir, e a tela diz isso quando é o
caso. Tudo fica gravado para comparar previsão com o que realmente aconteceu.

> Resultado acadêmico. Erro medido não é rentabilidade; nada aqui é recomendação
> de investimento.

## Rodar em quatro comandos

```bash
pip install -r requirements.txt
python scripts/importar_dados.py --reais   # planilhas que já vêm no repositório
python scripts/atualizar.py                # roda a IA e grava a execução do dia
python run.py                              # http://localhost:8000
```

O `run.py` serve a API **e** o dashboard na mesma porta: abra
`http://localhost:8000` e o front já estará falando com o backend.
Para checar só a API: `http://localhost:8000/api/health`.

### Dados

O repositório traz `dados/Base_Completa.xlsx`, a base alinhada que os dois
modelos consomem: data, dólar PTAX de venda (série 10813 do Banco Central),
fechamento da PETR4 e volatilidade derivada da ação, de 04/01/2000 em diante.
Só entram dias presentes nas três séries. São dados públicos, usados aqui para
fim acadêmico.

A base é versionada de propósito: ela define os cortes de treino, validação e
teste, e o `modelo_svr_univariado.joblib` foi validado sobre essa janela. Se
cada um regerar a sua, os números deixam de ser comparáveis.

Para atualizar com pregões novos:

```bash
python ia/Tratamento_Dados.py        # baixa, trata e regrava dados/Base_Completa.xlsx
python scripts/importar_dados.py --reais
```

Ou, pelo próprio painel, o botão **Atualizar**, que faz o caminho completo:
baixa as cotações, regera a base, retreina o SVR com os hiperparâmetros já
selecionados e roda a IA.

Com planilhas suas (CSV ou XLSX, formato BR ou ISO):

```bash
python scripts/importar_dados.py --dolar dados/dolar.csv --bolsa dados/acao.csv \
  --volatilidade dados/volatilidade.xlsx     # se omitir, calcula a partir da bolsa
```

Sem dados nenhum, `--exemplo` gera uma série sintética. Ela serve para mexer no
front, não para avaliar o modelo: é um passeio aleatório, e o nível dos preços
pode ficar longe da realidade.

Testes: `pytest -q` (backend, IA, comparação entre os modelos, decisão e
retreino; o do adaptador treina o Multistep de verdade em séries curtas).

## Fluxo diário

Depois do fechamento (ex.: cron `30 18 * * 1-5`):

```bash
python ia/Tratamento_Dados.py          # cotações novas -> dados/Base_Completa.xlsx
python scripts/importar_dados.py --reais
python scripts/atualizar.py            # IA + gravação
```

## Os dois modelos

| | entrada | alvo |
|---|---|---|
| **Multistep** (`ia/multistep.py`) | 12 fechamentos anteriores | fechamento em t+1 e t+2 |
| **SVR univariado** (`ia/svr/svr_univariado.py`) | 12 fechamentos anteriores | fechamento em t+1 e t+2 |

São independentes: o SVR **não** consome a saída do Multistep.
`ia/comparacao.py` alinha os dois por `(origem, data-alvo, horizonte)`, calcula
MAE, RMSE e MSE na escala do preço e escolhe o de menor MAE para decidir.

A decisão (`ia/decisao.py`) cruza o sinal do modelo com a posição informada:

| | alta | sem sinal | baixa |
|---|---|---|---|
| **sem posição** | APLICAR | MANTER | MANTER |
| **com posição** | APLICAR MAIS | MANTER | RETIRAR |

`sem sinal` é quando a variação prevista não supera o erro típico do modelo —
ou seja, está dentro do ruído. Nunca sai `RETIRAR` para quem não tem posição.

1. **Dados**: séries atualizadas entram na tabela `cotacoes`.
2. **Multistep**: os três indicadores são previstos para os próximos passos.
3. **SVR**: recebe as previsões multistep e estima o fechamento futuro da ação.
4. **Decisão**: variação prevista acima de +2% vira aplicar; abaixo de -2%,
   retirar; entre os dois, manter.
5. **Histórico**: previsão, valores usados e recomendação ficam gravados; no dia
   seguinte o backend compara com o fechamento real.

O backfill é **walk-forward**: a execução do dia 10 só enxerga dados até o dia 10.
Sem isso, as métricas das telas 2 e 3 não teriam valor.

## Estrutura

```
backend/            API Flask + histórico local (SQLite)
  routes/api.py       endpoints consumidos pelo front
  services/dados.py   importação das planilhas, volatilidade, leitura sem vazamento
  services/ia.py      contrato com a IA, validação e IA simulada
  services/pipeline.py execução diária e backfill walk-forward
  services/metricas.py previsto x real, MAE/RMSE/MAPE, acerto de direção
  db.py               schema (cotacoes, execucoes, previsoes)
ia/                 inteligência
  Tratamento_Dados.py coleta, tratamento, volatilidade e junção das séries
  multistep.py        previsão multistep por mínimos quadrados
  svr/                SVR univariado: treino, retreino e previsão
  comparacao.py       alinha os dois modelos e compara com a persistência
  decisao.py          classificação com a posição do usuário
  adaptador.py        ponte: gerar_recomendacao() no contrato do backend
  exemplo.py          esqueleto mínimo do contrato, para consulta
front/              dashboard (HTML/CSS/JS sem framework), servido pelo backend
scripts/            importar_dados.py, atualizar.py, demonstrar.py
tests/              pytest (backend, IA, comparação, decisão e retreino)
docs/               contrato da API e documentação de cada parte
dados/              Base_Completa.xlsx (versionada) e banco local (ignorado)
resultados_svr_univariado/  modelo treinado, métricas e avaliação do SVR
```

As duas últimas pastas são criadas na primeira execução; nada de dado entra no
repositório.

## Modo da IA

| Variável     | Valor                               | Efeito                                   |
|--------------|-------------------------------------|------------------------------------------|
| `IA_MODE`    | `real` (padrão)                     | usa `ia/adaptador.py` (multistep + SVR)  |
| `IA_MODE`    | `mock`                              | IA simulada, mesmo contrato, sem treino  |
| `IA_MODULE`  | `ia.adaptador:gerar_recomendacao`   | função chamada no modo real              |
| `PORT`       | `8000`                              | porta da API e do front                  |

Ajustes do modelo (`IA_DIMENSAO`, `IA_HORIZONTE`, `IA_LIMIAR`,
`IA_HORIZONTE_DECISAO`, `IA_BASE`, `IA_MODELO_SVR`, `IA_PREVISOES_SVR`) estão
documentados no topo de `ia/adaptador.py`.

O modo `mock` existe para mexer no front sem esperar treino; ele segue o mesmo
contrato e o mesmo limiar de 2%, mas **não tem valor preditivo**.

### Treino

O SVR vem pré-treinado em
`resultados_svr_univariado/modelo_svr_univariado.joblib`, com os
hiperparâmetros escolhidos por busca em grade. A atualização diária chama
`retreinar()`, que refaz apenas dois treinamentos com esses parâmetros fixos —
necessário porque a faixa Min–Max do artefato envelhece e o SVR com kernel RBF
não extrapola além dela.

O Multistep é resolvido por mínimos quadrados a cada execução, o que leva
segundos, e o resultado fica em cache no processo.

A comparação entre os modelos usa `previsoes_svr.csv`, gerado pela avaliação
original, nunca o artefato retreinado — o retreino vê a série inteira e serviria
para medir desempenho histórico com vazamento.

## API

Contrato completo em [docs/CONTRATO_API.md](docs/CONTRATO_API.md).

| Tela | Rota | Retorna |
|------|------|---------|
| 1. Dashboard | `GET /api/previsao/atual` | recomendação, fechamento previsto, os três indicadores |
| 2. Histórico | `GET /api/historico?indicador=bolsa&dias=30` | série observada |
| 2. Histórico | `GET /api/recomendacoes?dias=30` | recomendações passadas |
| 2 e 3 | `GET /api/avaliacao` | previsto x real, com erro |
| 3. Desempenho | `GET /api/metricas` | MAE, RMSE, MAPE e amostras do treino |
| - | `POST /api/atualizar` | roda o pipeline do dia |
| - | `GET /api/health` | status, modo da IA, última execução |

Rotas detalhadas para diagnóstico: `/api/visao-geral`, `/api/desempenho`,
`/api/indicadores/{dolar\|bolsa\|volatilidade}`.

## Divisão do trabalho

| Parte | Responsável | Onde está |
|-------|-------------|-----------|
| Dados, volatilidade e multistep | Ryan | `ia/Tratamento_Dados.py`, `ia/multistep.py` |
| SVR univariado e retreino | Lays | `ia/svr/` |
| Backend, comparação, decisão e integração | Miguel | `backend/`, `ia/adaptador.py`, `ia/comparacao.py`, `ia/decisao.py`, `scripts/` |
| Front-end e visualização | Isabella | `front/` |

## Tempo de execução

Medido nesta máquina, com a série de exemplo (1.792 pregões):

| Operação | Tempo |
|----------|-------|
| `POST /api/atualizar` (sem baixar cotações) | ~2,5 s |
| Botão **Atualizar** (baixa, regera a base, retreina o SVR e roda a IA) | ~45 s |
| Execuções seguintes no mesmo processo | segundos (comparação em cache) |
| `pytest -q` | ~20 s |

O SVR vem pré-treinado, então o custo de uma execução comum é só o Multistep,
resolvido por mínimos quadrados. O botão **Atualizar** é mais lento porque fala
com o Banco Central e o Yahoo, regera a base inteira e retreina os dois SVR.

## Limite conhecido do modelo

O SVR é treinado para prever o nível do preço e, com kernel RBF, não extrapola acima da faixa que viu no treino: quando o preço sobe para um patamar
novo, a previsão fica presa perto da média do treino e a recomendação vira
`retirar` de forma sistemática.

Isso aparece nos dois conjuntos de dados:

- `docs/RELATORIO_INTEGRACAO.md`, com dados reais da Petrobras: preço observado
  45,30, previsto 39,49 (h=1) e 37,90 (h=2), ambos `RETIRAR`.
- Série de exemplo deste repositório, que dobra de nível ao longo do período:
  preço 46,35, previsto 19,87, MAPE de 52% e acerto de direção de 43%.

O SVR recebe as mesmas entradas com que foi treinado, então o problema está no
espaço em que o modelo aprende, não na ligação entre as partes. O caminho usual
é treinar sobre retorno (`preço_futuro / preço_atual - 1`) em vez do nível, ou
renormalizar cada janela pelo último fechamento. Até lá, as telas 2 e 3 mostram
o tamanho do erro.

## Decisões de integração

- **Volatilidade**: é sempre `|ln(Pt/Pt-1)| * 100` (definição de
  `ia/Tratamento_Dados.py`). O backend calcula igual quando a planilha não é
  fornecida.
- **Datas-alvo**: o adaptador usa os próximos dias úteis; feriados da B3 não são
  considerados. Previsão que cai em feriado fica sem fechamento real e é
  ignorada nas métricas, em vez de comparada com o dia errado.
- **Erro**: em toda a API, `erro = real - previsto`.
- **Confiança**: distância relativa ao limiar (1.0 = variação de duas vezes o
  limiar), e não uma probabilidade.
- **Horizonte da decisão**: por padrão o último (`IA_HORIZONTE`, hoje 2 passos).
