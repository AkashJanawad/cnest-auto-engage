"""Relevance scoring engine for CNEST AutoEngage candidate articles."""
import logging
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional

from dateutil import parser as dateparser

from .schemas import Article

logger = logging.getLogger(__name__)

# ── Keyword Banks ─────────────────────────────────────────────────────────────

INDIA_KARNATAKA = [
    "india", "indian", "karnataka", "bangalore", "bengaluru", "belagavi",
    "mumbai", "delhi", "hyderabad", "pune", "chennai", "kolkata",
    "iit", "iim", "nit", "kle", "startup india", "make in india", "digital india",
    "sebi", "rbi", "nasscom", "sidbi", "dpiit", "atal", "niti aayog",
    "north karnataka", "dharwad", "hubli",
]

STARTUP_TERMS = [
    "startup", "founder", "entrepreneur", "venture", "unicorn", "funding",
    "series a", "series b", "series c", "seed", "pre-seed", "angel", "vc",
    "incubator", "accelerator", "pitch", "mvp", "pivot", "bootstrap",
    "equity", "valuation", "product market fit", "growth hacking",
    "ipo", "exit", "acquisition", "soonicorn", "decacorn",
]

STUDENT_TERMS = [
    "student", "college", "university", "campus", "youth", "young entrepreneur",
    "hackathon", "competition", "grant", "scholarship", "internship",
    "student founder", "college startup", "campus innovation", "fresher",
]

TECH_TERMS = [
    "ai", "artificial intelligence", "machine learning", "deep learning",
    "robotics", "iot", "internet of things", "blockchain", "web3",
    "fintech", "healthtech", "edtech", "agritech", "cleantech", "deeptech",
    "saas", "b2b", "b2c", "sustainability", "green tech", "space tech",
    "generative ai", "llm", "semiconductor", "ev", "drone",
]

NEGATIVE_TERMS = [
    "politics", "election", "politician", "government controversy",
    "cricket scandal", "bollywood gossip", "celebrity divorce",
    "crime scene", "murder suspect", "stock crash", "market crash",
]


# ── Scoring Helpers ───────────────────────────────────────────────────────────

def _keyword_hit_ratio(text: str, keywords: List[str]) -> float:
    """Count keyword matches, normalized to 0.0–1.0."""
    text_lower = text.lower()
    matches = sum(1 for kw in keywords if kw in text_lower)
    # Normalise: 3+ hits = 1.0
    return min(1.0, matches / 3.0)


def _freshness_score(published_at: Optional[str], max_hours: int = 72) -> float:
    """Linear decay from 1.0 (just published) to 0.0 (max_hours old)."""
    if not published_at:
        return 0.5  # unknown = neutral

    try:
        pub_time = dateparser.parse(published_at)
        if pub_time is None:
            return 0.5
        if pub_time.tzinfo is None:
            pub_time = pub_time.replace(tzinfo=timezone.utc)
        age_hours = (datetime.now(timezone.utc) - pub_time).total_seconds() / 3600
        age_hours = max(0.0, age_hours)
        return round(max(0.0, 1.0 - age_hours / max_hours), 4)
    except Exception:
        return 0.5


def _engagement_score(title: str) -> float:
    """Heuristic engagement potential from title characteristics."""
    score = 0.0
    if any(c.isdigit() for c in title):
        score += 0.35   # numbers attract readers ("₹10 Cr", "5 tips")
    if "?" in title:
        score += 0.25   # question headlines perform well
    if any(w in title.lower() for w in ["how", "why", "what", "top", "best", "first"]):
        score += 0.20
    if len(title) > 35:
        score += 0.20   # longer descriptive titles
    return min(1.0, score)


# ── Public API ────────────────────────────────────────────────────────────────

def score_article(article: Article, source_credibility: float = 0.8,
                  freshness_hours: int = 72) -> float:
    """
    Compute composite relevance score (0.0–1.0).

    Weights:
        Student usefulness       25 %
        India / Karnataka        20 %
        Startup relevance        20 %
        Freshness                15 %
        Source credibility       10 %
        Engagement potential     10 %
    """
    text = f"{article.title} {article.description}"

    student  = _keyword_hit_ratio(text, STUDENT_TERMS + STARTUP_TERMS)
    india    = _keyword_hit_ratio(text, INDIA_KARNATAKA)
    startup  = _keyword_hit_ratio(text, STARTUP_TERMS)
    fresh    = _freshness_score(article.published_at, freshness_hours)
    engage   = _engagement_score(article.title)
    negative = _keyword_hit_ratio(text, NEGATIVE_TERMS)

    raw = (
        student  * 0.25 +
        india    * 0.20 +
        startup  * 0.20 +
        fresh    * 0.15 +
        source_credibility * 0.10 +
        engage   * 0.10
    ) - negative * 0.40   # negative keyword penalty

    final = round(max(0.0, min(1.0, raw)), 4)
    logger.debug(f"score={final:.3f} | {article.title[:65]}")
    return final


def rank_articles(articles: List[Article],
                  source_credibility_map: Optional[Dict[str, float]] = None,
                  freshness_hours: int = 72,
                  min_score: float = 0.0) -> List[Article]:
    """Score all articles and return sorted list (highest first)."""
    if source_credibility_map is None:
        source_credibility_map = {}

    for art in articles:
        cred = source_credibility_map.get(art.source_name, 0.8)
        art.relevance_score = score_article(art, cred, freshness_hours)

    ranked = sorted(
        [a for a in articles if a.relevance_score >= min_score],
        key=lambda a: a.relevance_score,
        reverse=True,
    )
    logger.info(f"Ranked {len(ranked)}/{len(articles)} articles (min_score={min_score})")
    return ranked
