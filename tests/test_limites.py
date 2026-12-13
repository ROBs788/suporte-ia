import psycopg
import pytest
from fastapi.testclient import TestClient

from app import limites
from app.config import Config, obter_config
from app.main import app

cliente = TestClient(app)
TICKET = {"texto": "Fui cobrado duas vezes"}


@pytest.fixture(autouse=True)
def limite_baixo():
    app.dependency_overrides[obter_config] = lambda: Config(
        limite_pedidos_por_dia=2, orcamento_diario_usd=1.0
    )


def test_limite_por_usuario():
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 200
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 200
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 429


def test_orcamento_diario_estourado():
    app.dependency_overrides[limites.gasto_de_hoje] = lambda: 1.0
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 503


def test_sem_banco_recusa(monkeypatch):
    # Sem conseguir conferir o gasto, a API não chama o modelo.
    def sem_conexao():
        raise psycopg.OperationalError("banco fora do ar")

    del app.dependency_overrides[limites.gasto_de_hoje]
    monkeypatch.setattr(limites, "conexao", sem_conexao)
    assert cliente.post("/tickets/sugerir", json=TICKET).status_code == 503


def test_ticket_grande_demais():
    r = cliente.post("/tickets/sugerir", json={"texto": "a" * 4001})
    assert r.status_code == 422
