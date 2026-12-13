import psycopg
from fastapi.testclient import TestClient

from app import prompts, rag
from app.config import obter_config
from app.llm import ErroCredencial
from app.main import app
from app.rotas import tickets
from tests.conftest import FONTES, RESPOSTA, LLMFalso

cliente = TestClient(app)
TICKET = {"assunto": "Double charge", "texto": "I was charged twice this month."}


def test_health_responde():
    r = cliente.get("/health")
    assert r.status_code == 200
    assert r.json()["api"] is True


def test_sugerir_valida_entrada():
    assert cliente.post("/tickets/sugerir", json={"texto": ""}).status_code == 422


def test_sugerir_devolve_classificacao_resposta_e_fontes():
    r = cliente.post("/tickets/sugerir", json=TICKET)
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["classificacao"]["categoria"] == "cobranca"
    assert corpo["resposta"] == RESPOSTA
    assert corpo["fontes"][0]["origem"] == FONTES[0].origem
    assert corpo["versao_prompt"] == obter_config().versao_prompt


def test_sugerir_sem_credencial():
    class SemChave(LLMFalso):
        def gerar(self, **kwargs):
            raise ErroCredencial("sem chave")

    app.dependency_overrides[tickets.obter_llm] = SemChave
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 503


def test_sugerir_resposta_cortada():
    app.dependency_overrides[tickets.obter_llm] = lambda: LLMFalso(motivo_parada="max_tokens")
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 502


def test_sugerir_base_fora_do_ar(monkeypatch):
    def sem_banco(ticket, embedder, k):
        raise psycopg.OperationalError("banco fora do ar")

    monkeypatch.setattr(rag, "buscar_trechos", sem_banco)
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 503


def test_prompts_v1_existem():
    for versao in ("v1", "v2"):
        assert prompts.carregar("classificar", versao)
        assert prompts.carregar("sugerir", versao)
