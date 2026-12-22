# Job Radar

Finds software internships in Brazil, scores each new posting against a profile with an LLM, and saves only the good matches to Notion. It runs twice a day, or on demand through a webhook.

```
schedule or webhook
        │
        ▼
   n8n workflow ──── POST /search ───▶ reach-bridge (Python, FastAPI)
        │                                ├─ LinkedIn public pages
        │ ◀── normalized, no repeats ─── ├─ Gupy, through Jina Reader
        ▼                                └─ Indeed, best effort
   already in Notion? ── yes ─▶ skip
        │ no
        ▼
   Claude: score 0 to 100, structured JSON
        │ above 70
        ▼
      Notion
```

## What is worth a look

- **One adapter per source.** Each one implements the same `search()`. Adding a source does not touch deduplication, scoring or storage.
- **Deduplication on two keys.** Clean URL, and title plus company, because the same posting appears on different sites with different links.
- **The model is called once per posting.** Known postings are dropped before the LLM step.
- **Failures are visible.** A blocked or rate-limited source returns a note in `stats.notes` instead of an empty list that looks normal.
- **Closed by default.** The service publishes no port, runs as a non-root user and requires `X-API-Key`.

## Sources

Checked against the live sites on 2026-08-21: three search terms on three sources returned 50 postings, 37 after deduplication.

| Source | Status | How |
| --- | --- | --- |
| LinkedIn | works | Public pages for signed-out visitors, with the full description |
| Gupy | works | Public portal rendered by Jina Reader, without the description |
| Indeed | blocked | Cloudflare. The adapter reports the reason |

These are public pages, not official APIs. They can change, and each site has its own terms: keep the volume low and use it for your own search only.

## Run it

You need Docker, a Notion integration and an Anthropic API key.

```bash
git clone https://github.com/isisalencastro/vagas-estagio-dev.git
cd vagas-estagio-dev
cp .env.example .env      # fill BRIDGE_API_KEY and N8N_ENCRYPTION_KEY
docker compose up -d --build
```

1. Create the Notion database described in [notion/SCHEMA.md](notion/SCHEMA.md) (in Portuguese; the property names must match exactly).
2. In n8n, create three **Header Auth** credentials:

   | Used by | Header | Value |
   | --- | --- | --- |
   | reach-bridge | `X-API-Key` | your `BRIDGE_API_KEY` |
   | Notion | `Authorization` | `Bearer <integration secret>` |
   | Claude | `x-api-key` | your Anthropic key |

3. Import `n8n/workflow-vagas-estagio.json` and assign the credentials to the nodes.
4. In the **Configuração** node, set the database id and describe your profile. The quality of the score depends mostly on that text.
5. Activate the workflow.

The workflow and the Notion fields are in Portuguese because the search is for the Brazilian market.

### On demand

```bash
curl -X POST https://YOUR-N8N/webhook/buscar-vagas \
  -H 'content-type: application/json' \
  -d '{"remote_only": true, "since_days": 3}'
```

The n8n webhook has no authentication as shipped. Turn on Header Auth in that node before exposing it to the internet.

## API

| Route | What it does |
| --- | --- |
| `GET /health` | Status per source, without searching |
| `GET /sources` | Registered sources |
| `POST /search` | Search, deduplicate and return normalized postings |

`POST /search` accepts `keywords`, `sources`, `location`, `since_days` (1 to 30), `remote_only`, `limit_per_source` and `fetch_details`. All are optional.

## Development

```bash
uv venv --python 3.12
uv pip install -r requirements-dev.txt
uv run --no-project python -m pytest
```

The tests cover parsing, deduplication, authentication, isolation of a failing source, and whether the workflow uses the same property names as the Notion schema. They do not call the real sites.

```
bridge/
  main.py             routes and deduplication
  models.py           normalized posting, remote detection, canonical URL
  http_utils.py       HTTP client, Jina Reader, challenge-page detection
  markdown_utils.py   Markdown link parser with nested brackets
  adapters/           one file per source
n8n/                  the workflow
notion/               database schema
tests/
```
