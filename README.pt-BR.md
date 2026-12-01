# Vagas de Estágio Dev — n8n + Notion + Claude

🇺🇸 [Read in English](README.md) · 🇧🇷 Português

Busca vagas de **estágio em desenvolvimento no Brasil**, pontua cada uma contra
o seu perfil com a Claude API, e grava no Notion só o que passar de 70% de
compatibilidade. Roda sozinho 2× por dia e também sob demanda, quando a Hermess
chamar pelo WhatsApp.

```
                    ┌───────────────────────────────────────────┐
  Hermess (WhatsApp)│  POST /webhook/buscar-vagas               │
        │           │                                           │
        ▼           ▼                                           │
  ┌──────────────────────┐   POST /search   ┌──────────────────┐│
  │        n8n           │─────────────────▶│   reach-bridge   ││
  │  (workflow de 13 nós)│◀─────────────────│  FastAPI :8765   ││
  └──────────┬───────────┘   37 vagas       └────────┬─────────┘│
             │                                       │          │
             │ 1 chamada por vaga nova               ├─ LinkedIn (guest API)
             ▼                                       ├─ Gupy     (Jina Reader)
      ┌──────────────┐                               └─ Indeed   (bloqueado ⚠)
      │  Claude API  │  score 0-100 + motivo
      │  (Opus 5)    │
      └──────┬───────┘
             │  só o que passa de 70%
             ▼
      ┌──────────────┐
      │    Notion    │
      └──────────────┘
```

---

## O que funciona, e o que não

Tudo abaixo foi testado de verdade contra a web em 21/08/2026, não é estimativa.

| Fonte | Situação | Como |
|---|---|---|
| **LinkedIn** | ✅ funciona | `jobs-guest` API pública — título, empresa, cidade, data **e a descrição completa** (1.6k–4.5k caracteres), sem login e sem cookie. |
| **Gupy** | ✅ funciona | Portal público lido via Jina Reader. Traz título, empresa, cidade e data. Não traz descrição — o card do portal não tem. |
| **Indeed** | ❌ bloqueado | Cloudflare (`Just a moment...`). Sem endpoint anônimo; a API de publisher foi descontinuada. Ver abaixo. |

Um teste real da bridge (3 termos de busca × 3 fontes): **50 vagas brutas → 37
únicas depois da deduplicação, em 2,9 segundos.**

### Sobre o Indeed

O adapter está pronto e ligado, mas o Cloudflare barra o acesso anônimo. Ele
**nunca devolve lista vazia em silêncio** — reporta o motivo no campo
`stats.notes` da resposta, e esse aviso sobe até a mensagem que a Hermess manda
no WhatsApp. Se o Indeed abrir, ele volta a funcionar sozinho.

Única saída conhecida: uma `JINA_API_KEY` (a tier paga do Reader renderiza JS e
*às vezes* passa). Avaliei o **Programathor** como substituto e **descartei** —
a listagem dele não renderiza para o Reader, só devolve links de filtro.

Na prática, LinkedIn + Gupy cobrem bem o mercado de estágio em dev no BR.

### Sobre o `agent-reach`

