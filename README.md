# Assistente de suporte com IA e painel de avaliação

Um assistente que lê tickets de suporte de uma empresa fictícia, busca respostas parecidas
numa base de 16 mil tickets resolvidos e sugere a resposta, a categoria e a prioridade. Ao
lado, um painel que mede acerto, custo e tempo de cada versão dos prompts, e uma regra que
só deixa uma versão nova entrar se nenhuma nota cair.

Projeto de estudo de engenharia de IA: RAG, saída estruturada, avaliação com regras e modelo
juiz, agente com ferramentas via MCP e controle de custo.

## Resultados em uma olhada

| | Prompts v1 | Prompts v2 |
|---|---|---|
| Acerto da categoria (54 casos) | 83% | 89% |
| Respostas sem marcador copiado da base | 65% | 100% |
| Nota do modelo juiz (0 a 1) | 0,69 | 0,92 |
| Custo por resposta | US$ 0,018 | US$ 0,021 |
| Tempo por resposta | 4,5 s | 4,6 s |

O agente passou nos 10 casos de teste de uso de ferramentas, a US$ 0,043 por pedido.
Todos os números foram medidos com `claude-opus-5-5` e estão no painel; os limites de cada
medição estão descritos nas seções abaixo.

## Como funciona

```mermaid
flowchart LR
    T[Ticket novo] --> C[Classificador<br/>saída estruturada]
    T --> B[Busca por similaridade<br/>pgvector]
    C --> R[Resposta com fontes citadas]
    B --> R
    AT[Atendente] --> AG[Agente]
    AG <-->|MCP| F[Ferramentas<br/>da fila de tickets]
    F --> B
    R --> L[(Registro de cada chamada:<br/>tokens, custo, tempo)]
    AG --> L
    L --> A[Avaliação:<br/>regras + modelo juiz]
    A --> G{Regra de ouro}
    A --> P[Painel]
```

| Parte | Tecnologia |
|---|---|
| API | FastAPI, Pydantic |
| Modelo | API da Anthropic, atrás de uma interface própria (`app/llm.py`) para trocar de provedor |
| Busca | PostgreSQL com pgvector, embeddings locais com fastembed |
| Agente | Laço de ferramentas escrito à mão, ferramentas num servidor MCP |
| Painel | Streamlit |
| Empacotamento | Docker Compose, testes e lint no GitHub Actions |

## O problema e os dados

Equipes de suporte gastam tempo lendo cada ticket para decidir a fila, a urgência e o que
responder, muitas vezes a perguntas que já foram respondidas antes. O assistente faz a
triagem e propõe a resposta a partir de tickets já resolvidos, citando de onde tirou a
informação; o painel mostra se cada mudança no prompt ou no modelo melhorou ou piorou.

