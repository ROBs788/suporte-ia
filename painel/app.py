"""Painel de avaliação. Rodar com: streamlit run painel/app.py

Lê as tabelas `rodadas`, `avaliacoes` e `chamadas`. Não chama o modelo.
"""

import sys
from pathlib import Path

import altair as alt
import pandas as pd
import psycopg
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import obter_config
from avaliacao import consultas
from avaliacao.rodar import comparar

COR_BARRA = "#3266ad"
NOTA_BAIXA = 0.75  # abaixo disso o caso entra na lista de problemas

st.set_page_config(page_title="Avaliação do assistente", layout="wide")
st.title("Avaliação do assistente de suporte")


@st.cache_data(ttl=30)
def carregar_resumos() -> list[dict]:
    return consultas.resumos()


@st.cache_data(ttl=30)
def carregar_casos(rodada: str) -> pd.DataFrame:
    return pd.DataFrame(consultas.casos_da_rodada(rodada))


def pct(valor: float | None) -> str:
    return "-" if valor is None else f"{valor:.0%}"


def nota(valor: float | None) -> str:
    return "-" if valor is None else f"{valor:.2f}"


def dolar(valor: float | None, casas: int = 4) -> str:
    return "-" if valor is None else f"US$ {valor:.{casas}f}"


def segundos(ms: float | None) -> str:
    return "-" if ms is None else f"{ms / 1000:.1f} s"


try:
    resumos = carregar_resumos()
    for linha in resumos:  # o banco devolve em UTC; mostrar no horário da máquina
        linha["criado_em"] = linha["criado_em"].astimezone().replace(tzinfo=None)
    uso = consultas.uso_da_api_hoje()
except psycopg.Error:
    st.error("Não foi possível ler o banco. Suba com `docker compose up -d db` e recarregue.")
    st.stop()

if not resumos:
    st.info("Ainda não há rodadas. Rode `python -m avaliacao.rodar --versao v1` e recarregue.")
    st.stop()

por_id = {r["rodada"]: r for r in resumos}
ids = list(por_id)


def rotulo(rodada: str) -> str:
    r = por_id[rodada]
    return (f"{r['versao_prompt']} · {r['modelo']} · juiz {r['versao_juiz']} · "
            f"{r['criado_em']:%d/%m %H:%M} · {r['casos']} casos")


# ---------------------------------------------------------------- rodada escolhida
escolhida = st.selectbox("Rodada", ids, format_func=rotulo)
r = por_id[escolhida]

c1, c2, c3 = st.columns(3)
c1.metric("Acerto da categoria", pct(r["acerto_categoria"]))
c2.metric("Nota do juiz (0 a 1)", nota(r["nota_juiz"]))
c3.metric("Respostas sem marcador copiado", pct(r["respostas_limpas"]))
c4, c5, c6 = st.columns(3)
c4.metric("Custo por resposta", dolar(r["custo_por_resposta_usd"], 3))
c5.metric("Tempo por resposta", segundos(r["tempo_medio_ms"]))
c6.metric("Falhas de chamada", r["falhas"])
st.caption(
    f"Prompt {r['versao_prompt']}, modelo {r['modelo']}, juiz {r['modelo_juiz']} "
    f"(prompt do juiz {r['versao_juiz']}). "
    f"A rodada inteira custou {dolar(r['custo_da_rodada_usd'], 2)}, contando o juiz. "
    "Custo e tempo por resposta somam as duas chamadas do assistente (classificar e responder)."
)

casos = carregar_casos(escolhida)

