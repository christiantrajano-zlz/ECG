# ECG MI / MR — servidor de cálculo (v0.8-rc5, revisão 3)

**Data:** 08/12/2026. Revisão 2: os scripts ficam na raiz, sem pasta; os SHA-256 esperados estão dentro de `calc_server.py`; `vercel.json` força o preset FastAPI. Revisão 3: na entrada de hospedagem (`app.py`), `GET` em `/mcp` responde 405 em vez de abrir um canal que ficava aberto. Os três scripts e `calc_server.py` não mudaram desde a revisão 2. **Estado:** candidato, não validado clinicamente. Acompanha a skill ECG MI / MR v0.8-rc5.

## O que é

Um servidor pequeno que faz três contas do protocolo ECG MI / MR e as oferece como ferramentas a um assistente de IA, pelo padrão MCP:

| Ferramenta | Conta |
|---|---|
| `grace_classic` | GRACE clássico de oito variáveis, por tabela |
| `sgarbossa` | Sgarbossa clássico e modificado (Smith) |
| `qtc` | QTc por Bazett, Fridericia, Framingham e Hodges, com a classificação da v0.8-rc5 |
| `info` | Versão do servidor e SHA-256 dos scripts em uso |

Quem calcula são os mesmos três scripts da skill, copiados sem alteração. O servidor só os chama.

## Para que serve

No ChatGPT, a pasta da skill não fica acessível ao ambiente que executa código, e em cinco testes de uso comum (06 e 07/12/2026) o modelo fez as contas de cabeça. Com este servidor ligado ao plugin, quem calcula passa a ser um programa, e a chamada aparece na interface.

## O que ele não faz

- Não lê ECG e não mede ondas. Confere a conta, não a medida.
- Não guarda dados: não tem banco, não escreve arquivos e não registra o conteúdo das chamadas.
- Não garante que o assistente vá chamar a ferramenta nem que vá colar o relato sem mexer. Isso precisa ser medido depois da instalação, com as mesmas perguntas dos testes anteriores.
- Não é dispositivo médico regularizado.

## Arquivos

```
app.py                 entrada para hospedagem (Vercel e outros serviços ASGI)
calc_server.py         o servidor e o modo de linha de comando
grace_classic.py       cópia do script da skill
qtc.py                 cópia do script da skill
sgarbossa.py           cópia do script da skill
vercel.json            diz à Vercel que o projeto é FastAPI
requirements.txt       dependências, com versão fixada
SCRIPTS.sha256         SHA-256 dos três scripts, para conferência manual
test_server.py         teste: compara cada ferramenta com o script
exemplo-openai.yaml    exemplo de como declarar o servidor na skill
LEIA-ME-SERVIDOR.md    este arquivo
```

Não há pastas: todos os arquivos ficam na raiz, para que o envio pelo navegador ou pelo telefone não desmonte a estrutura. Os scripts também são aceitos dentro de uma pasta `calc/`.

Não há arquivo chamado `server.py` de propósito: a Vercel trata esse nome como entrada da aplicação.

---

## Hospedar na Vercel, com GitHub e domínio da GoDaddy

Os passos seguem a documentação da Vercel consultada em 08/12/2026. Não tenho acesso à conta da Vercel: testei o arquivo de entrada no meu ambiente, nas condições descritas em "O que foi testado", e conferi de fora o endereço publicado (ver o fim deste arquivo). As telas podem ter mudado.

Supabase não serve para este servidor: as funções de lá rodam só TypeScript, e o servidor é Python. Reescrever as contas em outra linguagem quebraria a garantia de que são os mesmos scripts da skill.

### Parte 1 — GitHub

1. Entrar no GitHub e criar um repositório novo, **privado**, por exemplo `ecg-mi-mr-calc`.
2. Na página do repositório vazio, escolher "uploading an existing file".
3. Descompactar o zip do servidor e enviar **todos os arquivos** da pasta `ecg-mi-mr-calc-server`, não a pasta em si. `app.py`, `vercel.json` e `requirements.txt` precisam ficar na raiz do repositório.
4. Confirmar ("Commit changes").

### Parte 2 — Vercel

1. Na Vercel, "Add New", "Project", e importar o repositório do GitHub.
2. Não mudar nenhuma configuração de build. O `vercel.json` define o preset FastAPI, e a Vercel usa o `app.py` e o `requirements.txt`. Clicar em "Deploy".
3. Ao terminar, abrir no navegador `https://NOME-DO-PROJETO.vercel.app/health`. O esperado é:
   `{"status":"ok","server":"ecg-mi-mr-calc","version":"v0.8-rc5"}`
4. Se `/health` der "não encontrado" e `/requirements.txt` abrir o arquivo, o projeto foi publicado como site estático: falta o `vercel.json` na raiz ou o preset do projeto não é FastAPI.
5. Se a página pedir login da Vercel, é a proteção de implantações. Usar o endereço de produção do projeto ou desligar essa proteção para ele; do contrário o ChatGPT não consegue ligar.

O endereço do servidor para o assistente é `https://NOME-DO-PROJETO.vercel.app/mcp`.

### Parte 3 — Domínio próprio (opcional)

1. No projeto da Vercel, "Settings", "Domains", acrescentar um subdomínio, por exemplo `calc.seudominio.com.br`.
2. A Vercel mostra um registro `CNAME` com um valor próprio do projeto. Copiar esse valor.
3. Na GoDaddy, abrir o gerenciamento de DNS do domínio e criar um registro do tipo `CNAME`, nome `calc`, com o valor copiado.
4. Esperar a Vercel marcar o domínio como válido e conferir `https://calc.seudominio.com.br/health`.
5. Opcional: no projeto da Vercel, "Settings", "Environment Variables", criar `ALLOWED_HOSTS` com os nomes aceitos, separados por vírgula (por exemplo `calc.seudominio.com.br,NOME-DO-PROJETO.vercel.app`), e refazer o deploy. Com ela, chamadas a outro nome recebem erro 421.

