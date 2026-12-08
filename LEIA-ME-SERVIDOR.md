# ECG MI / MR — servidor de cálculo (v0.8-rc6)

**Data:** 08/12/2026. **Estado:** candidato, não validado clinicamente. Acompanha a skill ECG MI / MR v0.8-rc6. **Skill e servidor têm de ser da mesma versão.**

Mudou em relação à v0.8-rc5 (revisão 3): ferramenta nova `killip`; scripts da v0.8-rc6; a linha de origem deixou de trazer a instrução "Colar o relato acima sem alteração", que passou para a descrição das ferramentas.

## O que é

Um servidor pequeno que faz quatro contas do protocolo ECG MI / MR e as oferece como ferramentas a um assistente de IA, pelo padrão MCP:

| Ferramenta | Conta |
|---|---|
| `grace_classic` | GRACE clássico de oito variáveis, por tabela |
| `killip` | Classe de Killip pela regra do protocolo, a partir dos achados informados; devolve a lista padrão de perguntas quando faltam dados |
| `sgarbossa` | Sgarbossa clássico e modificado (Smith) |
| `qtc` | QTc por Bazett, Fridericia, Framingham e Hodges, em milissegundos inteiros, com a classificação da v0.8-rc5 |
| `info` | Versão do servidor e SHA-256 dos scripts em uso |

Quem calcula são os mesmos quatro scripts da skill, copiados sem alteração. O servidor só os chama.

## Para que serve

No ChatGPT, a pasta da skill não fica acessível ao ambiente que executa código. Em cinco perguntas de uso comum com a v0.8-rc3, sem servidor (06 e 07/12/2026), o modelo fez as contas de cabeça. Em 08/12/2026, com a v0.8-rc5 e este servidor ligado, o programa foi chamado nas quatro perguntas que pediam conta e o relato foi colado sem alteração; em todas a skill foi chamada pela etiqueta, e foi uma execução por pergunta.

## O que ele não faz

- Não lê ECG, não mede ondas e não examina o paciente. Confere a conta e a regra, não a medida nem o exame.
- Não guarda dados: não tem banco, não escreve arquivos e não registra o conteúdo das chamadas.
- Não garante que o assistente vá chamar a ferramenta nem que vá colar o relato sem mexer. Isso se mede depois da instalação.
- Não é dispositivo médico regularizado.

## Arquivos

```
app.py                 entrada para hospedagem (Vercel e outros serviços ASGI)
calc_server.py         o servidor e o modo de linha de comando
grace_classic.py       cópia do script da skill
killip.py              cópia do script da skill
qtc.py                 cópia do script da skill
sgarbossa.py           cópia do script da skill
vercel.json            diz à Vercel que o projeto é FastAPI
requirements.txt       dependências, com versão fixada
SCRIPTS.sha256         SHA-256 dos quatro scripts, para conferência manual
test_server.py         teste: compara cada ferramenta com o script
exemplo-openai.yaml    exemplo de como declarar o servidor na skill
LEIA-ME-SERVIDOR.md    este arquivo
```

Não há pastas: todos os arquivos ficam na raiz, para que o envio pelo navegador ou pelo telefone não desmonte a estrutura. Os scripts também são aceitos dentro de uma pasta `calc/`.

Não há arquivo chamado `server.py` de propósito: a Vercel trata esse nome como entrada da aplicação.

---

## Atualizar um servidor que já está no ar (v0.8-rc5 para v0.8-rc6)

1. No repositório do GitHub, "Add file", "Upload files", escolher **os doze arquivos** desta pasta e confirmar ("Commit changes"). Os que já existem são substituídos; `killip.py` entra como novo.
2. A Vercel refaz a publicação sozinha. Conferir `https://SEU-ENDERECO/health`: o esperado é `"version":"v0.8-rc6"`.
3. Se o `/health` der erro depois do envio, o mais provável é envio parcial: o servidor recusa carregar quando um script não confere com o SHA-256 esperado ou quando as versões estão misturadas. Reenviar os doze arquivos.
4. No assistente, a lista de ferramentas do servidor pode ter ficado guardada. Se `killip` não aparecer, atualizar ou recriar a ligação com o servidor. Não sei como cada assistente faz isso; no ChatGPT, procurar a opção de atualizar as ferramentas do plugin ou criar o plugin de novo com o mesmo endereço.
5. Só então instalar a skill v0.8-rc6.

## Hospedar do zero na Vercel, com GitHub e domínio da GoDaddy

Os passos seguem a documentação da Vercel consultada em 08/12/2026. Não tenho acesso à conta da Vercel: testei o arquivo de entrada no meu ambiente, e a versão v0.8-rc5 foi conferida de fora no endereço publicado (ver o fim deste arquivo). As telas podem ter mudado.

Supabase não serve para este servidor: as funções de lá rodam só TypeScript, e o servidor é Python. Reescrever as contas em outra linguagem quebraria a garantia de que são os mesmos scripts da skill.

### Parte 1 — GitHub

1. Criar um repositório novo, **privado**, por exemplo `ecg-mi-mr-calc`.
2. Na página do repositório vazio, escolher "uploading an existing file".
3. Enviar **todos os arquivos** desta pasta, não a pasta em si. `app.py`, `vercel.json` e `requirements.txt` precisam ficar na raiz do repositório.
4. Confirmar ("Commit changes").

### Parte 2 — Vercel

1. "Add New", "Project", e importar o repositório do GitHub.
2. Não mudar nenhuma configuração de build. O `vercel.json` define o preset FastAPI. Clicar em "Deploy".
3. Abrir `https://NOME-DO-PROJETO.vercel.app/health`. O esperado é:
   `{"status":"ok","server":"ecg-mi-mr-calc","version":"v0.8-rc6"}`