# ---------------------------------------------------------------- por categoria
st.subheader("Acerto por categoria")
por_categoria = (
    casos.groupby("categoria_esperada")
    .agg(acerto=("categoria_certa", "mean"), certos=("categoria_certa", "sum"),
         casos=("caso_id", "count"), nota_juiz=("nota_juiz", "mean"))
    .reset_index()
    .rename(columns={"categoria_esperada": "categoria"})
)
por_categoria["rotulo"] = [
    f"{c} de {n}" for c, n in zip(por_categoria["certos"], por_categoria["casos"], strict=True)
]
base = alt.Chart(por_categoria).encode(
    y=alt.Y("categoria:N", sort="-x", title=None),
    x=alt.X("acerto:Q", title="Casos com a categoria certa",
            # o domínio passa de 100% para o rótulo caber depois da barra
            scale=alt.Scale(domain=[0, 1.12]),
            axis=alt.Axis(format="%", values=[0, 0.25, 0.5, 0.75, 1])),
    tooltip=[
        alt.Tooltip("categoria:N", title="Categoria"),
        alt.Tooltip("acerto:Q", title="Acerto", format=".0%"),
        alt.Tooltip("rotulo:N", title="Casos certos"),
        alt.Tooltip("nota_juiz:Q", title="Nota média do juiz", format=".2f"),
    ],
)
st.altair_chart(
    base.mark_bar(color=COR_BARRA, size=18, cornerRadiusEnd=4)
    + base.mark_text(align="left", dx=6, color="#8c8c8c").encode(text="rotulo:N"),
    width="stretch",
)

# ---------------------------------------------------------------- comparação
st.subheader("Comparação entre versões")
if len(ids) < 2:
    st.info("Com duas rodadas ou mais, aqui aparece se a versão nova pode substituir a atual.")
else:
    a, b, c = st.columns([2, 2, 1])
    nova_id = a.selectbox("Versão nova", ids, format_func=rotulo, index=0)
    atual_id = b.selectbox("Versão atual", ids, format_func=rotulo, index=1)
    tolerancia = c.number_input("Queda tolerada", 0.0, 0.2, 0.0, 0.01, format="%.2f")
    nova, atual = por_id[nova_id], por_id[atual_id]

    def delta(campo: str, formato: str, escala: float = 1.0) -> str | None:
        if nova[campo] is None or atual[campo] is None:
            return None
        return format((nova[campo] - atual[campo]) * escala, formato)

    d1, d2, d5 = st.columns(3)
    d1.metric("Acerto da categoria", pct(nova["acerto_categoria"]),
              delta("acerto_categoria", "+.1%"))
    d2.metric("Nota do juiz", nota(nova["nota_juiz"]), delta("nota_juiz", "+.2f"))
    d5.metric("Respostas sem marcador copiado", pct(nova["respostas_limpas"]),
              delta("respostas_limpas", "+.1%"))
    d3, d4 = st.columns(2)
    d3.metric("Custo por resposta", dolar(nova["custo_por_resposta_usd"], 3),
              delta("custo_por_resposta_usd", "+.4f"), delta_color="inverse")
    d4.metric("Tempo por resposta", segundos(nova["tempo_medio_ms"]),
              delta("tempo_medio_ms", "+.1f", 0.001), delta_color="inverse")

    motivos = comparar(nova, atual, tolerancia)
    if nova_id == atual_id:
        st.info("Escolha duas rodadas diferentes.")
    elif motivos:
        st.error("Não substituir a versão atual:\n" + "\n".join(f"- {m}" for m in motivos))
    else:
        st.success("Pode substituir: nenhuma nota caiu.")
    st.caption("Regra de ouro: a versão nova só entra se o acerto da categoria, a nota do juiz e "
               "a parcela de respostas sem marcador não caírem e as falhas não aumentarem. "
               "Custo e tempo são informativos.")

# ---------------------------------------------------------------- todas as rodadas
st.subheader("Todas as rodadas")
tabela = pd.DataFrame(resumos)[
    ["criado_em", "versao_prompt", "modelo", "versao_juiz", "casos", "acerto_categoria",
     "nota_juiz", "respostas_limpas", "custo_por_resposta_usd", "tempo_medio_ms", "falhas",
     "rodada"]
]
st.dataframe(
    tabela,
    hide_index=True,
    width="stretch",
    column_config={
        "criado_em": st.column_config.DatetimeColumn("Quando", format="DD/MM/YYYY HH:mm"),
        "versao_prompt": "Prompt",
        "modelo": "Modelo",
        "casos": "Casos",
        "acerto_categoria": st.column_config.NumberColumn("Acerto da categoria", format="percent"),
        "versao_juiz": "Juiz",
        "nota_juiz": st.column_config.NumberColumn("Nota do juiz", format="%.2f"),
        "respostas_limpas": st.column_config.NumberColumn("Sem marcador", format="percent"),
        "custo_por_resposta_usd": st.column_config.NumberColumn("Custo por resposta (US$)",
                                                                format="%.4f"),
        "tempo_medio_ms": st.column_config.NumberColumn("Tempo por resposta (ms)", format="%.0f"),
        "falhas": "Falhas",
        "rodada": "Identificador",
    },
)