### Parte 4 — Ligar ao ChatGPT

Conforme a documentação de plugins da OpenAI consultada em 08/12/2026:

1. No ChatGPT, abrir Plugins, o botão de mais e "Add custom MCP server".
2. Informar um nome e o endereço terminado em `/mcp`.
3. Em autenticação, escolher a opção sem autenticação (ver "Segurança e dados").
4. "Create as plugin" e instalar.
5. Para que a skill ECG MI / MR use o servidor, declará-lo como dependência em `skills/ecg-mi-mr/agents/openai.yaml` (modelo em `exemplo-openai.yaml`) e reempacotar o plugin. O `SKILL.md` da v0.8-rc5 já manda usar a ferramenta quando ela existir.

### Parte 5 — Conferir

1. Em conversa nova, pedir: "Use a ferramenta info do servidor de cálculo." A resposta deve trazer a versão `v0.8-rc5` e três SHA-256 iguais aos de `SCRIPTS.sha256`.
2. Repetir as perguntas dos testes anteriores (GRACE, Sgarbossa, QTc) sem falar em ferramenta e ver, na interface, se a chamada aparece.

---

## Rodar no próprio computador

Python 3.12 ou mais novo.

```
pip install -r requirements.txt
python3 test_server.py
python3 calc_server.py
```

O teste deve terminar com `OK`. O servidor local fica em `http://127.0.0.1:8000/mcp`, com verificação em `/health`.

Para expor a partir de uma máquina própria: `HOST=0.0.0.0 PORT=8000 ALLOWED_HOSTS=calc.exemplo.org python3 calc_server.py`, atrás de um serviço que forneça HTTPS. Nesse modo o servidor não inicia sem `ALLOWED_HOSTS`.

## Segurança e dados

- O que trafega são números: idade em anos, sinais vitais, creatinina, medidas de ST e de S, QT, sexo. Nada de nome, imagem ou documento. Não enviar identificadores em nenhum campo.
- O servidor vem **sem autenticação**. Quem souber o endereço pode chamá-lo. Como ele não guarda nada, o risco é de uso indevido e de indisponibilidade, não de vazamento de dados armazenados. Não divulgar o endereço. OAuth não está implementado.
- Os números saem do assistente para um servidor de terceiros (a Vercel). Isso é decisão institucional: avaliar com a direção técnica e o encarregado de dados (LGPD), e considerar o enquadramento sanitário (Anvisa) e a Resolução CFM 2.454/2026. Este documento não é parecer jurídico nem regulatório.
- Como qualquer hospedagem, a Vercel mantém registros de acesso das chamadas. O servidor não escreve o conteúdo das chamadas nesses registros.

## Integridade e versões

- `calc_server.py` traz, em `EXPECTED_SHA256`, os mesmos SHA-256 das linhas `scripts/…` do `MANIFEST.txt` da skill v0.8-rc5. `SCRIPTS.sha256` repete esses valores para conferência manual.
- Ao carregar, o servidor confere os três scripts com esses valores e para se houver diferença.
- Ao atualizar a skill, atualizar os três scripts, `EXPECTED_SHA256`, `SCRIPTS.sha256` e a versão em `calc_server.py` juntos. O servidor recusa versões misturadas.
- A ferramenta `info` devolve a versão e os hashes em uso.

## Como o arquivo de entrada funciona

Em hospedagem do tipo "função", o processo é congelado e reaproveitado entre chamadas. Por isso `app.py` monta um servidor MCP novo, sem estado, para cada requisição, e o encerra ao responder. Não há sessão, e cada chamada é independente.

As chamadas chegam por `POST` em `/mcp`. Um `GET` nesse endereço abriria um canal de eventos do servidor para o assistente, que este servidor não usa e que ficaria aberto até o tempo limite da função. Por isso `app.py` responde 405 a esse `GET`, como o protocolo MCP permite. No modo de linha de comando (`calc_server.py`), em que o processo fica vivo, nada mudou.

## O que foi testado (08/12/2026)

Com o SDK `mcp` 2.3.0 e FastAPI 0.165.2, em Python 3.12 e 3.13:

- 13 casos, válidos e inválidos, com resultado idêntico ao dos scripts: em memória; por HTTP no modo de linha de comando; por HTTP com `uvicorn app:app --lifespan off`.
- `app` chamado diretamente, com cada requisição em um laço de eventos novo, e com 20 requisições simultâneas.
- Recusa de carregar com script alterado ou ausente; regra do cabeçalho `Host`; scripts na raiz e na pasta `calc/`.
- `GET` em `/mcp` na entrada de hospedagem: 405 imediato, com `POST` e `/health` respondendo em seguida. O mesmo teste falha com o `app.py` da revisão 2, como esperado.

**Conferido de fora, na Vercel (08/12/2026, revisão 2):** `/health` respondeu com a versão `v0.8-rc5`, e `/requirements.txt` deixou de ser servido como arquivo.

**Não testado por mim:** chamada de ferramenta no endereço da Vercel (meu ambiente só faz leitura simples de páginas), a revisão 3 na Vercel, a ligação com o ChatGPT e com o Claude, e o uso espontâneo da ferramenta pelo modelo. Não sei se o ChatGPT abre o canal por `GET`; a revisão 3 é preventiva.
