import logging
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import create_react_agent
from llm import get_llm
from config import CONFIG
from news_sources import fetch_all
from persistence import load_recent_urls
from tools import CurationSession, build_tools


llm = get_llm()


def run_curator(top_n: int | None = None, critique: str | None = None) -> list[dict]:
    """Run the curator agent: harvest, dedup, and select today's stories.

    If `critique` is given (a revision round driven by the critic), it is
    appended to the prompt so the agent corrects its previous selection."""
    cfg = CONFIG.get("curator", {})
    if top_n is None:
        top_n = cfg.get("top_n", 15)

    session = CurationSession(
        seen_urls=load_recent_urls(),
        budget=cfg.get("tool_budget", 12),
    )
    session.add_items(fetch_all())  # initial harvest from enabled sources

    numbered = "\n".join(f"{i}. {item['title']}" for i, item in enumerate(session.items))
    prompt = (
        f"You are an AI news curator. Assemble today's best {top_n} stories about AI, "
        "machine learning, and technology, then deliver them by calling finalize.\n\n"
        f"You start with {len(session.items)} fresh candidates (already filtered against "
        f"recently sent stories):\n{numbered or '(none — fetch or search for stories first)'}\n\n"
        "Guidelines:\n"
        "- Your candidates already span all sources (Hacker News, Google, Meta, NVIDIA). "
        "In almost all cases, select directly from them and finalize.\n"
        "- Minimize tool calls — each one is expensive. Only call fetch_source/search_web "
        f"if a major topic is clearly missing (budget: {session.budget}); read_article only "
        "when a title is genuinely ambiguous.\n"
        "- Prefer stories with broad impact, novel research, or significant industry news\n"
        "- Only select individual articles about a specific event or release — NEVER "
        "homepages, category/topic pages, or newsletter landing pages\n"
        "- Avoid topical duplicates covering the same event\n"
        f"- Aim to select exactly {top_n} stories. Your candidates usually contain enough — "
        f"pick the best {top_n}. If they fall short, call search_web/fetch_source to reach "
        f"{top_n}. Only select fewer if {top_n} worthwhile stories genuinely do not exist today\n"
        "- Finish by calling finalize with the chosen 0-based candidate indices"
    )
    if critique:
        prompt += (
            f"\n\nA reviewing editor REJECTED your previous selection:\n{critique}\n"
            "Produce an improved selection that directly addresses this feedback."
        )

    agent = create_react_agent(llm, build_tools(session))
    try:
        agent.invoke(
            {"messages": [{"role": "user", "content": prompt}]},
            {"recursion_limit": cfg.get("recursion_limit", 25)},
        )
    except GraphRecursionError:
        logging.warning("[curator] recursion limit hit before finalize")

    if not session.finalized:
        logging.warning(f"[curator] agent did not finalize; falling back to first {top_n} candidates")
    return session.selected or session.items[:top_n]
