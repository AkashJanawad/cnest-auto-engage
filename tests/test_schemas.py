"""Tests for GeminiContent schema validation."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.python.schemas import GeminiContent, Article


# ── GeminiContent.from_dict ────────────────────────────────────────────────────

def _sample_data(**overrides):
    base = {
        "category":         "STARTUP_NEWS",
        "headline":         "Bangalore startup raises ₹10 Cr seed round",
        "hook":             "A student-founded startup just got funded.",
        "summary":          "CNEST-incubated startup raised ₹10 Cr.",
        "why_it_matters":   "Shows students that incubation leads to funding.",
        "takeaway":         "Apply to CNEST incubation program today.",
        "poster_title":     "Startup Raises ₹10 Cr",
        "poster_body":      "A student-founded startup secured seed funding, proving that college incubators work.",
        "whatsapp_caption": "🚀 *CNEST Daily Insight*\n\n*Startup Raises ₹10 Cr*",
        "hashtags":         ["#CNEST", "#Startups", "#Funding"],
        "source_name":      "YourStory",
        "source_url":       "https://yourstory.com/test",
        "source_date":      "2026-09-25",
        "confidence":       0.88,
        "is_evergreen":     False,
    }
    base.update(overrides)
    return base


def test_from_dict_parses_correctly():
    content = GeminiContent.from_dict(_sample_data())
    assert content.category       == "STARTUP_NEWS"
    assert content.headline       == "Bangalore startup raises ₹10 Cr seed round"
    assert content.confidence     == 0.88
    assert content.is_evergreen   is False
    assert "#CNEST" in content.hashtags


def test_from_dict_uses_defaults_for_missing_fields():
    content = GeminiContent.from_dict({})
    assert content.category   == "STARTUP_NEWS"
    assert content.confidence == 0.0
    assert isinstance(content.hashtags, list)


def test_validate_passes_for_complete_news_content():
    content = GeminiContent.from_dict(_sample_data())
    assert content.validate() is True


def test_validate_fails_without_headline():
    content = GeminiContent.from_dict(_sample_data(headline=""))
    assert content.validate() is False


def test_validate_fails_without_summary():
    content = GeminiContent.from_dict(_sample_data(summary=""))
    assert content.validate() is False


def test_validate_fails_news_without_source_url():
    content = GeminiContent.from_dict(_sample_data(source_url="", is_evergreen=False))
    assert content.validate() is False


def test_validate_passes_evergreen_without_source_url():
    content = GeminiContent.from_dict(
        _sample_data(source_url="", is_evergreen=True)
    )
    assert content.validate() is True


def test_confidence_is_float():
    content = GeminiContent.from_dict(_sample_data(confidence="0.75"))
    assert isinstance(content.confidence, float)
    assert content.confidence == 0.75


# ── Article schema ─────────────────────────────────────────────────────────────

def test_article_defaults():
    art = Article(title="Test", description="desc",
                  source_name="src", url="https://x.com")
    assert art.relevance_score == 0.0
    assert art.fingerprint is None
    assert art.published_at is None
