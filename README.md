# Internship Job Radar · n8n + Notion + Claude

🇺🇸 English · 🇧🇷 [Leia em português](README.pt-BR.md)

Finds **software development internships in Brazil**, scores each listing against your profile with the Claude API,
and saves to Notion only the ones above 70% compatibility. It runs on its own twice a day and on demand, when a
WhatsApp assistant (Hermes) calls it.

```
                    ┌───────────────────────────────────────────┐
  Hermes (WhatsApp) │  POST /webhook/buscar-vagas               │
        │           │                                           │
        ▼           ▼                                           │
  ┌──────────────────────┐   POST /search   ┌──────────────────┐│
  │        n8n           │─────────────────▶│   reach-bridge   ││
  │  (13-node workflow)  │◀─────────────────│  FastAPI :8765   ││
  └──────────┬───────────┘   37 listings    └────────┬─────────┘│
             │                                       │          │
             │ 1 call per new listing                ├─ LinkedIn (guest API)
             ▼                                       ├─ Gupy     (Jina Reader)
      ┌──────────────┐                               └─ Indeed   (blocked ⚠)
      │  Claude API  │  score 0-100 + reason
      └──────┬───────┘
             │  only what scores above 70%
             ▼
      ┌──────────────┐
      │    Notion    │
      └──────────────┘
```

## Highlights

- **Python scraping microservice** (FastAPI) with pluggable source adapters and anti-bot detection.
- **LLM-as-a-judge scoring** with the Claude API, returning a 0-100 score and a reason per listing.
- **Two-layer deduplication**: canonical URLs plus `(title, company)` matching, then a Notion lookup before scoring,
  so nothing is stored or paid for twice.
- **Rate limiting and fault isolation**: per-API throttling and `continueRegularOutput` so one failure never takes down
  the batch.
- **Secure by default**: the bridge publishes no host port, lives only on the internal Docker network and requires an
  API key.
- **Cheap to run**: about US$ 3 to 5 per month.

---

## What works and what doesn't

Everything below was tested live against the web on 2026-08-21; none of it is an estimate.

| Source | Status | How |
|---|---|---|
| **LinkedIn** | ✅ works | Public `jobs-guest` API: title, company, city, date **and the full description** (1.6k–4.5k characters), with no login and no cookie. |
| **Gupy** | ✅ works | Public portal read through Jina Reader. Returns title, company, city and date. No description: the portal card does not have one. |
| **Indeed** | ❌ blocked | Cloudflare (`Just a moment...`). No anonymous endpoint, and the publisher API was discontinued. See below. |

A real bridge run (3 search terms × 3 sources): **50 raw listings → 37 unique after deduplication, in 2.9 seconds.**

### About Indeed

The adapter is ready and enabled, but Cloudflare blocks anonymous access. It **never silently returns an empty
list**: it reports the reason in the `stats.notes` field of the response, and that warning reaches the WhatsApp
message. If Indeed opens up, it starts working again on its own.

The only known way around it is a `JINA_API_KEY` (the paid Reader tier renders JS and *sometimes* gets through).
Programathor was evaluated as a replacement and **dropped**: its listing page does not render for the Reader, only
filter links come back.

In practice, LinkedIn + Gupy cover the Brazilian dev internship market well.

### About `agent-reach`

