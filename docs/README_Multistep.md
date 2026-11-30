# Multistep

Previsão multistep direta por mínimos quadrados, em `ia/multistep.py`.

Dado um histórico de fechamentos, estima o valor em t+1 e t+2 a partir das `d`
observações anteriores. Um conjunto de coeficientes por horizonte, resolvido de
uma vez por `pinv(X) @ Y`.

## Uso

```python
from ia.multistep import Multistep

# IndiceColuna é 1-based, como no Excel: 1=Data, 2=Dolar, 3=Ativo, 4=Volatilidade
modelo = Multistep(Dimensao=12, Horizonte=2, IndiceColuna=3)
previsoes = modelo.criarModelo()   # (n_teste, horizonte), já na escala do preço
```

O construtor lê `dados/Base_Completa.xlsx` sozinho, via
`selecionar_coluna(indice, CAMINHO_BASE)`. **Um objeto por coluna que se quer
prever**: ele não trata várias séries de uma vez.

| parâmetro | padrão | o que faz |
|---|---|---|
| `Dimensao` | 10 | quantas observações passadas entram como entrada (o lag) |
| `Horizonte` | 2 | quantos passos à frente prever |
| `TamanhoDoTreinamento` | 0.80 | fração da série para treino |
| `TamanhoDaValidacao` | 0.10 | fração para validação |
| `TamanhoDoTeste` | 0.10 | fração para teste; os três precisam somar 1 |
| `IndiceColuna` | 1 | coluna da base, contada a partir de 1 |
| `pasta_saida` | `resultados_multistep` | onde grava o `.npz` |

## O que o treino faz

A normalização Min–Max usa apenas a fatia de treino, e é reaplicada ao resto —
assim a escala não carrega informação de dados futuros. A divisão é cronológica
e os limites descontam `Dimensao` e `Horizonte`, para que nenhuma amostra de
treino tenha alvo dentro da validação ou do teste.

`criarModelo()` devolve as previsões do **conjunto de teste**, não previsões
futuras, e grava `resultados_multistep/modelo_multistep.npz` com `coefs`,
`maxData`, `minData`, `dimensao` e `horizonte`.

## Previsão futura

O `.npz` permite prever sem retreinar: normaliza a janela mais recente com
`minData`/`maxData`, inverte a ordem (a observação mais recente primeiro, como
no `shift` usado no treino), acrescenta o intercepto e multiplica pelos
coeficientes. É o que `ia/adaptador.py` faz em `_prever_multistep_futuro`.

`criarModelo()` não retorna datas. Para comparar com outro modelo é preciso
reproduzir os cortes internos e descobrir a que origem cada linha corresponde —
`ia/comparacao.py` faz isso em `previsoes_multistep`.

## Comparação com o SVR

O Multistep e o SVR univariado (`ia/svr/svr_univariado.py`) são **modelos
independentes**: ambos preveem o fechamento em t+1 e t+2 a partir da mesma
série, e o SVR não consome a saída do Multistep. `ia/comparacao.py` alinha os
dois por `(origem, data-alvo, horizonte)` e escolhe o de menor MAE para decidir.
