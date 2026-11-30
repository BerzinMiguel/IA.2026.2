"""Mostra o caminho completo da IA, passo a passo, em um comando.

    python scripts/demonstrar.py                 # usa o ultimo pregao do banco
    python scripts/demonstrar.py --data 2026-09-15
    python scripts/demonstrar.py --sem-explicacao
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config import Config  # noqa: E402
from backend.db import connect  # noqa: E402
from backend.services.dados import carregar_historico, datas_disponiveis  # noqa: E402
from ia import adaptador  # noqa: E402
from ia.comparacao import MULTISTEP, PERSISTENCIA, SVR  # noqa: E402

LARGURA = 72

METODO = """
  ENTRADA
    dados/Base_Completa.xlsx, alinhada pela intersecao de datas: um dia so
    entra se existe nas tres series. Nenhum dia faltante e preenchido.
      Data                   pregao
      Dolar                  cotacao de venda (PTAX, Banco Central)
      Ativo                  fechamento da acao acompanhada
      Volatividade do ativo  |ln(Pt / Pt-1)| * 100, associada a data t

    Os modelos usam apenas a coluna Ativo. Dolar e volatilidade ficam na base
    como contexto, mas nenhum dos dois modelos atuais os consome.

  DOIS MODELOS INDEPENDENTES
    Ambos recebem as d ultimas observacoes do fechamento e preveem t+1 e t+2.
    O SVR NAO consome a saida do Multistep: sao caminhos paralelos sobre a
    mesma serie, comparados no fim.

      Multistep   regressao linear direta por minimos quadrados sobre os d
                  ultimos valores, um conjunto de coeficientes por horizonte,
                  resolvido por pinv(X) @ y.

      SVR         kernel RBF sobre Min-Max ajustado no treino. C, gamma e
                  epsilon vieram de uma busca em grade escolhida pelo menor
                  MSE na validacao, e ficam fixos no artefato salvo.

    A normalizacao Min-Max e ajustada somente no treino e reaplicada ao resto,
    para que a escala nao carregue informacao de dados futuros. A separacao e
    temporal e estrita em treino, validacao e teste.

  COMPARACAO
    As previsoes dos dois sao alinhadas por (origem, data-alvo, horizonte) e
    avaliadas na mesma janela de teste. Comparar MAE entre recortes diferentes
    nao significa nada, por isso so entram datas que os dois previram.
    Vence o de menor MAE, e e ele quem gera a recomendacao.

  BASELINE, O CRITERIO DE ACEITE
    Junto das metricas vai a persistencia: o preco em t+h e o preco de hoje.
    E o modelo trivial. Um modelo que nao bate esses numeros nao justifica
    existir, por melhor que seja o MSE dele contra si mesmo.

  DECISAO
    O sinal sai da variacao prevista contra o limiar:
        acima de +limiar  -> alta
        abaixo de -limiar -> baixa
        entre os dois     -> sem sinal
    `sem sinal` significa que a variacao prevista nao supera o erro tipico do
    modelo, ou seja, esta dentro do ruido.

    A recomendacao cruza esse sinal com a posicao do usuario:
                     alta          sem sinal   baixa
      sem posicao    APLICAR       MANTER      MANTER
      com posicao    APLICAR MAIS  MANTER      RETIRAR
    Nunca sai RETIRAR para quem nao tem posicao. O preco de entrada nao entra
    na decisao, apenas no relato de resultado.

  POR QUE WALK-FORWARD
    Cada execucao recebe apenas o historico ate a data de referencia. A
    previsao do dia 10 e feita com o que existia no dia 10 e so depois e
    comparada ao fechamento real do dia-alvo. Avaliar de outro jeito,
    treinando com a serie toda e medindo no meio dela, produz um erro menor e
    sem significado.
"""

LIMITE = """
  RESOLVIDO - o colapso em preditor constante
    Numa arquitetura anterior o SVR previa o nivel do preco e consumia as
    previsoes multistep de dolar e volatilidade. Como o preco sobe ao longo da
    serie, treino e teste caiam em faixas que quase nao se cruzavam, a busca em
    grade escolhia o menor C e o menor gamma possiveis, e o modelo virava uma
    constante: respondia o mesmo valor para qualquer entrada e recomendava
    retirar todo dia, com confianca 1,0.

  ATENCAO - a faixa de normalizacao envelhece
    O SVR com kernel RBF nao extrapola alem da faixa de precos vista no treino.
    Por isso a atualizacao diaria retreina o modelo com os hiperparametros ja
    selecionados: sem isso, o artefato salvo fica preso a uma faixa antiga e as
    previsoes travam no teto quando o preco sobe para um patamar novo.

  LIMITE QUE PERMANECE - o ganho sobre a baseline e minimo
    Os dois modelos empatam com a persistencia ou perdem dela. O fechamento de
    uma acao em um ou dois pregoes e proximo de um passeio aleatorio, e isso e
    o esperado para dados diarios. O resultado honesto do trabalho e este: a
    cadeia funciona, esta medida de forma correta, e o poder preditivo e baixo.
