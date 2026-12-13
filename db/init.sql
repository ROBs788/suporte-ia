-- Roda uma vez, quando o volume do banco é criado.
CREATE EXTENSION IF NOT EXISTS vector;

-- Base de conhecimento (Fase 3). A dimensão do vetor precisa bater com o modelo de
-- MODELO_EMBEDDING no .env; se trocar o modelo, ajuste aqui e recrie o banco.
CREATE TABLE IF NOT EXISTS documentos (
    id          BIGSERIAL PRIMARY KEY,
    origem      TEXT NOT NULL,           -- id do ticket no conjunto de dados
    assunto     TEXT NOT NULL DEFAULT '',
    texto       TEXT NOT NULL,           -- o que o cliente escreveu
    resposta    TEXT NOT NULL,           -- o que o atendente respondeu
    categoria   TEXT NOT NULL,
    embedding   vector(384) NOT NULL     -- do assunto + texto
);

CREATE INDEX IF NOT EXISTS documentos_embedding_idx
    ON documentos USING hnsw (embedding vector_cosine_ops);

-- Registro de cada chamada ao modelo (Fase 4)
CREATE TABLE IF NOT EXISTS chamadas (
    id              BIGSERIAL PRIMARY KEY,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    origem          TEXT NOT NULL DEFAULT 'api',  -- api | avaliacao
    etapa           TEXT NOT NULL,       -- classificar | sugerir | juiz | agente
    versao_prompt   TEXT NOT NULL,
    modelo          TEXT NOT NULL,
    entrada         JSONB NOT NULL,
    resposta        JSONB,
    tokens_entrada  INTEGER,
    tokens_saida    INTEGER,
    custo_usd       NUMERIC(10, 6),
    tempo_ms        INTEGER,
    erro            TEXT
);

CREATE INDEX IF NOT EXISTS chamadas_criado_em_idx ON chamadas (criado_em);

-- Uma execução de avaliacao/rodar.py (Fase 4)
CREATE TABLE IF NOT EXISTS rodadas (
    id              TEXT PRIMARY KEY,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    versao_prompt   TEXT NOT NULL,
    modelo          TEXT NOT NULL,
    modelo_juiz     TEXT NOT NULL,
    versao_juiz     TEXT NOT NULL DEFAULT 'v1'
);

-- Nota de cada caso de teste em cada rodada
CREATE TABLE IF NOT EXISTS avaliacoes (
    id                      BIGSERIAL PRIMARY KEY,
    rodada                  TEXT NOT NULL REFERENCES rodadas (id) ON DELETE CASCADE,
    caso_id                 TEXT NOT NULL,
    categoria_esperada      TEXT NOT NULL,
    categoria_obtida        TEXT,
    categoria_certa         BOOLEAN NOT NULL DEFAULT false,
    resposta                TEXT,
    resposta_limpa          BOOLEAN,         -- regra: sem marcadores como <tel_num>
    nota_juiz               NUMERIC(3, 2),   -- 0.00 a 1.00
    comentario_juiz         TEXT,
    chamada_classificar_id  BIGINT REFERENCES chamadas (id),
    chamada_sugerir_id      BIGINT REFERENCES chamadas (id),
    chamada_juiz_id         BIGINT REFERENCES chamadas (id),
    erro                    TEXT,            -- preenchido quando alguma chamada falhou
    UNIQUE (rodada, caso_id)
);

-- Fila de tickets em que o agente trabalha (Fase 5). Dados de demonstração,
-- recriados por agente/dados_demo.py.
CREATE TABLE IF NOT EXISTS tickets (
    id               TEXT PRIMARY KEY,
    assunto          TEXT NOT NULL,
    texto            TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'aberto',
        -- aberto | em_andamento | aguardando_revisao | resolvido | escalado
    rascunho         TEXT,               -- resposta sugerida, à espera de um atendente
    motivo_escalacao TEXT,
    atualizado_em    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Resultado de cada caso de teste do agente: usou as ferramentas certas?
CREATE TABLE IF NOT EXISTS avaliacoes_agente (
    id              BIGSERIAL PRIMARY KEY,
    rodada          TEXT NOT NULL,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    versao_prompt   TEXT NOT NULL,
    modelo          TEXT NOT NULL,
    caso_id         TEXT NOT NULL,
    pedido          TEXT NOT NULL,
    passou          BOOLEAN NOT NULL,
    problemas       JSONB NOT NULL,      -- lista de textos; vazia quando passou
    ferramentas     JSONB NOT NULL,      -- chamadas feitas, na ordem
    status_final    TEXT,
    resposta        TEXT,
    custo_usd       NUMERIC(10, 6),
    tempo_ms        INTEGER,
    passos          INTEGER,
    UNIQUE (rodada, caso_id)
);
