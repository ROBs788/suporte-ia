"""Fase 4: as duas formas de dar nota."""

import json
import re

from app import prompts, registro
from app.config import obter_config
from app.llm import ClienteLLM, ErroLLM, RespostaLLM
from app.rag import montar_pedido
from app.schemas import Classificacao, Sugestao
from avaliacao.casos import Caso

# Marcadores que o conjunto de dados põe no lugar de dados apagados: <tel_num>, <acc_num>...
MARCADOR = re.compile(r"<[a-z][a-z_]*>")

ESQUEMA_JUIZ = {
    "type": "object",
    "properties": {
        # A justificativa vem antes para o modelo raciocinar antes de fixar a nota.
        "justificativa": {"type": "string"},
        "nota": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
    },
    "required": ["justificativa", "nota"],
    "additionalProperties": False,
}


def categoria_certa(caso: Caso, obtida: Classificacao) -> bool:
    """Regra simples: a categoria bate com a esperada?"""
    return obtida.categoria == caso.categoria_esperada


def marcadores_copiados(resposta: str) -> list[str]:
    """Regra simples: a resposta reproduz marcadores da base, como "ligue para <tel_num>"?"""
    return sorted(set(MARCADOR.findall(resposta)))


def montar_pedido_juiz(caso: Caso, sugestao: Sugestao) -> str:
    return (
        f"{montar_pedido(caso.ticket, sugestao.fontes)}\n\n"
        f"<resposta_de_referencia>\n{caso.resposta_esperada or '(não há)'}\n"
        f"</resposta_de_referencia>\n\n"
        f"<resposta_avaliada>\n{sugestao.resposta}\n</resposta_avaliada>"
    )


def nota_do_juiz(
    caso: Caso, sugestao: Sugestao, llm: ClienteLLM
) -> tuple[float, str, RespostaLLM]:
    """Modelo juiz: a resposta resolve o problema sem inventar?

    Devolve (nota de 0 a 1, comentário, dados da chamada). A nota de 1 a 5 do juiz
    vira 0, 0.25, 0.5, 0.75 ou 1.
    """
    config = obter_config()
    resposta = registro.chamar(
        llm,
        etapa="juiz",
        versao_prompt=config.versao_juiz,
        sistema=prompts.carregar("juiz", config.versao_juiz),
        mensagem=montar_pedido_juiz(caso, sugestao),
        modelo=config.modelo_juiz,
        esquema=ESQUEMA_JUIZ,
        extra={"caso_id": caso.id},
    )
    try:
        dados = json.loads(resposta.texto)
        nota = int(dados["nota"])
        comentario = str(dados["justificativa"])
        if resposta.motivo_parada not in (None, "end_turn") or not 1 <= nota <= 5:
            raise ValueError
    except (ValueError, KeyError, TypeError) as e:
        raise ErroLLM(f"O juiz respondeu fora do formato: {resposta.texto[:200]}") from e
    return (nota - 1) / 4, comentario, resposta
