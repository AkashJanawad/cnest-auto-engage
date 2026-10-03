"""Tests for the relevance scoring engine."""
import sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.python.schemas import Article
from src.python.relevance import score_article, rank_articles


def _art(title, desc="", source="TestSource", url="https://example.com/test"):
    return Article(
        title=title, description=desc, source_name=source, url=url,
        published_at=datetime.now(timezone.utc).isoformat(),
    )


# ── score_article ──────────────────────────────────────────────────────────────

def test_india_startup_scores_high():
    art = _art(
        "Bangalore startup raises ₹50 Cr Series A",
        "An Indian edtech startup for student entrepreneurs raises Series A funding from VC.",
    )
    score = score_article(art, source_credibility=0.9)
    assert score >= 0.50, f"Expected high score for India+startup article, got {score}"


def test_karnataka_student_scores_very_high():
    art = _art(
        "KLE University student wins startup hackathon in Karnataka",
        "Young student founder from Belagavi wins incubation grant for college startup.",
    )
    score = score_article(art, source_credibility=0.95)
    assert score >= 0.60, f"Expected very high score, got {score}"


def test_irrelevant_content_scores_low():
    art = _art(
        "Stock market crash fears grip Wall Street",
        "US recession fears and political controversy dominate news.",
    )
    score = score_article(art, source_credibility=0.9)
    assert score < 0.40, f"Expected low score for irrelevant content, got {score}"


def test_old_article_reduced_freshness():
    art = _art("Indian startup gets seed funding", "Good startup news")
    art.published_at = "2020-01-01T00:00:00Z"  # 6 years old
    score = score_article(art, source_credibility=0.9, freshness_hours=72)
    # Freshness = 0, so overall score should be noticeably lower
    fresh_art = _art("Indian startup gets seed funding", "Good startup news")
    fresh_art.published_at = datetime.now(timezone.utc).isoformat()
    fresh_score = score_article(fresh_art, source_credibility=0.9, freshness_hours=72)
    assert score < fresh_score, "Old article should score lower than fresh one"


def test_negative_keywords_reduce_score():
    art = _art(
        "Politics and election controversy dominate",
        "Celebrity murder scandal and cricket controversy.",
    )
    score = score_article(art)
    assert score < 0.35, f"Negative keywords should reduce score, got {score}"


# ── rank_articles ──────────────────────────────────────────────────────────────

def test_rank_articles_sorted_descending():
    articles = [
        _art("Random cooking recipe"),
        _art("Indian startup unicorn raises Series B funding",
             "Student founders in Bangalore build edtech startup"),
        _art("Karnataka hackathon opportunity for college students",
             "Government grant for young entrepreneurs in incubator"),
    ]
    ranked = rank_articles(articles, min_score=0.0)
    scores = [a.relevance_score for a in ranked]
    assert scores == sorted(scores, reverse=True), "Articles should be sorted highest first"


def test_rank_applies_min_score_filter():
    articles = [
        _art("Celebrity gossip today"),
        _art("Indian startup raises ₹100 Cr Series B from top VC",
             "Edtech startup for student founders in Bangalore."),
    ]
    ranked = rank_articles(articles, min_score=0.50)
    # Low-score article should be filtered out
    assert all(a.relevance_score >= 0.50 for a in ranked)


def test_rank_uses_credibility_map():
    art = _art("Startup news", "Indian startup funding round")
    high_score = score_article(art, source_credibility=1.0)
    ranked_low  = rank_articles([art], source_credibility_map={"TestSource": 0.0}, min_score=0.0)
    assert high_score > ranked_low[0].relevance_score
