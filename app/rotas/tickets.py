import psycopg
from fastapi import APIRouter, Depends, HTTPException

from app.embeddings import Embedder, embedder_padrao
from app.limites import verificar_limites
from app.llm import ClienteAnthropic, ClienteLLM, ErroCredencial, ErroLLM
from app.rag import sugerir
from app.schemas import Sugestao, TicketEntrada

router = APIRouter(prefix="/tickets", tags=["tickets"])


def obter_llm() -> ClienteLLM:
    return ClienteAnthropic()


def obter_embedder() -> Embedder:
    return embedder_padrao()


@router.post("/sugerir", response_model=Sugestao, dependencies=[Depends(verificar_limites)])
def sugerir_resposta(
    ticket: TicketEntrada,
    llm: ClienteLLM = Depends(obter_llm),
    embedder: Embedder = Depends(obter_embedder),
) -> Sugestao:
    """Classifica o ticket e sugere uma resposta com base em tickets já resolvidos."""
    try:
        return sugerir(ticket, llm, embedder)
    except ErroCredencial as e:
        raise HTTPException(503, "O assistente está sem acesso ao modelo.") from e
    except ErroLLM as e:
        raise HTTPException(502, f"O modelo não respondeu como esperado: {e}") from e
    except psycopg.Error as e:
        raise HTTPException(503, "A base de conhecimento está indisponível.") from e
