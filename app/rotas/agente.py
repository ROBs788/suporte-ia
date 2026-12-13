from typing import Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from agente.agente import executar_agente
from app.limites import verificar_limites
from app.llm import ClienteAgente, ClienteAnthropic, ErroCredencial, ErroLLM

router = APIRouter(prefix="/agente", tags=["agente"])


class PedidoAgente(BaseModel):
    pedido: str = Field(min_length=1, max_length=500, examples=["Trate o ticket T-1001."])


class RespostaDoAgente(BaseModel):
    resposta: str
    ferramentas: list[dict[str, Any]]
    passos: int
    interrompido: bool


def obter_llm_agente() -> ClienteAgente:
    return ClienteAnthropic()


@router.post("/executar", response_model=RespostaDoAgente,
             dependencies=[Depends(verificar_limites)])
def executar(
    corpo: PedidoAgente, llm: ClienteAgente = Depends(obter_llm_agente)
) -> RespostaDoAgente:
    """Passa um pedido ao agente, que usa as ferramentas da fila de tickets (via MCP)."""
    try:
        r = executar_agente(corpo.pedido, llm)
    except ErroCredencial as e:
        raise HTTPException(503, "O assistente está sem acesso ao modelo.") from e
    except ErroLLM as e:
        raise HTTPException(502, f"O modelo não respondeu como esperado: {e}") from e
    except psycopg.Error as e:
        raise HTTPException(503, "A fila de tickets está indisponível.") from e
    return RespostaDoAgente(
        resposta=r.resposta, ferramentas=r.ferramentas, passos=r.passos,
        interrompido=r.interrompido,
    )
