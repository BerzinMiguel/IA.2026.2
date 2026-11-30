"""Etapa 5: roda Multistep e SVR nas mesmas datas e compara os resultados.

Os dois modelos são independentes (cada um prevê t+1 e t+2 a partir da própria
série de fechamentos) e cobrem a mesma janela de teste. Esta camada só faz a
ponte: alinha as previsões por `(origem, horizonte)`, calcula as métricas na
escala original e escolhe quem decide.

Por que a persistência entra junto: ela é o modelo trivial ("o preço em t+h é o
de hoje") e serve de critério de aceite. Sem ela, "o melhor dos dois" pode ser
pior que não fazer nada, e a tela daria a impressão contrária.

A seleção do modelo que decide usa o MAE do conjunto de teste, por horizonte.
MAE e não MSE porque está na unidade do preço e é menos dominado por outliers,
o que importa numa série com dias de choque como a da PETR4.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
BASE_COMPLETA = RAIZ / "dados" / "Base_Completa.xlsx"
COLUNA_ATIVO = "Ativo"

class SemSobreposicao(ValueError):
    """As janelas de teste dos dois modelos nao se cruzam."""


MULTISTEP = "multistep"
SVR = "svr"
PERSISTENCIA = "persistencia"


def carregar_base(caminho=None) -> pd.DataFrame:
    """Lê a Base_Completa já alinhada por `juntar_bases`."""
    dados = pd.read_excel(Path(caminho or BASE_COMPLETA))
    dados["Data"] = pd.to_datetime(dados["Data"], errors="coerce")
    if dados["Data"].isna().any():
        raise ValueError("A base contém datas inválidas.")
    if dados["Data"].duplicated().any():
        raise ValueError("A base contém datas duplicadas.")
    return dados.sort_values("Data").reset_index(drop=True)


def erros(real, previsto) -> dict:
    """MSE, RMSE e MAE na escala original, como o grupo combinou."""
    real = np.asarray(real, dtype=float)
    previsto = np.asarray(previsto, dtype=float)
    if real.shape != previsto.shape:
        raise ValueError("Séries de tamanhos diferentes.")
    if real.size == 0:
        raise ValueError("Sem amostras para avaliar.")
    mse = float(np.mean((real - previsto) ** 2))
    return {
        "MSE": mse,
        "RMSE": float(np.sqrt(mse)),
        "MAE": float(np.mean(np.abs(real - previsto))),
        "amostras": int(real.size),
    }


def previsoes_multistep(base: pd.DataFrame, dimensao: int, horizonte: int,
                        train_split=0.80, valid_split=0.10) -> pd.DataFrame:
    """Previsões do Multistep no conjunto de teste, com origem e data-alvo.

    Reproduz os cortes de `Multistep.criarModelo` para saber a que origem cada
    linha corresponde. O modelo do Ryan devolve só a matriz de previsões, sem
    as datas; sem esse alinhamento não dá para comparar com o SVR.
    """
    from ia.multistep import Multistep

    indice_coluna = list(base.columns).index(COLUNA_ATIVO) + 1  # 1-based
    modelo = Multistep(
        Dimensao=dimensao, Horizonte=horizonte,
        TamanhoDoTreinamento=train_split, TamanhoDaValidacao=valid_split,
        TamanhoDoTeste=round(1 - train_split - valid_split, 10),
        IndiceColuna=indice_coluna,
    )
    previsto = np.asarray(modelo.criarModelo(), dtype=float)

    total = len(base)
    train_size = int(np.floor(train_split * total))
    valid_size = int(np.floor(valid_split * total))
    # X começa em `dimensao`; o teste começa em `testStart` dentro de X.
    primeira_origem = dimensao + (train_size + valid_size - dimensao - 1)

    linhas = []
    for i in range(len(previsto)):
        idx_origem = primeira_origem + i
        for h in range(1, horizonte + 1):
            idx_alvo = idx_origem + h
            if idx_alvo >= total:
                continue
            linhas.append({
                "origem": base["Data"].iloc[idx_origem],
                "data_alvo": base["Data"].iloc[idx_alvo],
                "horizonte": h,
                "real": float(base[COLUNA_ATIVO].iloc[idx_alvo]),
                "preco_origem": float(base[COLUNA_ATIVO].iloc[idx_origem]),
                MULTISTEP: float(previsto[i, h - 1]),
            })
    if not linhas:
        raise ValueError("O Multistep não produziu previsões de teste.")
    return pd.DataFrame(linhas)


def previsoes_svr(caminho_csv) -> pd.DataFrame:
    """Previsões já geradas pelo SVR univariado (executar_svr_univariado.py)."""
    dados = pd.read_csv(Path(caminho_csv))
    faltando = {"origem", "data_alvo", "horizonte", "real", "SVR_otimizado"} - set(dados.columns)
    if faltando:
        raise ValueError(f"previsoes_svr.csv sem colunas: {sorted(faltando)}")
    dados["origem"] = pd.to_datetime(dados["origem"])
    dados["data_alvo"] = pd.to_datetime(dados["data_alvo"])
    return dados.rename(columns={"SVR_otimizado": SVR})[
        ["origem", "data_alvo", "horizonte", "real", SVR]
    ]


def alinhar(multistep: pd.DataFrame, svr: pd.DataFrame) -> pd.DataFrame:
    """Interseção por (origem, horizonte): só datas que os dois previram.

    Sem isso a comparação é inválida — foi o problema que apareceu ao comparar
    splits diferentes: MAE menor pode significar só um recorte mais fácil.
    """
    juntos = multistep.merge(
        svr, on=["origem", "data_alvo", "horizonte"], suffixes=("", "_svr")
    )
    if juntos.empty:
        # Acontece ao cortar a base: o teste do Multistep é proporcional
        # (80/10/10) e desloca, enquanto o CSV do SVR cobre uma janela fixa.
        raise SemSobreposicao(
            "Multistep e SVR não têm datas em comum. O teste do Multistep vai de "
            f"{multistep['origem'].min().date()} a {multistep['origem'].max().date()} "
            f"e o do SVR de {svr['origem'].min().date()} a {svr['origem'].max().date()}; "
            "regere previsoes_svr.csv para a mesma base."
        )
    divergencia = (juntos["real"] - juntos["real_svr"]).abs().max()
    if divergencia > 1e-6:
        raise ValueError(
            f"O valor real diverge entre os dois modelos (máx {divergencia:.6f}); "
            "provavelmente foram gerados sobre bases diferentes."
        )
    juntos = juntos.drop(columns=["real_svr"])
    juntos[PERSISTENCIA] = juntos["preco_origem"]
    return juntos.sort_values(["horizonte", "origem"]).reset_index(drop=True)


def comparar(alinhado: pd.DataFrame) -> dict:
    """Métricas por horizonte e quem vence no MAE do teste."""
    resultado = {}
    for h, grupo in alinhado.groupby("horizonte"):
        metricas = {
            nome: erros(grupo["real"], grupo[nome])
            for nome in (MULTISTEP, SVR, PERSISTENCIA)
        }
        candidatos = (MULTISTEP, SVR)
        vencedor = min(candidatos, key=lambda n: metricas[n]["MAE"])
        resultado[int(h)] = {
            "metricas": metricas,
            "modelo_decisor": vencedor,
            # Honestidade na tela: o vencedor pode perder do trivial.
            "bate_persistencia": metricas[vencedor]["MAE"] < metricas[PERSISTENCIA]["MAE"],
            "periodo": {
                "primeira_origem": grupo["origem"].min().date().isoformat(),
                "ultima_origem": grupo["origem"].max().date().isoformat(),
            },
        }
    return resultado
