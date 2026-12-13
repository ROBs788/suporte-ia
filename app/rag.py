"""Fase 3: busca na base de conhecimento e resposta com citação das fontes."""

from app import prompts, registro
from app.classificador import classificar, montar_mensagem
from app.config import obter_config
from app.db import conexao
from app.embeddings import Embedder, para_pgvector, texto_para_embedding
from app.llm import ClienteLLM, ErroLLM, RespostaLLM
from app.schemas import Fonte, Sugestao, TicketEntrada


def buscar_trechos(ticket: TicketEntrada, embedder: Embedder, k: int) -> list[Fonte]:
    """Os k tickets já resolvidos mais parecidos com o novo, por distância de cosseno."""
    [vetor] = embedder.embed([texto_para_embedding(ticket.assunto, ticket.texto)])
    with conexao() as con:
        linhas = con.execute(
            """
            SELECT id, origem, assunto, texto, resposta,
                   1 - (embedding <=> %(v)s::vector) AS similaridade
            FROM documentos
            ORDER BY embedding <=> %(v)s::vector
            LIMIT %(k)s
            """,
            {"v": para_pgvector(vetor), "k": k},
        ).fetchall()
    return [
        Fonte(
            documento_id=id_,
            origem=origem,
            pergunta=texto_para_embedding(assunto, texto),
            resposta=resposta,
            similaridade=round(similaridade, 4),
        )
        for id_, origem, assunto, texto, resposta, similaridade in linhas
    ]


def montar_pedido(ticket: TicketEntrada, fontes: list[Fonte]) -> str:
    trechos = "\n".join(
        f'<trecho numero="{i}">\n<pergunta>\n{f.pergunta}\n</pergunta>\n'
        f"<resposta>\n{f.resposta}\n</resposta>\n</trecho>"
        for i, f in enumerate(fontes, start=1)
    )
    return (
        f"<base_de_conhecimento>\n{trechos}\n</base_de_conhecimento>\n\n"
        f"<ticket>\n{montar_mensagem(ticket)}\n</ticket>"
    )


def sugerir_detalhado(
    ticket: TicketEntrada,
    llm: ClienteLLM,
    embedder: Embedder,
    *,
    versao: str | None = None,
    modelo: str | None = None,
) -> tuple[Sugestao, RespostaLLM, RespostaLLM]:
    """Classifica o ticket, busca tickets parecidos e pede a resposta citando as fontes.

    Devolve também os dados das duas chamadas (classificação e resposta), que a
    avaliação usa para somar custo e tempo.
    """
    config = obter_config()
    versao = versao or config.versao_prompt
    modelo = modelo or config.modelo

    classificacao, chamada_classificar = classificar(ticket, llm, versao=versao, modelo=modelo)
    fontes = buscar_trechos(ticket, embedder, config.k_trechos)

    resposta = registro.chamar(
        llm,
        etapa="sugerir",
        versao_prompt=versao,
        sistema=prompts.carregar("sugerir", versao),
        mensagem=montar_pedido(ticket, fontes),
        modelo=modelo,
        extra={"documentos": [f.documento_id for f in fontes]},
    )
    if resposta.motivo_parada not in (None, "end_turn"):
        raise ErroLLM(f"O modelo parou antes de terminar ({resposta.motivo_parada}).")

    sugestao = Sugestao(
        classificacao=classificacao,
        resposta=resposta.texto.strip(),
        fontes=fontes,
        versao_prompt=versao,
        modelo=resposta.modelo,
    )
    return sugestao, chamada_classificar, resposta


def sugerir(ticket: TicketEntrada, llm: ClienteLLM, embedder: Embedder) -> Sugestao:
    return sugerir_detalhado(ticket, llm, embedder)[0]
