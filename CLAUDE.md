# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

This is an AI news aggregator deployed on Hugging Face Spaces. A curator agent gathers stories from multiple sources (Hacker News, Google AI blog, Meta engineering blog, NVIDIA developer blog), selects the best ones, translates titles to Chinese using Gemini, formats them as markdown, and optionally posts to Discord. The app exposes a FastAPI REST API.

## Running the App

```bash
uv sync
python app.py
```

The server starts on port 7860. Set required environment variables first (see below). Dependencies are tracked in both `pyproject.toml`/`uv.lock` (local dev via uv) and `requirements.txt` (HF Spaces) — keep them in sync.

## Environment Variables

- `GOOGLE_API_KEY` — Required (unless `LOCAL_LLM_URL` is set). Powers Gemini for curation and translation; `config.py` raises `RuntimeError` on startup if neither is set.
- `LOCAL_LLM_URL` — Optional. OpenAI-compatible endpoint for a local model (see `llm.py`); takes precedence over Gemini.
- `DISCORD_WEBHOOK_URL` — Optional. If set, the graph POSTs formatted news to Discord.
- `HF_DATASET_REPO` — Optional. HF dataset repo (e.g. `user/news-urls`) used by `persistence.py` to store sent URLs for dedup. Without it, dedup and URL saving are skipped.
- `HF_TOKEN` — Optional. Auth for the HF dataset repo, and if set, the `/v1/news/fetch` endpoint requires `Authorization: Bearer <HF_TOKEN>`.

## Architecture

The outer flow is a **LangGraph** state machine in `graph_runner.py` (`NewsState` TypedDict), with an agentic core, an optional review loop, and a deterministic tail:

```
curate (ReAct agent) → critic → translate → format → send_discord → END
   ▲                      │
   └──── REVISE ──────────┘   (conditional edge, bounded by critic.max_revisions)
```

The `curate → critic` loop is non-linear: the critic reviews the selection and either approves (→ translate) or routes back to `curate` with feedback. It is toggle-able — with `critic.enabled: false` the graph reverts to the linear single-pass `curate → translate`.

- **`curator.py`** — `run_curator(critique=None)` pre-seeds candidates from enabled sources, then runs a LangGraph ReAct agent that owns fetching, dedup, and selection. On a revision round, `critique` is appended to the prompt so the agent corrects its prior selection. Guardrails: a tool-call budget and `recursion_limit` (both in `config.yaml` under `curator:`), with a fallback to the first `top_n` candidates if the agent never calls `finalize`. Note: each revision re-runs the full harvest (re-fetches sources, re-loads seen URLs) — a known cost of the minimal loop design.
- **`critic.py`** — `critique_selection(items)` runs one editor LLM pass over the proposed digest, returning `(approved, feedback)`. Catches non-articles, off-topic items, topical duplicates, and low-signal picks.
- **`tools.py`** — `CurationSession` (per-run mutable state: candidate pool, seen URLs, budget) and `build_tools()` which closes over it: `fetch_source`, `search_web` (ddgs), `read_article` (trafilatura), `add_item`, `finalize`. All tool calls are logged with a `[curator]` prefix. `is_index_page()` rejects homepages and category/listing pages — applied to `add_item` and `search_web` results (search-derived items only; source feeds are not filtered, so a Show HN linking a homepage still passes).
- **`news_sources/`** — registry pattern (`REGISTRY` in `__init__.py`). `hackernews.py` uses the HN Firebase API with a thread pool; `google.py`, `meta.py`, `nvidia.py` parse RSS feeds via the shared `rss_date()` helper in `base.py` (formats RFC-822 feed dates to `YYYY-MM-DD`). Sources are enabled/limited per `config.yaml` for the initial harvest, but the agent may `fetch_source` from any registered source.
- **`translator.py`** — One batched LLM call translating all titles to Chinese.
- **`formatter.py`** — Numbered markdown with the translated title as a blockquote.
- **`graph_runner.py`** — Assembles the graph; `node_send_discord` chunks messages (≤2000 chars), then calls `save_urls`. Note: if `DISCORD_WEBHOOK_URL` is unset, URLs are not saved either.
- **`persistence.py`** — Stores sent URLs in an HF dataset repo: `recent_urls.json` (rolling 180 days, used for dedup) and `all_urls.json` (append-only history).
- **`llm.py`** — `get_llm()` returns a local OpenAI-compatible model or `gemini-3.5-flash-lite` per config/env.
- **`config.py` / `config.yaml`** — YAML config with hot reload via `POST /api/reload-config`.

### app.py

FastAPI app with endpoints:
- `POST /v1/news/fetch` — Triggers the graph as a background task (used by GitHub Actions).
- `POST /api/reload-config` — Reloads `config.yaml` without restart.
- `GET /api/ping` — Health check.
