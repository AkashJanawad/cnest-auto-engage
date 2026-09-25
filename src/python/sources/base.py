"""Abstract base class for all content source adapters."""
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import List

from ..schemas import Article

logger = logging.getLogger(__name__)


class BaseSource(ABC):
    """All source adapters extend this class."""

    def __init__(self, name: str, credibility: float = 0.8, timeout: int = 10):
        self.name        = name
        self.credibility = credibility
        self.timeout     = timeout
        self.logger      = logging.getLogger(f"cnest.source.{name}")

    @abstractmethod
    def fetch(self) -> List[Article]:
        """Fetch and return articles. May raise on error."""
        ...

    def safe_fetch(self) -> List[Article]:
        """Wraps fetch() so one failing source never crashes the pipeline."""
        try:
            articles = self.fetch()
            self.logger.info(f"Fetched {len(articles)} articles")
            return articles
        except Exception as e:
            self.logger.error(f"Source failed: {e}")
            return []

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat()
