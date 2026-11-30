"""Camada de inteligência do projeto.

- `ia.Tratamento_Dados`  coleta, tratamento e junção das séries (Ryan)
- `ia.multistep`   previsão multistep por mínimos quadrados (Ryan)
- `ia.svr`         SVR univariado, treino e previsão (Lays)
- `ia.comparacao`  alinha os dois modelos e compara com a persistência
- `ia.decisao`     classificação com a posição do usuário
- `ia.adaptador`   ponte com o backend: `gerar_recomendacao` (Miguel)
- `ia.exemplo`     modelo mínimo do contrato, para consulta

Nada é importado aqui para manter o custo de `import ia` baixo e evitar
depender de scikit-learn quando só o tratamento de dados é usado.
"""
