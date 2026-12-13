"""Fase 5: o agente. Recebe um pedido de um atendente, decide quais ferramentas usar e
repete até terminar. As ferramentas vêm de um servidor MCP (agente/servidor_mcp.py).

O laço é escrito à mão, em vez de usar o executor pronto do SDK, para gravar cada
chamada ao modelo na tabela `chamadas` e guardar a lista de ferramentas usadas, que é
o que os casos de teste conferem.
"""

import asyncio
import json
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app import prompts, registro
from app.config import obter_config
from app.llm import (
    ClienteAgente,
    ClienteAnthropic,
    ErroCredencial,
    ErroLLM,
    RespostaLLM,
    custo_usd,
)

RAIZ = Path(__file__).resolve().parent.parent


class Caixa(Protocol):
    """De onde vêm as ferramentas. O agente não sabe se é MCP ou outra coisa."""

    async def listar(self) -> list[dict[str, Any]]:
        """Definições no formato da API: name, description, input_schema."""
        ...

    async def chamar(self, nome: str, entrada: dict[str, Any]) -> tuple[str, bool]:
        """Executa a ferramenta. Devolve (resultado em texto, se deu erro)."""
        ...


class CaixaMCP:
    def __init__(self, sessao: ClientSession) -> None:
        self._sessao = sessao

    async def listar(self) -> list[dict[str, Any]]:
        resultado = await self._sessao.list_tools()
        return [
            {"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
            for t in resultado.tools
        ]

    async def chamar(self, nome: str, entrada: dict[str, Any]) -> tuple[str, bool]:
        resultado = await self._sessao.call_tool(nome, entrada)
        texto = "\n".join(c.text for c in resultado.content if getattr(c, "text", None))
        return texto or "(sem conteúdo)", bool(resultado.is_error)


@asynccontextmanager
async def abrir_caixa_mcp() -> AsyncIterator[CaixaMCP]:
    """Sobe o servidor MCP como processo filho e conversa com ele pela entrada/saída padrão."""
    parametros = StdioServerParameters(
        command=sys.executable,
        args=["-X", "utf8", "-m", "agente.servidor_mcp"],
        cwd=str(RAIZ),
        env=dict(os.environ),  # o servidor precisa do endereço do banco
    )
    async with (
        stdio_client(parametros) as (leitura, escrita),
        ClientSession(leitura, escrita) as sessao,
    ):
        await sessao.initialize()
        yield CaixaMCP(sessao)


def _recusou(texto: str) -> bool:
    """As ferramentas avisam que não fizeram nada devolvendo {"erro": "..."}."""
    try:
        dados = json.loads(texto)
    except ValueError:
        return False
    return isinstance(dados, dict) and "erro" in dados


@dataclass
class ResultadoAgente:
    resposta: str
    ferramentas: list[dict[str, Any]] = field(default_factory=list)  # nome, entrada, erro
    passos: int = 0  # chamadas ao modelo
    tempo_ms: int = 0
    custo_usd: float | None = 0.0
    modelo: str = ""
    interrompido: bool = False  # bateu no teto de passos sem terminar


def _chamar_modelo(
    llm: ClienteAgente, pedido: str, passo: int, versao: str, **parametros: Any
) -> tuple[Any, RespostaLLM]:
    """Uma chamada ao modelo, registrada na tabela `chamadas` (inclusive quando falha)."""
    dados = {
        "etapa": "agente",
        "versao_prompt": versao,
        "modelo": parametros["modelo"],
        "entrada": {"pedido": pedido, "passo": passo},
    }
    try:
        r = llm.conversar(**parametros)
    except ErroCredencial:
        raise
    except ErroLLM as e:
        registro.registrar_chamada(**dados, resposta=None, erro=str(e))
        raise
    usos = [{"ferramenta": u.nome, "entrada": u.entrada} for u in r.usos]
    resumo = RespostaLLM(
        texto=json.dumps({"texto": r.texto, "usos": usos}, ensure_ascii=False),
        modelo=r.modelo,
        tokens_entrada=r.tokens_entrada,
        tokens_saida=r.tokens_saida,
        tempo_ms=r.tempo_ms,
        motivo_parada=r.motivo_parada,
    )
    registro.registrar_chamada(**dados, resposta=resumo)
    return r, resumo


async def executar(
    pedido: str,
    llm: ClienteAgente,
    caixa: Caixa,
    *,
    versao: str | None = None,
    modelo: str | None = None,
) -> ResultadoAgente:
    config = obter_config()
    versao = versao or config.versao_agente
    modelo = modelo or config.modelo
    sistema = prompts.carregar("agente", versao)
    ferramentas = await caixa.listar()
    mensagens: list[dict[str, Any]] = [{"role": "user", "content": pedido}]
    resultado = ResultadoAgente(resposta="", modelo=modelo)

    for passo in range(1, config.max_passos_agente + 1):
        r, resumo = _chamar_modelo(
            llm, pedido, passo, versao,
            sistema=sistema, mensagens=mensagens, ferramentas=ferramentas, modelo=modelo,
        )
        resultado.passos = passo
        resultado.tempo_ms += r.tempo_ms
        custo = custo_usd(resumo)
        resultado.custo_usd = (
            None if custo is None or resultado.custo_usd is None else resultado.custo_usd + custo
        )
        resultado.modelo = r.modelo

        if r.motivo_parada == "end_turn":
            resultado.resposta = r.texto.strip()
            return resultado
        if r.motivo_parada != "tool_use":
            raise ErroLLM(f"O modelo parou antes de terminar ({r.motivo_parada}).")

        mensagens.append({"role": "assistant", "content": r.conteudo})
        retornos = []
        for uso in r.usos:
            texto, erro = await caixa.chamar(uso.nome, uso.entrada)
            erro = erro or _recusou(texto)
            resultado.ferramentas.append({"nome": uso.nome, "entrada": uso.entrada, "erro": erro})
            retornos.append(
                {"type": "tool_result", "tool_use_id": uso.id, "content": texto, "is_error": erro}
            )
        mensagens.append({"role": "user", "content": retornos})

    resultado.interrompido = True
    resultado.resposta = "O agente atingiu o limite de passos sem concluir o pedido."
    return resultado


def executar_agente(
    pedido: str,
    llm: ClienteAgente | None = None,
    *,
    versao: str | None = None,
    modelo: str | None = None,
) -> ResultadoAgente:
    """Versão síncrona: sobe o servidor MCP, roda o agente e encerra o servidor."""

    async def _rodar() -> ResultadoAgente:
        async with abrir_caixa_mcp() as caixa:
            return await executar(
                pedido, llm or ClienteAnthropic(), caixa, versao=versao, modelo=modelo
            )

    return asyncio.run(_rodar())
