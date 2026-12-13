"""Substitutos do modelo, do embedding e do banco: os testes não chamam a API nem o Postgres."""

import pytest

from app import limites, rag, registro
from app.llm import RespostaLLM
from app.main import app
from app.rotas import tickets
from app.schemas import Fonte

CLASSIFICACAO = '{"titulo": "Cobrança duplicada", "categoria": "cobranca", "prioridade": "alta"}'
JUIZ = '{"justificativa": "Responde ao problema com base no trecho.", "nota": 4}'
RESPOSTA = "We will refund the duplicate charge within 5 business days [1]."
FONTES = [
    Fonte(
        documento_id=7,
        origem="tk-00007",
        pergunta="Charged twice\nI was billed twice for my plan.",
        resposta="Duplicate charges are refunded within 5 business days.",
        similaridade=0.91,
    )
]


class LLMFalso:
    """Devolve a classificação ou a nota do juiz conforme o esquema pedido, e a
    resposta ao cliente quando não há esquema."""

    def __init__(self, motivo_parada: str = "end_turn"):
        self.motivo_parada = motivo_parada
        self.pedidos: list[dict] = []

    def gerar(self, **kwargs) -> RespostaLLM:
        self.pedidos.append(kwargs)
        esquema = kwargs.get("esquema")
        if esquema is None:
            texto = RESPOSTA
        else:
            texto = JUIZ if "nota" in esquema["properties"] else CLASSIFICACAO
        return RespostaLLM(texto, kwargs["modelo"], 1000, 100, 250, self.motivo_parada)


class EmbedderFalso:
    def embed(self, textos):
        return [[0.0] * 384 for _ in textos]


@pytest.fixture
def llm_falso():
    return LLMFalso()


@pytest.fixture
def chamadas(monkeypatch):
    """Substitui a gravação no banco: guarda as chamadas numa lista."""
    gravadas: list[dict] = []

    def registrar(**dados) -> int:
        gravadas.append(dados | {"origem": registro._origem.get()})
        return len(gravadas)

    monkeypatch.setattr(registro, "registrar_chamada", registrar)
    return gravadas


@pytest.fixture(autouse=True)
def assistente_falso(monkeypatch, llm_falso, chamadas):
    limites.zerar_contagem()
    monkeypatch.setattr(rag, "buscar_trechos", lambda ticket, embedder, k: FONTES[:k])
    app.dependency_overrides[limites.gasto_de_hoje] = lambda: 0.0
    app.dependency_overrides[tickets.obter_llm] = lambda: llm_falso
    app.dependency_overrides[tickets.obter_embedder] = EmbedderFalso
    yield
    app.dependency_overrides.clear()
