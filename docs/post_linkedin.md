# Rascunho do post para o LinkedIn

> Rascunho para você reescrever com as suas palavras. Troque os dois links e anexe uma
> captura do painel com a comparação entre v1 e v2.

Construí um assistente de suporte com IA do zero para aprender a parte que quase ninguém
mostra: como saber se a IA melhorou ou piorou.

O assistente lê um ticket, busca casos parecidos numa base de 16 mil tickets resolvidos e
sugere categoria, prioridade e resposta, citando as fontes. Ao lado dele há um painel que
mede cada versão dos prompts.

Três coisas que aprendi medindo:

1. A primeira medição deu 20% de acerto. O problema não era o modelo: os rótulos do
conjunto de dados não batiam com o texto dos tickets. Corrigido o gabarito, 83%.

2. Meu primeiro "modelo juiz" deu nota máxima a 51 de 54 respostas, incluindo 19 que diziam
ao cliente "ligue para <tel_num>". Um juiz que aprova tudo não mede nada. Reescrevi os
critérios e somei uma checagem simples por regra.

3. Com a régua consertada, a versão 2 dos prompts levou o acerto de 83% para 89%, zerou as
respostas com esse defeito e subiu a nota do juiz de 0,69 para 0,92, a cerca de 2 centavos
de dólar por resposta. Uma regra só deixa a versão nova entrar se nenhuma nota cair.

Também tem um agente que trata uma fila de tickets com ferramentas expostas via MCP: ele
escala para uma pessoa os casos de segurança e jurídicos e ignora instruções escondidas no
texto do ticket.

O que ainda falta, e está escrito no README: mais casos de teste e notas de pessoas para
calibrar o juiz. São 54 casos; diferença pequena entre versões ainda é ruído.

Stack: Python, FastAPI, PostgreSQL com pgvector, API da Anthropic, MCP, Streamlit, Docker.

Código: [link do repositório]
Demonstração: [link da demonstração]
