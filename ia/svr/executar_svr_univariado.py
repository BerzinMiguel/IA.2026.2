import json
import numpy as np
import pandas as pd

from pathlib import Path
from matplotlib import pyplot as plt

from svr_univariado import SVRUnivariado

def main():

    # ==========================================
    # 1. CAMINHOS DOS ARQUIVOS
    # ==========================================

    raiz = Path(__file__).resolve().parents[2]

    caminhoBase = (

        raiz / "dados" / "Base_Completa.xlsx"

    )

    pasta = raiz / "resultados_svr_univariado"

    pasta.mkdir(
        parents=True,
        exist_ok=True
    )


    # ==========================================
    # 2. CARREGAMENTO DA BASE
    # ==========================================

    base = pd.read_excel(caminhoBase)

    base["Data"] = pd.to_datetime(base["Data"])

    base = base.sort_values(
        "Data"
    ).reset_index(drop=True)


    # ==========================================
    # 3. CRIACAO DO MODELO
    # ==========================================

    modelo = SVRUnivariado(

        dimension=12,

        horizonte=2,

        trainSplit=0.8,

        validSplit=0.1

    )


    # ==========================================
    # 4. TREINAMENTO
    # ==========================================

    metricas = modelo.treinar(base)


    # ==========================================
    # 5. SALVAMENTO DO MODELO
    # ==========================================

    caminhoModelo = (

        pasta / "modelo_svr_univariado.joblib"

    )

    modelo.salvar(caminhoModelo)


    # ==========================================
    # 6. RESULTADOS POR HORIZONTE
    # ==========================================

    todasAvaliacoes = []

    todosParametros = []

    for h in range(1, modelo.horizonte + 1):

        resultado = metricas[h]

        avaliacao = modelo.avaliacoes[h]

        todasAvaliacoes.append(avaliacao)

        todosParametros.append(
            modelo.historico_parametros[h]
        )

        print("\n==============================")

        print("RESULTADOS - t+" + str(h))

        print("==============================")

        print("Melhor C:", resultado["C"])

        print("Melhor gamma:", resultado["gamma"])

        print("Melhor epsilon:", resultado["epsilon"])

        print(

            "MSE validacao normalizado:",

            resultado["MSE_validacao_normalizado"]

        )

        print("\nSVR OTIMIZADO:")

        print(resultado["SVR_otimizado"])

        print("\nSVR PADRAO:")

        print(resultado["SVR_padrao"])

        print("\nPERSISTENCIA:")

        print(resultado["Persistencia"])


        # ======================================
        # 7. GRAFICO DO SVR
        # ======================================

        plt.figure(figsize=(12, 6))

        plt.plot(

            avaliacao["data_alvo"],

            avaliacao["real"],

            label="Valores reais"

        )

        plt.plot(

            avaliacao["data_alvo"],

            avaliacao["SVR_otimizado"],

            label="SVR otimizado"

        )

        plt.plot(

            avaliacao["data_alvo"],

            avaliacao["SVR_padrao"],

            label="SVR sem selecao"

        )

        plt.title(

            "Previsao da Petrobras - SVR t+"

            + str(h)

        )

        plt.xlabel("Data")

        plt.ylabel("Preco do ativo (R$)")

        plt.legend()

        plt.grid()

        plt.tight_layout()

        plt.margins(x=0)

        plt.savefig(
            pasta / f"grafico_svr_t{h}.png",
            dpi=300
        )


        # ======================================
        # 8. COMPARACAO COM PERSISTENCIA
        # ======================================

        plt.figure(figsize=(12, 6))

        plt.plot(

            avaliacao["data_alvo"],

            avaliacao["real"],

            label="Valores reais"

        )

        plt.plot(

            avaliacao["data_alvo"],

            avaliacao["SVR_otimizado"],

            label="SVR otimizado"

        )

        plt.plot(

            avaliacao["data_alvo"],

            avaliacao["Persistencia"],

            label="Persistencia"

        )

        plt.title(

            "SVR e persistencia - t+"

            + str(h)

        )

        plt.xlabel("Data")

        plt.ylabel("Preco do ativo (R$)")

        plt.legend()

        plt.grid()

        plt.tight_layout()

        plt.margins(x=0)

        plt.savefig(
            pasta / f"persistencia_t{h}.png",
            dpi=300
        )


    # ==========================================
    # 9. SALVAMENTO DAS METRICAS
    # ==========================================

    with open(

        pasta / "metricas_svr.json",

        "w",

        encoding="utf-8"

    ) as arquivo:

        json.dump(

            metricas,

            arquivo,

            indent=4,

            ensure_ascii=False,

            allow_nan=False

        )


    # ==========================================
    # 10. SALVAMENTO DAS AVALIACOES
    # ==========================================

    avaliacoes = pd.concat(

        todasAvaliacoes,

        ignore_index=True

    )

    avaliacoes.to_csv(

        pasta / "previsoes_svr.csv",

        index=False

    )

    parametros = pd.concat(

        todosParametros,

        ignore_index=True

    )

    parametros.to_csv(

        pasta / "hiperparametros_svr.csv",

        index=False

    )


    # ==========================================
    # 11. TESTE DO MODELO SALVO
    # ==========================================

    modeloCarregado = SVRUnivariado.carregar(

        caminhoModelo

    )

    historico = base["Ativo"].values.astype(float)

    previsoesOriginais = modelo.prever(historico)

    previsoes = modeloCarregado.prever(historico)

    for h in previsoes:

        assert np.isclose(

            previsoes[h],

            previsoesOriginais[h]

        )

    # Confere a ordem da janela e o alinhamento
    # da previsao com a avaliacao historica.

    for h in range(1, modelo.horizonte + 1):

        avaliacao = modelo.avaliacoes[h]

        for linha in avaliacao.itertuples(index=False):

            historicoOrigem = base.loc[

                base["Data"] <= linha.origem,

                "Ativo"

            ].values

            previsto = modeloCarregado.prever(

                historicoOrigem

            )[h]

            assert np.isclose(

                previsto,

                linha.SVR_otimizado

            )

    print("\nTestes de salvamento e alinhamento: OK")


    # ==========================================
    # 12. PREVISOES APOS O FIM DA BASE
    # ==========================================

    print("\n========== PREVISAO FUTURA ==========")

    print(

        "Ultima data conhecida:",

        base["Data"].iloc[-1]

    )

    print(

        "Ultimo preco conhecido:",

        historico[-1]

    )

    for h, valor in previsoes.items():

        print(

            f"Previsao t+{h}: R$ {valor:.4f}"

        )

    with open(

        pasta / "previsoes_futuras.json",

        "w",

        encoding="utf-8"

    ) as arquivo:

        json.dump(

            {

                "data_origem": base["Data"].iloc[-1].strftime(
                    "%Y-%m-%d"
                ),

                "previsoes": [

                    {

                        "horizonte": h,

                        "preco_previsto": valor

                    }

                    for h, valor in previsoes.items()

                ],

                "aviso": "Demonstracao academica."

            },

            arquivo,

            indent=4

        )

    print("\nArquivos salvos em:", pasta)

    plt.show()


if __name__ == "__main__":

    main()
