"""Busca cotações novas nas fontes e carrega no banco.

É o mesmo caminho de `scripts/baixar_dados.py` + `scripts/importar_dados.py`,
exposto para o botão Atualizar do front poder puxar pregões novos em vez de
só reprocessar o que já está no banco.

Fontes: PTAX de venda pela API de séries do Banco Central, e o fechamento
diário da ação pelo endpoint de cotações do Yahoo. A volatilidade é derivada
dos fechamentos da ação, não baixada.

Atenção: isto **reescreve as planilhas de `dados/`**, que são versionadas no
repositório. É o comportamento do script original (é assim que a base do
projeto é atualizada), mas significa que sincronizar deixa o repositório sujo.
Nenhum valor histórico muda; a atualização apenas acrescenta os pregões novos.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from ia.Tratamento_Dados import (ImportadorAcaoB3, ImportadorBancoCentral,
                                 TratadorDados,
                                 gerar_planilha_volatilidade_diaria,
                                 juntar_bases)

import pandas as pd

from ..config import Config
from .dados import datas_disponiveis, importar_planilhas

MODELO_SVR = (Path(__file__).resolve().parents[2]
              / "resultados_svr_univariado" / "modelo_svr_univariado.joblib")
TICKER_PADRAO = "PETR4.SA"
# None = todo o historico disponivel, igual ao bloco __main__ de
# ia/Tratamento_Dados.py. Com uma data fixa aqui o botao Atualizar encolhia a
# Base_Completa (6691 -> 1720 registros), descartando 20 anos de serie e
# mudando os cortes de treino/teste dos dois modelos.
INICIO_PADRAO = None


class FalhaAoSincronizar(RuntimeError):
    """As fontes externas não responderam ou devolveram série inutilizável."""


def retreinar_svr(base_completa: str | Path, destino: str | Path | None = None) -> dict:
    """Retreina os dois SVR com os hiperparametros ja selecionados.

    Usa `SVRUnivariado.retreinar`, que faz apenas dois treinamentos (um por
    horizonte) em vez da busca de 240 combinacoes. Isso importa porque a faixa
    de normalizacao do modelo salvo envelhece: o artefato de 27/11 tinha
    maxData=52,51 enquanto a base ja alcancava 59,68, e o SVR com kernel RBF
    nao extrapola alem da faixa vista no treino.

    O modelo retreinado usa toda a serie conhecida, entao NAO serve para medir
    desempenho historico. A comparacao em ia/comparacao.py continua lendo o
    previsoes_svr.csv da avaliacao original, sem vazamento.
    """
    import importlib.util

    base = pd.read_excel(Path(base_completa))
    arquivo = Path(__file__).resolve().parents[2] / "ia" / "svr" / "svr_univariado.py"
    spec = importlib.util.spec_from_file_location("ia_svr_univariado", arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    modelo = modulo.SVRUnivariado(dimension=12, horizonte=2)
    modelo.retreinar(base)
    destino = Path(destino or MODELO_SVR)
    modelo.salvar(destino)
    return {
        "artefato": str(destino),
        "observacoes": int(len(base)),
        "faixa_normalizacao": [float(modelo.minData), float(modelo.maxData)],
    }


def sincronizar(conn, *, inicio: str | None = INICIO_PADRAO, fim: str | None = None,
                ticker: str = TICKER_PADRAO, pasta: str | Path | None = None,
                retreinar: bool = True) -> dict:
    """Baixa, trata e importa as três séries. Devolve o que mudou.

    A contagem de pregões novos é feita contra o banco antes da importação,
    para o front poder dizer se havia mesmo algo a buscar.
    """
    pasta = Path(pasta or Config.DATA_DIR)
    inicio_d = date.fromisoformat(inicio) if inicio else None
    fim_d = date.fromisoformat(fim) if fim else date.today()
    if inicio_d and inicio_d > fim_d:
        raise ValueError("A data inicial não pode ser posterior à final.")

    antes = datas_disponiveis(conn)
    ultima_antes = antes[-1] if antes else None

    tratador = TratadorDados(pasta)
    planilhas = {}
    for importador in (ImportadorBancoCentral(ativo="Dolar", pasta=pasta),
                       ImportadorAcaoB3(ticker, ativo="Petrobras", pasta=pasta)):
        try:
            bruta = importador.importar_dados(inicio_d, fim_d)
            planilhas[importador.ativo] = tratador.tratar_dados(bruta)
        except Exception as erro:  # rede, formato inesperado, série vazia
            raise FalhaAoSincronizar(
                f"não foi possível baixar {importador.ativo}: {erro}"
            ) from erro

    volatilidade = gerar_planilha_volatilidade_diaria(
        planilhas["Petrobras"], pasta / "volatilidade.xlsx"
    )
    importar_planilhas(conn, planilhas["Dolar"], planilhas["Petrobras"], volatilidade)
    conn.commit()

    # Base_Completa.xlsx e a entrada dos dois modelos (Multistep e SVR), entao
    # tem de acompanhar as cotacoes novas; sem isso a IA roda sobre dados velhos.
    base_completa = juntar_bases(
        {
            "Dolar": (planilhas["Dolar"], "Valor"),
            "Ativo": (planilhas["Petrobras"], "Valor"),
            "Volatividade do ativo": (volatilidade, "Volatilidade_Diaria"),
        },
        destino=pasta / "Base_Completa.xlsx",
        pasta_tratados=pasta / "tratados_auxiliares",
    )

    retreino = retreinar_svr(base_completa) if retreinar else None

    depois = datas_disponiveis(conn)
    novas = [d for d in depois if ultima_antes is None or d > ultima_antes]
    return {
        "retreino_svr": retreino,
        "base_completa": str(base_completa),
        "ultima_data_antes": ultima_antes,
        "ultima_data": depois[-1] if depois else None,
        "pregoes_novos": len(novas),
        "datas_novas": novas[-10:],
        "ticker": ticker,
    }
