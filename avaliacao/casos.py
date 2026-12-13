"""Casos de teste: um JSON por linha em avaliacao/casos/casos.jsonl."""

import json
from pathlib import Path

from pydantic import BaseModel

from app.schemas import Categoria, Prioridade, TicketEntrada

ARQUIVO = Path(__file__).parent / "casos" / "casos.jsonl"


class Caso(BaseModel):
    id: str
    ticket: TicketEntrada
    categoria_esperada: Categoria
    prioridade_esperada: Prioridade | None = None
    resposta_esperada: str | None = None  # usada pelo modelo juiz


def carregar_casos(arquivo: Path = ARQUIVO) -> list[Caso]:
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    return [Caso.model_validate(json.loads(linha)) for linha in linhas if linha.strip()]
