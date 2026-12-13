"""Fase 4: toda chamada ao modelo passa por `chamar`, que grava uma linha na tabela
`chamadas` com o que entrou, o que saiu, tokens, custo e tempo."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from psycopg.types.json import Jsonb

from app.db import conexao
from app.llm import ClienteLLM, ErroCredencial, ErroLLM, RespostaLLM, custo_usd

# "api" para pedidos de usuários, "avaliacao" para rodadas de teste. O orçamento
# diário da demonstração só conta o que veio da API.
_origem: ContextVar[str] = ContextVar("origem", default="api")


@contextmanager
def origem(nome: str) -> Iterator[None]:
    marca = _origem.set(nome)
    try:
        yield
    finally:
        _origem.reset(marca)


def registrar_chamada(
    *,
    etapa: str,
    versao_prompt: str,
    modelo: str,
    entrada: dict[str, Any],
    resposta: RespostaLLM | None,
    erro: str | None = None,
) -> int:
    """Insere a linha e devolve o id, para a avaliação poder apontar para ela."""
    r = resposta
    with conexao() as con:
        linha = con.execute(
            """
            INSERT INTO chamadas (origem, etapa, versao_prompt, modelo, entrada, resposta,
                                  tokens_entrada, tokens_saida, custo_usd, tempo_ms, erro)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                _origem.get(),
                etapa,
                versao_prompt,
                r.modelo if r else modelo,
                Jsonb(entrada),
                Jsonb({"texto": r.texto, "motivo_parada": r.motivo_parada}) if r else None,
                r.tokens_entrada if r else None,
                r.tokens_saida if r else None,
                custo_usd(r) if r else None,
                r.tempo_ms if r else None,
                erro,
            ),
        ).fetchone()
    return linha[0]


def chamar(
    llm: ClienteLLM,
    *,
    etapa: str,
    versao_prompt: str,
    sistema: str,
    mensagem: str,
    modelo: str,
    esquema: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
    registrar: bool = True,
) -> RespostaLLM:
    """Chama o modelo e registra o resultado, inclusive quando a chamada falha.

    `extra` vai junto na coluna `entrada` (por exemplo, os ids dos trechos usados).
    """
    entrada = {"mensagem": mensagem, **(extra or {})}
    dados = {"etapa": etapa, "versao_prompt": versao_prompt, "modelo": modelo, "entrada": entrada}
    try:
        resposta = llm.gerar(sistema=sistema, mensagem=mensagem, modelo=modelo, esquema=esquema)
    except ErroCredencial:
        raise  # nada foi enviado ao modelo
    except ErroLLM as e:
        if registrar:
            registrar_chamada(**dados, resposta=None, erro=str(e))
        raise
    if registrar:
        resposta.chamada_id = registrar_chamada(**dados, resposta=resposta)
    return resposta
