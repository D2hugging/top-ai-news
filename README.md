---
title: AI News Bot
emoji: 🤖
colorFrom: red
colorTo: indigo
sdk: gradio
sdk_version: 5.35.0
app_file: app.py
pinned: false
license: apache-2.0
short_description: Daily AI news digest, curated by an agent and translated to Chinese
---

# AI News Bot

A daily AI/tech news digest. A **curator agent** gathers stories from multiple
sources, a **critic** reviews the selection, titles are translated to Chinese,
and the result is posted to Discord. Runs as a FastAPI service, triggered on a
schedule by GitHub Actions.

## Pipeline

```
curate (agent) → critic → translate → format → send_discord
   ▲                │
   └──── revise ────┘
```

- **Curate** — a LangGraph ReAct agent harvests from Hacker News and the Google /
  Meta / NVIDIA blogs, can `search_web` and `read_article` for more, dedups
  against recently sent stories, and selects the best of the day.
- **Critic** — an editor pass that rejects non-articles, duplicates, and
  off-topic items, sending the selection back for revision (bounded). Toggle via
  `critic.enabled` in `config.yaml`.
- **Translate / format / send** — batched Chinese translation, markdown
  formatting, and chunked Discord delivery.

## Running locally

```bash
uv sync
python app.py            # serves on :7860
```

Set `GOOGLE_API_KEY` (or `LOCAL_LLM_URL` for a local OpenAI-compatible model)
first. Optional: `DISCORD_WEBHOOK_URL`, `HF_DATASET_REPO`, `HF_TOKEN`. Trigger a
run with `curl -X POST http://127.0.0.1:7860/v1/news/fetch`.

Behavior is configured in `config.yaml` (sources, curator budget, critic). See
`CLAUDE.md` for the full architecture.

---

Configuration reference: https://huggingface.co/docs/hub/spaces-config-reference
