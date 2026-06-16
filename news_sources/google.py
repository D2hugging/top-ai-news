import feedparser
from .base import NewsSource, rss_date


class GoogleNewsSource(NewsSource):
    name = "google"

    def fetch(self, limit=10):
        feed = feedparser.parse("https://blog.google/technology/ai/rss/")
        return [
            {"title": e.title, "url": e.link, "created_at": rss_date(e)}
            for e in feed.entries[:limit]
        ]
