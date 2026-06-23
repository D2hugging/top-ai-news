import logging
from llm import get_llm
from config import CONFIG

llm = get_llm()


def critique_selection(items: list[dict]) -> tuple[bool, str]:
    """Editor pass over the proposed digest. Returns (approved, feedback)."""
    if not items:
        return True, ""  # nothing to critique
    target = CONFIG.get("curator", {}).get("top_n", 15)
    listing = "\n".join(f"{i}. {it['title']}  ({it['url']})" for i, it in enumerate(items))
    prompt = (
        "You are the editor reviewing a proposed AI-news digest before it ships.\n"
        f"Proposed items ({len(items)}):\n{listing}\n\n"
        "Flag only clear problems:\n"
        "- Clearly off-topic items (unrelated to AI or technology)\n"
        "- Homepages, category, or listing pages instead of individual articles\n"
        "- Topical duplicates (several items about the same event)\n\n"
        f"The digest should hold about {target} items. If you ask to drop any, also say "
        "replacements are needed — do not shrink the list for borderline or merely "
        "tech-adjacent stories; keep those.\n\n"
        "If the digest is solid, reply exactly: APPROVE\n"
        "Otherwise reply: REVISE: <which items to drop, and that replacements are needed>"
    )
    resp = llm.invoke(prompt).content.strip()
    if resp.upper().startswith("APPROVE"):
        logging.info("[critic] APPROVE")
        return True, ""
    feedback = resp.split(":", 1)[-1].strip() if ":" in resp else resp
    logging.info(f"[critic] REVISE: {feedback}")
    return False, feedback
