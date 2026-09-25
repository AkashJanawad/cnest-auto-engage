"""RSS / Atom feed source adapter."""
import logging
import re
from typing import List

import feedparser

from ..schemas import Article
from .base import BaseSource

logger = logging.getLogger(__name__)

_HTML_RE = re.compile(r"<[^>]+>")
_WS_RE   = re.compile(r"\s+")


def _strip_html(text: str, max_len: int = 1000) -> str:
    text = _HTML_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text[:max_len]


class RSSSource(BaseSource):
    """Fetches articles from an RSS 2.0 or Atom feed."""

    def __init__(self, name: str, url: str, credibility: float = 0.8,
                 timeout: int = 10, max_articles: int = 20):
        super().__init__(name, credibility, timeout)
        self.url          = url
        self.max_articles = max_articles

    def fetch(self) -> List[Article]:
        feed = feedparser.parse(
            self.url,
            request_headers={"User-Agent": "CNEST-AutoEngage/1.0 (+https://klecnest.org)"},
        )

        if feed.bozo and not feed.entries:
            raise ValueError(f"Feed parse error: {feed.bozo_exception}")

        articles = []
        for entry in feed.entries[: self.max_articles]:
            title = getattr(entry, "title", "").strip()
            url   = getattr(entry, "link",  "").strip()
            if not title or not url:
                continue

            # Description: prefer summary, fall back to content
            desc = (
                getattr(entry, "summary",     "")
                or getattr(entry, "description", "")
                or (entry.content[0].value if hasattr(entry, "content") and entry.content else "")
            )
            desc = _strip_html(desc)

            published = (
                getattr(entry, "published", "")
                or getattr(entry, "updated",  "")
                or ""
            )

            articles.append(Article(
                title        = title,
                description  = desc,
                source_name  = self.name,
                url          = url,
                published_at = str(published) if published else None,
                retrieved_at = self._utc_now(),
            ))

        return articles
