import pytest

from app import registro
from app.config import obter_config
from app.llm import ErroCredencial, ErroLLM
from app.rag import sugerir
from app.schemas import TicketEntrada
from avaliacao import rodar as modulo_rodar
from avaliacao.casos import carregar_casos
from avaliacao.notas import marcadores_copiados, nota_do_juiz
from avaliacao.rodar import avaliar_caso, comparar
from tests.conftest import EmbedderFalso, LLMFalso

TICKET = TicketEntrada(assunto="Double charge", texto="I was charged twice this month.")
CASO = next(c for c in carregar_casos() if c.categoria_esperada == "cobranca")


def test_cada_chamada_e_registrada(llm_falso, chamadas):
    sugerir(TICKET, llm_falso, EmbedderFalso())
    assert [c["etapa"] for c in chamadas] == ["classificar", "sugerir"]
    assert all(c["origem"] == "api" and c["versao_prompt"] == obter_config().versao_prompt for c in chamadas)
    assert chamadas[1]["entrada"]["documentos"] == [7]
    assert chamadas[1]["resposta"].tokens_saida == 100


def test_falha_do_modelo_tambem_e_registrada(chamadas):
    class Quebrado(LLMFalso):
        def gerar(self, **kwargs):
            raise ErroLLM("fora do ar")

    with pytest.raises(ErroLLM):
        sugerir(TICKET, Quebrado(), EmbedderFalso())
    assert chamadas[0]["erro"] == "fora do ar"
    assert chamadas[0]["resposta"] is None


def test_sem_credencial_nada_e_registrado(chamadas):
    class SemChave(LLMFalso):
        def gerar(self, **kwargs):
            raise ErroCredencial("sem chave")

    with pytest.raises(ErroCredencial):
        sugerir(TICKET, SemChave(), EmbedderFalso())
    assert chamadas == []


def test_avaliar_caso_da_as_duas_notas(llm_falso, chamadas):
    with registro.origem("avaliacao"):
        linha = avaliar_caso(CASO, llm_falso, EmbedderFalso(), "v1", "claude-opus-5-5")
    assert linha["categoria_certa"] is True
    assert linha["nota_juiz"] == 0.75  # nota 4 de 5
    assert linha["erro"] is None
    assert linha["resposta_limpa"] is True
    assert (linha["chamada_classificar_id"], linha["chamada_sugerir_id"],
            linha["chamada_juiz_id"]) == (1, 2, 3)
    assert {c["origem"] for c in chamadas} == {"avaliacao"}
    # O juiz vê a referência e a resposta avaliada.
    pedido_juiz = llm_falso.pedidos[2]["mensagem"]
    assert CASO.resposta_esperada in pedido_juiz
    assert linha["resposta"] in pedido_juiz


def test_falha_do_juiz_nao_perde_a_resposta(chamadas):
    class JuizRuim(LLMFalso):
        def gerar(self, **kwargs):
            r = super().gerar(**kwargs)
            if kwargs.get("esquema") and "nota" in kwargs["esquema"]["properties"]:
                r.texto = "sem json"
            return r

    linha = avaliar_caso(CASO, JuizRuim(), EmbedderFalso(), "v1", "m")
    assert linha["erro"].startswith("juiz:")
    assert linha["categoria_certa"] is True and linha["nota_juiz"] is None


def test_juiz_converte_nota_para_zero_a_um(llm_falso):
    from app.schemas import Classificacao, Sugestao
    from tests.conftest import FONTES

    sugestao = Sugestao(
        classificacao=Classificacao(titulo="t", categoria="cobranca", prioridade="alta"),
        resposta="r", fontes=FONTES, versao_prompt="v1", modelo="m",
    )
    nota, comentario, _ = nota_do_juiz(CASO, sugestao, llm_falso)
    assert nota == 0.75 and comentario


def test_rodar_grava_uma_linha_por_caso(monkeypatch, llm_falso):
    gravadas = []
    monkeypatch.setattr(modulo_rodar, "criar_rodada", lambda *a: None)
    monkeypatch.setattr(modulo_rodar, "gravar_avaliacao", lambda rodada, l: gravadas.append(l))
    rodada = modulo_rodar.rodar("v1", limite=3, llm=llm_falso, embedder=EmbedderFalso())
    assert rodada.startswith("v1-claude-opus-5-5-")
    assert len(gravadas) == 3


RESUMO = {
    "casos": 54, "acerto_categoria": 0.83, "respostas_limpas": 0.90, "nota_juiz": 0.80,
    "falhas": 0, "versao_juiz": "v2", "modelo_juiz": "claude-opus-5-5",
}


@pytest.mark.parametrize(
    ("mudanca", "tolerancia", "pode"),
    [
        ({}, 0.0, True),
        ({"acerto_categoria": 0.90, "nota_juiz": 0.85}, 0.0, True),
        ({"acerto_categoria": 0.81}, 0.0, False),
        ({"acerto_categoria": 0.81}, 0.02, True),
        ({"nota_juiz": 0.70}, 0.0, False),
        ({"acerto_categoria": 0.95, "nota_juiz": 0.79}, 0.0, False),  # melhora uma, piora outra
        ({"falhas": 2}, 0.0, False),
        ({"respostas_limpas": 0.70}, 0.0, False),
        ({"versao_juiz": "v1"}, 0.0, False),  # juízes diferentes não se comparam
        ({"casos": 5}, 0.0, False),
        ({"nota_juiz": None}, 0.0, False),
    ],
)
def test_regra_de_ouro(mudanca, tolerancia, pode):
    motivos = comparar(RESUMO | mudanca, RESUMO, tolerancia)
    assert (motivos == []) is pode


def test_marcadores_copiados():
    assert marcadores_copiados("Call us at <tel_num> or see <link>. Ref <tel_num>.") == [
        "<link>", "<tel_num>"]
    assert marcadores_copiados("Refund in 5 days [1]. Use x < 3 and y > 2.") == []


def test_prompts_v2_existem():
    from app import prompts

    for nome in ("classificar", "sugerir", "juiz"):
        assert prompts.carregar(nome, "v2")
