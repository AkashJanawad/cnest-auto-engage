"""Duplicate detection for CNEST AutoEngage using URL + title fingerprinting."""
import hashlib
import logging
import re
from typing import List
from urllib.parse import urlparse

from .schemas import Article

logger = logging.getLogger(__name__)


# ── Text normalization ─────────────────────────────────────────────────────────

def _normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_url(url: str) -> str:
    """Strip query params, fragments, and trailing slashes."""
    try:
        p = urlparse(url)
        return f"{p.netloc}{p.path}".rstrip("/").lower()
    except Exception:
        return url.lower()


# ── Fingerprint ────────────────────────────────────────────────────────────────

def generate_fingerprint(article: Article) -> str:
    """
    Stable 16-char hex fingerprint from normalized URL + key title words.
    Survives minor headline edits and URL query-string variations.
    """
    norm_title = _normalize_text(article.title)
    norm_url   = _normalize_url(article.url)

    # Take first 5 significant words (>4 chars) as topic anchor
    words = [w for w in norm_title.split() if len(w) > 4][:5]
    entity = " ".join(words)

    composite  = f"{norm_url}|{entity}"
    fingerprint = hashlib.sha256(composite.encode()).hexdigest()[:16]
    return fingerprint


# ── Public API ─────────────────────────────────────────────────────────────────

def is_duplicate(article: Article, existing_fingerprints: List[str]) -> bool:
    """Return True if article fingerprint already exists in history."""
    fp = generate_fingerprint(article)
    article.fingerprint = fp
    if fp in existing_fingerprints:
        logger.info(f"Duplicate [{fp}]: {article.title[:60]}")
        return True
    return False


def filter_duplicates(articles: List[Article],
                      existing_fingerprints: List[str]) -> List[Article]:
    """Remove duplicates from list, mutating each article's .fingerprint field."""
    fresh = [a for a in articles if not is_duplicate(a, existing_fingerprints)]
    logger.info(f"Dedup: {len(articles)} → {len(fresh)} unique articles")
    return fresh
