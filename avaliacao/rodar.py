"""Fase 4: roda os casos de teste numa versão do prompt, dá as notas e grava no banco.

Uso:
  python -m avaliacao.rodar --versao v1 [--modelo ...] [--limite 5]
  python -m avaliacao.rodar --versao v2 --comparar-com <rodada atual>
  python -m avaliacao.rodar --listar

Cada caso faz três chamadas pagas: classificar, responder e julgar. Precisa do banco no ar
com a base de conhecimento carregada.
"""

import argparse
import sys
from datetime import datetime
from typing import Any

from app import registro
from app.config import obter_config
from app.db import conexao
from app.embeddings import Embedder, embedder_padrao
from app.llm import ClienteAnthropic, ClienteLLM, ErroCredencial, ErroLLM
from app.rag import sugerir_detalhado
from avaliacao import consultas
from avaliacao.casos import Caso, carregar_casos
from avaliacao.notas import categoria_certa, marcadores_copiados, nota_do_juiz


def avaliar_caso(
    caso: Caso, llm: ClienteLLM, embedder: Embedder, versao: str, modelo: str
) -> dict[str, Any]:
    """Roda o assistente num caso e dá as duas notas. Uma falha de chamada vira
    uma linha com `erro`, para a rodada continuar."""
    linha: dict[str, Any] = {
        "caso_id": caso.id,
        "categoria_esperada": caso.categoria_esperada.value,
        "categoria_obtida": None,
        "categoria_certa": False,
        "resposta": None,
        "resposta_limpa": None,
        "nota_juiz": None,
        "comentario_juiz": None,
        "chamada_classificar_id": None,
        "chamada_sugerir_id": None,
        "chamada_juiz_id": None,
        "erro": None,
    }
    try:
        sugestao, c_classificar, c_sugerir = sugerir_detalhado(
            caso.ticket, llm, embedder, versao=versao, modelo=modelo
        )
    except ErroCredencial:
        raise
    except ErroLLM as e:
        return linha | {"erro": f"assistente: {e}"}
    linha |= {
        "categoria_obtida": sugestao.classificacao.categoria.value,
        "categoria_certa": categoria_certa(caso, sugestao.classificacao),
        "resposta": sugestao.resposta,
        "resposta_limpa": not marcadores_copiados(sugestao.resposta),
        "chamada_classificar_id": c_classificar.chamada_id,
        "chamada_sugerir_id": c_sugerir.chamada_id,
    }
    try:
        nota, comentario, c_juiz = nota_do_juiz(caso, sugestao, llm)
    except ErroCredencial:
        raise
    except ErroLLM as e:
        return linha | {"erro": f"juiz: {e}"}
    return linha | {
        "nota_juiz": nota,
        "comentario_juiz": comentario,
        "chamada_juiz_id": c_juiz.chamada_id,
    }


def criar_rodada(rodada: str, versao: str, modelo: str, modelo_juiz: str, versao_juiz: str) -> None:
    with conexao() as con:
        con.execute(
            "INSERT INTO rodadas (id, versao_prompt, modelo, modelo_juiz, versao_juiz) "
            "VALUES (%s, %s, %s, %s, %s)",
            (rodada, versao, modelo, modelo_juiz, versao_juiz),
        )


def gravar_avaliacao(rodada: str, linha: dict[str, Any]) -> None:
    colunas = list(linha)
    with conexao() as con:
        con.execute(
            f"INSERT INTO avaliacoes (rodada, {', '.join(colunas)}) "
            f"VALUES (%s, {', '.join(['%s'] * len(colunas))})",
            (rodada, *linha.values()),
        )


def rodar(
    versao: str,
    modelo: str | None = None,
    *,
    limite: int | None = None,
    llm: ClienteLLM | None = None,
    embedder: Embedder | None = None,
) -> str:
    """Avalia cada caso e grava em `avaliacoes`. Devolve o identificador da rodada."""
    config = obter_config()
    modelo = modelo or config.modelo
    llm = llm or ClienteAnthropic()
    embedder = embedder or embedder_padrao()
    casos = carregar_casos()[:limite]

    rodada = f"{versao}-{modelo}-{datetime.now():%Y%m%d-%H%M%S}"
    criar_rodada(rodada, versao, modelo, config.modelo_juiz, config.versao_juiz)
    with registro.origem("avaliacao"):
        for i, caso in enumerate(casos, start=1):
            linha = avaliar_caso(caso, llm, embedder, versao, modelo)
            gravar_avaliacao(rodada, linha)
            nota = "-" if linha["nota_juiz"] is None else f"{linha['nota_juiz']:.2f}"
            marca = linha["erro"] or ("ok" if linha["categoria_certa"] else "categoria errada")
            if linha["resposta_limpa"] is False:
                marca += ", marcador copiado"
            print(f"[{i}/{len(casos)}] {caso.id}: {marca}, juiz {nota}")
    return rodada


