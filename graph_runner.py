from langgraph.graph import StateGraph, END
from typing import TypedDict, List
import os
import logging
import requests
from config import CONFIG
from translator import translate_titles
from formatter import format_markdown
from curator import run_curator
from critic import critique_selection
from persistence import save_urls


class NewsState(TypedDict):
    items: List[dict]
    translated: List[str]
    markdown: str
    critique: str    # critic feedback for the next curate round
    approved: bool   # critic verdict on the current selection
    revisions: int   # revision rounds taken so far


def node_curate(state: NewsState):
    # the curator agent owns fetching, dedup, and selection (see curator.py)
    return {"items": run_curator(critique=state.get("critique"))}


def node_critic(state: NewsState):
    approved, feedback = critique_selection(state["items"])
    return {
        "approved": approved,
        "critique": feedback,
        "revisions": state.get("revisions", 0) + 1,
    }


def route_after_critic(state: NewsState) -> str:
    max_rev = CONFIG.get("critic", {}).get("max_revisions", 2)
    if state.get("approved") or state.get("revisions", 0) >= max_rev:
        return "translate"
    return "curate"


def node_translate(state: NewsState):
    titles = [item['title'] for item in state['items']]
    return {"translated": translate_titles(titles)}


def node_format(state: NewsState):
    return {"markdown": format_markdown("Top AI News", state['items'], state['translated'])}


def notify_discord(content: str):
    """Post a short alert message to Discord. No-op if the webhook is unset."""
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        logging.warning(f"DISCORD_WEBHOOK_URL not set, skipping alert: {content}")
        return
    try:
        requests.post(webhook_url, json={"content": content[:2000]})
    except Exception as e:
        logging.error(f"Failed to send Discord alert: {e}")


def is_quota_error(exc: BaseException) -> bool:
    """True if the exception looks like a Gemini rate-limit/quota (429) error."""
    s = str(exc).lower()
    return "429" in s or "resource_exhausted" in s or "exceeded your current quota" in s


def node_send_discord(state: NewsState):
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        print("DISCORD_WEBHOOK_URL not set, skipping notification.")
        return

    # split by "\n"
    parts = state["markdown"].split("\n")
    header = parts[0]
    news_items_str = ["\n".join(parts[i:i+2]) for i in range(1, len(parts), 2)]

    # send in chunks to avoid exceeding Discord message length limits
    chunk_size = CONFIG.get("discord", {}).get("chunk_size", 2000)
    message_chunk = header + "\n"
    for item_str in news_items_str:
        if len(message_chunk) + len(item_str) + 1 > chunk_size:
            requests.post(webhook_url, json={"content": message_chunk})
            message_chunk = ""  # new chunk
        message_chunk += item_str + "\n"

    if message_chunk:  # the last chunk
        requests.post(webhook_url, json={"content": message_chunk})

    save_urls(state["items"])


def build_graph():
    builder = StateGraph(NewsState)
    # add nodes
    builder.add_node("curate", node_curate)
    builder.add_node("translate", node_translate)
    builder.add_node("format", node_format)
    builder.add_node("send_discord", node_send_discord)

    # add edges
    builder.set_entry_point("curate")

    # optional critic loop: review the selection and send back for revision
    # (bounded by critic.max_revisions). Disable to get the single-pass path.
    if CONFIG.get("critic", {}).get("enabled", True):
        builder.add_node("critic", node_critic)
        builder.add_edge("curate", "critic")
        builder.add_conditional_edges(
            "critic", route_after_critic,
            {"curate": "curate", "translate": "translate"},
        )
    else:
        builder.add_edge("curate", "translate")

    builder.add_edge("translate", "format")
    builder.add_edge("format", "send_discord")
    builder.add_edge("send_discord", END)

    return builder.compile()
