"""Fase 3: gera o embedding de cada ticket de dados/processados/base_conhecimento.jsonl
e grava na tabela `documentos`. Apaga o que havia antes, então pode ser rodado de novo.

Uso: python scripts/gerar_embeddings.py [--limite 500]

Precisa do banco no ar (docker compose up -d db). Na primeira vez baixa o modelo de
embedding do Hugging Face.
"""

import argparse
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.db import conexao
from app.embeddings import embedder_padrao, para_pgvector, texto_para_embedding

BASE = RAIZ / "dados" / "processados" / "base_conhecimento.jsonl"
LOTE = 256


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--limite", type=int, help="carregar só os primeiros N tickets")
    args = p.parse_args()

    with BASE.open(encoding="utf-8") as f:
        tickets = [json.loads(linha) for linha in f][: args.limite]
    embedder = embedder_padrao()
    inicio = time.perf_counter()

    with conexao() as con:
        con.execute("TRUNCATE documentos RESTART IDENTITY")
        for i in range(0, len(tickets), LOTE):
            lote = tickets[i : i + LOTE]
            vetores = embedder.embed(texto_para_embedding(t["assunto"], t["texto"]) for t in lote)
            with con.cursor() as cur:
                cur.executemany(
                    "INSERT INTO documentos (origem, assunto, texto, resposta, categoria, embedding)"
                    " VALUES (%s, %s, %s, %s, %s, %s::vector)",
                    [
                        (t["id"], t["assunto"], t["texto"], t["resposta"], t["categoria"],
                         para_pgvector(v))
                        for t, v in zip(lote, vetores, strict=True)
                    ],
                )
            print(f"{min(i + LOTE, len(tickets))}/{len(tickets)}")

    print(f"Pronto: {len(tickets)} tickets em {time.perf_counter() - inicio:.0f} s")


if __name__ == "__main__":
    main()
