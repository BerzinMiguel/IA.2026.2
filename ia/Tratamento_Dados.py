"""Coleta e tratamento de séries temporais financeiras.

Dependências: pandas, requests e openpyxl (instale com
``python -m pip install pandas requests openpyxl``).

O módulo guarda um arquivo bruto e um arquivo tratado para cada ativo. As
planilhas são ordenadas da data mais antiga para a mais recente, deixando o
último registro no fim para uso em previsões multistep.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from math import log
from pathlib import Path
from typing import Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
import requests


class ImportadorDados(ABC):
    """Classe base para provedores que baixam uma série e geram planilha."""

    def __init__(self, ativo: str, pasta: str | Path = "dados") -> None:
        self.ativo = ativo
        self.pasta = Path(pasta)
        # O nome do arquivo usa um identificador simples e seguro.
        seguro = "".join(c if c.isalnum() or c in "-_" else "_" for c in ativo)
        self.arquivo_bruto = self.pasta / f"{seguro}_bruto.xlsx"

    @abstractmethod
    def buscar_dados(self, inicio: Optional[date], fim: date) -> pd.DataFrame:
        """Busca no provedor e retorna Data, Hora, Valor e Ativo."""

    def importar_dados(self, inicio: Optional[date], fim: date) -> Path:
        """Baixa a série, ordena por data/hora e salva a planilha bruta."""
        if inicio is not None and inicio > fim:
            raise ValueError("A data inicial deve ser anterior ou igual à data final.")
        dados = self.buscar_dados(inicio, fim)
        dados = _normalizar_colunas(dados)
        self.pasta.mkdir(parents=True, exist_ok=True)
        dados.to_excel(self.arquivo_bruto, index=False)
        return self.arquivo_bruto


class ImportadorBancoCentral(ImportadorDados):
    """Importa a cotação diária de venda do dólar (série SGS 10813/PTAX)."""

    URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados"

    def __init__(
        self,
        serie: int = 10813,
        ativo: str = "Dólar",
        inicio_historico: Optional[date] = None,
        **kwargs,
    ) -> None:
        super().__init__(ativo, **kwargs)
        self.serie = serie
        self.inicio_historico = inicio_historico or (
            date(1984, 11, 28) if serie == 10813 else date(1900, 1, 1)
        )

    def buscar_dados(self, inicio: Optional[date], fim: date) -> pd.DataFrame:
        # O SGS limita séries diárias a janelas de até 10 anos e exige
        # dataInicial. Sem início definido, usamos o início conhecido da série.
        cursor = inicio or self.inicio_historico
        linhas = []
        encontrou_bloco = False
        while cursor <= fim:
            aniversario = date(
                cursor.year + 9,
                cursor.month,
                min(cursor.day, monthrange(cursor.year + 9, cursor.month)[1]),
            )
            fim_bloco = min(fim, aniversario - timedelta(days=1))
            params = {
                "formato": "json",
                "dataInicial": cursor.strftime("%d/%m/%Y"),
                "dataFinal": fim_bloco.strftime("%d/%m/%Y"),
            }
            resposta = requests.get(self.URL.format(serie=self.serie), params=params, timeout=30)
            if resposta.status_code == 404:
                # O SGS pode responder 404 para períodos anteriores à série.
                cursor = fim_bloco + timedelta(days=1)
                continue
            resposta.raise_for_status()
            encontrou_bloco = True
            registros = resposta.json()
            linhas.extend(
                {"Data": pd.to_datetime(item["data"], dayfirst=True), "Hora": "", "Valor": item["valor"], "Ativo": self.ativo}
                for item in registros
            )
            cursor = fim_bloco + timedelta(days=1)
        if not encontrou_bloco:
            raise RuntimeError(
                f"Não foi possível localizar dados SGS para a série {self.serie} "
                f"entre {inicio or self.inicio_historico:%d/%m/%Y} e {fim:%d/%m/%Y}."
            )
        return pd.DataFrame(linhas, columns=["Data", "Hora", "Valor", "Ativo"])


class ImportadorAcaoB3(ImportadorDados):
    """Importa fechamentos diários de uma ação B3 via endpoint de gráficos Yahoo.

    Informe o ticker Yahoo, por exemplo ``PETR4.SA`` ou ``VALE3.SA``.
    A API retorna candles diários; apenas o campo de fechamento é usado.
    """

    URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"

    def __init__(self, ticker: str = "PETR4.SA", ativo: Optional[str] = None, **kwargs) -> None:
        self.ticker = ticker
        super().__init__(ativo or ticker, **kwargs)

    def buscar_dados(self, inicio: Optional[date], fim: date) -> pd.DataFrame:
        # O limite superior da API é exclusivo; somamos um dia para incluir fim.
        fim_utc = int(datetime.combine(fim + timedelta(days=1), time.min, ZoneInfo("UTC")).timestamp())
        # Sem início informado, envia o início da época Unix para que o Yahoo
        # retorne todo o histórico disponível, em vez de aplicar a janela padrão.
        inicio_utc = (
            int(datetime.combine(inicio, time.min, ZoneInfo("UTC")).timestamp())
            if inicio is not None
            else 0
        )
        params = {
            "period1": inicio_utc,
            "period2": fim_utc,
            "interval": "1d",
            "events": "history",
        }
        headers = {"User-Agent": "Mozilla/5.0 (compatible; DataCollector/1.0)"}
        resposta = requests.get(self.URL.format(ticker=quote(self.ticker)), params=params, headers=headers, timeout=30)
        resposta.raise_for_status()
        payload = resposta.json().get("chart", {})
        if payload.get("error"):
            raise RuntimeError(f"Erro do provedor Yahoo Finance: {payload['error']}")
        resultado = (payload.get("result") or [None])[0]
        if resultado is None:
            return pd.DataFrame(columns=["Data", "Hora", "Valor", "Ativo"])
        timestamps = resultado.get("timestamp") or []
        cotacoes = resultado.get("indicators", {}).get("quote", [{}])[0]
        fechamentos = cotacoes.get("close") or []
        linhas = []
        for instante, fechamento in zip(timestamps, fechamentos):
            if fechamento is None:
                continue
            # Preserva a data de negociação local da B3; a hora fica vazia
            # porque cada candle representa o fechamento diário, não intradiário.
            dia = datetime.fromtimestamp(instante, ZoneInfo("America/Sao_Paulo")).date()
            linhas.append({"Data": pd.Timestamp(dia), "Hora": "", "Valor": fechamento, "Ativo": self.ativo})
        return pd.DataFrame(linhas, columns=["Data", "Hora", "Valor", "Ativo"])


def _normalizar_colunas(dados: pd.DataFrame) -> pd.DataFrame:
    """Aplica schema comum e ordenação estável sem deslocar valores entre datas."""
    colunas = ["Data", "Hora", "Valor", "Ativo"]
    if dados.empty:
        return pd.DataFrame(columns=colunas)
    dados = dados.copy()
    for coluna in colunas:
        if coluna not in dados:
            dados[coluna] = "" if coluna == "Hora" else pd.NA
    dados["Data"] = pd.to_datetime(dados["Data"], errors="coerce")
    dados["Valor"] = pd.to_numeric(dados["Valor"].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    dados = dados.dropna(subset=["Data", "Valor"])
    return dados[colunas].sort_values(["Data", "Hora"], kind="stable", na_position="last").reset_index(drop=True)


def selecionar_coluna(
    numero_coluna: int,
    base: pd.DataFrame | str | Path,
) -> pd.DataFrame:
    """Retorna somente a coluna escolhida de uma base.

    ``numero_coluna`` é contado a partir de 1, como no Excel. ``base`` pode
    ser um DataFrame já carregado ou o caminho de uma planilha Excel.
    O resultado é um DataFrame de uma coluna, mantendo nome e ordem originais.
    """
    if not isinstance(numero_coluna, int) or isinstance(numero_coluna, bool):
        raise TypeError("O número da coluna deve ser um inteiro.")
    if isinstance(base, pd.DataFrame):
        dados = base
    else:
        dados = pd.read_excel(Path(base))
    if numero_coluna < 1 or numero_coluna > len(dados.columns):
        raise ValueError(
            f"A coluna deve estar entre 1 e {len(dados.columns)}."
        )
    return dados.iloc[:, [numero_coluna - 1]].copy()


def gerar_planilha_volatilidade_diaria(
    planilha: str | Path,
    destino: str | Path | None = None,
    coluna_valor: str = "Valor",
    nome_ativo: Optional[str] = None,
) -> Path:
    """Gera uma planilha com Data, Volatilidade_Diaria e Ativo.

    A volatilidade diária é o módulo do retorno logarítmico percentual entre
    fechamentos consecutivos: ``abs(ln(preço_t / preço_t-1)) * 100``. Cada
    resultado fica associado à data ``t`` (o fechamento mais recente usado),
    sem usar dados de datas posteriores. A primeira data fica sem valor, pois
    não há fechamento anterior para calcular o retorno.

    ``planilha`` pode ser uma série diária do dólar ou de um ativo B3 com as
    colunas ``Data`` e ``Valor``. Valores nulos, não numéricos ou não positivos
    são descartados. Se houver mais de um registro no mesmo dia, mantém-se o
    último da planilha de origem. A série resultante fica em ordem crescente.
    """
    origem = Path(planilha)
    dados = pd.read_excel(origem)
    if "Data" not in dados or coluna_valor not in dados:
        raise ValueError("A planilha precisa conter as colunas 'Data' e 'Valor'.")

    dados = dados.copy()
    dados["Data"] = pd.to_datetime(dados["Data"], errors="coerce")
    dados[coluna_valor] = pd.to_numeric(
        dados[coluna_valor].astype(str).str.replace(",", ".", regex=False), errors="coerce"
    )
    dados = dados.dropna(subset=["Data", coluna_valor])
    dados = dados[dados[coluna_valor] > 0]
    dados = dados.sort_values("Data", kind="stable").drop_duplicates("Data", keep="last")
    if nome_ativo is None:
        nome_ativo = (
            str(dados["Ativo"].dropna().iloc[0])
            if "Ativo" in dados and not dados["Ativo"].dropna().empty
            else origem.stem.replace("_bruto", "").replace("_tratado", "")
        )

    razoes = dados[coluna_valor].astype(float) / dados[coluna_valor].astype(float).shift(1)
    volatilidade = razoes.map(lambda razao: pd.NA if pd.isna(razao) else abs(log(razao)) * 100)
    resultado = pd.DataFrame({
        "Data": dados["Data"].to_numpy(),
        "Volatilidade_Diaria": volatilidade.to_numpy(),
        "Ativo": nome_ativo,
    })
    if destino is None:
        destino = origem.with_name(f"{origem.stem}_volatilidade_diaria.xlsx")
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    resultado.to_excel(destino, index=False)
    return destino


def juntar_bases(
    bases: dict[str, tuple[str | Path, str]],
    destino: str | Path,
    pasta_tratados: str | Path = "dados/tratados_auxiliares",
) -> Path:
    """Alinha séries por data e salva apenas dias completos em ordem cronológica.

    ``bases`` mapeia o nome final de cada coluna (por exemplo, ``Dolar``,
    ``Ativo`` e ``Volatividade do ativo``) para ``(planilha, coluna_de_valor)``.
    Cada planilha passa por ``TratadorDados`` antes da junção; datas sem valor
    em qualquer série são removidas, resultando em um período comum.
    """
    if not bases:
        raise ValueError("Informe ao menos uma base para juntar.")

    tratador = TratadorDados(pasta_saida=pasta_tratados)
    series = []
    for nome_coluna, (planilha, coluna_origem) in bases.items():
        tratado = tratador.tratar_dados(
            planilha, coluna_valor=coluna_origem, nome_ativo=nome_coluna
        )
        dados = pd.read_excel(tratado, usecols=["Data", "Valor"])
        dados["Data"] = pd.to_datetime(dados["Data"], errors="coerce").dt.normalize()
        dados = dados.dropna(subset=["Data", "Valor"]).drop_duplicates("Data", keep="last")
        dados = dados.rename(columns={"Valor": nome_coluna})
        series.append(dados)

    resultado = series[0]
    for serie in series[1:]:
        resultado = resultado.merge(serie, on="Data", how="inner", sort=False)
    resultado = resultado.dropna().sort_values("Data", kind="stable").reset_index(drop=True)
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    resultado.to_excel(destino, index=False)
    return destino


class TratadorDados:
    """Lê uma planilha bruta, remove registros inválidos e grava a tratada."""

    def __init__(self, pasta_saida: str | Path = "dados") -> None:
        self.pasta_saida = Path(pasta_saida)

    def tratar_dados(
        self,
        planilha: str | Path,
        hora_fechamento: Optional[str] = None,
        coluna_valor: str = "Valor",
        nome_ativo: Optional[str] = None,
    ) -> Path:
        """Mantém datas/valores válidos e, opcionalmente, apenas a hora definida.

        Para séries diárias, ``Hora`` pode vir vazia: cada linha já representa
        um fechamento diário. Para dados intradiários, informe, por exemplo,
        ``hora_fechamento="17:00"``; só linhas exatamente nesse horário ficam.
        Fins de semana e feriados sem cotação não são preenchidos artificialmente.
        """
        origem = Path(planilha)
        dados = pd.read_excel(origem)
        if "Data" not in dados or coluna_valor not in dados:
            raise ValueError("A planilha precisa conter as colunas 'Data' e 'Valor'.")
        if "Hora" not in dados:
            dados["Hora"] = ""
        dados["Data"] = pd.to_datetime(dados["Data"], errors="coerce")
        dados[coluna_valor] = pd.to_numeric(
            dados[coluna_valor].astype(str).str.replace(",", ".", regex=False), errors="coerce"
        )
        # Remove linhas sem data, sem preço ou com células vazias nos campos usados.
        dados = dados.dropna(subset=["Data", coluna_valor]).copy()
        dados["Hora"] = dados["Hora"].fillna("").astype(str).str.strip()
        dados = dados[dados["Hora"].str.lower().ne("nan")]
        if hora_fechamento is not None:
            # Compara HH:MM para tolerar horas vindas do Excel como HH:MM:SS.
            hora_alvo = hora_fechamento[:5]
            dados = dados[dados["Hora"].str.slice(0, 5).eq(hora_alvo)]
        if nome_ativo is None:
            nome_ativo = str(dados["Ativo"].dropna().iloc[0]) if "Ativo" in dados and not dados["Ativo"].dropna().empty else origem.stem.replace("_bruto", "")
        # A ordenação é feita pelo par da mesma linha; nenhum preço é separado da data.
        tratados = dados.assign(Valor=dados[coluna_valor], Ativo=nome_ativo)
        tratados = tratados[["Data", "Hora", "Valor", "Ativo"]]
        tratados = tratados.sort_values(["Data", "Hora"], kind="stable").drop_duplicates(
            subset=["Data", "Hora"], keep="last"
        ).reset_index(drop=True)
        self.pasta_saida.mkdir(parents=True, exist_ok=True)
        destino = self.pasta_saida / f"{origem.stem.replace('_bruto', '')}_tratado.xlsx"
        tratados.to_excel(destino, index=False)
        return destino


# Ancorado no arquivo, nao no diretorio de execucao: rodando de dentro de ia/
# o caminho relativo "dados/" cairia em ia/dados/, onde multistep.py e
# executar_svr_univariado.py nao procuram (ambos usam <raiz>/dados/).
PASTA_DADOS = Path(__file__).resolve().parent.parent / "dados"


if __name__ == "__main__":
    # Exemplo: baixe dólar e PETR4 em arquivos separados e trate cada um.
    data_inicial = None  # Sem limite inicial: baixar todo o histórico disponível.
    data_final = date.today() #com a bases, devo fazer um tratamento para que as bases quando juntas, iniciem na mesma data, e todo o resto, deve ser excluido
    importadores = [
        ImportadorBancoCentral(pasta=PASTA_DADOS),
        ImportadorAcaoB3("PETR4.SA", ativo="Ação Petrobras", pasta=PASTA_DADOS),
    ]
    tratador = TratadorDados(pasta_saida=PASTA_DADOS)
    arquivos_tratados = {}
    for importador in importadores:
        arquivo = importador.importar_dados(data_inicial, data_final)
        arquivo_tratado = tratador.tratar_dados(arquivo)
        arquivos_tratados[importador.ativo] = arquivo_tratado
        print(f"{importador.ativo}: {arquivo} -> {arquivo_tratado}")

    arquivo_volatilidade = gerar_planilha_volatilidade_diaria(
        arquivos_tratados["Ação Petrobras"],
        destino=PASTA_DADOS / "Petrobras_volatilidade_diaria.xlsx",
        nome_ativo="Ação Petrobras",
    )
    arquivo_completo = juntar_bases(
        {
            "Dolar": (arquivos_tratados["Dólar"], "Valor"),
            "Ativo": (arquivos_tratados["Ação Petrobras"], "Valor"),
            "Volatividade do ativo": (arquivo_volatilidade, "Volatilidade_Diaria"),
        },
        destino=PASTA_DADOS / "Base_Completa.xlsx",
        pasta_tratados=PASTA_DADOS / "tratados_auxiliares",
    )
    print(f"Base alinhada: {arquivo_completo}")
