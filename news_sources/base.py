import time
from abc import ABC, abstractmethod


def rss_date(entry) -> str:
    """Format a feedparser entry's date as YYYY-MM-DD.

    RSS feeds use RFC-822 dates (e.g. 'Mon, 01 Jun 2026 10:00:00 GMT'), so
    slicing the raw 'published' string is wrong — use feedparser's parsed
    struct_time instead."""
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    return time.strftime("%Y-%m-%d", parsed) if parsed else ""


class NewsSource(ABC):
    name: str  # each subclass declares this

    @abstractmethod
    def fetch(self, limit: int = 10) -> list[dict]:
        """
        Returns a list of items, each with keys:
          - title: str
          - url: str
          - created_at: str  (YYYY-MM-DD)
          - points: int      (optional)
        """
        ...
