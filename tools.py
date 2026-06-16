import logging
from datetime import datetime, timezone
from typing import List
from urllib.parse import urlparse
from langchain_core.tools import tool
from news_sources import REGISTRY

BUDGET_MSG = "Tool budget exhausted. Call finalize now with the best indices from the current candidates."

# path endings that mark a listing page rather than an article
INDEX_WORDS = {
    "category", "categories", "topic", "topics", "tag", "tags", "section",
    "sections", "news", "blog", "blogs", "newsletter", "newsletters",
    "archive", "archives", "search", "feed", "rss", "author", "authors", "latest",
}
# parent segments whose children are listings, not articles (/category/<name>)
LISTING_PARENTS = {"category", "categories", "topic", "topics", "tag", "tags",
                   "section", "sections", "author", "authors"}


def is_index_page(url: str) -> bool:
    """Heuristic: True for homepages and category/topic/tag listing pages,
    False for URLs that look like individual articles. Applied only to
    search-derived items — source feeds may legitimately link homepages
    (e.g. Show HN)."""
    segments = [s for s in urlparse(url).path.split("/") if s]
    if not segments:
        return True  # bare domain
    last = segments[-1].lower()
    if last in INDEX_WORDS:
        return True
    if len(segments) >= 2 and segments[-2].lower() in LISTING_PARENTS:
        return True
    # a lone short generic segment with no query is a section page, not an article
    if len(segments) == 1 and not urlparse(url).query and "-" not in last and not any(c.isdigit() for c in last):
        return True
    return False


class CurationSession:
    """Mutable state shared by the tools of one curation run."""

    def __init__(self, seen_urls: set, budget: int = 12):
        self.items: list[dict] = []      # candidate pool; indices are stable once added
        self.seen_urls = set(seen_urls)  # urls already sent in past runs
        self.selected: list[dict] = []
        self.finalized = False
        self.budget = budget             # remaining fetch/search/read calls

    def add_items(self, new_items: list[dict]) -> list[dict]:
        existing = {item["url"] for item in self.items} | self.seen_urls
        fresh = []
        for item in new_items:
            if item["url"] not in existing:
                existing.add(item["url"])
                fresh.append(item)
        self.items.extend(fresh)
        return fresh

    def spend(self) -> bool:
        self.budget -= 1
        return self.budget >= 0


def build_tools(session: CurationSession) -> list:
    @tool
    def fetch_source(source: str, limit: int = 10) -> str:
        """Fetch news items from one source. source must be one of: hackernews,
        google, meta, nvidia. Already-seen URLs are filtered out; new candidates
        are returned with their candidate indices."""
        logging.info(f"[curator] fetch_source(source={source}, limit={limit})")
        if source not in REGISTRY:
            return f"Unknown source '{source}'. Choose from: {list(REGISTRY.keys())}"
        if not session.spend():
            return BUDGET_MSG
        offset = len(session.items)
        fresh = session.add_items(REGISTRY[source].fetch(min(limit, 30)))
        if not fresh:
            return f"No new items from {source} (all duplicates or already sent)."
        preview = "\n".join(f"{offset + j}. {item['title']}" for j, item in enumerate(fresh))
        return f"Added {len(fresh)} new candidates from {source}:\n{preview}\nTotal candidates: {len(session.items)}"

    @tool
    def search_web(query: str, max_results: int = 5) -> str:
        """Search the web for recent AI/tech news articles. Results are NOT
        candidates yet — use add_item to promote one into the candidate list.
        Use specific queries (an event, a model name), not generic ones like
        'latest AI news'."""
        logging.info(f"[curator] search_web(query={query!r})")
        if not session.spend():
            return BUDGET_MSG
        try:
            from ddgs import DDGS
            results = DDGS().text(query, max_results=min(max_results, 10))
        except Exception as e:
            return f"Search failed: {e}"
        articles = [r for r in results if not is_index_page(r["href"])]
        if not articles:
            return ("No article results — only homepages or category pages were found. "
                    "Try a more specific query (a concrete event, product, or paper).")
        return "\n".join(f"- {r['title']}\n  {r['href']}" for r in articles)

    @tool
    def read_article(url: str) -> str:
        """Download a web page and return its main article text (truncated).
        Use when a title alone is not enough to judge a story. Pass the exact
        URL of the candidate, not a placeholder."""
        logging.info(f"[curator] read_article(url={url})")
        if not url.startswith(("http://", "https://")):
            return f"Invalid URL {url!r}. Pass the exact http(s) URL of the candidate item."
        if not session.spend():
            return BUDGET_MSG
        try:
            import trafilatura
            downloaded = trafilatura.fetch_url(url)
            text = trafilatura.extract(downloaded) if downloaded else None
        except Exception as e:
            return f"Failed to read {url}: {e}"
        if not text:
            return f"Could not extract article text from {url}"
        return text[:3000]

    @tool
    def add_item(title: str, url: str) -> str:
        """Add a specific article (e.g. one found via search_web) to the
        candidate list. Homepages, category pages, and newsletter landing
        pages are rejected — only individual stories are accepted."""
        logging.info(f"[curator] add_item(title={title!r}, url={url})")
        if not url.startswith(("http://", "https://")):
            return f"Invalid URL {url!r}. Pass the exact http(s) URL."
        if is_index_page(url):
            return ("Rejected: that is a homepage or category/listing page, not an "
                    "individual article. Only specific stories can be candidates — "
                    "pick a concrete article URL instead.")
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        fresh = session.add_items([{"title": title, "url": url, "created_at": today, "points": 0}])
        if not fresh:
            return "Not added: already a candidate or sent recently."
        return f"Added as candidate {len(session.items) - 1}: {title}"

    @tool
    def finalize(indices: List[int]) -> str:
        """Finish curation by selecting the candidates at the given 0-based
        indices. Call exactly once, when you are satisfied with the selection."""
        logging.info(f"[curator] finalize(indices={indices})")
        valid = [session.items[i] for i in indices if 0 <= i < len(session.items)]
        session.selected = valid
        session.finalized = True
        return f"Finalized {len(valid)} items. Curation complete."

    return [fetch_source, search_web, read_article, add_item, finalize]
