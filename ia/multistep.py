"""Normalização Min–Max e previsão multistep direta por mínimos quadrados."""

from pathlib import Path
import numpy as np
import pandas as pd
from Tratamento_Dados import selecionar_coluna
# Permite importar este módulo tanto como ia.Multistep quanto executado dentro
# da pasta ia.

# Caminho da planilha; use selecionar_coluna(numero, CAMINHO_BASE) na classe.
CAMINHO_BASE = Path(__file__).resolve().parent.parent / "dados" / "Base_Completa.xlsx"




class Multistep:
    def __init__(self,Dimensao=10, Horizonte = 2, TamanhoDoTreinamento= 80, TamanhoDaValidacao=10, TamanhoDoTeste= 10, IndiceColuna = 1, pasta_saida="resultados_multistep"):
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

        # Divisão cronológica
        trainEnd = trainSize - self.Dimensao - self.Horizonte + 1

        validEnd = trainSize + validSize - self.Dimensao - self.Horizonte + 1

        train = X[:trainEnd]
        trainTarget = Y[:trainEnd]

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

        # Separação da base de teste
        test = X[validEnd:]
        test = np.column_stack((test, np.ones(len(test))))

        # Previsão direta
        previsoes = test @ self.Modelo

        # Retorno à escala original
        previsoes = previsoes * (maxData - minData) + minData

        # Retorna as previsões
        return previsoes
        
        


   
