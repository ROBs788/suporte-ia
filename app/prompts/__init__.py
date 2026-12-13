"""Prompts ficam em arquivos versionados (nome_v1.md, nome_v2.md...) para o painel
poder comparar versões."""

from pathlib import Path

PASTA = Path(__file__).parent


def carregar(nome: str, versao: str) -> str:
    return (PASTA / f"{nome}_{versao}.md").read_text(encoding="utf-8")
