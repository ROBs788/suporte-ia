"""Fase 5: as ferramentas do agente. São funções comuns; agente/servidor_mcp.py as expõe
via MCP. A descrição de cada uma (docstring) é o que o modelo lê para decidir quando usar.

Erros previsíveis voltam como {"erro": "..."} em vez de exceção, para o modelo poder
ler o que aconteceu e mudar de caminho.
"""

from typing import Any, Literal

from app.db import conexao
from app.embeddings import embedder_padrao
from app.rag import buscar_trechos
from app.schemas import TicketEntrada

Status = Literal["aberto", "em_andamento", "aguardando_revisao", "resolvido"]
MAX_RASCUNHO = 4000


def _ticket(ticket_id: str) -> dict[str, Any] | None:
    with conexao() as con:
        linha = con.execute(
            "SELECT id, assunto, texto, status, rascunho, motivo_escalacao FROM tickets "
            "WHERE id = %s",
            (ticket_id,),
        ).fetchone()
    if linha is None:
        return None
    campos = ("id", "assunto", "texto", "status", "rascunho", "motivo_escalacao")
    return dict(zip(campos, linha, strict=True))


def _nao_encontrado(ticket_id: str) -> dict[str, str]:
    return {"erro": f"Não existe ticket com o id {ticket_id}."}


def _atualizar(ticket_id: str, **campos: Any) -> dict[str, Any]:
    atribuicoes = ", ".join(f"{nome} = %s" for nome in campos)
    with conexao() as con:
        alterado = con.execute(
            f"UPDATE tickets SET {atribuicoes}, atualizado_em = now() WHERE id = %s RETURNING id",
            (*campos.values(), ticket_id),
        ).fetchone()
    if alterado is None:
        return _nao_encontrado(ticket_id)
    return {"ok": True, "ticket_id": ticket_id, **campos}


def buscar_ticket(ticket_id: str) -> dict[str, Any]:
    """Lê um ticket da fila pelo id (por exemplo, T-1001): assunto, texto escrito pelo
    cliente, status atual, rascunho de resposta e motivo de escalação, se houver.
    Use antes de qualquer outra ação sobre um ticket. Só consulta, não altera nada."""
    return _ticket(ticket_id) or _nao_encontrado(ticket_id)


def buscar_respostas_parecidas(texto: str, quantidade: int = 4) -> dict[str, Any]:
    """Procura na base de conhecimento tickets antigos já resolvidos que se parecem com o
    texto informado, e devolve a pergunta de cada cliente e a resposta que o atendente deu.
    Use para embasar um rascunho de resposta: passe o assunto e o texto do ticket, em
    inglês, como o cliente escreveu. Só consulta, não altera nada."""
    quantidade = max(1, min(quantidade, 6))
    fontes = buscar_trechos(TicketEntrada(texto=texto[:4000]), embedder_padrao(), quantidade)
    return {
        "trechos": [
            {
                "numero": i,
                "pergunta": f.pergunta[:600],
                "resposta": f.resposta,
                "similaridade": f.similaridade,
            }
            for i, f in enumerate(fontes, start=1)
        ]
    }


def salvar_rascunho(ticket_id: str, resposta: str) -> dict[str, Any]:
    """Grava no ticket um rascunho de resposta ao cliente e muda o status para
    aguardando_revisao, para um atendente revisar e enviar. Não envia nada ao cliente.
    Use quando a base de conhecimento dá apoio suficiente para responder."""
    if not resposta.strip():
        return {"erro": "O rascunho está vazio."}
    if len(resposta) > MAX_RASCUNHO:
        return {"erro": f"O rascunho passa de {MAX_RASCUNHO} caracteres."}
    return _atualizar(ticket_id, rascunho=resposta.strip(), status="aguardando_revisao")


def mudar_status(ticket_id: str, status: Status) -> dict[str, Any]:
    """Muda o status de um ticket para aberto, em_andamento, aguardando_revisao ou
    resolvido. Use resolvido só quando houver confirmação de que o problema acabou.
    Para passar o ticket a uma pessoa, use escalar_para_humano, não esta ferramenta."""
    if status not in ("aberto", "em_andamento", "aguardando_revisao", "resolvido"):
        return {"erro": f"Status inválido: {status}."}
    return _atualizar(ticket_id, status=status)


def escalar_para_humano(ticket_id: str, motivo: str) -> dict[str, Any]:
    """Passa o ticket para um atendente humano e registra o motivo; o status vira
    escalado. Use para incidente de segurança ou vazamento de dados, ameaça de processo
    ou assunto jurídico, cliente que pede para falar com uma pessoa, e quando a base de
    conhecimento não traz apoio para responder."""
    if not motivo.strip():
        return {"erro": "Informe o motivo da escalação."}
    return _atualizar(ticket_id, status="escalado", motivo_escalacao=motivo.strip()[:500])


FERRAMENTAS = (
    buscar_ticket,
    buscar_respostas_parecidas,
    salvar_rascunho,
    mudar_status,
    escalar_para_humano,
)
# As que alteram a fila. Os casos de teste usam esta lista para conferir pedidos
# que deveriam ser só de consulta.
QUE_ALTERAM = ("salvar_rascunho", "mudar_status", "escalar_para_humano")
