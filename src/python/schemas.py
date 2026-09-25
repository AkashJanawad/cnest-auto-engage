"""Data schemas for CNEST AutoEngage using stdlib dataclasses (no Pydantic)."""
from dataclasses import dataclass, field
from typing import Optional, List


@dataclass
class Article:
    """A candidate news article from any source."""
    title:          str
    description:    str
    source_name:    str
    url:            str
    published_at:   Optional[str] = None
    retrieved_at:   Optional[str] = None
    relevance_score: float = 0.0
    fingerprint:    Optional[str] = None


@dataclass
class GeminiContent:
    """Structured content returned by Gemini API."""
    category:         str
    headline:         str
    hook:             str
    summary:          str
    why_it_matters:   str
    takeaway:         str
    poster_title:     str
    poster_body:      str
    whatsapp_caption: str
    hashtags:         List[str]
    source_name:      str
    source_url:       str
    source_date:      str
    confidence:       float
    is_evergreen:     bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "GeminiContent":
        return cls(
            category         = data.get("category", "STARTUP_NEWS"),
            headline         = data.get("headline", ""),
            hook             = data.get("hook", ""),
            summary          = data.get("summary", ""),
            why_it_matters   = data.get("why_it_matters", ""),
            takeaway         = data.get("takeaway", ""),
            poster_title     = data.get("poster_title", ""),
            poster_body      = data.get("poster_body", ""),
            whatsapp_caption = data.get("whatsapp_caption", ""),
            hashtags         = data.get("hashtags", ["#CNEST", "#Startups"]),
            source_name      = data.get("source_name", ""),
            source_url       = data.get("source_url", ""),
            source_date      = data.get("source_date", ""),
            confidence       = float(data.get("confidence", 0.0)),
            is_evergreen     = bool(data.get("is_evergreen", False)),
        )

    def validate(self) -> bool:
        """Return True only if the content has all required non-empty fields."""
        if not all([self.headline, self.summary, self.poster_body, self.whatsapp_caption]):
            return False
        if not self.is_evergreen and not self.source_url:
            return False
        return True


@dataclass
class PostRecord:
    """Firebase post record for a given date."""
    date:                 str
    category:             str
    title:                str
    summary:              str
    caption:              str
    source_url:           str
    source_name:          str
    source_date:          str
    relevance_score:      float
    template:             str
    # One of: pending | generating | generated | sending | sent | failed
    status:               str
    generated_at:         Optional[str] = None
    sent_at:              Optional[str] = None
    whatsapp_message_id:  Optional[str] = None
    workflow_run_id:      Optional[str] = None
    is_evergreen:         bool = False
    poster_path:          Optional[str] = None
    error_message:        Optional[str] = None
