import numpy as np
import pandas as pd
import joblib

from pathlib import Path
from sklearn.svm import SVR
from sklearn.metrics import mean_squared_error as mse
from sklearn.metrics import mean_absolute_error as mae


class SVRUnivariado:

    def __init__(
        self,
        dimension=12,
        horizonte=2,
        trainSplit=0.8,
        validSplit=0.1
    ):

        self.dimension = dimension
        self.horizonte = horizonte

        self.trainSplit = trainSplit
        self.validSplit = validSplit

        self.modelos = {}

        self.metricas = {}

        self.avaliacoes = {}

        self.historico_parametros = {}

        self.minData = None
        self.maxData = None

        self.treinado = False


    def treinar(self, base):

        # ======================================
        # 1. PREPARACAO DA BASE
        # ======================================

        self.treinado = False

        self.modelos = {}
        self.metricas = {}
        self.avaliacoes = {}
        self.historico_parametros = {}

        base = base.copy()

        base["Data"] = pd.to_datetime(base["Data"])

        base = base.sort_values(
            "Data"
        ).reset_index(drop=True)

        if base["Data"].isna().any():
            raise ValueError("Existem datas invalidas.")

        if base["Data"].duplicated().any():
            raise ValueError("Existem datas duplicadas.")

        dataset = base["Ativo"].values.astype(float)

        if not np.isfinite(dataset).all():
            raise ValueError("Existem valores invalidos.")

        if self.dimension < 1 or self.horizonte < 1:
            raise ValueError("Dimensao e horizonte invalidos.")

        if not (
            0 < self.trainSplit < 1
            and 0 < self.validSplit < 1
            and self.trainSplit + self.validSplit < 1
        ):
            raise ValueError("Divisao da base invalida.")

        trainSize = int(
            np.floor(self.trainSplit * len(dataset))
        )

        validSize = int(
            np.floor(self.validSplit * len(dataset))
        )

        testStart = trainSize + validSize

        if (
            trainSize < self.dimension + self.horizonte
            or validSize < self.horizonte
            or len(dataset) - testStart < self.horizonte
        ):
            raise ValueError("Base insuficiente.")

        print("\n========== BASE DE DADOS ==========")

        print("Quantidade de registros:", len(dataset))

        print("Treinamento:", trainSize)

        print("Validacao:", validSize)

        print("Teste:", len(dataset) - testStart)


        # ======================================
        # 2. NORMALIZACAO MIN-MAX
        # ======================================

        self.maxData = np.max(
            dataset[0:trainSize]
        )

        self.minData = np.min(
            dataset[0:trainSize]
        )

        if self.maxData == self.minData:

            raise ValueError(
                "O intervalo de normalizacao e zero."
            )

        ndataset = (
            (dataset - self.minData)
            / (self.maxData - self.minData)
        )

        datasetSeries = pd.Series(ndataset)


        # ======================================
        # 3. HIPERPARAMETROS
        # ======================================

        g = (10.0)**np.arange(-5, 3, 1)

        e = (10.0)**np.arange(-4, -1, 1)

        c = (10.0)**np.arange(-2, 3, 1)

        total = len(g) * len(e) * len(c)


        # ======================================
        # 4. TREINAMENTO POR HORIZONTE
        # ======================================

        for h in range(1, self.horizonte + 1):

            print("\n==============================")

            print("HORIZONTE t+" + str(h))

            print("==============================")


            # ==================================
            # 5. JANELA TEMPORAL
            # ==================================

            datasetShifted = pd.concat(

                [
                    datasetSeries.shift(i)

                    for i in range(
                        self.dimension + h
                    )
                ],

                axis=1

            )

            # Coluna zero: valor que sera previsto.
            #
            # t+1: entradas com atrasos 1 a 12.
            #
            # t+2: entradas com atrasos 2 a 13.

            inicio = self.dimension + h - 1


            # ==================================
            # 6. DIVISAO CRONOLOGICA
            # ==================================

            train = datasetShifted.iloc[
                inicio:trainSize,
                h:h + self.dimension
            ].values

            trainTarget = datasetShifted.iloc[
                inicio:trainSize,
                0
            ].values

            # A primeira origem da validacao
            # nao pode anteceder o fim do treino.

            validStart = trainSize + h - 1

            valid = datasetShifted.iloc[
                validStart:testStart,
                h:h + self.dimension
            ].values

            validTarget = datasetShifted.iloc[
                validStart:testStart,
                0
            ].values

            # Usa as mesmas origens de teste
            # para todos os horizontes.

            testFirst = testStart + h - 1

            testEnd = (
                len(dataset)
                - self.horizonte
                + h
            )

            test = datasetShifted.iloc[
                testFirst:testEnd,
                h:h + self.dimension
            ].values

            testTarget = datasetShifted.iloc[
                testFirst:testEnd,
                0
            ].values

            print("Treinamento:", train.shape)

            print("Validacao:", valid.shape)

            print("Teste:", test.shape)


            # ==================================
            # 7. SELECAO DOS HIPERPARAMETROS
            # ==================================

            bestValue = float("inf")

            bestSVR = None

            contador = 0

            historico = []

            for i in g:

                for j in e:

                    for k in c:

                        mySVR = SVR(

                            C=k,

                            gamma=i,

                            epsilon=j

                        )

                        mySVR.fit(
                            train,
                            trainTarget
                        )

                        predVals = mySVR.predict(
                            valid
                        )

                        erro = mse(
                            predVals,
                            validTarget
                        )

                        historico.append({

                            "horizonte": h,

                            "gamma": i,

                            "epsilon": j,

                            "C": k,

                            "MSE_validacao": erro

                        })

                        if erro < bestValue:

                            bestValue = erro

                            bestSVR = mySVR

                        contador += 1

                        print(

                            "Horizonte t+" + str(h),

                            "- Modelo",

                            contador,

                            "de",

                            total

                        )


            # ==================================
            # 8. TESTE DO SVR OTIMIZADO
            # ==================================

            predTest = bestSVR.predict(test)


            # ==================================
            # 9. SVR SEM OTIMIZACAO
            # ==================================

            SVR_no_Selection = SVR()

            SVR_no_Selection.fit(
                train,
                trainTarget
            )

            predTestNoSelection = (
                SVR_no_Selection.predict(test)
            )


            # ==================================
            # 10. DESNORMALIZACAO
            # ==================================

            testReal = self.desnormalizar(
                testTarget
            )

            predReal = self.desnormalizar(
                predTest
            )

            predRealNoSelection = (
                self.desnormalizar(
                    predTestNoSelection
                )
            )


            # ==================================
            # 11. BASELINE DE PERSISTENCIA
            # ==================================

            indicesAlvo = np.arange(
                testFirst,
                testEnd
            )

            indicesOrigem = indicesAlvo - h

            persistencia = dataset[indicesOrigem]


            # ==================================
            # 12. METRICAS
            # ==================================

            self.metricas[h] = {

                "C": float(bestSVR.C),

                "gamma": float(bestSVR.gamma),

                "epsilon": float(bestSVR.epsilon),

                "MSE_validacao_normalizado": float(
                    bestValue
                ),

                "MSE_teste_normalizado": float(
                    mse(testTarget, predTest)
                ),

                "SVR_otimizado": self.calcular_erros(
                    testReal,
                    predReal
                ),

                "SVR_padrao": self.calcular_erros(
                    testReal,
                    predRealNoSelection
                ),

                "Persistencia": self.calcular_erros(
                    testReal,
                    persistencia
                )

            }


            # ==================================
            # 13. ARMAZENAMENTO DOS RESULTADOS
            # ==================================

            self.modelos[h] = bestSVR

            self.historico_parametros[h] = (
                pd.DataFrame(historico)
            )

            self.avaliacoes[h] = pd.DataFrame({

                "origem": base["Data"].iloc[
                    indicesOrigem
                ].values,

                "data_alvo": base["Data"].iloc[
                    indicesAlvo
                ].values,

                "horizonte": h,

                "real": testReal,

                "SVR_otimizado": predReal,

                "SVR_padrao": predRealNoSelection,

                "Persistencia": persistencia

            })


        self.treinado = True

        return self.metricas


    # ==========================================
    # 14. DESNORMALIZACAO
    # ==========================================

    def desnormalizar(self, valores):

        return (

            valores * (self.maxData - self.minData)

            + self.minData

        )


    # ==========================================
    # 15. CALCULO DOS ERROS
    # ==========================================

    @staticmethod
    def calcular_erros(real, previsto):

        erroMSE = mse(real, previsto)

        return {

            "MSE": float(erroMSE),

            "RMSE": float(np.sqrt(erroMSE)),

            "MAE": float(mae(real, previsto))

        }


    def retreinar(self, base):
        """Atualiza os dois modelos com todo o historico conhecido.

        Uso operacional; nao utilizar para avaliar o teste historico.
        """
        if self.dimension != 12 or self.horizonte != 2:
            raise ValueError("Configuracao esperada: janela 12 e horizonte 2.")

        base = base.copy()
        base["Data"] = pd.to_datetime(base["Data"])
        base = base.sort_values("Data").reset_index(drop=True)
        if base["Data"].isna().any() or base["Data"].duplicated().any():
            raise ValueError("Datas invalidas ou duplicadas.")
        dataset = base["Ativo"].values.astype(float)
        if not np.isfinite(dataset).all():
            raise ValueError("Existem valores invalidos na base.")
        if len(dataset) < self.dimension + self.horizonte + 1:
            raise ValueError("Historico insuficiente.")

        parametros = {
            1: {"C": 100.0, "gamma": 0.01, "epsilon": 0.01},
            2: {"C": 10.0, "gamma": 0.01, "epsilon": 0.01}
        }
        minData = float(np.min(dataset))
        maxData = float(np.max(dataset))
        if maxData == minData:
            raise ValueError("O intervalo de normalizacao e zero.")
        datasetSeries = pd.Series((dataset - minData) / (maxData - minData))
        novos_modelos = {}

        for h in (1, 2):
            datasetShifted = pd.concat(
                [datasetSeries.shift(i) for i in range(self.dimension + h)],
                axis=1
            )
            inicio = self.dimension + h - 1
            X = datasetShifted.iloc[inicio:, h:h + self.dimension].values
            Y = datasetShifted.iloc[inicio:, 0].values
            modelo = SVR(kernel="rbf", **parametros[h])
            print(f"Retreinando SVR t+{h}...")
            modelo.fit(X, Y)
            novos_modelos[h] = modelo
            print(f"SVR t+{h} atualizado!")

        self.modelos = novos_modelos
        self.minData = minData
        self.maxData = maxData
        self.metricas = {}
        self.avaliacoes = {}
        self.historico_parametros = {}
        self.treinado = True
        return self


    # ==========================================
    # 16. PREVISAO FUTURA
    # ==========================================

    
    
    def prever(self, historico):

        if not self.treinado:

            raise RuntimeError(
                "O modelo ainda nao foi treinado."
            )

        historico = np.asarray(
            historico,
            dtype=float
        )

        if historico.ndim != 1:

            raise ValueError(
                "Informe um vetor de precos."
            )

        if len(historico) < self.dimension:

            raise ValueError(
                "Historico insuficiente."
            )

        if not np.isfinite(historico).all():

            raise ValueError(
                "Historico possui valores invalidos."
            )

        # Ultimas observacoes conhecidas
        janela = historico[-self.dimension:]

        # Normalizacao com os limites do treino
        janela = (

            (janela - self.minData)

            / (self.maxData - self.minData)

        )

        # Mesma ordem utilizada pelo shift:
        # observacao mais recente primeiro.
        janela = janela[::-1].reshape(1, -1)

        previsoes = {}

        for h in range(1, self.horizonte + 1):

            previsto = self.modelos[h].predict(
                janela
            )[0]

            previsto = self.desnormalizar(
                previsto
            )

            previsoes[h] = float(previsto)

        return previsoes


    # ==========================================
    # 17. SALVAMENTO
    # ==========================================

    def salvar(self, caminho):

        if not self.treinado:

            raise RuntimeError(
                "Treine o modelo antes de salvar."
            )

        caminho = Path(caminho)

        caminho.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        artefato = {

            "versao": 1,

            "dimension": self.dimension,

            "horizonte": self.horizonte,

            "minData": self.minData,

            "maxData": self.maxData,

            "modelos": self.modelos

        }

        joblib.dump(
            artefato,
            caminho
        )


    # ==========================================
    # 18. CARREGAMENTO
    # ==========================================

    @classmethod
    def carregar(cls, caminho):

        # Carregar somente arquivos confiaveis
        # gerados pelo proprio projeto.

        artefato = joblib.load(caminho)

        if artefato.get("versao") != 1:

            raise ValueError(
                "Versao do modelo incompativel."
            )

        objeto = cls(

            dimension=artefato["dimension"],

            horizonte=artefato["horizonte"]

        )

        objeto.minData = artefato["minData"]

        objeto.maxData = artefato["maxData"]

        objeto.modelos = artefato["modelos"]

        objeto.treinado = True

        return objeto