# ---------------------------------------------------------------- casos com problema
st.subheader("Casos com problema")
problema = casos[
    ~casos["categoria_certa"] | casos["erro"].notna() | (casos["nota_juiz"] < NOTA_BAIXA)
    | casos["resposta_limpa"].eq(False)
]
if problema.empty:
    st.success("Nenhum caso com categoria errada, nota baixa do juiz, marcador copiado ou "
               "falha de chamada.")
else:
    st.caption(f"{len(problema)} de {len(casos)} casos: categoria errada, nota do juiz abaixo "
               f"de {NOTA_BAIXA:.2f}, marcador copiado ou falha de chamada.")
    for caso in problema.itertuples():
        marcas = []
        if caso.erro:
            marcas.append("falha de chamada")
        elif not caso.categoria_certa:
            marcas.append(f"categoria: esperada {caso.categoria_esperada}, "
                          f"veio {caso.categoria_obtida}")
        if pd.notna(caso.nota_juiz) and caso.nota_juiz < NOTA_BAIXA:
            marcas.append(f"juiz {caso.nota_juiz:.2f}")
        if caso.resposta_limpa is False:
            marcas.append("marcador copiado")
        with st.expander(f"{caso.caso_id} · {' · '.join(marcas)}"):
            if caso.erro:
                st.write(f"**Erro:** {caso.erro}")
            if caso.comentario_juiz:
                st.write(f"**Comentário do juiz:** {caso.comentario_juiz}")
            if caso.resposta:
                st.write("**Resposta sugerida:**")
                st.text(caso.resposta)

# ---------------------------------------------------------------- agente
st.subheader("Agente: usou as ferramentas certas?")
rodadas_agente = consultas.rodadas_do_agente()
if not rodadas_agente:
    st.info("Ainda não há rodadas do agente. Rode `python -m avaliacao.rodar_agente`.")
else:
    ra = rodadas_agente[0]
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("Casos aprovados", f"{ra['aprovados']} de {ra['casos']}")
    a2.metric("Custo por pedido", dolar(ra["custo_por_pedido_usd"], 3))
    a3.metric("Tempo por pedido", segundos(ra["tempo_medio_ms"]))
    a4.metric("Chamadas ao modelo por pedido", f"{ra['passos']:.1f}")
    st.caption(
        f"Rodada mais recente: prompt {ra['versao_prompt']}, modelo {ra['modelo']}, "
        f"{ra['criado_em'].astimezone():%d/%m %H:%M}. Cada caso é um pedido de um atendente; "
        "a conferência é por regra: ferramentas obrigatórias, ferramentas proibidas e o "
        "status em que o ticket termina."
    )
    casos_agente = pd.DataFrame(consultas.casos_do_agente(ra["rodada"]))
    casos_agente["resultado"] = [
        "passou" if passou else "; ".join(problemas)
        for passou, problemas in zip(casos_agente["passou"], casos_agente["problemas"],
                                     strict=True)
    ]
    casos_agente["ferramentas"] = [
        " → ".join(f["nome"] for f in usadas) or "nenhuma"
        for usadas in casos_agente["ferramentas"]
    ]
    st.dataframe(
        casos_agente[["caso_id", "pedido", "ferramentas", "status_final", "resultado"]],
        hide_index=True,
        width="stretch",
        column_config={
            "caso_id": "Caso",
            "pedido": "Pedido do atendente",
            "ferramentas": "Ferramentas usadas, na ordem",
            "status_final": "Status final do ticket",
            "resultado": "Resultado",
        },
    )

# ---------------------------------------------------------------- uso da demonstração
st.subheader("Uso da API hoje")
orcamento = obter_config().orcamento_diario_usd
u1, u2 = st.columns(2)
u1.metric("Pedidos de sugestão", uso["pedidos"])
u2.metric("Gasto", dolar(uso["custo_usd"], 2))
st.caption(f"Teto diário de US$ {orcamento:.2f}. Só contam pedidos feitos pela API; as rodadas "
           "de avaliação ficam fora deste orçamento.")
