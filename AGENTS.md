# Repository guide

## Purpose

**Cognivelle Command Center** is a standalone unified platform combining:
- **Client Hunting** (Client CRM with Kanban + deal values/priority/next action, Website Contact Crawler, Lead Scoring, Google Maps via `pymapscraper`, Live Reddit & Facebook Search)
- **Remote Job & Startup Hunting** (HN, RemoteOK, WWR, Remotive, Himalayas, Jobicy, Arbeitnow, Show HN, YC Launches, Funding News — zero Google Sheets)
- **Two-stage Groq Classification** for social posts (keyword filter → Groq BD classifier) and **Personal vs Cognivelle** apply-channel classification for every job/HN/startup lead
- **Unified Outreach Queue** (live SMTP sending with CV PDF attachments, WhatsApp gateway + `wa.me`, follow-up scheduler, blacklist/suppression)
- **Solo & Multi-Member Team Mode** (clean single-operator UX by default, instant switch to multi-member team with round-robin assignment)

## Directory layout

- `backend/` — Unified FastAPI REST API + SQLite database layer (`workspace/.enrichment_contacts.sqlite3`) + unit tests.
- `web/` — React 19 + TypeScript + Vite + Tailwind CSS v4 frontend (served by FastAPI from `web/dist` in production).
- `outreach_core/` — Vendored pure job/startup discovery & pipeline modules (standalone; zero Google Sheets dependency).
- `cvs/` — CV YAML profiles (`ai_ml`, `web`, `general`) and optional PDF attachments.
- `prompts/` — Scoring, drafting, and judging prompt templates.
- `mcp/` — Business-enrichment MCP server (`search_google` compatibility router, bounded workspace file tools, contact store).
- `agent/` — Groq-backed CLI agent (`agent/main.py`). The legacy Streamlit UI has been retired in favor of `web/`.
- `mvp/`, `IngestionAutomationPipeline/`, `pymapscraper/` — Background scraper/pipeline supervisors and adapters.
- `workspace/` — Single unified SQLite database (`workspace/.enrichment_contacts.sqlite3`) and bounded user data directory.

## Local commands

```bash
# Run unified app (single port :8000, auto-builds web/dist if missing)
./start.sh

# Run dev mode (FastAPI --reload :8000 + Vite HMR :5173)
./dev.sh
```

## Verification

```bash
PYTHONPATH=. uv run --project backend python -m unittest discover -s backend/tests -v
uv run --project mcp python -m unittest discover -s mcp/tests -v
npm --prefix web run build
git diff --check
```

## Rules & safety

- Never commit `.env`, API keys, SQLite databases, `node_modules/`, or `web/dist/`.
- Keep `workspace/.enrichment_contacts.sqlite3` as the single source of truth; `oa_*` tables coexist cleanly with MCP tables.
- Preserve `search_google` compatibility in `mcp/src/enrichment_mcp/crawlers/google.py` and keep MCP file tools bounded to `workspace/`.
