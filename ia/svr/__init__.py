"""SVR univariado (modelo do professor).

O modelo antigo (ia/svr/modelo.py e ia/svr/integracao.py), que consumia as
previsões multistep de dólar e volatilidade, foi removido: a arquitetura
atual usa Multistep e SVR como modelos independentes, comparados em
ia/comparacao.py.

`svr_univariado.py` não é importado aqui de propósito — ele é carregado por
caminho em ia/adaptador.py, para que importar o pacote não exija matplotlib.
"""
