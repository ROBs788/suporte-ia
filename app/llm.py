"""Camada fina sobre o modelo. O resto do código só conhece `ClienteLLM`,
então trocar de provedor é escrever outra classe com o mesmo método."""

import time
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic

from app.config import obter_config


@dataclass
class RespostaLLM:
    texto: str
    modelo: str
    tokens_entrada: int
    tokens_saida: int
    tempo_ms: int
    motivo_parada: str | None = None  # "end_turn" quando terminou normalmente
    chamada_id: int | None = None  # linha na tabela `chamadas`, quando foi registrada


class ErroLLM(Exception):
    """A chamada ao modelo falhou ou não terminou normalmente."""


class ErroCredencial(ErroLLM):
    """Não há chave da API, ou ela foi recusada. Não adianta tentar de novo."""


class ClienteLLM(Protocol):
    def gerar(
        self, *, sistema: str, mensagem: str, modelo: str, esquema: dict[str, Any] | None = None
    ) -> RespostaLLM:
        """`esquema` é um JSON Schema; quando presente, a resposta é um JSON nesse formato."""
        ...


@dataclass
class UsoFerramenta:
    id: str
    nome: str
    entrada: dict[str, Any]


@dataclass
class RespostaAgente:
    """Uma resposta do modelo numa conversa com ferramentas."""

    # Vai de volta na próxima mensagem exatamente como veio (inclui o raciocínio do modelo).
    conteudo: Any
    texto: str
    usos: list[UsoFerramenta]
    modelo: str
    tokens_entrada: int
    tokens_saida: int
    tempo_ms: int
    motivo_parada: str | None = None  # "tool_use" quando o modelo pediu ferramentas


class ClienteAgente(Protocol):
    def conversar(
        self,
        *,
        sistema: str,
        mensagens: list[dict[str, Any]],
        ferramentas: list[dict[str, Any]],
        modelo: str,
    ) -> RespostaAgente: ...


class ClienteAnthropic:
    def __init__(self) -> None:
        config = obter_config()
        # Sem chave no .env, o SDK procura ANTHROPIC_API_KEY no ambiente ou o login
        # feito com `ant auth login`.
        self._cliente = anthropic.Anthropic(api_key=config.anthropic_api_key or None)
        self._max_tokens = config.max_tokens_resposta
        self._esforco = config.esforco

    def _criar(self, **pedido: Any) -> tuple[Any, int]:
        """Faz a chamada e traduz os erros do SDK. Devolve a resposta e o tempo em ms."""
        inicio = time.perf_counter()
        try:
            r = self._cliente.messages.create(max_tokens=self._max_tokens, **pedido)
        except anthropic.AuthenticationError as e:
            raise ErroCredencial("A chave da API foi recusada.") from e
        except TypeError as e:
            # É assim que o SDK avisa que não encontrou nenhuma credencial.
            if "authentication" not in str(e):
                raise
            raise ErroCredencial(
                "Nenhuma chave da API encontrada. Preencha ANTHROPIC_API_KEY no arquivo .env."
            ) from e
        except anthropic.RateLimitError as e:
            raise ErroLLM("Limite de requisições da API atingido.") from e
        except anthropic.APIStatusError as e:
            raise ErroLLM(f"Erro da API ({e.status_code}): {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ErroLLM("Sem conexão com a API.") from e
        return r, round((time.perf_counter() - inicio) * 1000)

    def gerar(
        self, *, sistema: str, mensagem: str, modelo: str, esquema: dict[str, Any] | None = None
    ) -> RespostaLLM:
        saida: dict[str, Any] = {"effort": self._esforco}
        if esquema is not None:
            saida["format"] = {"type": "json_schema", "schema": esquema}
        r, tempo_ms = self._criar(
            model=modelo,
            system=sistema,
            messages=[{"role": "user", "content": mensagem}],
            output_config=saida,
        )
        return RespostaLLM(
            texto="".join(bloco.text for bloco in r.content if bloco.type == "text"),
            modelo=r.model,
            tokens_entrada=r.usage.input_tokens,
            tokens_saida=r.usage.output_tokens,
            tempo_ms=tempo_ms,
            motivo_parada=r.stop_reason,
        )

    def conversar(
        self,
        *,
        sistema: str,
        mensagens: list[dict[str, Any]],
        ferramentas: list[dict[str, Any]],
        modelo: str,
    ) -> RespostaAgente:
        r, tempo_ms = self._criar(
            model=modelo,
            system=sistema,
            messages=mensagens,
            tools=ferramentas,
            output_config={"effort": self._esforco},
        )
        return RespostaAgente(
            conteudo=r.content,
            texto="".join(bloco.text for bloco in r.content if bloco.type == "text"),
            usos=[
                UsoFerramenta(bloco.id, bloco.name, dict(bloco.input))
                for bloco in r.content
                if bloco.type == "tool_use"
            ],
            modelo=r.model,
            tokens_entrada=r.usage.input_tokens,
            tokens_saida=r.usage.output_tokens,
            tempo_ms=tempo_ms,
            motivo_parada=r.stop_reason,
        )


# Preço em dólares por milhão de tokens (entrada, saída), conferido em nov/2026.
# Atualizar a partir de https://platform.claude.com/docs/en/about-claude/pricing
PRECOS_USD = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def custo_usd(resposta: RespostaLLM) -> float | None:
    """Custo da chamada, ou None se o modelo não está na tabela de preços."""
    preco = PRECOS_USD.get(resposta.modelo)
    if preco is None:
        return None
    entrada, saida = preco
    return (resposta.tokens_entrada * entrada + resposta.tokens_saida * saida) / 1_000_000
