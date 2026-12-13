"""Fase 2: ticket -> título, categoria e prioridade."""

from pydantic import ValidationError

from app import prompts, registro
from app.config import obter_config
from app.llm import ClienteLLM, ErroLLM, RespostaLLM
from app.schemas import Categoria, Classificacao, Prioridade, TicketEntrada

# Enviado ao modelo como formato obrigatório da resposta (saída estruturada).
ESQUEMA = {
    "type": "object",
    "properties": {
        "titulo": {"type": "string"},
        "categoria": {"type": "string", "enum": [c.value for c in Categoria]},
        "prioridade": {"type": "string", "enum": [p.value for p in Prioridade]},
    },
    "required": ["titulo", "categoria", "prioridade"],
    "additionalProperties": False,
}


def montar_mensagem(ticket: TicketEntrada) -> str:
    if ticket.assunto:
        return f"Assunto: {ticket.assunto}\n\n{ticket.texto}"
    return ticket.texto


def classificar(
    ticket: TicketEntrada,
    llm: ClienteLLM,
    *,
    versao: str | None = None,
    modelo: str | None = None,
    registrar: bool = True,
) -> tuple[Classificacao, RespostaLLM]:
    """Devolve a classificação e os dados da chamada (tokens, tempo), que a avaliação usa.

    Levanta `ErroLLM` se o modelo não terminou normalmente ou devolveu algo fora do formato.
    """
    config = obter_config()
    versao = versao or config.versao_prompt
    resposta = registro.chamar(
        llm,
        etapa="classificar",
        versao_prompt=versao,
        sistema=prompts.carregar("classificar", versao),
        mensagem=montar_mensagem(ticket),
        modelo=modelo or config.modelo,
        esquema=ESQUEMA,
        registrar=registrar,
    )
    if resposta.motivo_parada not in (None, "end_turn"):
        raise ErroLLM(f"O modelo parou antes de terminar ({resposta.motivo_parada}).")
    try:
        return Classificacao.model_validate_json(resposta.texto), resposta
    except ValidationError as e:
        raise ErroLLM(f"Resposta fora do formato esperado: {resposta.texto[:200]}") from e
