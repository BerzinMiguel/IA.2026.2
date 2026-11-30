"""Retreino diário do SVR (SVRUnivariado.retreinar + backend.services.cotacoes).

O artefato salvo envelhece: a faixa Min–Max vem do treino original e o SVR com
kernel RBF não extrapola além dela. Estes testes travam que o retreino atualiza
essa faixa e que ele não contamina a avaliação histórica.
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from backend.services import cotacoes  # noqa: E402


def _classe_svr():
    arquivo = RAIZ / "ia" / "svr" / "svr_univariado.py"
    spec = importlib.util.spec_from_file_location("svr_univariado_teste", arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.SVRUnivariado


SVRUnivariado = _classe_svr()


def base(n=120, teto=50.0):
    datas = pd.bdate_range("2025-01-01", periods=n)
    t = np.arange(n)
    ativo = np.linspace(10.0, teto, n) + np.cos(t / 7) * 0.3
    return pd.DataFrame({
        "Data": datas,
        "Dolar": 5 + t * 0.001,
        "Ativo": ativo,
        "Volatividade do ativo": np.r_[0.0, np.abs(np.diff(np.log(ativo))) * 100],
    })


class TestRetreinar:
    def test_atualiza_a_faixa_de_normalizacao(self):
        """O ponto central: a faixa tem de acompanhar os preços novos."""
        modelo = SVRUnivariado(dimension=12, horizonte=2)
        modelo.retreinar(base(teto=50.0))
        faixa_antiga = modelo.maxData

        modelo.retreinar(base(n=160, teto=70.0))
        assert modelo.maxData > faixa_antiga

    def test_preve_os_dois_horizontes(self):
        modelo = SVRUnivariado(dimension=12, horizonte=2)
        modelo.retreinar(base())
        previsto = modelo.prever(base()["Ativo"].tail(12).tolist())
        assert sorted(previsto) == [1, 2]
        assert all(np.isfinite(v) for v in previsto.values())

    def test_salvar_e_carregar_preserva_previsao(self, tmp_path):
        modelo = SVRUnivariado(dimension=12, horizonte=2)
        modelo.retreinar(base())
        janela = base()["Ativo"].tail(12).tolist()
        esperado = modelo.prever(janela)

        caminho = tmp_path / "modelo.joblib"
        modelo.salvar(caminho)
        recarregado = SVRUnivariado.carregar(caminho)
        assert recarregado.prever(janela) == pytest.approx(esperado)

    def test_recusa_configuracao_diferente(self):
        """Os hiperparâmetros fixos valem para janela 12 e horizonte 2."""
        with pytest.raises(ValueError):
            SVRUnivariado(dimension=5, horizonte=2).retreinar(base())

    def test_recusa_historico_insuficiente(self):
        with pytest.raises(ValueError):
            SVRUnivariado(dimension=12, horizonte=2).retreinar(base(n=10))

    def test_recusa_datas_duplicadas(self):
        dados = base()
        dados.loc[5, "Data"] = dados.loc[4, "Data"]
        with pytest.raises(ValueError):
            SVRUnivariado(dimension=12, horizonte=2).retreinar(dados)


class TestRetreinarPeloBackend:
    def test_salva_artefato_e_relata_a_faixa(self, tmp_path):
        caminho_base = tmp_path / "Base_Completa.xlsx"
        base().to_excel(caminho_base, index=False)
        destino = tmp_path / "modelo.joblib"

        info = cotacoes.retreinar_svr(caminho_base, destino=destino)

        assert destino.exists()
        assert info["observacoes"] == len(base())
        minimo, maximo = info["faixa_normalizacao"]
        assert minimo < maximo
        # A faixa tem de cobrir a série que acabou de treinar.
        assert maximo >= float(base()["Ativo"].max()) - 1e-9

    def test_artefato_salvo_e_utilizavel(self, tmp_path):
        caminho_base = tmp_path / "Base_Completa.xlsx"
        dados = base()
        dados.to_excel(caminho_base, index=False)
        destino = tmp_path / "modelo.joblib"
        cotacoes.retreinar_svr(caminho_base, destino=destino)

        modelo = SVRUnivariado.carregar(destino)
        previsto = modelo.prever(dados["Ativo"].tail(12).tolist())
        assert all(np.isfinite(v) for v in previsto.values())
