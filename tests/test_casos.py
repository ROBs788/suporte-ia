from collections import Counter

from app.schemas import Categoria
from avaliacao.casos import carregar_casos


def test_casos_de_teste_validos_e_balanceados():
    casos = carregar_casos()
    por_categoria = Counter(c.categoria_esperada for c in casos)
    assert len(casos) == 54
    assert len({c.id for c in casos}) == 54
    assert set(por_categoria) == set(Categoria) - {Categoria.OUTROS}
    assert set(por_categoria.values()) == {6}
    assert all(c.resposta_esperada for c in casos)
