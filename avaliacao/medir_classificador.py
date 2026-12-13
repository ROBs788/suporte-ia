"""Fase 2: roda o classificador nos casos de teste e mede o acerto.

Uso: python -m avaliacao.medir_classificador [--versao v1] [--modelo ...] [--limite 5]

Cada caso é uma chamada paga à API. Use --limite para um teste rápido antes de rodar tudo.
O resultado completo fica em avaliacao/resultados/, um arquivo por versão e modelo.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from app.classificador import classificar
from app.config import obter_config
from app.llm import ClienteAnthropic, ClienteLLM, ErroCredencial, ErroLLM, custo_usd
from avaliacao.casos import Caso, carregar_casos

PASTA_RESULTADOS = Path(__file__).parent / "resultados"


def medir(casos: list[Caso], llm: ClienteLLM, versao: str, modelo: str) -> dict:
    linhas = []
    for i, caso in enumerate(casos, start=1):
        linha = {
            "id": caso.id,
            "categoria_esperada": caso.categoria_esperada,
            "prioridade_esperada": caso.prioridade_esperada,
        }
        try:
            obtida, resposta = classificar(
                caso.ticket, llm, versao=versao, modelo=modelo, registrar=False
            )
            linha |= {
                "categoria_obtida": obtida.categoria,
                "prioridade_obtida": obtida.prioridade,
                "titulo": obtida.titulo,
                "categoria_certa": obtida.categoria == caso.categoria_esperada,
                "prioridade_certa": (
                    obtida.prioridade == caso.prioridade_esperada
                    if caso.prioridade_esperada
                    else None
                ),
                "tokens_entrada": resposta.tokens_entrada,
                "tokens_saida": resposta.tokens_saida,
                "tempo_ms": resposta.tempo_ms,
                "custo_usd": custo_usd(resposta),
            }
        except ErroCredencial:
            raise  # sem credencial, todos os casos falhariam
        except ErroLLM as e:
            linha |= {"erro": str(e), "categoria_certa": False, "prioridade_certa": None}
        linhas.append(linha)
        marca = "ok" if linha["categoria_certa"] else linha.get("erro", "errou")
        print(f"[{i}/{len(casos)}] {caso.id}: {marca}")

    com_resposta = [x for x in linhas if "erro" not in x]
    custos = [x["custo_usd"] for x in com_resposta if x["custo_usd"] is not None]
    n = len(linhas)
    com_prioridade = [x for x in linhas if x["prioridade_certa"] is not None]
    por_categoria = {}
    for x in linhas:
        certos, total = por_categoria.get(x["categoria_esperada"], (0, 0))
        por_categoria[x["categoria_esperada"]] = (certos + x["categoria_certa"], total + 1)
    return {
        "versao_prompt": versao,
        "modelo": modelo,
        "casos": n,
        "acerto_categoria": sum(x["categoria_certa"] for x in linhas) / n,
        "acerto_por_categoria": {c: certos / total for c, (certos, total) in por_categoria.items()},
        # Só é medido quando os casos trazem prioridade esperada.
        "acerto_prioridade": (
            sum(x["prioridade_certa"] for x in com_prioridade) / len(com_prioridade)
            if com_prioridade
            else None
        ),
        "falhas_de_chamada": n - len(com_resposta),
        "custo_total_usd": sum(custos) if custos else None,
        "custo_medio_usd": sum(custos) / len(custos) if custos else None,
        "tempo_medio_ms": (
            round(sum(x["tempo_ms"] for x in com_resposta) / len(com_resposta))
            if com_resposta
            else None
        ),
        "linhas": linhas,
    }


def imprimir_resumo(r: dict) -> None:
    print(f"\nPrompt {r['versao_prompt']} | modelo {r['modelo']} | {r['casos']} casos")
    print(f"Acerto da categoria:  {r['acerto_categoria']:.0%}")
    for categoria, acerto in sorted(r["acerto_por_categoria"].items(), key=lambda kv: -kv[1]):
        print(f"  {categoria}: {acerto:.0%}")
    if r["acerto_prioridade"] is not None:
        print(f"Acerto da prioridade: {r['acerto_prioridade']:.0%}")
    if r["falhas_de_chamada"]:
        print(f"Chamadas que falharam: {r['falhas_de_chamada']}")
    if r["custo_total_usd"] is not None:
        print(f"Custo: US$ {r['custo_total_usd']:.4f} no total, "
              f"US$ {r['custo_medio_usd']:.5f} por ticket")
    if r["tempo_medio_ms"] is not None:
        print(f"Tempo médio: {r['tempo_medio_ms']} ms")

    erros = Counter(
        (x["categoria_esperada"], x["categoria_obtida"])
        for x in r["linhas"]
        if "erro" not in x and not x["categoria_certa"]
    )
    if erros:
        print("Confusões de categoria (esperada -> obtida):")
        for (esperada, obtida), n in erros.most_common():
            print(f"  {esperada} -> {obtida}: {n}")


def main() -> None:
    config = obter_config()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--versao", default=config.versao_prompt)
    p.add_argument("--modelo", default=config.modelo)
    p.add_argument("--limite", type=int, help="rodar só os primeiros N casos")
    args = p.parse_args()

    casos = carregar_casos()[: args.limite]
    try:
        resultado = medir(casos, ClienteAnthropic(), args.versao, args.modelo)
    except ErroCredencial as e:
        sys.exit(f"Não foi possível rodar: {e}")
    imprimir_resumo(resultado)

    if args.limite is None:
        PASTA_RESULTADOS.mkdir(exist_ok=True)
        arquivo = PASTA_RESULTADOS / f"classificador_{args.versao}_{args.modelo}.json"
        arquivo.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nResultado gravado em {arquivo.relative_to(Path.cwd())}")
    else:
        print("\nRodada parcial (--limite): resultado não gravado.")


if __name__ == "__main__":
    main()
