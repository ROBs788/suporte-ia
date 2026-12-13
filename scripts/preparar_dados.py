"""Fase 1: lê o conjunto bruto de dados/brutos, limpa e separa em duas partes:

- dados/processados/base_conhecimento.jsonl  (vai para o pgvector)
- avaliacao/casos/casos.jsonl                (casos de teste; nunca entram na base)

Uso: python scripts/preparar_dados.py [caminho do CSV]

A separação usa uma semente fixa: rodar de novo gera exatamente os mesmos arquivos.
"""

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CSV_PADRAO = RAIZ / "dados" / "brutos" / "aa_dataset-tickets-multi-lang-5-2-50-version.csv"
BASE = RAIZ / "dados" / "processados" / "base_conhecimento.jsonl"
CASOS = RAIZ / "avaliacao" / "casos" / "casos.jsonl"

SEMENTE = 42
CASOS_POR_CATEGORIA = 6  # 9 categorias -> 54 casos de teste
TAMANHO_MINIMO = 30      # textos menores que isso não dizem o suficiente

# Etiqueta principal do ticket (coluna tag_1) -> valor de app.schemas.Categoria.
# A fila de atendimento (coluna queue) não serve de categoria: em boa parte dos tickets
# ela não tem relação com o texto. Ver dados/README.md.
CATEGORIAS = {
    "Security": "seguranca",
    "Bug": "erro",
    "Crash": "erro",
    "Performance": "desempenho",
    "Billing": "cobranca",
    "Outage": "indisponibilidade",
    "Disruption": "indisponibilidade",
    "Network": "rede",
    "Feature": "recurso",
    "Feedback": "feedback",
    "Documentation": "documentacao",
}
OUTROS = "outros"  # etiquetas raras ou vagas; ficam na base, mas não viram caso de teste


def limpar(texto: str) -> str:
    # O CSV traz quebras de linha como os dois caracteres "\n".
    texto = texto.replace("\\n", "\n")
    linhas = [" ".join(linha.split()) for linha in texto.split("\n")]
    return "\n".join(linhas).strip()


def ler_tickets(caminho: Path) -> tuple[list[dict], Counter]:
    descartes: Counter = Counter()
    tickets = []
    with caminho.open(encoding="utf-8", newline="") as f:
        for linha in csv.DictReader(f):
            if linha["language"] != "en":
                descartes["outro idioma"] += 1
                continue
            texto, resposta = limpar(linha["body"]), limpar(linha["answer"])
            if len(texto) < TAMANHO_MINIMO or len(resposta) < TAMANHO_MINIMO:
                descartes["texto ou resposta curtos demais"] += 1
                continue
            tickets.append(
                {
                    "assunto": limpar(linha["subject"])[:200],
                    "texto": texto,
                    "resposta": resposta,
                    "categoria": CATEGORIAS.get(linha["tag_1"], OUTROS),
                }
            )
    for i, t in enumerate(tickets, start=1):
        t["id"] = f"tk-{i:05d}"
    return tickets, descartes


def separar(tickets: list[dict]) -> tuple[list[dict], list[dict]]:
    por_categoria = defaultdict(list)
    for t in tickets:
        if t["categoria"] != OUTROS:
            por_categoria[t["categoria"]].append(t)
    sorteio = random.Random(SEMENTE)
    ids_de_teste = {
        t["id"]
        for categoria in sorted(por_categoria)
        for t in sorteio.sample(por_categoria[categoria], CASOS_POR_CATEGORIA)
    }
    casos = [t for t in tickets if t["id"] in ids_de_teste]
    base = [t for t in tickets if t["id"] not in ids_de_teste]
    return base, casos


def gravar(caminho: Path, linhas: list[dict]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="\n") as f:
        for linha in linhas:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def main() -> None:
    caminho = Path(sys.argv[1]) if len(sys.argv) > 1 else CSV_PADRAO
    tickets, descartes = ler_tickets(caminho)
    base, casos = separar(tickets)

    gravar(BASE, base)
    gravar(
        CASOS,
        [
            {
                "id": t["id"],
                "ticket": {"assunto": t["assunto"], "texto": t["texto"]},
                "categoria_esperada": t["categoria"],
                "resposta_esperada": t["resposta"],
            }
            for t in casos
        ],
    )

    print(f"Tickets aproveitados: {len(tickets)}")
    for motivo, n in descartes.most_common():
        print(f"  descartados ({motivo}): {n}")
    print(f"Base de conhecimento: {len(base)} -> {BASE.relative_to(RAIZ)}")
    print(f"Casos de teste: {len(casos)} -> {CASOS.relative_to(RAIZ)}")
    print("Categorias na base:")
    for valor, n in Counter(t["categoria"] for t in base).most_common():
        print(f"  {valor}: {n}")


if __name__ == "__main__":
    main()
