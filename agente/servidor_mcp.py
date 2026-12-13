"""Servidor MCP com as ferramentas do agente.

Rodar: python -m agente.servidor_mcp   (fala MCP pela entrada e saída padrão)

O agente deste projeto se conecta a ele, e qualquer cliente MCP também pode: Claude
Desktop, Claude Code ou outro assistente passam a ter as mesmas ferramentas.
"""

from mcp.server.mcpserver import MCPServer

from agente.ferramentas import FERRAMENTAS

servidor = MCPServer(
    "suporte-ia",
    instructions="Ferramentas da fila de tickets de suporte: consultar um ticket, procurar "
    "respostas parecidas na base de conhecimento, salvar rascunho, mudar status e escalar.",
)
for funcao in FERRAMENTAS:
    servidor.tool()(funcao)

if __name__ == "__main__":
    servidor.run()
