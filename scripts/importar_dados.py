"""Carrega as séries no banco local.

Com a base real que vem no repositório (dados/Base_Completa.xlsx):
    python scripts/importar_dados.py --reais

Com planilhas suas:
    python scripts/importar_dados.py --dolar dados/dolar.csv --bolsa dados/acao.csv \
        [--volatilidade dados/volatilidade.xlsx]

Sem planilhas (série sintética, só para demonstração):
    python scripts/importar_dados.py --exemplo
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config import Config  # noqa: E402
from backend.db import connect, init_db  # noqa: E402
import pandas as pd  # noqa: E402

from backend.services.dados import (gerar_dados_exemplo,  # noqa: E402
                                    importar_planilhas, salvar_serie)

# Base unica versionada no repositorio, gerada por ia/Tratamento_Dados.py.
# E a mesma que o Multistep e o SVR consomem: uma linha por pregao, com as
# tres series ja alinhadas pela intersecao de datas.
BASE_COMPLETA = "Base_Completa.xlsx"
COLUNAS_BASE = {"dolar": "Dolar", "bolsa": "Ativo",
                "volatilidade": "Volatividade do ativo"}

p = argparse.ArgumentParser()
p.add_argument("--reais", action="store_true",
               help="usa dados/Base_Completa.xlsx, versionada no repositório")
p.add_argument("--dolar")
p.add_argument("--bolsa")
p.add_argument("--volatilidade", help="opcional; se omitido, calcula a partir da bolsa")
p.add_argument("--exemplo", action="store_true")
a = p.parse_args()

conn = connect(Config.DB_PATH)
init_db(conn)

if a.reais:
    caminho = Path(Config.DATA_DIR) / BASE_COMPLETA
    if not caminho.is_file():
        p.error(f"não encontrei {caminho}; rode python ia/Tratamento_Dados.py")
    base = pd.read_excel(caminho)
    faltando = [c for c in COLUNAS_BASE.values() if c not in base.columns]
    if faltando:
        p.error(f"{caminho} sem as colunas {faltando}")
    base["Data"] = pd.to_datetime(base["Data"], errors="coerce")
    series = {
        indicador: pd.Series(
            base[coluna].to_numpy(dtype=float), index=base["Data"]
        ).dropna()
        for indicador, coluna in COLUNAS_BASE.items()
    }
    print("Importado:", {nome: salvar_serie(conn, nome, serie)
                         for nome, serie in series.items()})
elif a.exemplo:
    print("Dados de exemplo:", gerar_dados_exemplo(conn))
elif a.dolar and a.bolsa:
    print("Importado:", importar_planilhas(conn, a.dolar, a.bolsa, a.volatilidade))
else:
    p.error("informe --reais, --exemplo, ou --dolar e --bolsa")