"""


def titulo(numero, texto):
    print()
    print("=" * LARGURA)
    print(f"{numero}. {texto}")
    print("=" * LARGURA)


def main():
    p = argparse.ArgumentParser(description="Demonstracao do backend de IA")
    p.add_argument("--data", help="data de referencia YYYY-MM-DD")
    p.add_argument("--sem-explicacao", action="store_true",
                   help="pula a descricao do metodo e mostra so o resultado")
    a = p.parse_args()

    conn = connect(Config.DB_PATH)
    data_ref = a.data or datas_disponiveis(conn)[-1]
    historico = carregar_historico(conn, ate=data_ref)
    opcoes = adaptador._opcoes()  # mesma leitura de ambiente que o adaptador faz

    if not a.sem_explicacao:
        titulo(1, "COMO A ANALISE FUNCIONA")
        print(METODO)
        print("  CONFIGURACAO ATIVA NESTA EXECUCAO")
        print(f"    dimensao (lags)        {opcoes['dimensao']}")
        print(f"    horizonte              {opcoes['horizonte']} pregoes")
        print(f"    limiar da decisao      {opcoes['limiar'] * 100:.1f}%")
        print(f"    base                   {opcoes['base']}")
        print(f"    artefato do SVR        {opcoes['modelo_svr']}")

    titulo(2, f"ENTRADA: o que a IA enxerga em {data_ref}")
    for nome, serie in historico.items():
        print(f"  {nome:13} {len(serie):5} observacoes   ultimo valor: {serie.iloc[-1]:.4f}")
    print(f"\n  Ultima data de cada serie: {max(s.index.max() for s in historico.values()).date()}")
    print("  Nenhuma linha posterior a data de referencia foi carregada.")

    titulo(3, "MULTISTEP E SVR, EM PARALELO")
    print("  Treinando e prevendo...\n")
    saida = adaptador.gerar_recomendacao(historico, data_ref)
    entradas = saida["entradas"]
    final = saida["previsao_final"]

    print(f"  Modelo: {saida['versao_modelo']}\n")
    print("  Previsao de cada modelo para o fechamento da acao:")
    for modelo, pontos in saida["previsoes"].items():
        valores = ", ".join(f"{p['data']}: {p['valor']:.4f}" for p in pontos)
        marca = "  <- decide" if modelo == entradas["modelo_decisor"] else ""
        print(f"    {modelo:11} {valores}{marca}")

    titulo(4, "COMPARACAO NA MESMA JANELA DE TESTE")
    metricas = entradas["metricas_modelo"]
    comparacao = metricas["comparacao"]
    periodo = metricas["periodo_teste"]
    print(f"  Janela: {periodo['primeira_origem']} a {periodo['ultima_origem']}"
          f"   ({comparacao[SVR]['amostras']} amostras)\n")
    print(f"    {'':13} {'MAE':>10} {'RMSE':>10} {'MSE':>10}")
    for nome in (MULTISTEP, SVR, PERSISTENCIA):
        e = comparacao[nome]
        print(f"    {nome:13} {e['MAE']:10.4f} {e['RMSE']:10.4f} {e['MSE']:10.4f}")
    print(f"\n  Vence o de menor MAE: {entradas['modelo_decisor'].upper()}")
    if entradas["bate_persistencia"]:
        print("  Ele supera a persistencia, entao justifica existir.")
    else:
        print("  ATENCAO: ele NAO supera a persistencia. Vencer o outro modelo")
        print("  nao significa ser melhor que repetir o preco de hoje.")
    print("\n  MAE, RMSE e MSE estao na unidade do preco.")

    titulo(5, "DECISAO")
    print(f"  fechamento atual   {entradas['bolsa_atual']:.4f}")
    print(f"  previsto p/ {final['data']}   {final['valor']:.4f}")
    print(f"  variacao prevista  {entradas['variacao_prevista_pct']:+.3f}%")
    print(f"\n  Limiar de {entradas['limiar_pct']:.1f}%  ->  sinal: {entradas['sinal'].upper()}")
    print(f"    RECOMENDACAO: {saida['recomendacao'].upper()}"
          f"   (confianca {saida['confianca']})")
    print("\n  Esta e a recomendacao para quem NAO informou posicao.")
    print("  Com quantidade e cotacao de compra, POST /api/decisao devolve")
    print("  APLICAR MAIS ou RETIRAR conforme a matriz da secao 1.")

    titulo(6, "CONTRATO ENTREGUE AO BACKEND")
    print(json.dumps(saida, ensure_ascii=False, indent=2)[:1200])
    print("  ...")
    print("\n  O backend valida esse dicionario e grava em execucoes/previsoes.")
    print("  Qualquer campo fora do contrato vira HTTP 502, sem gravar nada.")

    if not a.sem_explicacao:
        titulo(7, "LIMITES CONHECIDOS")
        print(LIMITE)
    conn.close()


if __name__ == "__main__":
    main()