Você pediu o [`Panniantong/Agent-Reach`](https://github.com/Panniantong/Agent-Reach)
(73.9k ⭐), e a intenção está respeitada — mas vale explicar a forma.

O Agent-Reach **não é uma API**: é uma camada de capacidade em CLI (instala,
diagnostica e roteia backends) feita para um *agente* usar por shell. Ele não
sobe servidor HTTP nem MCP. Como aqui existem **dois** consumidores — o n8n e a
Hermess — a integração virou um serviço HTTP (`reach-bridge`) que usa a mesma
estratégia de leitura que o Agent-Reach usaria: guest APIs públicos e o **Jina
Reader**, que é exatamente o backend do canal `web` dele.

Ganho concreto: LinkedIn sem cookie. O README do próprio Agent-Reach recomenda
**conta descartável** para os canais que exigem cookie, porque raspar logado
fere o ToS e arrisca banimento. O caminho `jobs-guest` evita isso inteiro.

Se quiser o Agent-Reach instalado na VPS para a Hermess usar em *outras* coisas
(Twitter, Reddit, YouTube, GitHub), ele convive numa boa — só não é o que move
este workflow.

---

## Instalação

### 1. Subir a bridge

```bash
cd ~/vagas-estagio-dev
cp .env.example .env

# gere os dois segredos
echo "BRIDGE_API_KEY=$(openssl rand -hex 24)"   # cole no .env
echo "N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)" # cole no .env

docker compose up -d --build
docker compose logs -f reach-bridge   # espere "Application startup complete"
```

> **Já tem n8n rodando na VPS?** Apague o bloco `n8n:` do `docker-compose.yml`,
> suba só a bridge, e conecte o seu container à rede:
> ```bash
> docker network connect vagas-estagio-dev_vagas <nome-do-seu-n8n>
> ```
> O endereço `http://reach-bridge:8765` passa a funcionar de dentro dele.

Teste (de dentro da rede do Docker):

```bash
docker compose exec n8n wget -qO- http://reach-bridge:8765/health
```

### 2. Preparar o Notion

Siga [`notion/SCHEMA.md`](notion/SCHEMA.md) — os nomes das propriedades precisam
bater exatamente, e tem um passo de permissão que derruba quase todo mundo.

### 3. Credenciais no n8n

`Settings → Credentials → Add credential`. São três, todas do tipo
**Header Auth**:

| Nome da credencial | Name | Value |
|---|---|---|
| `reach-bridge X-API-Key` | `X-API-Key` | o `BRIDGE_API_KEY` do `.env` |
| `Notion Authorization Bearer` | `Authorization` | `Bearer ntn_seu_token_aqui` |
| `Anthropic x-api-key` | `x-api-key` | sua chave de <https://console.anthropic.com> |

> Header Auth genérico em vez das credenciais nativas de propósito: assim o
> workflow controla explicitamente os headers `Notion-Version` e
> `anthropic-version`, sem depender do que cada versão do n8n injeta.

### 4. Importar o workflow

`Workflows → ⋯ → Import from File` → `n8n/workflow-vagas-estagio.json`.

Depois abra o nó **Configuração** e ajuste:

- `notion_db_id` — o ID da sua database.
- `perfil_system` — **o mais importante.** O texto vem com um perfil de exemplo;
  troque pela sua stack real, sua cidade, e o que você não quer receber. A
  qualidade do corte de 70% depende quase inteiramente daqui.
- `corte_minimo` — 70.

Reassocie as três credenciais nos nós que as usam (o n8n não casa por ID entre
instalações) e **ative** o workflow.

---

## Como rodar

**Automático:** 08:17 e 18:17, dias úteis. Os minutos quebrados são de
propósito — todo mundo agenda no `:00` e é o pior horário pra bater em API.

**Manual:** botão *Execute workflow* no n8n.

**Pela Hermess:**

```bash
curl -X POST https://SEU-N8N/webhook/buscar-vagas \
  -H 'content-type: application/json' \
  -d '{"remote_only": true, "since_days": 3}'
```

Body é todo opcional: `keywords[]`, `sources[]`, `location`, `since_days`,
`remote_only`, `limit_per_source`.

A resposta já vem pronta pro WhatsApp:

```json
{
  "texto": "🔎 Busca de estágio concluída.\n37 vagas encontradas, 6 acima de 70%...",
  "total_encontradas": 37,
  "aprovadas": 6,
  "gravadas_no_notion": 6,
  "vagas": [ ... ]
}
```

A Hermess só precisa mandar o campo `texto`. Se ela usa definição de tool em
JSON, isto basta:

```json
{
  "name": "buscar_vagas_estagio",
  "description": "Busca vagas de estágio em desenvolvimento no LinkedIn e na Gupy, pontua a compatibilidade com o perfil da Isis e salva no Notion as que passarem de 70%. Retorna um resumo pronto para enviar.",
  "input_schema": {
    "type": "object",
    "properties": {
      "remote_only": { "type": "boolean", "description": "Só vagas remotas" },
      "since_days":  { "type": "integer", "description": "Janela em dias (1-30)" },
      "keywords":    { "type": "array", "items": { "type": "string" } }
    }
  }
}
```

---

## Custo

O scoring usa **`claude-opus-5`**. Só vaga **nova** é pontuada — o que já está
no Notion é descartado antes de chegar na LLM.

| Momento | Vagas pontuadas | Custo aproximado |
|---|---|---|
| Primeira execução | ~37 | ~US$ 0,70 |
| Dia normal | 3–8 novas | ~US$ 0,10 |
| Mês | — | ~US$ 3 a 5 |

O nó usa `effort: 'low'`, que é o suficiente pra uma classificação curta.
Prompt caching não ajudaria: o system prompt tem ~450 tokens e o mínimo
cacheável é ~1024. Se quiser gastar menos, dá pra trocar `claude-opus-5` por
`claude-sonnet-5` no nó **Claude: compatibilidade** — a decisão é sua; o Opus
erra menos em julgar "isso é estágio de verdade?".

---

## Detalhes que importam

**Deduplicação em duas camadas.** A bridge normaliza a URL (tira `?refId=`,
`?jobBoardSource=` etc.) e também compara `(título, empresa)` — a mesma vaga
aparece no LinkedIn e na Gupy com URLs completamente diferentes. Depois, o
workflow consulta o Notion vaga a vaga antes de pontuar, então nada é gravado
nem pago duas vezes.

**Remoto.** A heurística lê "remoto/home office/presencial/híbrido" e dá
precedência ao presencial (vaga híbrida quase sempre cita "remoto" no texto).
O valor final que vai pro Notion é o do **Claude**, que leu a descrição inteira.

**Limites de taxa.** Notion em lotes de 3/s (o limite deles), Claude em 4/s,
e as descrições do LinkedIn com no máximo 4 requisições simultâneas — o
`jobs-guest` devolve 429 rápido se você forçar.

**Falha isolada.** Os nós de rede usam `onError: continueRegularOutput`. Uma
vaga que falhe no scoring fica com 0, é barrada pelo corte e aparece no campo
`erro_scoring`, sem derrubar as outras 36.

**Segurança.** A bridge não publica porta no host — só existe na rede interna
do Docker, e ainda exige `X-API-Key`. Não adicione um `ports:` a ela.

---

## Desenvolvimento local

```bash
cd bridge
uv venv .venv --python 3.12          # 3.14 não tem wheel de lxml/pydantic-core
uv pip install --python .venv/bin/python -r requirements.txt
BRIDGE_API_KEY=teste ./.venv/bin/uvicorn main:app --port 8765

curl -s -X POST localhost:8765/search \
  -H 'content-type: application/json' -H 'X-API-Key: teste' \
  -d '{"since_days":14,"limit_per_source":10}' | jq '.stats'
```

| Rota | O que faz |
|---|---|
| `GET /health` | Status por fonte, sem buscar nada. |
| `GET /sources` | Fontes registradas. |
| `POST /search` | Busca, deduplica e devolve vagas normalizadas. |

### Estrutura

```
bridge/
├── main.py                # FastAPI: /health, /sources, /search + dedup
├── models.py              # Job normalizado, detecção de remoto, URL canônica
├── http_utils.py          # client HTTP, Jina Reader, detector de anti-bot
├── markdown_utils.py      # parser do markdown do Jina (colchetes aninhados)
└── adapters/
    ├── linkedin.py        # guest API + descrição completa
    ├── gupy.py            # portal via Jina
    └── indeed.py          # melhor esforço; reporta o bloqueio
n8n/workflow-vagas-estagio.json
notion/SCHEMA.md
```

Para adicionar uma fonte: crie `adapters/nova.py` com `NAME`, `REQUIRES_AUTH` e
`async def search(...) -> tuple[list[Job], str]`, e registre em
`adapters/__init__.py`. O resto (dedup, scoring, Notion) não muda.
