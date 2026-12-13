import pytest

from app.classificador import ESQUEMA, classificar
from app.llm import ErroLLM, RespostaLLM, custo_usd
from app.schemas import Categoria, Prioridade, TicketEntrada
from avaliacao.casos import carregar_casos
from avaliacao.medir_classificador import medir

TICKET = TicketEntrada(assunto="Double charge", texto="I was charged twice this month.")


class LLMFixo:
    """Devolve sempre o mesmo texto e guarda o que recebeu."""

    def __init__(self, texto: str, motivo_parada: str = "end_turn"):
        self.texto, self.motivo_parada = texto, motivo_parada
        self.recebido: dict = {}

    def gerar(self, **kwargs) -> RespostaLLM:
        self.recebido = kwargs
        return RespostaLLM(
            texto=self.texto,
            modelo=kwargs["modelo"],
            tokens_entrada=1000,
            tokens_saida=100,
            tempo_ms=250,
            motivo_parada=self.motivo_parada,
        )


BOA = '{"titulo": "Cobrança duplicada", "categoria": "cobranca", "prioridade": "alta"}'


def test_classifica_e_envia_prompt_e_esquema():
    llm = LLMFixo(BOA)
    obtida, resposta = classificar(TICKET, llm, versao="v1", modelo="claude-opus-5-5")
    assert obtida.categoria == Categoria.COBRANCA
    assert obtida.prioridade == Prioridade.ALTA
    assert resposta.tempo_ms == 250
    assert llm.recebido["esquema"] == ESQUEMA
    assert "Double charge" in llm.recebido["mensagem"]
    assert "cobranca" in llm.recebido["sistema"]


@pytest.mark.parametrize(
    "texto",
    ["não é json", '{"titulo": "x", "categoria": "inexistente", "prioridade": "alta"}'],
)
def test_resposta_fora_do_formato_vira_erro(texto):
    with pytest.raises(ErroLLM):
        classificar(TICKET, LLMFixo(texto), versao="v1", modelo="m")


def test_resposta_interrompida_vira_erro():
    with pytest.raises(ErroLLM):
        classificar(TICKET, LLMFixo(BOA, motivo_parada="max_tokens"), versao="v1", modelo="m")


def test_esquema_cobre_todas_as_categorias():
    assert set(ESQUEMA["properties"]["categoria"]["enum"]) == {c.value for c in Categoria}


def test_custo():
    r = RespostaLLM("", "claude-opus-5-5", 1_000_000, 1_000_000, 0)
    assert custo_usd(r) == pytest.approx(24.0)
    assert custo_usd(RespostaLLM("", "modelo-desconhecido", 1, 1, 0)) is None


def test_medir_calcula_acerto():
    casos = carregar_casos()
    r = medir(casos, LLMFixo(BOA), "v1", "claude-opus-5-5")
    # O modelo falso responde sempre "cobranca": acerta só os 6 casos dessa categoria.
    assert r["casos"] == 54
    assert r["acerto_categoria"] == pytest.approx(6 / 54)
    assert r["acerto_por_categoria"]["cobranca"] == 1.0
    assert r["acerto_prioridade"] is None  # os casos não trazem prioridade esperada
    assert r["falhas_de_chamada"] == 0
    assert r["tempo_medio_ms"] == 250
