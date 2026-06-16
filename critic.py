import logging
from llm import get_llm

llm = get_llm()


def critique_selection(items: list[dict]) -> tuple[bool, str]:
    """Editor pass over the proposed digest. Returns (approved, feedback)."""
    if not items:
        return True, ""  # nothing to critique
    listing = "\n".join(f"{i}. {it['title']}  ({it['url']})" for i, it in enumerate(items))
    prompt = (
        "You are the editor reviewing a proposed AI-news digest before it ships.\n"
        f"Proposed items ({len(items)}):\n{listing}\n\n"
        "Check for these problems:\n"
        "- Non-AI / off-topic items\n"
        "- Homepages, category, or listing pages instead of individual articles\n"
        "- Topical duplicates (several items about the same event)\n"
        "- Low-signal or clickbait items\n\n"
        "If the digest is solid, reply exactly: APPROVE\n"
        "Otherwise reply: REVISE: <specific, actionable feedback on which items to "
        "drop or what to find instead>"
    )
    resp = llm.invoke(prompt).content.strip()
    if resp.upper().startswith("APPROVE"):
        logging.info("[critic] APPROVE")
        return True, ""
    feedback = resp.split(":", 1)[-1].strip() if ":" in resp else resp
    logging.info(f"[critic] REVISE: {feedback}")
    return False, feedback
