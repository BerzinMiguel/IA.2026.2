"""Normalização Min–Max e previsão multistep direta por mínimos quadrados."""

from pathlib import Path
import numpy as np
import pandas as pd

from Bases_para_Treinamento import PreparadorBases


class Multistep:
    def __init__(self,Dimensao=10, Horizonte = 2, TamanhoDoTreinamento= 80, TamanhoDaValidacao=10, TamanhoDoTeste= 10, IndiceColuna = 0, pasta_saida="resultados_multistep"):
        self.preparador = PreparadorBases(Path(pasta_saida) / "normalizados")
        self.Dimensao= Dimensao 
        self.Horizonte = Horizonte
        self.TamanhoDoTreinamento = TamanhoDoTreinamento
        self.TamanhoDaValidacao = TamanhoDaValidacao
        self.TamanhoDoTeste = TamanhoDoTeste
        self.IndiceColuna = IndiceColuna
        
        
        


   