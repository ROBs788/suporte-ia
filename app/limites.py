"""Proteção da conta da API: limite de pedidos por usuário e orçamento diário.

Estes limites são a segunda linha de defesa. A primeira é o limite de gasto do
workspace no Console da Anthropic, que vale mesmo se houver um erro aqui.
"""

from collections import Counter
from datetime import date
from threading import Lock

import psycopg
from fastapi import Depends, HTTPException, Request

from app.config import Config, obter_config
from app.db import conexao

# Contagem em memória: zera se a API reiniciar e não é compartilhada entre processos.
# Basta para uma demonstração com um processo só; com mais de um, mover para o banco.
_pedidos: Counter[tuple[str, date]] = Counter()
_trava = Lock()


def identificar(request: Request) -> str:
    """Quem está pedindo. Por enquanto, o IP; trocar por código de acesso ou login
    se quiser um controle mais preciso."""
    return request.client.host if request.client else "desconhecido"


def gasto_de_hoje() -> float:
    """Soma do custo das chamadas de hoje feitas pela API (rodadas de avaliação não contam). Sem banco não dá para saber quanto já
    foi gasto, então a API recusa em vez de arriscar."""
    try:
        with conexao() as con:
            linha = con.execute(
                "SELECT COALESCE(SUM(custo_usd), 0) FROM chamadas "
                "WHERE origem = 'api' AND criado_em >= date_trunc('day', now())"
            ).fetchone()
    except psycopg.Error as e:
        raise HTTPException(503, "Não foi possível conferir o orçamento de hoje.") from e
    return float(linha[0])


def verificar_limites(
    request: Request,
    config: Config = Depends(obter_config),
    gasto: float = Depends(gasto_de_hoje),
) -> None:
    if gasto >= config.orcamento_diario_usd:
        raise HTTPException(503, "A demonstração atingiu o limite de uso de hoje. Volte amanhã.")

    hoje = date.today()
    chave = (identificar(request), hoje)
    with _trava:
        for antiga in [c for c in _pedidos if c[1] != hoje]:
            del _pedidos[antiga]
        if _pedidos[chave] >= config.limite_pedidos_por_dia:
            raise HTTPException(
                429, f"Limite de {config.limite_pedidos_por_dia} pedidos por dia atingido."
            )
        _pedidos[chave] += 1


def zerar_contagem() -> None:
    with _trava:
        _pedidos.clear()
