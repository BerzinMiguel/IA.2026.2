"""Testes da ponte IA -> backend (ia/adaptador.py), com os modelos reais.

A arquitetura atual usa Multistep e SVR independentes sobre a
Base_Completa.xlsx, comparados em ia/comparacao.py. O adaptador lê a base
direto, então os testes montam uma base sintética pequena em disco e apontam
IA_BASE para ela, em vez de passar séries pelo `historico`.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.services.ia import validar_saida  # noqa: E402
from ia import adaptador  # noqa: E402
from ia.comparacao import MULTISTEP, PERSISTENCIA, SVR  # noqa: E402

DIMENSAO, HORIZONTE = 12, 2


def base_sintetica(n=400):
    """Série suave e crescente: previsível o bastante para o treino convergir."""
    datas = pd.bdate_range("2024-01-01", periods=n)
    t = np.arange(n)
    ativo = 30 + t * 0.01 + np.cos(t / 9) * 0.4
    return pd.DataFrame({
        "Data": datas,
        "Dolar": 5 + t * 0.0005 + np.sin(t / 5) * 0.02,
        "Ativo": ativo,
        "Volatividade do ativo": np.r_[0.0, np.abs(np.diff(np.log(ativo))) * 100],
    })


def previsoes_svr_falsas(base, erro=0.05):
    """CSV no formato de resultados_svr_univariado/previsoes_svr.csv.

    Cobre a mesma janela que o Multistep usará no teste, para o alinhamento
    por (origem, data_alvo, horizonte) encontrar pares.
    """
    total = len(base)
    inicio = int(np.floor(0.8 * total)) + int(np.floor(0.1 * total)) - 1
    linhas = []
    for i in range(inicio, total - HORIZONTE):
        for h in range(1, HORIZONTE + 1):
            real = float(base["Ativo"].iloc[i + h])
            linhas.append({
                "origem": base["Data"].iloc[i].date().isoformat(),
                "data_alvo": base["Data"].iloc[i + h].date().isoformat(),
                "horizonte": h,
                "real": real,
                "SVR_otimizado": real + erro,
                "Persistencia": float(base["Ativo"].iloc[i]),
            })
    return pd.DataFrame(linhas)


class SVRFalso:
    """Dublê de SVRUnivariado: mesma interface usada pelo adaptador."""

    dimension = DIMENSAO

    def prever(self, historico):
        ultimo = float(historico[-1])
        return {h: ultimo + 0.1 * h for h in range(1, HORIZONTE + 1)}


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    base = base_sintetica()
    caminho_base = tmp_path / "Base_Completa.xlsx"
    base.to_excel(caminho_base, index=False)
    caminho_csv = tmp_path / "previsoes_svr.csv"
    previsoes_svr_falsas(base).to_csv(caminho_csv, index=False)

    monkeypatch.setenv("IA_BASE", str(caminho_base))
    monkeypatch.setenv("IA_PREVISOES_SVR", str(caminho_csv))
    monkeypatch.setenv("IA_DIMENSAO", str(DIMENSAO))
    monkeypatch.setenv("IA_HORIZONTE", str(HORIZONTE))
    monkeypatch.setattr(adaptador, "_carregar_svr", lambda caminho: SVRFalso())
    # O Multistep do Ryan grava modelo_multistep.npz na pasta de saída.
    monkeypatch.chdir(tmp_path)
    adaptador.limpar_cache()
    yield base
    adaptador.limpar_cache()


def referencia(base, posicao=-1):
    return base["Data"].iloc[posicao].date().isoformat()


def test_saida_respeita_o_contrato_do_backend(ambiente):
    saida = validar_saida(adaptador.gerar_recomendacao({}, referencia(ambiente)))
    assert saida["recomendacao"] in ("aplicar", "manter", "retirar")
    assert set(saida["previsoes"]) == {MULTISTEP, SVR}
    for serie in saida["previsoes"].values():
        assert len(serie) == HORIZONTE
        for ponto in serie:
            assert ponto["data"] and np.isfinite(ponto["valor"])
    assert 0 <= saida["confianca"] <= 1
    json.dumps(saida)  # precisa ser serializável para o backend gravar


def test_previsoes_trazem_os_dois_modelos_e_a_comparacao(ambiente):
    entradas = adaptador.gerar_recomendacao({}, referencia(ambiente))["entradas"]
    comparacao = entradas["metricas_modelo"]["comparacao"]
    assert set(comparacao) == {MULTISTEP, SVR, PERSISTENCIA}
    for metricas in comparacao.values():
        assert {"MAE", "RMSE", "MSE", "amostras"} <= set(metricas)
    assert entradas["modelo_decisor"] in (MULTISTEP, SVR)
    assert isinstance(entradas["bate_persistencia"], bool)


def test_decisor_e_o_de_menor_mae(ambiente):
    entradas = adaptador.gerar_recomendacao({}, referencia(ambiente))["entradas"]
    comparacao = entradas["metricas_modelo"]["comparacao"]
    esperado = min((MULTISTEP, SVR), key=lambda n: comparacao[n]["MAE"])
    assert entradas["modelo_decisor"] == esperado


def test_nao_usa_dados_posteriores_a_data_referencia(ambiente, tmp_path):
    """Walk-forward: cortar a base no meio tem de mudar o que a IA enxerga.

    Cortar desloca a janela de teste do Multistep (80/10/10 e proporcional),
    entao o CSV do SVR precisa ser regerado para a base cortada - e o
    adaptador exige exatamente isso, com SemSobreposicao.
    """
    corte = referencia(ambiente, -40)
    cortada = ambiente.iloc[:-39].reset_index(drop=True)
    previsoes_svr_falsas(cortada).to_csv(tmp_path / "previsoes_svr.csv", index=False)
    adaptador.limpar_cache()
    saida = adaptador.gerar_recomendacao({}, corte)
    assert saida["previsao_final"]["data"] > corte
    atual = saida["entradas"]["bolsa_atual"]
    esperado = float(ambiente["Ativo"].iloc[-40])
    assert atual == pytest.approx(esperado, abs=1e-6)
    assert saida["entradas"]["observacoes_base"] == len(ambiente) - 39


def test_horizonte_de_decisao_configuravel(ambiente, monkeypatch):
    monkeypatch.setenv("IA_HORIZONTE_DECISAO", "1")
    adaptador.limpar_cache()
    saida = adaptador.gerar_recomendacao({}, referencia(ambiente))
    assert saida["entradas"]["horizonte_decisao"] == 1
    assert saida["previsao_final"]["data"] == saida["previsoes"][SVR][0]["data"]


def test_horizonte_de_decisao_invalido(ambiente, monkeypatch):
    monkeypatch.setenv("IA_HORIZONTE_DECISAO", "9")
    adaptador.limpar_cache()
    with pytest.raises(ValueError):
        adaptador.gerar_recomendacao({}, referencia(ambiente))


def test_base_sem_dados_ate_a_referencia(ambiente):
    with pytest.raises(ValueError):
        adaptador.gerar_recomendacao({}, "1999-01-04")


def test_recomendacao_segue_o_limiar(ambiente, monkeypatch):
    """Limiar enorme: tudo vira manter, porque nada supera a banda."""
    monkeypatch.setenv("IA_LIMIAR", "5")
    adaptador.limpar_cache()
    saida = adaptador.gerar_recomendacao({}, referencia(ambiente))
    assert saida["recomendacao"] == "manter"
    assert saida["entradas"]["sinal"] == "sem_sinal"


def test_cache_nao_congela_a_janela_de_previsao(ambiente, tmp_path):
    """Duas datas seguidas têm de gerar alvos e preços diferentes.

    O cache guarda a comparação (treino caro), mas a base da previsão é relida
    a cada chamada. Reaproveitá-la fazia o backfill gravar a mesma data-alvo e
    o mesmo valor para todos os dias.
    """
    previsoes_svr_falsas(ambiente).to_csv(tmp_path / "previsoes_svr.csv", index=False)
    adaptador.limpar_cache()

    primeira = adaptador.gerar_recomendacao({}, referencia(ambiente, -2))
    segunda = adaptador.gerar_recomendacao({}, referencia(ambiente, -1))

    assert primeira["previsao_final"]["data"] != segunda["previsao_final"]["data"]
    assert (primeira["entradas"]["bolsa_atual"]
            != segunda["entradas"]["bolsa_atual"])
    assert (primeira["entradas"]["observacoes_base"] + 1
            == segunda["entradas"]["observacoes_base"])