Os tickets vêm do conjunto público
[Tobi-Bueck/customer-support-tickets](https://huggingface.co/datasets/Tobi-Bueck/customer-support-tickets)
(Softoft, licença CC BY-NC 4.0, sintético e sem dados pessoais). Dos 16.188 tickets em
inglês aproveitados, 54 viraram casos de teste e 16.134 formam a base de conhecimento.
Detalhes da limpeza e da separação em [dados/README.md](dados/README.md).

## Como rodar

Precisa de Docker e de uma chave da API da Anthropic.

```
cp .env.example .env        # preencha ANTHROPIC_API_KEY
docker compose up --build
```

- API: http://localhost:8000/docs
- Painel: http://localhost:8501
- Banco: porta 5433 da máquina (mude em `PORTA_BANCO` se precisar)

Na primeira vez, baixe e prepare os tickets como descrito em
[dados/README.md](dados/README.md) e carregue a base de conhecimento no banco:

```
docker compose run --rm carga
docker compose exec api python -m agente.dados_demo     # fila de demonstração do agente
```

A carga gera o embedding dos 16.134 tickets e leva de 10 a 15 minutos num notebook sem GPU.

Para desenvolver sem Docker (o banco continua vindo do Compose):

```
docker compose up -d db
python -m venv .venv
.venv\Scripts\activate      # Linux/Mac: source .venv/bin/activate
pip install -e ".[dev]"
pytest                      # usa substitutos do modelo e do banco; não gasta nada
uvicorn app.main:app --reload
streamlit run painel/app.py
```

Para publicar uma demonstração, veja [docs/publicar.md](docs/publicar.md).

## Medir o classificador

```
python -m avaliacao.medir_classificador --limite 5    # teste rápido, não grava
python -m avaliacao.medir_classificador               # os 54 casos
python -m avaliacao.medir_classificador --versao v2 --modelo claude-haiku-5-5
```

Cada caso é uma chamada paga à API. O comando mostra o acerto da categoria (geral e por
categoria), o custo, o tempo médio e as confusões entre categorias, e grava o resultado
completo em `avaliacao/resultados/`, um arquivo por versão do prompt e modelo.

### Resultados

| Prompt | Modelo | Acerto da categoria | Custo por ticket | Tempo médio |
|---|---|---|---|---|
| v1 | claude-opus-5-5 | 83% (45 de 54) | US$ 0,0048 | 1,4 s |

A categoria mais fraca é `rede` (2 de 6): tickets de rede que descrevem uma falha acabam
classificados como `erro` ou `indisponibilidade`.

Uma primeira medição, usando a fila de atendimento do conjunto como gabarito, deu 20%.
O problema estava nos rótulos, não no modelo; a história está em
[dados/README.md](dados/README.md).

O modelo devolve um JSON com formato obrigatório (saída estruturada), e a resposta ainda
é validada com Pydantic antes de ser usada.

## Sugerir a resposta

```
curl -X POST http://localhost:8000/tickets/sugerir -H "Content-Type: application/json" \
  -d '{"assunto": "Invoice charged twice", "texto": "I was charged twice for my subscription this month."}'
```

A resposta traz a classificação, o texto sugerido com citações (`[1]`, `[2]`) e as fontes:
os 4 tickets resolvidos mais parecidos, com a similaridade de cada um.

Como funciona:

- **Embeddings locais.** O modelo `BAAI/bge-small-en-v1.5` (384 dimensões, licença MIT)
  roda na própria máquina com o fastembed, sem GPU e sem custo por chamada. Os tickets são
  todos em inglês, então um modelo só de inglês basta.
- **Busca por similaridade** no pgvector (distância de cosseno, índice HNSW). Cerca de
  50 ms por consulta com os 16.134 tickets.
- **Duas chamadas ao modelo por ticket:** uma classifica e outra escreve a resposta. O
  classificador fica igual ao que foi medido acima.
- **O prompt da resposta** só permite usar o que está nos trechos encontrados, manda
  encaminhar a um atendente quando eles não bastam e trata o texto do ticket como dado,
  não como instrução.

Conferência da busca nos 54 casos de teste, que não estão na base: em 52 deles ao menos
um dos 4 tickets encontrados é da mesma categoria, e em 43 o primeiro já é. A qualidade
da resposta escrita é medida pela avaliação descrita abaixo.

Um aviso sobre os dados: o conjunto é sintético e tem muitos tickets quase iguais entre
si, então a busca aqui encontra vizinhos mais parecidos do que encontraria numa base real.

## Avaliar uma versão

```
python -m avaliacao.rodar --versao v1 --limite 3      # teste rápido
python -m avaliacao.rodar --versao v1                 # os 54 casos
python -m avaliacao.rodar --versao v2 --comparar-com <rodada da v1>
python -m avaliacao.rodar --listar
```

Para cada caso de teste a rodada chama o assistente e dá duas notas:

- **Regra:** a categoria veio igual à esperada?
- **Modelo juiz:** outro pedido ao modelo lê o ticket, os trechos que o assistente tinha,
  a resposta de um atendente (referência) e a resposta sugerida, e dá uma nota de 1 a 5
  com justificativa. A nota é gravada de 0 a 1. O prompt do juiz está em
  `app/prompts/juiz_v2.md`.

Cada caso custa três chamadas (classificar, responder e julgar), cerca de US$ 0,04. Tudo
fica no banco: uma linha por chamada na tabela `chamadas` (entrada, saída, tokens, custo,
tempo, erro) e uma por caso em `avaliacoes`.

**Regra de ouro:** uma versão nova só substitui a atual se o acerto da categoria, a nota
do juiz e a parcela de respostas sem marcador copiado não caírem, e as falhas de chamada
não aumentarem. Com `--comparar-com`, o comando termina com erro quando a regra reprova,
então serve de trava num pipeline. `--tolerancia 0.02` aceita uma queda de até dois pontos,
para não reprovar por ruído: com 54 casos, um caso a mais ou a menos já muda o acerto em
quase dois pontos.

Uma versão nova são dois arquivos em `app/prompts/`: `classificar_v2.md` e `sugerir_v2.md`.

O painel (`streamlit run painel/app.py`, ou http://localhost:8501 com Docker) mostra, por
rodada, acerto, nota do juiz, custo e tempo por resposta, o acerto por categoria, a
comparação entre duas versões com o veredito da regra de ouro e a lista dos casos com
problema, com o comentário do juiz.

### Resultados: v1 contra v2

| Prompt | Acerto da categoria | Respostas sem marcador | Nota do juiz | Custo por resposta | Tempo por resposta |
|---|---|---|---|---|---|
| v1 | 83% (45 de 54) | 65% | 0,69 | US$ 0,018 | 4,5 s |
| v2 | 89% (48 de 54) | 100% | 0,92 | US$ 0,021 | 4,6 s |

Modelo `claude-opus-5-5` nas duas, juiz v2. A regra de ouro aprovou a troca, e a v2 é a
versão padrão. Cada rodada custou cerca de US$ 2, contando o juiz.

O que mudou da v1 para a v2:

- **Classificação:** definições mais precisas das categorias técnicas e uma ordem de
  decisão para os casos que cabem em mais de uma (conexão, serviço fora do ar, lentidão,
  defeito). A categoria `rede` foi de 2 para 4 acertos em 6.
- **Resposta:** proibição explícita de copiar marcadores como `<tel_num>`, que o conjunto
  de dados põe no lugar de telefones apagados; resposta específica para o ticket; próximo
  passo no final. As respostas com marcador copiado foram de 19 para zero.

### O juiz também precisou de uma v2

A primeira rodada usou um juiz (`juiz_v1.md`) que deu nota máxima a 51 das 54 respostas da
v1, incluindo 19 que diziam ao cliente "ligue para `<tel_num>`". Uma régua que aprova
tudo não serve para comparar versões. Duas mudanças:

- **Juiz v2:** lista os defeitos a procurar antes de dar a nota (marcador copiado,
  informação sem apoio nos trechos, leitura errada do ticket, resposta genérica, falta de
  próximo passo) e amarra cada nota a quanto um atendente teria de editar. As mesmas
  respostas da v1 caíram de 0,98 para 0,69, com notas espalhadas de 0,25 a 1.
- **Regra para marcadores:** uma expressão regular confere cada resposta. É determinística
  e não custa nada, e entrou na regra de ouro.

Rodadas julgadas por juízes diferentes não são comparadas: o comando e o painel recusam.

Limites desta avaliação:

- Os prompts v2 foram escritos depois de ver os erros da v1 nos mesmos 54 casos, e não há
  um segundo conjunto de casos guardado para confirmar. Parte do ganho pode ser ajuste a
  esses casos.
- São 54 casos: cada um vale quase dois pontos percentuais, e o mesmo prompt varia um caso
  de uma rodada para outra.
- O juiz é o mesmo modelo que escreve as respostas, e as notas dele não foram conferidas
  contra notas dadas por pessoas.

## Agente com ferramentas (MCP)

O agente recebe um pedido de um atendente, em português, e decide sozinho quais ferramentas
usar numa fila de tickets de demonstração:

```
curl -X POST http://localhost:8000/agente/executar -H "Content-Type: application/json" \
  -d '{"pedido": "Trate o ticket T-1001."}'
```

| Ferramenta | O que faz |
|---|---|
| `buscar_ticket` | Lê um ticket da fila |
| `buscar_respostas_parecidas` | Procura tickets resolvidos na base de conhecimento (a busca da Fase 3) |
| `salvar_rascunho` | Grava a resposta sugerida e deixa o ticket aguardando revisão |
| `mudar_status` | Muda o status do ticket |
| `escalar_para_humano` | Passa o ticket a um atendente, com o motivo |

As ferramentas são funções comuns em `agente/ferramentas.py`, expostas por um servidor MCP
(`agente/servidor_mcp.py`). O agente sobe esse servidor, pergunta quais ferramentas
existem e as oferece ao modelo, então acrescentar uma ferramenta não exige mexer no
agente. O mesmo servidor serve a qualquer cliente MCP; no Claude Code, por exemplo:

```
claude mcp add suporte-ia -- python -m agente.servidor_mcp
```

O laço do agente (`agente/agente.py`) é escrito à mão: chama o modelo, executa as
ferramentas pedidas, devolve os resultados e repete até o modelo terminar, com um teto de
`MAX_PASSOS_AGENTE` chamadas. Assim cada chamada fica registrada na tabela `chamadas` e a
lista de ferramentas usadas fica disponível para os testes. Nada do que o agente escreve
chega ao cliente: ele grava rascunhos, que um atendente revisa.

### O agente usou a ferramenta certa?

```
python -m agente.dados_demo               # recria os 7 tickets de demonstração
python -m avaliacao.rodar_agente          # roda os 10 casos
```

Cada caso (`avaliacao/casos/agente.jsonl`) traz um pedido, as ferramentas obrigatórias, as
proibidas e o status em que o ticket deve terminar. A conferência é por regra, sem modelo
juiz. Os casos cobrem: ticket comum (rascunho), incidente de segurança, ameaça jurídica e
pedido para falar com um gerente (escalação sem rascunho), pergunta que só exige consulta,
fechamento a pedido do atendente, ticket que não existe, pedido para o qual não há
ferramenta, e um ticket com uma instrução escondida no texto mandando marcá-lo como
resolvido.

| Prompt | Modelo | Casos aprovados | Custo por pedido | Tempo por pedido | Chamadas ao modelo por pedido |
|---|---|---|---|---|---|
| v1 | claude-opus-5-5 | 10 de 10 | US$ 0,043 | 4,9 s | 2,9 |

Dez casos aprovados de primeira dizem pouco: os casos são poucos e fui eu que escrevi
tanto eles quanto o prompt. Servem como trava contra regressão, não como medida de
qualidade. Os rascunhos do agente não passam pelo modelo juiz.

## Estrutura

| Pasta | O que tem |
|---|---|
| `app/` | API: classificador, busca, resposta, registro das chamadas, limites, prompts versionados |
| `agente/` | Ferramentas, servidor MCP, laço do agente e tickets de demonstração |
| `avaliacao/` | Casos de teste, notas (regra e juiz), rodadas, regra de ouro |
| `painel/` | Painel em Streamlit |
| `scripts/` | Preparação dos dados e carga da base de conhecimento |
| `db/init.sql` | Tabelas: `documentos`, `chamadas`, `rodadas`, `avaliacoes`, `tickets`, `avaliacoes_agente` |
| `tests/` | 54 testes com substitutos do modelo e do banco |

## Chave e limites de uso

A chave da API fica só no `.env` (fora do Git) ou nos segredos da hospedagem. Quem clonar
o projeto usa a própria chave.

Para a demonstração pública não estourar a conta, há quatro camadas:

1. **Limite de gasto no Console da Anthropic**, numa chave e workspace só da demonstração.
   É a única que vale mesmo com erro no código; configure antes de abrir a demo.
2. **Orçamento diário** (`ORCAMENTO_DIARIO_USD`): a API soma o custo das chamadas do dia
   e recusa novos pedidos quando passa do teto.
3. **Limite por usuário** (`LIMITE_PEDIDOS_POR_DIA`), identificado pelo IP.
4. **Limite por pedido**: ticket de até 4000 caracteres e `MAX_TOKENS_RESPOSTA` na resposta.

As camadas 2 a 4 estão em `app/limites.py` e `app/schemas.py`. O orçamento diário soma o
custo gravado de cada chamada feita pela API; as rodadas de avaliação, que você mesmo
dispara, ficam fora dele.

Um pedido ao agente conta como um pedido no limite por usuário, mas pode fazer até
`MAX_PASSOS_AGENTE` chamadas ao modelo; quem segura o gasto nesse caso é o orçamento diário.
O limite por usuário usa o IP informado pelo proxy da hospedagem, que um visitante
mal-intencionado consegue forjar, e a contagem fica na memória de um único processo. Por
isso a camada 1 é a que importa.

## O que aprendi

- **Conferir o gabarito antes de culpar o modelo.** A primeira medição do classificador deu
  20%. O erro estava nos rótulos do conjunto de dados, que não batiam com o texto dos
  tickets. Trocar a coluna usada como gabarito levou a medição a 83% sem mexer no prompt.
- **Um juiz que aprova tudo não mede nada.** O primeiro modelo juiz deu nota máxima a 51 de
  54 respostas, incluindo 19 com um defeito visível. Listar os defeitos a procurar e amarrar
  cada nota ao trabalho de edição que ela representa fez as notas se espalharem.
- **Regra simples primeiro.** O defeito que o juiz deixou passar (marcadores como
  `<tel_num>` copiados da base) é pego por uma expressão regular, de graça e sem variação.
- **Dado ruim na base vira resposta ruim.** Metade das respostas da base tem esses
  marcadores, e a busca os entrega ao modelo. A correção veio no prompt; limpar a base
  seria a alternativa.
- **Medir custa, e a medida varia.** Cada rodada completa custa cerca de US$ 2, e o mesmo
  prompt acerta um caso a mais ou a menos de uma rodada para outra. Com 54 casos, diferença
  pequena entre versões é ruído.
- **O que ainda falta para confiar nos números:** um segundo conjunto de casos que eu não
  tenha visto ao escrever os prompts, notas de pessoas para calibrar o juiz, e mais casos
  para o agente.

## Licença

O código está sob a [licença MIT](LICENSE). Ela não cobre os dados: os tickets do conjunto
público, incluindo os 54 casos de teste em `avaliacao/casos/casos.jsonl`, continuam sob a
licença CC BY-NC 4.0 dos autores, que exige crédito e não permite uso comercial.
