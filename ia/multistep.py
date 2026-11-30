"""Normalização Min–Max e previsão multistep direta por mínimos quadrados."""

from pathlib import Path
import numpy as np
import pandas as pd
# Permite importar este módulo tanto como ia.multistep quanto executado dentro
# da pasta ia. O import absoluto é o que vale quando o backend usa o pacote;
# o relativo ao arquivo cobre quem roda `python multistep.py` de dentro de ia/.
try:
    from ia.Tratamento_Dados import selecionar_coluna
except ImportError:  # executado de dentro da própria pasta ia/
    from Tratamento_Dados import selecionar_coluna

# Caminho da planilha; use selecionar_coluna(numero, CAMINHO_BASE) na classe.
CAMINHO_BASE = Path(__file__).resolve().parent.parent / "dados" / "Base_Completa.xlsx"




class Multistep:
    def __init__(self,Dimensao=10, Horizonte = 2, TamanhoDoTreinamento= 0.80, TamanhoDaValidacao=0.10, TamanhoDoTeste= 0.10, IndiceColuna = 1, pasta_saida="resultados_multistep"):

        self.Base = selecionar_coluna(IndiceColuna, CAMINHO_BASE)
        self.Dimensao= Dimensao 
        self.Horizonte = Horizonte
        self.TamanhoDoTreinamento = TamanhoDoTreinamento
        self.TamanhoDaValidacao = TamanhoDaValidacao
        self.TamanhoDoTeste = TamanhoDoTeste
        
        self.PastaSaida = Path(pasta_saida)
        self.PastaSaida.mkdir(parents=True, exist_ok=True)
    
    def criarModelo(self):
        dataset = self.Base.iloc[:, 0].values.astype(float)
        
        trainSize = int(np.floor(self.TamanhoDoTreinamento*len(dataset)))
        validSize = int(np.floor(self.TamanhoDaValidacao*len(dataset)))

        maxData = np.max(dataset[0:trainSize])
        minData = np.min(dataset[0:trainSize])

        ndataset  = (dataset  - minData)/(maxData-minData) #normalização
        
        datasetSeries = pd.Series(ndataset)
        
        datasetShifted = pd.concat(
            [datasetSeries.shift(i) for i in range(self.Dimensao + self.Horizonte)],
            axis=1
        )

        X = datasetShifted.iloc[:, 1:self.Dimensao + 1].values

        Y = np.column_stack([
            datasetSeries.shift(-h).values
            for h in range(1, self.Horizonte + 1)
        ])
        
         # Remove linhas sem histórico ou sem valores futuros
        inicio = self.Dimensao
        fim = len(dataset) - self.Horizonte

        X = X[inicio:fim]
        Y = Y[inicio:fim]

       # Divisão cronológica da base original
        N = len(dataset)

        trainSize = int(np.floor(self.TamanhoDoTreinamento * N))
        validSize = int(np.floor(self.TamanhoDaValidacao * N))
        testSize = N - trainSize - validSize  # Usa o restante para completar 100%

        # Verifica se as proporções configuradas somam 100%
        if not np.isclose(
            self.TamanhoDoTreinamento +
            self.TamanhoDaValidacao +
            self.TamanhoDoTeste, 1.0
        ):
            raise ValueError("As proporções de treinamento, validação e teste devem somar 1.")

        D = self.Dimensao
        H = self.Horizonte

        # Limites das amostras, considerando os valores futuros de Y
        trainEnd = trainSize - D - H

        validStart = trainSize - D - 1
        validEnd = trainSize + validSize - D - H

        testStart = trainSize + validSize - D - 1

        # Separação dos conjuntos
        train = X[:trainEnd]
        trainTarget = Y[:trainEnd]

        valid = X[validStart:validEnd]
        validTarget = Y[validStart:validEnd]

        test = X[testStart:]
        testTarget = Y[testStart:]
        # Treinamento por mínimos quadrados
        train = np.column_stack((train, np.ones(len(train))))

        X_inv = np.linalg.pinv(train)
        self.Modelo = X_inv @ trainTarget

        # Salvamento do modelo e parâmetros de normalização
        np.savez(
            self.PastaSaida / "modelo_multistep.npz",
            coefs=self.Modelo,
            maxData=maxData,
            minData=minData,
            dimensao=self.Dimensao,
            horizonte=self.Horizonte
        )

       # Previsão na validação (para avaliação do modelo)
        valid = np.column_stack((valid, np.ones(len(valid))))
        previsoesValidacao = valid @ self.Modelo

        # Previsão no conjunto de teste
        test = np.column_stack((test, np.ones(len(test))))
        previsoes = test @ self.Modelo

        # Retorno à escala original
        previsoes = previsoes * (maxData - minData) + minData

        return previsoes
        


   
