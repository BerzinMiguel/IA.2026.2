from pathlib import Path

import numpy as np
import pandas as pd

from svr_univariado import SVRUnivariado


raiz = Path(__file__).resolve().parents[2]

base = pd.read_excel(
    raiz / "dados" / "Base_Completa.xlsx"
)

base = base.sort_values("Data").reset_index(drop=True)

modelo = SVRUnivariado(
    dimension=12,
    horizonte=2
)

modelo.retreinar(base)

historico = base["Ativo"].values.astype(float)

previsoes = modelo.prever(historico)

assert set(previsoes) == {1, 2}
assert np.isfinite(list(previsoes.values())).all()

# Salvar separadamente do modelo experimental
pasta = raiz / "resultados_svr_atualizado"

pasta.mkdir(parents=True, exist_ok=True)

caminho = pasta / "modelo_svr_atualizado.joblib"

modelo.salvar(caminho)

modelo_carregado = SVRUnivariado.carregar(caminho)

previsoes_carregadas = modelo_carregado.prever(historico)

for h in [1, 2]:

    assert np.isclose(
        previsoes[h],
        previsoes_carregadas[h]
    )

print("\nRetreinamento concluido!")
print("Ultima data:", base["Data"].iloc[-1])
print("Previsao t+1:", previsoes[1])
print("Previsao t+2:", previsoes[2])
print("Testes de salvamento e carregamento: OK")