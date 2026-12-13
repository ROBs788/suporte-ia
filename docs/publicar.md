# Publicar uma demonstração

O caminho mais direto é um servidor com Docker (uma VPS pequena), porque roda o mesmo
`docker-compose.yml` usado no desenvolvimento. O contêiner da API carrega o modelo de
embedding na memória; reserve pelo menos 2 GB de RAM para o conjunto.

## Antes de abrir ao público

1. **Chave só da demonstração.** No Console da Anthropic, crie um workspace separado, defina
   um limite de gasto mensal baixo e gere uma chave dentro dele. É essa chave que vai para o
   servidor. Se ela vazar ou o código falhar, o prejuízo fica no limite do workspace.
2. **Limites no `.env` do servidor:** `ORCAMENTO_DIARIO_USD`, `LIMITE_PEDIDOS_POR_DIA` e
   `MAX_PASSOS_AGENTE`. Um pedido de sugestão custa cerca de US$ 0,02 e um pedido ao agente,
   cerca de US$ 0,04.
3. **Senha do banco:** troque `POSTGRES_PASSWORD` (o padrão `suporte` é só para a máquina
   local). A porta do banco só é publicada em `127.0.0.1`.
4. **Modelo mais barato, se quiser:** `MODELO=claude-haiku-5-5` reduz bastante o custo.
   Rode `python -m avaliacao.rodar --modelo claude-haiku-5-5` antes, para saber o que muda
   no acerto.

## Subir

No servidor, com o repositório clonado e o `.env` preenchido:

```
docker compose up -d --build
docker compose exec api python -m agente.dados_demo
```

## Levar a base de conhecimento

Gerar os embeddings de novo no servidor leva de 10 a 15 minutos e exige baixar o conjunto
de dados. A alternativa é copiar a tabela pronta da sua máquina:

```
# na sua máquina
docker compose exec -T db pg_dump -U suporte -Fc -t documentos suporte > documentos.dump

# no servidor, depois de enviar o arquivo
docker compose exec -T db pg_restore -U suporte -d suporte --clean --if-exists < documentos.dump
```

O mesmo vale para as tabelas `rodadas`, `avaliacoes`, `chamadas` e `avaliacoes_agente`, se
você quiser que o painel público mostre as rodadas feitas na sua máquina (acrescente um
`-t` para cada uma).

## Endereço público e HTTPS

Publique a API (porta 8000) e o painel (porta 8501) atrás de um proxy com HTTPS, como o
Caddy ou o Nginx. O Streamlit usa WebSocket, então o proxy precisa repassar a conexão com
upgrade (o Caddy faz isso sozinho).

A API já roda com `--proxy-headers`, para enxergar o IP do visitante informado pelo proxy.

## O que fica exposto

- `/docs` e as duas rotas da API, protegidas pelos limites de uso.
- O painel, que só lê o banco e não chama o modelo.
- A fila de demonstração do agente pode ser alterada por qualquer visitante (é o que o
  agente faz). Para voltar ao estado inicial: `docker compose exec api python -m agente.dados_demo`.

## Depois de publicar

- Faça um pedido de teste e confira no painel se ele aparece em "Uso da API hoje".
- Faça pedidos até passar de `LIMITE_PEDIDOS_POR_DIA` e confira se a API responde 429.
