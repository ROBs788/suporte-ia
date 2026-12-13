"""Transforma texto em vetor. Roda localmente (ONNX, sem GPU); o modelo é baixado do
Hugging Face na primeira vez que é usado."""

from collections.abc import Iterable
from functools import lru_cache
from typing import Protocol

from app.config import obter_config


class Embedder(Protocol):
    def embed(self, textos: Iterable[str]) -> list[list[float]]: ...


class EmbedderLocal:
    def __init__(self, modelo: str) -> None:
        from fastembed import TextEmbedding  # import demorado; só quando é usado

        self._modelo = TextEmbedding(modelo)

    def embed(self, textos: Iterable[str]) -> list[list[float]]:
        return [vetor.tolist() for vetor in self._modelo.embed(list(textos))]


@lru_cache
def embedder_padrao() -> Embedder:
    return EmbedderLocal(obter_config().modelo_embedding)


def texto_para_embedding(assunto: str, texto: str) -> str:
    """O mesmo formato para os tickets da base e para o ticket novo, para a comparação
    ser de igual para igual."""
    return f"{assunto}\n{texto}" if assunto else texto


def para_pgvector(vetor: list[float]) -> str:
    """Formato de texto que o pgvector aceita com `%s::vector`."""
    return "[" + ",".join(f"{x:.6f}" for x in vetor) + "]"
