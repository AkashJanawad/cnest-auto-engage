"""Hacker News API source adapter."""
import datetime
import logging
import re
from typing import List

import httpx

from ..schemas import Article
from .base import BaseSource

logger = logging.getLogger(__name__)

HN_BASE    = "https://hacker-news.firebaseio.com/v0"
_HTML_RE   = re.compile(r"<[^>]+>")
_WS_RE     = re.compile(r"\s+")


def _strip_html(text: str, max_len: int = 800) -> str:
    text = _HTML_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text[:max_len]


class HackerNewsSource(BaseSource):
    """Fetches high-scoring stories from the Hacker News API (free, no auth)."""

    def __init__(self, name: str = "HackerNews", credibility: float = 0.75,
                 timeout: int = 10, min_score: int = 100, max_articles: int = 15):
        super().__init__(name, credibility, timeout)
        self.min_score    = min_score
        self.max_articles = max_articles

    def fetch(self) -> List[Article]:
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.get(f"{HN_BASE}/topstories.json")
            resp.raise_for_status()
            top_ids: List[int] = resp.json()[:60]

        articles: List[Article] = []

        with httpx.Client(timeout=self.timeout) as client:
            for story_id in top_ids:
                if len(articles) >= self.max_articles:
                    break
                try:
                    r = client.get(f"{HN_BASE}/item/{story_id}.json")
                    r.raise_for_status()
                    item = r.json()

                    if not item or item.get("type") != "story":
                        continue
                    if (item.get("score") or 0) < self.min_score:
                        continue

                    title = (item.get("title") or "").strip()
                    url   = item.get("url") or f"https://news.ycombinator.com/item?id={story_id}"
                    text  = _strip_html(item.get("text") or "")
                    desc  = text or f"HN Score: {item.get('score', 0)} | {title}"

                    ts = item.get("time", 0)
                    pub = (
                        datetime.datetime.utcfromtimestamp(ts).isoformat() + "Z"
                        if ts else None
                    )

                    articles.append(Article(
                        title        = title,
                        description  = desc,
                        source_name  = self.name,
                        url          = url,
                        published_at = pub,
                        retrieved_at = self._utc_now(),
                    ))
                except Exception as e:
                    self.logger.debug(f"HN item {story_id} error: {e}")
                    continue

        return articles