4. Se `/health` der "não encontrado" e `/requirements.txt` abrir o arquivo, o projeto foi publicado como site estático: falta o `vercel.json` na raiz ou o preset do projeto não é FastAPI.
5. Se a página pedir login da Vercel, é a proteção de implantações. Usar o endereço de produção do projeto ou desligar essa proteção para ele.

O endereço do servidor para o assistente é `https://NOME-DO-PROJETO.vercel.app/mcp`.

### Parte 3 — Domínio próprio (opcional)

1. No projeto da Vercel, "Settings", "Domains", acrescentar um subdomínio, por exemplo `calc.seudominio.com.br`.
2. A Vercel mostra um registro `CNAME` com um valor próprio do projeto. Copiar esse valor.
3. Na GoDaddy, abrir o gerenciamento de DNS do domínio e criar um registro do tipo `CNAME`, nome `calc`, com o valor copiado.
4. Esperar a Vercel marcar o domínio como válido e conferir `https://calc.seudominio.com.br/health`.
5. Opcional: em "Settings", "Environment Variables", criar `ALLOWED_HOSTS` com os nomes aceitos, separados por vírgula, e refazer o deploy. Com ela, chamadas a outro nome recebem erro 421.

### Parte 4 — Ligar ao ChatGPT

Conforme a documentação de plugins da OpenAI consultada em 08/12/2026 e o que funcionou nesse dia:

1. Plugins, botão de mais, "Add custom MCP server".
2. Nome (sugestão: `ecg-mi-mr-calc`) e o endereço **terminado em `/mcp`**.
3. Em "Authentication", a opção sem autenticação. Com "OAuth" a tela acusa "Couldn't discover OAuth settings".
4. "Create as plugin".
5. Para que a skill declare o servidor como dependência, ver `exemplo-openai.yaml`. O formato foi lido por resumo da documentação; conferir no dia.

### Parte 5 — Conferir

1. Em conversa nova: "Use a ferramenta info do servidor de cálculo." A resposta deve trazer `v0.8-rc6` e quatro SHA-256 iguais aos de `SCRIPTS.sha256`.
2. Na Vercel, a aba "Logs" do projeto mostra cada chamada a `/mcp`, com horário, sem o conteúdo. Serve de prova de que o programa foi chamado, independente do que o assistente declarar.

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

- O que trafega são números e achados sem identificação: idade em anos, sinais vitais, creatinina, medidas de ST e de S, QT, sexo, achados do exame (estertores, terceira bulha e outros). Nada de nome, imagem ou documento. Não enviar identificadores em nenhum campo.
- O servidor vem **sem autenticação**. Quem souber o endereço pode chamá-lo. Como ele não guarda nada, o risco é de uso indevido e de indisponibilidade, não de vazamento de dados armazenados. Não divulgar o endereço. Manter o repositório privado. OAuth não está implementado.
- Os dados saem do assistente para um servidor de terceiros (a Vercel). Isso é decisão institucional: avaliar com a direção técnica e o encarregado de dados (LGPD), e considerar o enquadramento sanitário (Anvisa) e a Resolução CFM 2.454/2026. Este documento não é parecer jurídico nem regulatório.
- A Vercel mantém registros de acesso das chamadas. O servidor não escreve o conteúdo das chamadas nesses registros.

## Integridade e versões

- `calc_server.py` traz, em `EXPECTED_SHA256`, os mesmos SHA-256 das linhas `scripts/…` do `MANIFEST.txt` da skill v0.8-rc6. `SCRIPTS.sha256` repete esses valores para conferência manual.
- Ao carregar, o servidor confere os quatro scripts com esses valores e a versão escrita em cada um, e para se houver diferença.
- Ao atualizar a skill, atualizar os scripts, `EXPECTED_SHA256`, `SCRIPTS.sha256` e a versão em `calc_server.py` juntos.
- A ferramenta `info` devolve a versão e os hashes em uso.

## Como o arquivo de entrada funciona

Em hospedagem do tipo "função", o processo é congelado e reaproveitado entre chamadas. Por isso `app.py` monta um servidor MCP novo, sem estado, para cada requisição, e o encerra ao responder. Não há sessão, e cada chamada é independente.

As chamadas chegam por `POST` em `/mcp`. Um `GET` nesse endereço abriria um canal de eventos que este servidor não usa e que ficaria aberto até o tempo limite da função. `app.py` responde 405 a esse `GET`, como o protocolo MCP permite.

## O que foi testado (08/12/2026)

Com o SDK `mcp` 2.3.0 e FastAPI 0.165.2, em Python 3.12 e 3.13:

- 22 casos, válidos e inválidos, com resultado idêntico ao dos scripts: em memória; por HTTP no modo de linha de comando; por HTTP com `uvicorn app:app --lifespan off`.
- `app` chamado diretamente, com cada requisição em um laço de eventos novo, e com 20 requisições simultâneas.
- Recusa de carregar com script alterado, ausente ou de outra versão; regra do cabeçalho `Host`; `GET` em `/mcp` com 405 imediato.

**Conferido na Vercel com a v0.8-rc5 (08/12/2026):** `/health` respondendo; sete chamadas a `/mcp` no registro da Vercel, nos horários dos testes feitos no ChatGPT; relatos colados pelo ChatGPT idênticos aos dos scripts.

**Não testado por mim:** a v0.8-rc6 na Vercel; a ferramenta `killip` em qualquer assistente; o uso espontâneo das ferramentas pelo modelo com a v0.8-rc6.
