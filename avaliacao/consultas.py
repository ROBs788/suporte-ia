"""Leituras das tabelas de avaliação, usadas pela linha de comando e pelo painel."""

from typing import Any

from psycopg.rows import dict_row

from app.db import conexao

_RESUMO = """
SELECT r.id AS rodada, r.criado_em, r.versao_prompt, r.modelo, r.modelo_juiz, r.versao_juiz,
       count(*)                                               AS casos,
       avg(a.categoria_certa::int)::float                     AS acerto_categoria,
       avg(a.resposta_limpa::int)::float                      AS respostas_limpas,
       avg(a.nota_juiz)::float                                AS nota_juiz,
       count(*) FILTER (WHERE a.erro IS NOT NULL)             AS falhas,
       avg(cc.custo_usd + cs.custo_usd)::float                AS custo_por_resposta_usd,
       avg(cc.tempo_ms + cs.tempo_ms)::float                  AS tempo_medio_ms,
       (COALESCE(sum(cc.custo_usd), 0) + COALESCE(sum(cs.custo_usd), 0)
        + COALESCE(sum(cj.custo_usd), 0))::float              AS custo_da_rodada_usd
FROM rodadas r
JOIN avaliacoes a ON a.rodada = r.id
LEFT JOIN chamadas cc ON cc.id = a.chamada_classificar_id
LEFT JOIN chamadas cs ON cs.id = a.chamada_sugerir_id
LEFT JOIN chamadas cj ON cj.id = a.chamada_juiz_id
{filtro}
GROUP BY r.id
ORDER BY r.criado_em DESC
"""


def _linhas(sql: str, parametros: tuple = ()) -> list[dict[str, Any]]:
    with conexao() as con, con.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, parametros).fetchall()


def resumos() -> list[dict[str, Any]]:
    """Uma linha por rodada, da mais recente para a mais antiga."""
    return _linhas(_RESUMO.format(filtro=""))


def resumo(rodada: str) -> dict[str, Any]:
    linhas = _linhas(_RESUMO.format(filtro="WHERE r.id = %s"), (rodada,))
    if not linhas:
        raise LookupError(f"Rodada não encontrada: {rodada}")
    return linhas[0]


def casos_da_rodada(rodada: str) -> list[dict[str, Any]]:
    return _linhas(
        """
        SELECT a.caso_id, a.categoria_esperada, a.categoria_obtida, a.categoria_certa,
               a.nota_juiz::float AS nota_juiz, a.comentario_juiz, a.resposta, a.resposta_limpa,
               a.erro,
               (cc.custo_usd + cs.custo_usd)::float AS custo_usd,
               cc.tempo_ms + cs.tempo_ms AS tempo_ms
        FROM avaliacoes a
        LEFT JOIN chamadas cc ON cc.id = a.chamada_classificar_id
        LEFT JOIN chamadas cs ON cs.id = a.chamada_sugerir_id
        WHERE a.rodada = %s
        ORDER BY a.caso_id
        """,
        (rodada,),
    )


def uso_da_api_hoje() -> dict[str, Any]:
    return _linhas(
        """
        SELECT count(*) FILTER (WHERE etapa = 'sugerir') AS pedidos,
               COALESCE(sum(custo_usd), 0)::float AS custo_usd
        FROM chamadas
        WHERE origem = 'api' AND criado_em >= date_trunc('day', now())
        """
    )[0]


def rodadas_do_agente() -> list[dict[str, Any]]:
    return _linhas(
        """
        SELECT rodada, min(criado_em) AS criado_em, min(versao_prompt) AS versao_prompt,
               min(modelo) AS modelo, count(*) AS casos,
               count(*) FILTER (WHERE passou) AS aprovados,
               avg(custo_usd)::float AS custo_por_pedido_usd,
               avg(tempo_ms)::float AS tempo_medio_ms, avg(passos)::float AS passos
        FROM avaliacoes_agente
        GROUP BY rodada
        ORDER BY min(criado_em) DESC
        """
    )


def casos_do_agente(rodada: str) -> list[dict[str, Any]]:
    return _linhas(
        """
        SELECT caso_id, pedido, passou, problemas, ferramentas, status_final, resposta
        FROM avaliacoes_agente WHERE rodada = %s ORDER BY id
        """,
        (rodada,),
    )
