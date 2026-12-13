"""Contratos de entrada e saída. A saída do modelo é validada contra estes modelos (Fase 2)."""

from enum import StrEnum

from pydantic import BaseModel, Field


class Categoria(StrEnum):
    # Vêm da etiqueta principal de cada ticket do conjunto (ver scripts/preparar_dados.py).
    SEGURANCA = "seguranca"
    ERRO = "erro"
    DESEMPENHO = "desempenho"
    COBRANCA = "cobranca"
    INDISPONIBILIDADE = "indisponibilidade"
    REDE = "rede"
    RECURSO = "recurso"
    FEEDBACK = "feedback"
    DOCUMENTACAO = "documentacao"
    OUTROS = "outros"


class Prioridade(StrEnum):
    BAIXA = "baixa"
    MEDIA = "media"
    ALTA = "alta"


class TicketEntrada(BaseModel):
    # Os tamanhos máximos limitam o custo de um pedido sozinho.
    assunto: str = Field(default="", max_length=200)
    texto: str = Field(min_length=1, max_length=4000)


class Classificacao(BaseModel):
    titulo: str
    categoria: Categoria
    prioridade: Prioridade


class Fonte(BaseModel):
    """Um ticket já resolvido da base de conhecimento. A posição na lista de fontes
    é o número citado na resposta ([1], [2]...)."""

    documento_id: int
    origem: str  # id do ticket no conjunto de dados
    pergunta: str
    resposta: str
    similaridade: float


class Sugestao(BaseModel):
    classificacao: Classificacao
    resposta: str
    fontes: list[Fonte]
    versao_prompt: str
    modelo: str
