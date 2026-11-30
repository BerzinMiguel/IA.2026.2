# Tratamento de dados financeiros

## Instalação

Atualize o instalador e instale as bibliotecas usadas pelo arquivo:

```bash
python -m pip install --upgrade pip
python -m pip install pandas requests openpyxl
```

## Funções

- `ImportadorBancoCentral`: baixa a série diária do dólar pelo SGS do Banco Central.
- `ImportadorAcaoB3`: baixa os fechamentos diários de um ticker B3 via Yahoo Finance (por exemplo, `PETR4.SA`).
- `ImportadorDados.importar_dados`: salva a coleta bruta em Excel.
- `TratadorDados.tratar_dados`: valida e ordena os registros e salva a planilha tratada.
- `gerar_planilha_volatilidade_diaria`: recebe uma planilha com `Data` e `Valor` e cria outra com `Data`, `Volatilidade_Diaria` e `Ativo`.
- `selecionar_coluna`: devolve uma única coluna da base, contada a partir de 1 como no Excel. É por ela que o Multistep escolhe a série que vai prever.
- `juntar_bases`: alinha as séries por data e grava só os dias presentes em todas, em ordem cronológica. É o que produz `dados/Base_Completa.xlsx`.

## Gerar a base

```bash
python ia/Tratamento_Dados.py
```

Baixa dólar e PETR4, trata cada série, calcula a volatilidade e grava
`dados/Base_Completa.xlsx` com as colunas `Data`, `Dolar`, `Ativo` e
`Volatividade do ativo`. Os caminhos são ancorados na raiz do repositório, então
não importa de qual pasta o comando é executado.

Essa é a base única que o Multistep e o SVR consomem, e ela é versionada de
propósito: define os cortes de treino, validação e teste, e o
`modelo_svr_univariado.joblib` foi validado sobre essa janela. Se cada pessoa
regerar a sua, os números deixam de ser comparáveis.

O botão **Atualizar** do painel faz esse mesmo caminho pelo backend
(`backend/services/cotacoes.py`), e ainda retreina o SVR com os hiperparâmetros
já selecionados.

As planilhas ficam em ordem cronológica crescente, com a data mais recente na última linha. A volatilidade é o módulo do retorno logarítmico percentual entre dois fechamentos consecutivos e é atribuída à data do fechamento mais recente. A primeira data não tem valor de volatilidade, pois não existe fechamento anterior. Fins de semana e feriados não são preenchidos artificialmente.

Exemplo:

```python
from ia.tratamento import gerar_planilha_volatilidade_diaria

arquivo = gerar_planilha_volatilidade_diaria("dados/PETR4_tratado.xlsx")
print(arquivo)
```