The original request was to use [`Panniantong/Agent-Reach`](https://github.com/Panniantong/Agent-Reach). Agent-Reach
**is not an API**: it is a CLI capability layer (installs, diagnoses and routes backends) meant for an *agent* to use
through a shell. It runs no HTTP or MCP server. Since this project has **two** consumers, n8n and the WhatsApp
assistant, the integration became an HTTP service (`reach-bridge`) that uses the same reading strategy Agent-Reach
would: public guest APIs and **Jina Reader**, which is exactly the backend of its `web` channel.

Concrete gain: LinkedIn without cookies. Agent-Reach's own README recommends a **throwaway account** for cookie-based
channels, because scraping while logged in breaks the ToS and risks a ban. The `jobs-guest` path avoids that entirely.

---

## Installation

### 1. Start the bridge

```bash
cd ~/vagas-estagio-dev
cp .env.example .env

# generate the two secrets
echo "BRIDGE_API_KEY=$(openssl rand -hex 24)"     # paste into .env
echo "N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)" # paste into .env

docker compose up -d --build
docker compose logs -f reach-bridge   # wait for "Application startup complete"
```

> **Already running n8n on your server?** Delete the `n8n:` block from `docker-compose.yml`, start only the bridge, and
> connect your container to the network:
> ```bash
> docker network connect vagas-estagio-dev_vagas <your-n8n-container>
> ```
> `http://reach-bridge:8765` then works from inside it.

Test (from inside the Docker network):

```bash
docker compose exec n8n wget -qO- http://reach-bridge:8765/health
```

### 2. Prepare Notion

Follow [`notion/SCHEMA.md`](notion/SCHEMA.md): property names must match exactly, and there is a permission step that
trips up almost everyone.

### 3. Credentials in n8n

`Settings → Credentials → Add credential`. There are three, all of type **Header Auth**:

| Credential name | Name | Value |
|---|---|---|
| `reach-bridge X-API-Key` | `X-API-Key` | the `BRIDGE_API_KEY` from `.env` |
| `Notion Authorization Bearer` | `Authorization` | `Bearer ntn_your_token_here` |
| `Anthropic x-api-key` | `x-api-key` | your key from <https://console.anthropic.com> |

> Generic Header Auth instead of the native credentials is on purpose: the workflow explicitly controls the
> `Notion-Version` and `anthropic-version` headers, without depending on what each n8n version injects.

### 4. Import the workflow

`Workflows → ⋯ → Import from File` → `n8n/workflow-vagas-estagio.json`.

Then open the **Configuração** node and set:

- `notion_db_id`: your database ID.
- `perfil_system`: **the most important one.** It ships with a sample profile; replace it with your real stack, your
  city and what you don't want to receive. The quality of the 70% cut depends almost entirely on this.
- `corte_minimo`: 70.

Re-link the three credentials in the nodes that use them (n8n does not match them by ID across installs) and
**activate** the workflow.

---

## Running

**Automatic:** 08:17 and 18:17 on weekdays. The odd minutes are deliberate: everyone schedules at `:00`, the worst time
to hit an API.

**Manual:** the *Execute workflow* button in n8n.

**From the WhatsApp assistant:**

```bash
curl -X POST https://YOUR-N8N/webhook/buscar-vagas \
  -H 'content-type: application/json' \
  -d '{"remote_only": true, "since_days": 3}'
```

The body is optional: `keywords[]`, `sources[]`, `location`, `since_days`, `remote_only`, `limit_per_source`.

The response is ready for WhatsApp (message text in Portuguese):

```json
{
  "texto": "🔎 Busca de estágio concluída.\n37 vagas encontradas, 6 acima de 70%...",
  "total_encontradas": 37,
  "aprovadas": 6,
  "gravadas_no_notion": 6,
  "vagas": [ ... ]
}
```

The assistant only needs to send the `texto` field. If it uses JSON tool definitions, this is enough:

```json
{
  "name": "buscar_vagas_estagio",
  "description": "Searches LinkedIn and Gupy for software development internships, scores how well each one matches the candidate profile and saves those above 70% to Notion. Returns a summary ready to send.",
  "input_schema": {
    "type": "object",
    "properties": {
      "remote_only": { "type": "boolean", "description": "Remote listings only" },
      "since_days":  { "type": "integer", "description": "Time window in days (1-30)" },
      "keywords":    { "type": "array", "items": { "type": "string" } }
    }
  }
}
```

---

## Cost

Scoring uses the model configured in the **Claude: compatibilidade** node. Only **new** listings are scored: anything
already in Notion is dropped before it reaches the LLM.

| Moment | Listings scored | Approximate cost |
|---|---|---|
| First run | ~37 | ~US$ 0.70 |
| Normal day | 3–8 new | ~US$ 0.10 |
| Month | — | ~US$ 3 to 5 |

The node uses `effort: 'low'`, which is enough for a short classification. Prompt caching would not help: the system
prompt is ~450 tokens and the minimum cacheable size is ~1024. To spend less, switch to a smaller model in that node;
the larger one is better at judging "is this really an internship?".

---

## Details that matter

**Two-layer deduplication.** The bridge normalizes URLs (strips `?refId=`, `?jobBoardSource=` etc.) and also compares
`(title, company)`, because the same listing shows up on LinkedIn and Gupy with completely different URLs. Then the
workflow checks Notion listing by listing before scoring, so nothing is stored or paid for twice.

**Remote work.** The heuristic reads "remoto/home office/presencial/híbrido" and gives precedence to on-site (hybrid
listings almost always mention "remote" somewhere). The final value saved to Notion comes from **Claude**, which read
the whole description.

**Rate limits.** Notion in batches of 3/s (their limit), Claude at 4/s, and LinkedIn descriptions with at most 4
concurrent requests, since `jobs-guest` returns 429 quickly if you push it.

**Isolated failures.** Network nodes use `onError: continueRegularOutput`. A listing that fails scoring gets 0, is
blocked by the cut and shows up in the `erro_scoring` field, without taking down the other 36.

**Security.** The bridge publishes no host port: it exists only on the internal Docker network and still requires
`X-API-Key`. Do not add a `ports:` entry to it.

---

## Local development

```bash
cd bridge
uv venv .venv --python 3.12          # 3.14 has no lxml/pydantic-core wheels yet
uv pip install --python .venv/bin/python -r requirements.txt
BRIDGE_API_KEY=test ./.venv/bin/uvicorn main:app --port 8765

curl -s -X POST localhost:8765/search \
  -H 'content-type: application/json' -H 'X-API-Key: test' \
  -d '{"since_days":14,"limit_per_source":10}' | jq '.stats'
```

| Route | What it does |
|---|---|
| `GET /health` | Status per source, without searching. |
| `GET /sources` | Registered sources. |
| `POST /search` | Searches, deduplicates and returns normalized listings. |

### Structure

```
bridge/
├── main.py                # FastAPI: /health, /sources, /search + dedup
├── models.py              # Normalized Job, remote detection, canonical URL
├── http_utils.py          # HTTP client, Jina Reader, anti-bot detector
├── markdown_utils.py      # Parser for Jina's Markdown (nested brackets)
└── adapters/
    ├── linkedin.py        # guest API + full description
    ├── gupy.py            # portal through Jina
    └── indeed.py          # best effort; reports the block
n8n/workflow-vagas-estagio.json
notion/SCHEMA.md
```

To add a source: create `adapters/new.py` with `NAME`, `REQUIRES_AUTH` and
`async def search(...) -> tuple[list[Job], str]`, and register it in `adapters/__init__.py`. Everything else (dedup,
scoring, Notion) stays the same.
