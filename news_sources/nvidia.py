import feedparser
from .base import NewsSource, rss_date


class NvidiaNewsSource(NewsSource):
    name = "nvidia"

    def fetch(self, limit=10):
        feed = feedparser.parse("https://developer.nvidia.com/blog/feed/")
        return [
            {"title": e.title, "url": e.link, "created_at": rss_date(e)}
            for e in feed.entries[:limit]
        ]
