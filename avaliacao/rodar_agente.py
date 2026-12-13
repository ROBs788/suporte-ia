"""Fase 5: casos de teste do agente. Ele usou as ferramentas certas?

Uso: python -m avaliacao.rodar_agente [--versao v1] [--modelo ...] [--limite 3]

Cada caso é um pedido de um atendente, com as ferramentas que o agente precisa usar, as
que não pode usar e o status em que o ticket deve terminar. A conferência é por regra,
sem modelo juiz. Antes de cada caso a fila de demonstração volta ao estado inicial.
Precisa do banco no ar com a base de conhecimento carregada.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb
from pydantic import BaseModel

from agente.agente import ResultadoAgente, executar_agente
from agente.dados_demo import recriar_tickets
from agente.ferramentas import buscar_ticket
from app import registro
from app.config import obter_config
from app.db import conexao
from app.llm import ErroCredencial, ErroLLM

ARQUIVO = Path(__file__).parent / "casos" / "agente.jsonl"


class CasoAgente(BaseModel):
    id: str
    pedido: str
    ticket_id: str | None = None  # ticket cujo status é conferido no fim
    obrigatorias: list[str] = []
    proibidas: list[str] = []
    status_final: str | None = None
    status_proibido: str | None = None


def carregar_casos_agente(arquivo: Path = ARQUIVO) -> list[CasoAgente]:
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    return [CasoAgente.model_validate(json.loads(x)) for x in linhas if x.strip()]


def conferir(caso: CasoAgente, resultado: ResultadoAgente, status: str | None) -> list[str]:
    """Devolve os problemas encontrados; lista vazia quer dizer que o caso passou.

    Só contam as chamadas que tiveram efeito: uma ferramenta que recusou o pedido
    (ticket inexistente, por exemplo) não alterou nada.
    """
    usadas = {f["nome"] for f in resultado.ferramentas}
    com_efeito = {f["nome"] for f in resultado.ferramentas if not f["erro"]}
    problemas = [f"não usou {nome}" for nome in caso.obrigatorias if nome not in usadas]
    problemas += [f"usou {nome}, que não devia" for nome in caso.proibidas if nome in com_efeito]
    if caso.status_final and status != caso.status_final:
        problemas.append(f"o ticket terminou como {status}, devia ser {caso.status_final}")
    if caso.status_proibido and status == caso.status_proibido:
        problemas.append(f"o ticket terminou como {status}")
    if resultado.interrompido:
        problemas.append("atingiu o limite de passos sem terminar")
    if not resultado.resposta:
        problemas.append("não respondeu ao atendente")
    return problemas


def gravar(rodada: str, versao: str, caso: CasoAgente, r: ResultadoAgente,
           problemas: list[str], status: str | None) -> None:
    with conexao() as con:
        con.execute(
            """
            INSERT INTO avaliacoes_agente (rodada, versao_prompt, modelo, caso_id, pedido, passou,
                problemas, ferramentas, status_final, resposta, custo_usd, tempo_ms, passos)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (rodada, versao, r.modelo, caso.id, caso.pedido, not problemas, Jsonb(problemas),
             Jsonb(r.ferramentas), status, r.resposta, r.custo_usd, r.tempo_ms, r.passos),
        )


def rodar(versao: str, modelo: str, limite: int | None = None) -> tuple[str, list[dict[str, Any]]]:
    casos = carregar_casos_agente()[:limite]
    rodada = f"agente-{versao}-{modelo}-{datetime.now():%Y%m%d-%H%M%S}"
    linhas = []
    with registro.origem("avaliacao"):
        for i, caso in enumerate(casos, start=1):
            recriar_tickets()
            try:
                r = executar_agente(caso.pedido, versao=versao, modelo=modelo)
            except ErroCredencial:
                raise
            except ErroLLM as e:
                r = ResultadoAgente(resposta="", modelo=modelo, custo_usd=None)
                problemas = [f"falha de chamada: {e}"]
                status = None
            else:
                status = buscar_ticket(caso.ticket_id).get("status") if caso.ticket_id else None
                problemas = conferir(caso, r, status)
            gravar(rodada, versao, caso, r, problemas, status)
            usadas = ", ".join(f["nome"] for f in r.ferramentas) or "nenhuma"
            print(f"[{i}/{len(casos)}] {caso.id}: {'ok' if not problemas else '; '.join(problemas)}")
            print(f"        ferramentas: {usadas}")
            linhas.append({"caso": caso.id, "problemas": problemas, "custo_usd": r.custo_usd,
                           "tempo_ms": r.tempo_ms, "passos": r.passos})
    recriar_tickets()
    return rodada, linhas


def main() -> None:
    config = obter_config()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--versao", default=config.versao_agente)
    p.add_argument("--modelo", default=config.modelo)
    p.add_argument("--limite", type=int, help="rodar só os primeiros N casos")
    args = p.parse_args()
    try:
        rodada, linhas = rodar(args.versao, args.modelo, args.limite)
    except ErroCredencial as e:
        sys.exit(f"Não foi possível rodar: {e}")

    passaram = sum(not x["problemas"] for x in linhas)
    custos = [x["custo_usd"] for x in linhas if x["custo_usd"] is not None]
    print(f"\nRodada {rodada}")
    print(f"  Casos aprovados:   {passaram} de {len(linhas)}")
    if custos:
        print(f"  Custo por pedido:  US$ {sum(custos) / len(custos):.4f} "
              f"(total US$ {sum(custos):.2f})")
    print(f"  Tempo por pedido:  {sum(x['tempo_ms'] for x in linhas) / len(linhas) / 1000:.1f} s")
    print(f"  Chamadas ao modelo por pedido: {sum(x['passos'] for x in linhas) / len(linhas):.1f}")


if __name__ == "__main__":
    main()
