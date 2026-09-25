"""Tests for duplicate detection."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.python.schemas import Article
from src.python.duplicate_detector import (
    generate_fingerprint,
    is_duplicate,
    filter_duplicates,
)


def _art(title, url):
    return Article(title=title, description="test content",
                   source_name="TestSource", url=url)


# ── Fingerprint stability ──────────────────────────────────────────────────────

def test_same_article_same_fingerprint():
    a1 = _art("Startup raises funds in India", "https://inc42.com/article/123")
    a2 = _art("Startup raises funds in India", "https://inc42.com/article/123")
    assert generate_fingerprint(a1) == generate_fingerprint(a2)


def test_url_query_params_stripped():
    """Same article URL with different tracking params → same fingerprint."""
    a1 = _art("Startup funding round", "https://yourstory.com/article/abc?utm_source=x")
    a2 = _art("Startup funding round", "https://yourstory.com/article/abc?ref=newsletter")
    assert generate_fingerprint(a1) == generate_fingerprint(a2)


def test_different_articles_different_fingerprints():
    a1 = _art("Startup raises funds in India", "https://example.com/a1")
    a2 = _art("New hackathon for students in Bangalore", "https://example.com/a2")
    assert generate_fingerprint(a1) != generate_fingerprint(a2)


def test_fingerprint_is_16_chars():
    art = _art("Any article title", "https://example.com/art")
    fp = generate_fingerprint(art)
    assert len(fp) == 16, f"Expected 16-char fingerprint, got {len(fp)}: {fp}"


# ── is_duplicate ──────────────────────────────────────────────────────────────

def test_known_fingerprint_detected_as_duplicate():
    art = _art("India's biggest startup funding this year", "https://inc42.com/funding/456")
    fp  = generate_fingerprint(art)
    assert is_duplicate(art, [fp]) is True


def test_unknown_fingerprint_not_duplicate():
    art = _art("New Karnataka innovation program announced", "https://yourstory.com/new-prog")
    assert is_duplicate(art, ["abcdef1234567890"]) is False


def test_is_duplicate_sets_fingerprint_on_article():
    art = _art("Student startup in Belagavi wins award", "https://example.com/win")
    assert art.fingerprint is None
    is_duplicate(art, [])
    assert art.fingerprint is not None and len(art.fingerprint) == 16


# ── filter_duplicates ─────────────────────────────────────────────────────────

def test_filter_removes_known_duplicates():
    a1 = _art("Startup funding round", "https://example.com/a1")
    a2 = _art("New innovation lab opened", "https://example.com/a2")
    fp1 = generate_fingerprint(a1)
    result = filter_duplicates([a1, a2], [fp1])
    assert len(result) == 1
    assert result[0].url == "https://example.com/a2"


def test_filter_keeps_all_when_no_history():
    articles = [
        _art("Article one", "https://example.com/1"),
        _art("Article two", "https://example.com/2"),
        _art("Article three", "https://example.com/3"),
    ]
    result = filter_duplicates(articles, [])
    assert len(result) == 3


def test_filter_empty_list_safe():
    result = filter_duplicates([], ["someFingerprint"])
    assert result == []
