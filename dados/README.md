# Dados

## Origem

- **Conjunto:** [Tobi-Bueck/customer-support-tickets](https://huggingface.co/datasets/Tobi-Bueck/customer-support-tickets), no Hugging Face, criado por Softoft.
- **Arquivo usado:** `aa_dataset-tickets-multi-lang-5-2-50-version.csv` (26 MB, 28.587 tickets em inglês e alemão).
- **Licença:** CC BY-NC 4.0. Permite uso não comercial com atribuição; este projeto é de estudo e portfólio.
- **Natureza:** tickets sintéticos, sem dados pessoais.

## Como baixar

O arquivo bruto não entra no Git. Para baixar de novo:

```
curl -L -o dados/brutos/aa_dataset-tickets-multi-lang-5-2-50-version.csv https://huggingface.co/datasets/Tobi-Bueck/customer-support-tickets/resolve/main/aa_dataset-tickets-multi-lang-5-2-50-version.csv
python scripts/preparar_dados.py
```

## Limpeza

- Ficam só os tickets em inglês (12.249 em alemão descartados).
- Saem os tickets com texto ou resposta de menos de 30 caracteres (150).
- As quebras de linha, que vêm como `\n` literal, viram quebras de verdade, e espaços repetidos são reduzidos.

Sobram 16.188 tickets.

## De onde vem a categoria

A categoria é a etiqueta principal de cada ticket (coluna `tag_1`), agrupada em 9 categorias. Etiquetas raras ou vagas viram `outros`.

A escolha óbvia seria a fila de atendimento (coluna `queue`), e foi a primeira tentativa. Não serve: em boa parte dos tickets a fila não tem relação com o texto. Só 14% dos tickets da fila de devoluções mencionam devolução, troca ou reembolso, e há invasões de sistema rotuladas como RH. Com a fila como gabarito, o classificador acertava 20% dos casos, pouco acima do acaso (10%). As etiquetas batem com o texto: 99% dos tickets com a etiqueta `Billing` falam de cobrança.

A prioridade do conjunto tem o mesmo problema da fila e não é usada como gabarito. O classificador sugere uma prioridade, mas ela ainda não é medida.

| Categoria | Etiquetas de origem | Tickets na base |
|---|---|---|
| `seguranca` | Security | 3.287 |
| `erro` | Bug, Crash | 3.081 |
| `feedback` | Feedback | 2.134 |
| `recurso` | Feature | 1.806 |
| `desempenho` | Performance | 1.788 |
| `outros` | todas as demais | 1.310 |
| `indisponibilidade` | Outage, Disruption | 938 |
| `cobranca` | Billing | 830 |
| `rede` | Network | 612 |
| `documentacao` | Documentation | 348 |

## Separação

- **Casos de teste:** 54 tickets, 6 de cada uma das 9 categorias (sem `outros`), sorteados com semente fixa. Ficam em `avaliacao/casos/casos.jsonl` e entram no Git, para a avaliação ser reproduzível.
- **Base de conhecimento:** os outros 16.134, em `dados/processados/base_conhecimento.jsonl` (fora do Git).

Nenhum caso de teste aparece na base, para a busca não encontrar a própria resposta esperada.

## Limitações conhecidas

- Os rótulos são sintéticos e cada ticket tem várias etiquetas; a principal nem sempre é a única razoável. Um ticket de rede que também descreve um erro pode estar certo nas duas.
- A checagem de que as etiquetas batem com o texto foi feita por palavras-chave, não por revisão manual.
- Os casos de teste têm 6 por categoria, e a base é desbalanceada. O acerto medido trata todas as categorias com o mesmo peso.
- Não há gabarito confiável de prioridade.
