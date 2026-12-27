# Cognivelle Command Center

A single unified platform combining **Client Hunting**, **Remote Job Hunting**, **Startup & Founder Discovery**, **Live Reddit & Facebook Search**, **Outreach Review Queue**, and **Solo / Multi-Member Team Mode** — powered by a FastAPI backend, a React + TypeScript + Tailwind CSS frontend, and a single SQLite database (`workspace/.enrichment_contacts.sqlite3`).

> **Zero Google Sheets required.** Every workflow that previously lived in Google Sheets (`Leads Input`, `Review Queue`, `No Contact Email`, `New Startups`, `Personal Projects`, `Unclear Launches`, `Founder Outreach`, `Log`) and the legacy Streamlit app now has its own interactive web UI.

## Quick Start

### Production (single port `:8000`)
```bash
./start.sh
```
Builds `web/dist` automatically if missing and serves both the API and the React UI from `http://127.0.0.1:8000`.

### Development (hot reload)
```bash
./dev.sh
```
- Backend API: `http://127.0.0.1:8000`
- Frontend UI (HMR): `http://127.0.0.1:5173`

## Features

- **Command Center**: Unified KPIs for Remote Jobs, Client CRM, Social Signals, Outreach Queue, daily send cap bar, and integration readiness.
- **Remote Jobs**: Poll HN, RemoteOK, WWR, Remotive, Himalayas, Jobicy, Arbeitnow (and optional ATS boards), deterministic keyword + remote eligibility scoring, CV routing (`ai_ml`, `web`, `general`), manual intake, apply-on-source tab, and one-click email draft generation.
- **Startups & Founders**: Show HN (`new_startup`, `personal_project`, `unclear`), YC Launches, and Funding News triage with one-click promote to Founder Outreach and pitch drafting.
- **Client CRM**: Interactive drag-and-drop Kanban board + directory list view, contacts management, notes, Google Maps `places` sync, and email/WhatsApp draft triggers.
- **Reddit & Facebook Search**:
  - Live Reddit RSS search across custom subreddits with intent scoring.
  - Facebook public search via the configured MCP search router (`EXA_API_KEY`, `FIRECRAWL_API_KEY`, or `TAVILY_API_KEY` in `mcp/.env`), plus instant manual paste & analysis for private group posts.
  - One-click route any post to **Client CRM** or **Remote Jobs**.
- **Outreach & Review Queue**: Unified human-in-the-loop approval for Job/Founder emails, Client emails, WhatsApp drafts (`wa.me` links), and domain/email blacklist suppression.
- **Solo & Multi-Member Team Mode**: Toggle between a streamlined single-operator workflow (**Solo Mode**) and **Team Mode** (member CRUD, round-robin assignment, per-member workload counts, and owner filters across both Clients and Jobs).
- **AI Research Desk**: Groq-backed assistant injected with live workspace stats.
- **CV Profiles & Settings**: Edit `ai_ml`, `web`, and `general` YAML profiles, fit threshold, daily send cap, and early-career preferences.
- **Legacy `outreach.db` Importer**: Safely preview and idempotently import your existing `outreach-agent/outreach.db` data from **Services & Import**.

## Repository Layout

- `backend/` — Unified FastAPI REST API + SQLite database layer (`workspace/.enrichment_contacts.sqlite3`) + tests.
- `outreach_core/` — Vendored pure job/startup discovery & pipeline modules (no Google Sheets dependency).
- `web/` — Modern React 19 + TypeScript + Vite + Tailwind CSS v4 frontend.
- `cvs/` — CV YAML profiles (`ai_ml`, `web`, `general`) and optional PDFs.
- `prompts/` — Scoring, drafting, and judging prompt templates.
- `mcp/` — Preserved business-enrichment MCP server (`27/27` tests passing).
- `agent/` — Legacy CLI & Streamlit app (kept intact for reference).

## Verification

```bash
# Unified backend API tests
PYTHONPATH=. uv run --project backend python -m unittest discover -s backend/tests -v

# MCP server tests
uv run --project mcp python -m unittest discover -s mcp/tests -v

# Frontend TypeScript check & production build
npm --prefix web run build
```
