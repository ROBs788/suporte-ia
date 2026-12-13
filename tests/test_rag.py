from app.embeddings import para_pgvector, texto_para_embedding
from app.rag import montar_pedido, sugerir
from app.schemas import TicketEntrada
from tests.conftest import FONTES, RESPOSTA, EmbedderFalso

TICKET = TicketEntrada(assunto="Double charge", texto="I was charged twice this month.")


def test_pedido_numera_os_trechos_e_inclui_o_ticket():
    pedido = montar_pedido(TICKET, FONTES)
    assert '<trecho numero="1">' in pedido
    assert FONTES[0].resposta in pedido
    assert "I was charged twice" in pedido
    # O ticket vem depois da base, mais perto da instrução final.
    assert pedido.index("<base_de_conhecimento>") < pedido.index("<ticket>")


def test_sugerir_faz_duas_chamadas_e_devolve_as_fontes(llm_falso):
    sugestao = sugerir(TICKET, llm_falso, EmbedderFalso())
    assert sugestao.resposta == RESPOSTA
    assert sugestao.fontes == FONTES
    classificacao, resposta = llm_falso.pedidos
    assert classificacao["esquema"] is not None
    assert resposta.get("esquema") is None
    assert "citar" in resposta["sistema"] or "cite" in resposta["sistema"]


def test_formatos_de_embedding():
    assert texto_para_embedding("", "corpo") == "corpo"
    assert texto_para_embedding("assunto", "corpo") == "assunto\ncorpo"
    assert para_pgvector([0.5, -1.0]) == "[0.500000,-1.000000]"
