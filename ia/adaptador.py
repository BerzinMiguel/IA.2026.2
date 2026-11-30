"""Ponte entre a IA (Multistep + SVR independentes) e o backend.

O backend chama uma função, sempre com o mesmo contrato:

    gerar_recomendacao(historico: dict[str, pd.Series], data_referencia: str) -> dict

Arquitetura (definida pelo grupo em 30/11/2026)
-----------------------------------------------
Multistep e SVR são modelos **independentes**: cada um prevê o fechamento em
t+1 e t+2 a partir da própria série de preços, e o SVR não consome a saída do
Multistep. O sistema roda os dois nas mesmas datas, compara pelo MAE do
conjunto de teste e usa o vencedor para a decisão.

A persistência ("o preço em t+h é o de hoje") viaja junto como critério de
aceite. Hoje ela ganha dos dois modelos, e o campo `bate_persistencia` carrega
esse fato para a tela em vez de escondê-lo.

`previsoes` deixou de ser dólar/bolsa/volatilidade e passou a ser o que a
comparação produz: o real conhecido, a previsão do Multistep e a do SVR. Os
indicadores dólar e volatilidade continuam no banco como cotações observadas,
mas não são mais previstos — nenhum dos dois modelos novos os usa.

Variáveis de ambiente, todas opcionais:

    IA_DIMENSAO           lags usados pelos modelos (12)
    IA_HORIZONTE          passos previstos (2)
    IA_LIMIAR             banda de indiferença da decisão (0.02)
    IA_HORIZONTE_DECISAO  horizonte usado na decisão (0 = o último)
    IA_BASE               caminho da Base_Completa.xlsx
    IA_MODELO_SVR         caminho do modelo_svr_univariado.joblib
    IA_PREVISOES_SVR      caminho do previsoes_svr.csv (avaliação do SVR)

Cache
-----
Comparar exige treinar o Multistep sobre a base inteira, o que custa segundos.
O resultado fica em cache no processo, chaveado pela configuração e pela data
de referência, e só é reaproveitado para datas iguais ou posteriores — o mesmo
cuidado walk-forward de antes: o modelo do dia 10 nunca viu o dia 11.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np
import pandas as pd

from ia import comparacao
from ia.comparacao import MULTISTEP, PERSISTENCIA, SVR
from ia.decisao import classificar_sinal

RAIZ = Path(__file__).resolve().parent.parent
MODELO_SVR_PADRAO = RAIZ / "resultados_svr_univariado" / "modelo_svr_univariado.joblib"
PREVISOES_SVR_PADRAO = RAIZ / "resultados_svr_univariado" / "previsoes_svr.csv"

_CACHE: dict = {"chave": None, "dados": None, "ate": None}
_TRAVA = threading.Lock()


def _opcoes() -> dict:
    """Lê a configuração a cada chamada (facilita testes e troca sem reiniciar)."""
    return {
        "dimensao": int(os.getenv("IA_DIMENSAO", "12")),
        "horizonte": int(os.getenv("IA_HORIZONTE", "2")),
        "limiar": float(os.getenv("IA_LIMIAR", "0.02")),
        "horizonte_decisao": int(os.getenv("IA_HORIZONTE_DECISAO", "0")),
        "base": os.getenv("IA_BASE") or str(comparacao.BASE_COMPLETA),
        "modelo_svr": os.getenv("IA_MODELO_SVR") or str(MODELO_SVR_PADRAO),
        "previsoes_svr": os.getenv("IA_PREVISOES_SVR") or str(PREVISOES_SVR_PADRAO),
    }


def limpar_cache() -> None:
    """Descarta a comparação em memória (usado nos testes e ao trocar de modelo)."""
    with _TRAVA:
        _CACHE.update(chave=None, dados=None, ate=None)


def _carregar_svr(caminho: str):
    """Carrega o SVRUnivariado sem passar por ia.svr.__init__."""
    import importlib.util

    arquivo = RAIZ / "ia" / "svr" / "svr_univariado.py"
    spec = importlib.util.spec_from_file_location("ia_svr_univariado", arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.SVRUnivariado.carregar(caminho)


def _comparar(opcoes: dict, limite: pd.Timestamp) -> dict:
    """Roda os dois modelos até `limite` e devolve métricas e vencedor."""
    base = _base_ate(opcoes, limite)
    multistep = comparacao.previsoes_multistep(
        base, opcoes["dimensao"], opcoes["horizonte"]
    )
    svr = comparacao.previsoes_svr(opcoes["previsoes_svr"])
    svr = svr[svr["data_alvo"] <= limite]
    alinhado = comparacao.alinhar(multistep, svr)
    return {
        "alinhado": alinhado,
        "comparacao": comparacao.comparar(alinhado),
    }


def _base_ate(opcoes: dict, limite: pd.Timestamp) -> pd.DataFrame:
    """Base cortada na data de referência; nunca vem do cache.

    Reaproveitar a base junto com a comparação congelava a janela de previsão:
    o backfill gravava a mesma data-alvo e o mesmo valor para todos os dias.
    """
    base = comparacao.carregar_base(opcoes["base"])
    base = base[base["Data"] <= limite].reset_index(drop=True)
    if base.empty:
        raise ValueError(f"sem dados na base até {limite.date()}")
    return base


def _obter(opcoes: dict, limite: pd.Timestamp) -> dict:
    chave = tuple(sorted(opcoes.items()))
    if (_CACHE["chave"] == chave and _CACHE["dados"] is not None
            and _CACHE["ate"] <= limite):
        return _CACHE["dados"]
    dados = _comparar(opcoes, limite)
    _CACHE.update(chave=chave, dados=dados, ate=limite)
    return dados


def _datas_alvo(origem: pd.Timestamp, horizonte: int) -> list[str]:
    """Próximos dias úteis após a origem. Não considera feriados da B3."""
    datas = pd.bdate_range(origem + pd.Timedelta(days=1), periods=horizonte)
    return [d.date().isoformat() for d in datas]


def gerar_recomendacao(historico: dict[str, pd.Series], data_referencia: str) -> dict:
    opcoes = _opcoes()
    limite = pd.Timestamp(data_referencia).normalize()
    horizonte = opcoes["horizonte"]
    decisao = opcoes["horizonte_decisao"] or horizonte
    if not 1 <= decisao <= horizonte:
        raise ValueError(f"IA_HORIZONTE_DECISAO deve estar entre 1 e {horizonte}")

    with _TRAVA:
        resultado = _obter(opcoes, limite)["comparacao"]
        base = _base_ate(opcoes, limite)
        if decisao not in resultado:
            raise ValueError(f"sem comparação para o horizonte {decisao}")

        serie = base[comparacao.COLUNA_ATIVO].astype(float)
        preco_atual = float(serie.iloc[-1])
        origem = base["Data"].iloc[-1]
        datas = _datas_alvo(origem, horizonte)

        # Previsão futura: o Multistep treinado na base até a origem e o SVR
        # salvo pela Lays, ambos sobre a mesma janela de fechamentos.
        svr_modelo = _carregar_svr(opcoes["modelo_svr"])
        previsto_svr = svr_modelo.prever(serie.tail(svr_modelo.dimension).tolist())
        previsto_ms = _prever_multistep_futuro(base, opcoes["dimensao"], horizonte)

    escolhido = resultado[decisao]["modelo_decisor"]
    previsto = {MULTISTEP: previsto_ms, SVR: previsto_svr}[escolhido]
    valor_final = float(previsto[decisao])
    if not np.isfinite(valor_final) or valor_final <= 0:
        raise ValueError("modelo produziu previsão não positiva ou não finita")

    variacao = (valor_final / preco_atual - 1) * 100
    limiar_pct = opcoes["limiar"] * 100
    sinal = classificar_sinal(variacao, limiar_pct)
    recomendacao = {"alta": "aplicar", "baixa": "retirar"}.get(sinal, "manter")

    metricas = resultado[decisao]["metricas"]
    return {
        "versao_modelo": (f"multistep+svr-indep-d{opcoes['dimensao']}"
                          f"-h{horizonte}-{escolhido}"),
        # Agora são os dois modelos, não os três indicadores.
        "previsoes": {
            MULTISTEP: [{"data": datas[h - 1], "valor": round(float(previsto_ms[h]), 6)}
                        for h in range(1, horizonte + 1)],
            SVR: [{"data": datas[h - 1], "valor": round(float(previsto_svr[h]), 6)}
                  for h in range(1, horizonte + 1)],
        },
        "previsao_final": {"data": datas[decisao - 1], "valor": round(valor_final, 6)},
        "recomendacao": recomendacao,
        "confianca": (round(min(1.0, abs(variacao) / (2 * limiar_pct)), 3)
                      if limiar_pct > 0 else None),
        "entradas": {
            "bolsa_atual": round(preco_atual, 6),
            "variacao_prevista_pct": round(variacao, 3),
            "limiar_pct": round(limiar_pct, 4),
            "horizonte_decisao": decisao,
            "sinal": sinal,
            "modelo_decisor": escolhido,
            "bate_persistencia": resultado[decisao]["bate_persistencia"],
            "observacoes_base": int(len(base)),
            "metricas_modelo": {
                "MAE": metricas[escolhido]["MAE"],
                "RMSE": metricas[escolhido]["RMSE"],
                "MSE": metricas[escolhido]["MSE"],
                "amostras_teste": metricas[escolhido]["amostras"],
                "comparacao": {nome: metricas[nome] for nome in
                               (MULTISTEP, SVR, PERSISTENCIA)},
                "periodo_teste": resultado[decisao]["periodo"],
            },
        },
    }


def _prever_multistep_futuro(base: pd.DataFrame, dimensao: int, horizonte: int) -> dict:
    """Previsão do Multistep para as próximas datas, a partir do .npz salvo.

    O criarModelo() do Ryan treina e grava coeficientes e escala; aqui só
    aplicamos a janela mais recente, sem alterar o código dele.
    """
    from ia.multistep import Multistep

    indice = list(base.columns).index(comparacao.COLUNA_ATIVO) + 1
    modelo = Multistep(Dimensao=dimensao, Horizonte=horizonte, IndiceColuna=indice)
    modelo.criarModelo()
    coefs = modelo.Modelo

    serie = base[comparacao.COLUNA_ATIVO].astype(float).to_numpy()
    dados = np.load(modelo.PastaSaida / "modelo_multistep.npz")
    minimo, maximo = float(dados["minData"]), float(dados["maxData"])

    janela = (serie[-dimensao:] - minimo) / (maximo - minimo)
    # Mesma ordem do shift usado no treino: observação mais recente primeiro.
    entrada = np.r_[janela[::-1], 1.0]
    previsto = entrada @ coefs
    return {h: float(previsto[h - 1] * (maximo - minimo) + minimo)
            for h in range(1, horizonte + 1)}
