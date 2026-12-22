# Job Radar

Finds software internships in Brazil, asks Claude how well each new one matches your profile, and helps you follow the good ones up to the offer.

**[Try the demo](https://isisalencastro.github.io/vagas-estagio-dev/)** (invented postings, nothing to install)

![The interface: scored postings on the left, the selected one with the reason for its score on the right](docs/img/interface.png)

```
LinkedIn ─┐
Gupy ─────┼─▶ normalize ─▶ drop repeats ─▶ SQLite ─▶ Claude scores ─▶ web interface
Indeed ───┘                                          the new ones     command line
                    │                                                 CSV
                    └─▶ POST /search ─▶ n8n workflow ─▶ Notion (optional)
```

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
git clone https://github.com/isisalencastro/vagas-estagio-dev.git
cd vagas-estagio-dev
uv run job-radar serve        # http://localhost:8765
```

Searching needs no account. For the scores, give the machine access to the Claude API (it is billed by use), then write your profile in the interface:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

The same data is available in the terminal:

```bash
uv run job-radar search --profile examples/profile.md
uv run job-radar list --min 80
uv run job-radar mark 12 applied
uv run job-radar export jobs.csv
```

## What is worth a look

- **Each posting is scored once.** Known postings never reach the model again, and one that failed is tried in the next run.
- **Rules that must hold are code.** The model says whether it is an internship; Python makes sure that anything else never passes 39 points.
- **The posting is data, not instructions.** Its text comes from strangers, so the prompt isolates it. The evaluation includes a posting that tries to give itself a 100.
- **A failure is never a zero.** Refusals, cut answers and API errors stay visible and unscored. A bad key stops after one request.
- **Failures of the sources are visible too.** A blocked site returns a reason instead of an empty list that looks normal.
- **One adapter per source.** Adding a source does not touch deduplication, scoring or storage.

## Is the score any good?

`examples/eval.json` has 13 fictional postings, each with the range a person would accept. This command scores them and separates false alarms (time wasted) from misses (a job lost):

```bash
uv run job-radar eval
```

It makes 13 paid requests. No result is published here yet.

The model is `claude-opus-5-6`. Set `JOB_RADAR_MODEL` to compare another one.

## Sources

Last checked against the live sites on 2026-12-21.

| Source | Status | How |
| --- | --- | --- |
| LinkedIn | works | Public pages for signed-out visitors. Some postings come without the description |
| Gupy | works | Public portal rendered by Jina Reader, without the full description |
| Indeed | blocked | Cloudflare. The adapter reports the reason |

These are public pages, not official APIs. They can change, and each site has its own terms: keep the volume low and use it for your own search only.

## With n8n and Notion

The workflow in `n8n/` runs twice a day, or through a webhook, and saves the good matches to Notion. It uses the same search service, and the interface works beside it.

```bash
cp .env.example .env      # fill BRIDGE_API_KEY and N8N_ENCRYPTION_KEY
docker compose up -d --build
```

1. Create the Notion database described in [notion/SCHEMA.md](notion/SCHEMA.md).
2. In n8n, create four **Header Auth** credentials:

   | Used by | Header | Value |
   | --- | --- | --- |
   | Webhook | a name you choose | a long random secret |
   | reach-bridge | `X-API-Key` | your `BRIDGE_API_KEY` |
   | Notion | `Authorization` | `Bearer <integration secret>` |
   | Claude | `x-api-key` | your Anthropic key |

3. Import `n8n/workflow-vagas-estagio.json` and assign the credentials to the nodes.
4. In the **Configuração** node, set the database id and describe your profile.
5. Activate the workflow. It only remembers rejected postings while it is active.

The workflow keeps its own scores in Notion, and the interface keeps its own in SQLite. Use one of them for scoring, or you pay for both.

The workflow and the Notion fields are in Portuguese because the search is for the Brazilian market.

## API

| Route | What it does |
| --- | --- |
| `GET /` | Web interface |
| `GET /health` | Status per source, without searching |
| `GET /sources` | Registered sources |
| `POST /search` | Search, deduplicate and return normalized postings |

`POST /search` accepts `keywords`, `sources`, `location`, `since_days` (1 to 30), `remote_only`, `limit_per_source` and `fetch_details`. All are optional.

With `BRIDGE_API_KEY` set, everything except the page itself, `/health` and `/sources` asks for it. Without a key, the interface only answers on `localhost`.

## Development

```bash
uv run pytest
uv run ruff check .
python demo/build.py      # rebuilds the public demo in docs/
```

The tests do not call the real sites or the Claude API.

```
radar/
  adapters/      one file per source
  collect.py     parallel search and deduplication
  scoring.py     prompt, structured output, error handling
  pipeline.py    one run: search, store, score
  store.py       SQLite
  cli.py         command line
  main.py        HTTP service
  webapp.py      API of the interface
  web/           the interface: HTML, CSS and JavaScript, no build step
n8n/             the workflow
notion/          database schema
examples/        profile and evaluation set
```
