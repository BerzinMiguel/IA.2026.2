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


   
