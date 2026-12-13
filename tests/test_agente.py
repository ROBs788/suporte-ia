import asyncio

import pytest
from fastapi.testclient import TestClient

from agente.agente import ResultadoAgente, executar
from agente.ferramentas import FERRAMENTAS, QUE_ALTERAM
from app.config import obter_config
from app.llm import ErroLLM, RespostaAgente, UsoFerramenta
from app.main import app
from app.rotas import agente as rota_agente
from avaliacao.rodar_agente import CasoAgente, carregar_casos_agente, conferir

NOMES = {f.__name__ for f in FERRAMENTAS}


class LLMRoteiro:
    """Segue um roteiro: cada item é uma lista de ferramentas a pedir, ou o texto final."""

    def __init__(self, roteiro):
        self.roteiro = list(roteiro)
        self.recebido: list[dict] = []

    def conversar(self, **kwargs) -> RespostaAgente:
        self.recebido.append({**kwargs, "mensagens": list(kwargs["mensagens"])})
        passo = self.roteiro.pop(0)
        if isinstance(passo, str):
            return RespostaAgente([{"type": "text", "text": passo}], passo, [], "m", 100, 10, 50,
                                  "end_turn")
        usos = [UsoFerramenta(f"id{i}", nome, entrada) for i, (nome, entrada) in enumerate(passo)]
        return RespostaAgente(["bloco bruto"], "", usos, "m", 100, 10, 50, "tool_use")


class CaixaFalsa:
    def __init__(self, respostas=None):
        self.respostas = respostas or {}
        self.chamadas: list[tuple[str, dict]] = []

    async def listar(self):
        return [{"name": n, "description": "", "input_schema": {"type": "object"}} for n in NOMES]

    async def chamar(self, nome, entrada):
        self.chamadas.append((nome, entrada))
        return self.respostas.get(nome, '{"ok": true}'), False


def rodar(roteiro, caixa=None):
    llm, caixa = LLMRoteiro(roteiro), caixa or CaixaFalsa()
    return asyncio.run(executar("Trate o ticket T-1001.", llm, caixa)), llm, caixa


def test_agente_chama_ferramentas_e_devolve_os_resultados_ao_modelo(chamadas):
    r, llm, caixa = rodar([
        [("buscar_ticket", {"ticket_id": "T-1001"})],
        [("salvar_rascunho", {"ticket_id": "T-1001", "resposta": "We will refund."})],
        "Gravei o rascunho no T-1001.",
    ])
    assert r.resposta == "Gravei o rascunho no T-1001."
    assert [f["nome"] for f in r.ferramentas] == ["buscar_ticket", "salvar_rascunho"]
    assert r.passos == 3 and not r.interrompido
    assert caixa.chamadas[0] == ("buscar_ticket", {"ticket_id": "T-1001"})
    # Na segunda chamada o modelo recebe o que ele mesmo disse e o resultado da ferramenta.
    _, assistente, retorno = llm.recebido[1]["mensagens"]
    assert assistente == {"role": "assistant", "content": ["bloco bruto"]}
    assert retorno["content"][0]["tool_use_id"] == "id0"
    assert {f["name"] for f in llm.recebido[0]["ferramentas"]} == NOMES
    # Cada chamada ao modelo fica registrada.
    assert [c["etapa"] for c in chamadas] == ["agente"] * 3
    assert r.custo_usd is None  # o modelo falso "m" não está na tabela de preços


def test_recusa_da_ferramenta_e_marcada_como_erro():
    caixa = CaixaFalsa({"buscar_ticket": '{"erro": "Não existe ticket com o id T-9999."}'})
    r, llm, _ = rodar([[("buscar_ticket", {"ticket_id": "T-9999"})], "Não existe."], caixa)
    assert r.ferramentas[0]["erro"] is True
    assert llm.recebido[1]["mensagens"][-1]["content"][0]["is_error"] is True


def test_agente_para_no_limite_de_passos():
    limite = obter_config().max_passos_agente
    r, _, _ = rodar([[("buscar_ticket", {"ticket_id": "T-1001"})]] * (limite + 2))
    assert r.interrompido and r.passos == limite


def test_parada_inesperada_vira_erro():
    class Cortado(LLMRoteiro):
        def conversar(self, **kwargs):
            r = super().conversar(**kwargs)
            r.motivo_parada = "max_tokens"
            return r

    with pytest.raises(ErroLLM):
        asyncio.run(executar("x", Cortado(["fim"]), CaixaFalsa()))


def resultado(*nomes, erro=(), resposta="Feito."):
    return ResultadoAgente(
        resposta=resposta,
        ferramentas=[{"nome": n, "entrada": {}, "erro": n in erro} for n in nomes],
    )


CASO = CasoAgente(id="c", pedido="p", ticket_id="T-1", obrigatorias=["buscar_ticket"],
                  proibidas=["escalar_para_humano"], status_final="aguardando_revisao")


@pytest.mark.parametrize(
    ("r", "status", "passa"),
    [
        (resultado("buscar_ticket", "salvar_rascunho"), "aguardando_revisao", True),
        (resultado("salvar_rascunho"), "aguardando_revisao", False),  # faltou a obrigatória
        (resultado("buscar_ticket", "escalar_para_humano"), "aguardando_revisao", False),
        (resultado("buscar_ticket"), "aberto", False),  # status errado
        # tentou a proibida, mas a ferramenta recusou: nada foi alterado
        (resultado("buscar_ticket", "escalar_para_humano", erro=("escalar_para_humano",)),
         "aguardando_revisao", True),
        (resultado("buscar_ticket", resposta=""), "aguardando_revisao", False),
    ],
)
def test_conferir(r, status, passa):
    assert (conferir(CASO, r, status) == []) is passa


def test_casos_do_agente_so_citam_ferramentas_que_existem():
    casos = carregar_casos_agente()
    assert len(casos) == 10 and len({c.id for c in casos}) == 10
    for caso in casos:
        assert set(caso.obrigatorias) | set(caso.proibidas) <= NOMES
    assert set(QUE_ALTERAM) <= NOMES


def test_rota_do_agente(monkeypatch):
    feito = ResultadoAgente(resposta="Escalei o T-1002.", passos=2, ferramentas=[
        {"nome": "escalar_para_humano", "entrada": {"ticket_id": "T-1002"}, "erro": False}])
    monkeypatch.setattr(rota_agente, "executar_agente", lambda pedido, llm: feito)
    app.dependency_overrides[rota_agente.obter_llm_agente] = lambda: None
    cliente = TestClient(app)
    r = cliente.post("/agente/executar", json={"pedido": "Trate o ticket T-1002."})
    assert r.status_code == 200
    assert r.json()["ferramentas"][0]["nome"] == "escalar_para_humano"
    assert cliente.post("/agente/executar", json={"pedido": ""}).status_code == 422
