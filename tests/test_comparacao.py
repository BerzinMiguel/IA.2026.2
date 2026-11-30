"""Etapa 5: alinhamento e comparação entre Multistep, SVR e persistência."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ia.comparacao import (  # noqa: E402
    MULTISTEP, PERSISTENCIA, SVR, alinhar, comparar, erros,
)


def quadro_multistep(n=6, horizonte=2, desloca=0.0):
    linhas = []
    datas = pd.bdate_range("2026-01-05", periods=n + horizonte)
    for i in range(n):
        for h in range(1, horizonte + 1):
            linhas.append({
                "origem": datas[i], "data_alvo": datas[i + h], "horizonte": h,
                "real": 40.0 + i + h, "preco_origem": 40.0 + i,
                MULTISTEP: 40.0 + i + h + desloca,
            })
    return pd.DataFrame(linhas)


def quadro_svr(base, desloca=0.0):
    svr = base[["origem", "data_alvo", "horizonte", "real"]].copy()
    svr[SVR] = base["real"] + desloca
    return svr


class TestErros(unittest.TestCase):
    def test_previsao_perfeita(self):
        e = erros([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
        self.assertEqual((e["MSE"], e["RMSE"], e["MAE"]), (0.0, 0.0, 0.0))
        self.assertEqual(e["amostras"], 3)

    def test_valores_conhecidos(self):
        e = erros([10.0, 20.0], [12.0, 18.0])  # erros de +-2
        self.assertAlmostEqual(e["MAE"], 2.0)
        self.assertAlmostEqual(e["MSE"], 4.0)
        self.assertAlmostEqual(e["RMSE"], 2.0)

    def test_entradas_invalidas(self):
        with self.assertRaises(ValueError):
            erros([1.0, 2.0], [1.0])
        with self.assertRaises(ValueError):
            erros([], [])


class TestAlinhar(unittest.TestCase):
    def test_persistencia_e_o_preco_de_origem(self):
        ms = quadro_multistep()
        al = alinhar(ms, quadro_svr(ms))
        pd.testing.assert_series_equal(
            al[PERSISTENCIA], al["preco_origem"], check_names=False
        )

    def test_interseccao_descarta_datas_sem_par(self):
        ms = quadro_multistep(n=6)
        svr = quadro_svr(ms).iloc[:4]  # SVR cobre menos datas
        self.assertEqual(len(alinhar(ms, svr)), 4)

    def test_recusa_bases_divergentes(self):
        """Mesma data com 'real' diferente = bases distintas; não dá para comparar."""
        ms = quadro_multistep()
        svr = quadro_svr(ms)
        svr.loc[0, "real"] = svr.loc[0, "real"] + 5.0
        with self.assertRaises(ValueError):
            alinhar(ms, svr)

    def test_sem_datas_em_comum(self):
        ms = quadro_multistep()
        svr = quadro_svr(ms)
        svr["origem"] = svr["origem"] + pd.Timedelta(days=365)
        svr["data_alvo"] = svr["data_alvo"] + pd.Timedelta(days=365)
        with self.assertRaises(ValueError):
            alinhar(ms, svr)


class TestComparar(unittest.TestCase):
    def test_escolhe_o_de_menor_mae(self):
        ms = quadro_multistep(desloca=3.0)        # multistep erra muito
        al = alinhar(ms, quadro_svr(ms, desloca=0.1))  # svr erra pouco
        for h, d in comparar(al).items():
            self.assertEqual(d["modelo_decisor"], SVR)

    def test_multistep_pode_vencer(self):
        ms = quadro_multistep(desloca=0.1)
        al = alinhar(ms, quadro_svr(ms, desloca=3.0))
        for h, d in comparar(al).items():
            self.assertEqual(d["modelo_decisor"], MULTISTEP)

    def test_sinaliza_quando_perde_da_persistencia(self):
        """O vencedor entre os dois ainda pode ser pior que não fazer nada."""
        ms = quadro_multistep(desloca=5.0)
        al = alinhar(ms, quadro_svr(ms, desloca=4.0))
        for h, d in comparar(al).items():
            self.assertFalse(d["bate_persistencia"])

    def test_sinaliza_quando_bate_a_persistencia(self):
        ms = quadro_multistep(desloca=0.01)
        al = alinhar(ms, quadro_svr(ms, desloca=0.01))
        for h, d in comparar(al).items():
            self.assertTrue(d["bate_persistencia"])

    def test_um_resultado_por_horizonte(self):
        ms = quadro_multistep(horizonte=2)
        res = comparar(alinhar(ms, quadro_svr(ms)))
        self.assertEqual(sorted(res), [1, 2])
        for d in res.values():
            self.assertEqual(sorted(d["metricas"]), sorted([MULTISTEP, SVR, PERSISTENCIA]))


if __name__ == "__main__":
    unittest.main()