def comparar(novo: dict[str, Any], atual: dict[str, Any], tolerancia: float = 0.0) -> list[str]:
    """Regra de ouro: a versão nova só entra se nenhuma nota cair.

    Recebe os resumos das duas rodadas e devolve os motivos para NÃO substituir;
    lista vazia quer dizer que pode. `tolerancia` é a queda aceita em cada nota
    (0.02 = dois pontos percentuais), para não reprovar por ruído.
    """
    if novo["casos"] != atual["casos"]:
        n, a = novo["casos"], atual["casos"]
        return [f"As rodadas têm números de casos diferentes ({n} e {a}); não dá para comparar."]
    if novo["versao_juiz"] != atual["versao_juiz"] or novo["modelo_juiz"] != atual["modelo_juiz"]:
        return ["As rodadas foram julgadas por juízes diferentes; as notas não são comparáveis."]
    motivos = []
    for campo, nome, formato in (
        ("acerto_categoria", "O acerto da categoria", ".1%"),
        ("respostas_limpas", "A parcela de respostas sem marcadores copiados", ".1%"),
        ("nota_juiz", "A nota do juiz", ".2f"),
    ):
        n, a = novo[campo], atual[campo]
        if n is None or a is None:
            motivos.append(f"{nome} não foi medido em uma das rodadas.")
        elif n < a - tolerancia:
            motivos.append(f"{nome} caiu de {a:{formato}} para {n:{formato}}.")
    if novo["falhas"] > atual["falhas"]:
        motivos.append(f"As falhas de chamada subiram de {atual['falhas']} para {novo['falhas']}.")
    return motivos


def pode_substituir(rodada_nova: str, rodada_atual: str, tolerancia: float = 0.0) -> bool:
    return not comparar(consultas.resumo(rodada_nova), consultas.resumo(rodada_atual), tolerancia)


def imprimir_resumo(r: dict[str, Any]) -> None:
    def fmt(valor, formato):
        return "-" if valor is None else format(valor, formato)

    print(f"\nRodada {r['rodada']}")
    print(f"  Casos:                {r['casos']} ({r['falhas']} com falha de chamada)")
    print(f"  Acerto da categoria:  {fmt(r['acerto_categoria'], '.0%')}")
    print(f"  Sem marcador copiado: {fmt(r['respostas_limpas'], '.0%')}")
    print(f"  Nota do juiz (0 a 1): {fmt(r['nota_juiz'], '.2f')} (juiz {r['versao_juiz']})")
    print(f"  Custo por resposta:   US$ {fmt(r['custo_por_resposta_usd'], '.4f')}")
    print(f"  Tempo por resposta:   {fmt(r['tempo_medio_ms'], '.0f')} ms")
    print(f"  Custo da rodada:      US$ {fmt(r['custo_da_rodada_usd'], '.2f')} (com o juiz)")


def main() -> None:
    config = obter_config()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--versao", default=config.versao_prompt)
    p.add_argument("--modelo", default=config.modelo)
    p.add_argument("--limite", type=int, help="rodar só os primeiros N casos")
    p.add_argument("--comparar-com", metavar="RODADA", help="aplica a regra de ouro contra ela")
    p.add_argument("--tolerancia", type=float, default=0.0)
    p.add_argument("--listar", action="store_true", help="mostra as rodadas gravadas e sai")
    args = p.parse_args()

    if args.listar:
        for r in consultas.resumos():
            imprimir_resumo(r)
        return

    try:
        rodada = rodar(args.versao, args.modelo, limite=args.limite)
    except ErroCredencial as e:
        sys.exit(f"Não foi possível rodar: {e}")
    novo = consultas.resumo(rodada)
    imprimir_resumo(novo)

    if args.comparar_com:
        motivos = comparar(novo, consultas.resumo(args.comparar_com), args.tolerancia)
        if motivos:
            print("\nNÃO substituir a versão atual:")
            for m in motivos:
                print(f"  - {m}")
            sys.exit(1)
        print("\nPode substituir: nenhuma nota caiu.")


if __name__ == "__main__":
    main()
