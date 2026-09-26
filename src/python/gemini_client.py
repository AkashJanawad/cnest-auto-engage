"""OpenRouter LLM client for CNEST AutoEngage content generation.

The legacy filename/class name are intentionally retained for compatibility.
"""
import json
import requests
import logging
import re
import time
from typing import List, Optional


from .schemas import Article, GeminiContent

logger = logging.getLogger(__name__)

# ── Evergreen Topic Pool ───────────────────────────────────────────────────────

EVERGREEN_TOPICS: List[str] = [
    "What is product-market fit and why every startup needs it",
    "What does a startup incubator do — and how to apply",
    "What is bootstrapping and why many founders prefer it",
    "What is an MVP and how to build one in 2 weeks",
    "How startup equity and cap tables work for founders",
    "How student founders validate a startup idea before building",
    "Top 5 reasons why startups fail — and how to avoid them",
    "How to interview customers to discover real problems",
    "What is CAC (Customer Acquisition Cost) in simple terms",
    "What is LTV (Lifetime Value) and why it matters more than revenue",
    "What is burn rate and runway — survival metrics for startups",
    "What goes into a great startup pitch deck",
    "How patents protect startup innovations in India",
    "What is pre-seed vs seed vs Series A funding",
    "What is venture capital and how Indian VCs evaluate startups",
    "What is DPIIT Startup Recognition and why Indian founders should get it",
    "What is the Startup India scheme — benefits every founder must know",
    "How to win a startup hackathon as a college student",
    "What is deep tech and why it is India's next frontier",
    "How to register a company cheaply in India under ₹10,000",
    "What is a co-founder agreement and why you need one before writing code",
    "What are ESOPs and how they work for startup employees in India",
    "What is growth hacking — and 3 real examples",
    "What is a startup pivot — and famous pivots that saved companies",
    "What is a MOAT in business strategy and how to build one",
    "What is angel investing and how student founders find angel investors",
    "How to build a founding team as a student entrepreneur",
    "What is a term sheet in startup funding — explained simply",
    "What are incubators vs accelerators — key differences",
    "What is the NASSCOM startup ecosystem and how to join it",
]

# ── Prompt Templates ──────────────────────────────────────────────────────────

_JSON_SCHEMA = """{
  "category": "<STARTUP_NEWS|FOUNDER_STORY|STARTUP_LESSON|FUNDING|INCUBATION|OPPORTUNITY|INNOVATION|TECH_TREND|STUDENT_ENTREPRENEURSHIP|STARTUP_TERM|BUSINESS_LESSON|KARNATAKA_ECOSYSTEM|INDIA_STARTUP_ECOSYSTEM>",
  "headline": "<max 60 characters>",
  "hook": "<one engaging opening sentence>",
  "summary": "<2-3 sentence factual student-friendly explanation>",
  "why_it_matters": "<why a student or founder should care, 1-2 sentences>",
  "takeaway": "<one practical actionable lesson>",
  "poster_title": "<max 8 words for the poster>",
  "poster_body": "<25-45 words — clear and impactful for poster text>",
  "whatsapp_caption": "<complete WhatsApp-ready message with emojis and bold formatting>",
  "hashtags": ["#CNEST", "#Startups", "#Innovation"],
  "source_name": "<publication name or CNEST Learning Corner>",
  "source_url": "<URL or empty string if evergreen>",
  "source_date": "<publication date or empty>",
  "confidence": 0.85,
  "is_evergreen": false
}"""

_OPENROUTER_RESPONSE_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "cnest_daily_post",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": [
                        "STARTUP_NEWS",
                        "FOUNDER_STORY",
                        "STARTUP_LESSON",
                        "FUNDING",
                        "INCUBATION",
                        "OPPORTUNITY",
                        "INNOVATION",
                        "TECH_TREND",
                        "STUDENT_ENTREPRENEURSHIP",
                        "STARTUP_TERM",
                        "BUSINESS_LESSON",
                        "KARNATAKA_ECOSYSTEM",
                        "INDIA_STARTUP_ECOSYSTEM",
                    ],
                },
                "headline": {
                    "type": "string",
                },
                "hook": {
                    "type": "string",
                },
                "summary": {
                    "type": "string",
                },
                "why_it_matters": {
                    "type": "string",
                },
                "takeaway": {
                    "type": "string",
                },
                "poster_title": {
                    "type": "string",
                },
                "poster_body": {
                    "type": "string",
                },
                "whatsapp_caption": {
                    "type": "string",
                },
                "hashtags": {
                    "type": "array",
                    "items": {
                        "type": "string",
                    },
                },
                "source_name": {
                    "type": "string",
                },
                "source_url": {
                    "type": "string",
                },
                "source_date": {
                    "type": "string",
                },
                "confidence": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                },
                "is_evergreen": {
                    "type": "boolean",
                },
            },
            "required": [
                "category",
                "headline",
                "hook",
                "summary",
                "why_it_matters",
                "takeaway",
                "poster_title",
                "poster_body",
                "whatsapp_caption",
                "hashtags",
                "source_name",
                "source_url",
                "source_date",
                "confidence",
                "is_evergreen",
            ],
            "additionalProperties": False,
        },
    },
}

def _news_prompt(candidates: List[Article], category: str) -> str:
    block = ""
    for i, art in enumerate(candidates[:5], 1):
        block += (
            f"\nARTICLE {i}:\n"
            f"Title: {art.title}\n"
            f"Source: {art.source_name}\n"
            f"URL: {art.url}\n"
            f"Date: {art.published_at or 'unknown'}\n"
            f"Relevance Score: {art.relevance_score:.2f}\n"
            f"Content: {art.description[:700]}\n"
            f"---"
        )

    return f"""You are the content editor for CNEST (Centre for Next-Gen Entrepreneurship in Science and Technology Foundation) at KLE Technological University, Belagavi, Karnataka, India.

AUDIENCE: College students aged 18-25 interested in startups, entrepreneurship, and technology.

VERIFIED ARTICLES RETRIEVED TODAY:
{block}

PREFERRED CATEGORY: {category}

TASK:
1. Select the single MOST RELEVANT article for Indian college students interested in startups.
2. Write a concise, student-friendly, professional update based ONLY on facts in the provided article.
3. Do NOT add facts, statistics, or claims not present in the supplied content.
4. Generate a WhatsApp caption in this format:

[CATEGORY EMOJI] *CNEST Daily Insight*

*[Headline]*

[2-3 short paragraphs]

💡 *Why it matters:*
[1-2 sentences]

🎯 *Takeaway:*
[One actionable thought]

🔗 Source: [source name]

#CNEST #Startups #Innovation [2-3 more relevant hashtags]

RULES:
- Base ONLY on facts in the supplied articles
- No clickbait, no fake statistics, no political promotion
- Professional and engaging for mobile reading
- Poster body must be 25-45 words, clear enough to read on an image

Return ONLY a single valid JSON object matching this schema:
{_JSON_SCHEMA}

No markdown, no explanation, no code fences. JSON only."""


def _evergreen_prompt(topic: str, category: str) -> str:
    return f"""You are the educational content editor for CNEST, an incubation center at KLE Technological University, Belagavi, Karnataka.

AUDIENCE: College students aged 18-25 interested in startups and entrepreneurship.

TODAY'S TOPIC: {topic}
CATEGORY: {category}

No fresh news articles passed quality threshold today. Generate a high-quality EDUCATIONAL post.

Requirements:
- Explain the concept clearly for a first-year college student
- Use real examples (no invented statistics)
- Make students think: "I didn't know this" or "This is useful for me"
- Professional, modern, concise, positive
- WhatsApp caption format:

📚 *CNEST Learning Corner*

*[Topic Title]*

[2-3 clear educational paragraphs]

💡 *Why founders must know this:*
[Practical explanation]

🎯 *Key takeaway:*
[Actionable insight]

#CNEST #StartupLearning #Entrepreneurship #Innovation

Set is_evergreen=true, source_name="CNEST Learning Corner", source_url="".

Return ONLY a valid JSON object:
{_JSON_SCHEMA}

No markdown, no explanation. JSON only."""


# ── JSON Parsing ──────────────────────────────────────────────────────────────

def _strip_code_fences(text: str) -> str:
    """Remove common Markdown fences without touching JSON content."""
    text = (text or "").strip()
    text = re.sub(r"^\s*```(?:json|javascript|js)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    return text.strip()


def _balanced_json_objects(text: str):
    """
    Yield balanced {...} substrings while respecting JSON string escaping.

    This is safer than a greedy regex because reasoning models may emit prose,
    multiple braces, or examples before the final JSON object.
    """
    start = None
    depth = 0
    in_string = False
    escaped = False

    for idx, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = idx
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                yield text[start:idx + 1]
                start = None


def _repair_json_text(text: str) -> str:
    """Apply conservative repairs only; never change factual wording."""
    text = _strip_code_fences(text)

    # Remove a UTF-8 BOM / zero-width prefix occasionally produced by models.
    text = text.lstrip("\ufeff\u200b")

    # Normalize smart quotation marks used as JSON delimiters.
    text = (
        text.replace("\u201c", '"')
            .replace("\u201d", '"')
            .replace("\u2018", "'")
            .replace("\u2019", "'")
    )

    # Remove trailing commas before object/array closers.
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return text.strip()


def _parse_json(text: str) -> Optional[dict]:
    """
    Parse JSON from inconsistent free-model output.

    Accepted forms include:
    - plain JSON
    - ```json fenced JSON
    - reasoning/prose followed by JSON
    - multiple brace blocks where one is valid JSON
    - trailing commas
    - a JSON string that itself contains a JSON object
    """
    if not isinstance(text, str) or not text.strip():
        return None

    candidates = []
    stripped = _strip_code_fences(text)
    candidates.append(stripped)

    # Reasoning models often put the final answer after prose. Test every
    # balanced object independently rather than using one greedy regex.
    candidates.extend(_balanced_json_objects(stripped))

    seen = set()
    for candidate in candidates:
        repaired = _repair_json_text(candidate)
        if not repaired or repaired in seen:
            continue
        seen.add(repaired)

        try:
            value = json.loads(repaired)
        except (json.JSONDecodeError, TypeError):
            continue

        # Some models double-encode the JSON object as a JSON string.
        if isinstance(value, str):
            nested = _repair_json_text(value)
            try:
                value = json.loads(nested)
            except (json.JSONDecodeError, TypeError):
                continue

        if isinstance(value, dict):
            return value

    return None


def _extract_message_text(message: dict) -> str:
    """
    Extract assistant text across common OpenAI/OpenRouter-compatible shapes.

    We prefer `content`, but tolerate list-based content and reasoning/output
    fields used by some routed free models.
    """
    if not isinstance(message, dict):
        return ""

    values = []

    content = message.get("content")
    if isinstance(content, str):
        values.append(content)
    elif isinstance(content, list):
        for part in content:
            if isinstance(part, str):
                values.append(part)
            elif isinstance(part, dict):
                for key in ("text", "content", "output_text"):
                    value = part.get(key)
                    if isinstance(value, str):
                        values.append(value)
                        break

    # Some reasoning models expose the final/generated text differently.
    for key in ("output_text", "reasoning_content", "reasoning"):
        value = message.get(key)
        if isinstance(value, str):
            values.append(value)

    return "\n".join(v for v in values if v and v.strip()).strip()


def _normalize_response_data(
    data: dict,
    *,
    preferred_category: str,
    fallback_source_name: str = "",
    fallback_source_url: str = "",
    fallback_source_date: str = "",
    evergreen: bool = False,
) -> dict:
    """
    Normalize harmless formatting/schema variations without inventing facts.

    Missing presentation fields are derived only from other model-returned
    factual text (for example poster_title <- headline). Source metadata for
    news comes only from the retrieved article supplied by our own pipeline.
    """
    if not isinstance(data, dict):
        return {}

    normalized = dict(data)

    aliases = {
        "posterTitle": "poster_title",
        "posterBody": "poster_body",
        "whatsappCaption": "whatsapp_caption",
        "whyItMatters": "why_it_matters",
        "sourceName": "source_name",
        "sourceUrl": "source_url",
        "sourceDate": "source_date",
        "isEvergreen": "is_evergreen",
    }
    for old, new in aliases.items():
        if new not in normalized and old in normalized:
            normalized[new] = normalized[old]

    def clean(value):
        return value.strip() if isinstance(value, str) else value

    for key, value in list(normalized.items()):
        normalized[key] = clean(value)

    headline = str(normalized.get("headline") or "").strip()
    summary = str(normalized.get("summary") or "").strip()
    hook = str(normalized.get("hook") or "").strip()
    why = str(normalized.get("why_it_matters") or "").strip()
    takeaway = str(normalized.get("takeaway") or "").strip()

    if not normalized.get("category"):
        normalized["category"] = preferred_category

    # Presentation-only fallbacks reuse returned content; they do not add facts.
    if not normalized.get("hook"):
        normalized["hook"] = summary or headline
    if not normalized.get("summary"):
        normalized["summary"] = hook or headline
    if not normalized.get("why_it_matters"):
        normalized["why_it_matters"] = takeaway or normalized.get("summary", "")
    if not normalized.get("takeaway"):
        normalized["takeaway"] = why or normalized.get("summary", "")
    if not normalized.get("poster_title"):
        normalized["poster_title"] = headline
    if not normalized.get("poster_body"):
        normalized["poster_body"] = normalized.get("summary") or normalized.get("hook") or headline

    if evergreen:
        normalized["is_evergreen"] = True
        normalized["source_name"] = "CNEST Learning Corner"
        normalized["source_url"] = ""
        normalized.setdefault("source_date", "")
    else:
        normalized["is_evergreen"] = False
        if not normalized.get("source_name"):
            normalized["source_name"] = fallback_source_name
        if not normalized.get("source_url"):
            normalized["source_url"] = fallback_source_url
        if not normalized.get("source_date"):
            normalized["source_date"] = fallback_source_date

    hashtags = normalized.get("hashtags")
    if isinstance(hashtags, str):
        normalized["hashtags"] = [
            item for item in re.split(r"[\s,]+", hashtags.strip()) if item.startswith("#")
        ]
    elif not isinstance(hashtags, list):
        normalized["hashtags"] = []

    confidence = normalized.get("confidence", 0.85)
    try:
        if isinstance(confidence, str):
            value = confidence.strip()
            if value.endswith("%"):
                confidence = float(value[:-1]) / 100.0
            else:
                confidence = float(value)
        else:
            confidence = float(confidence)
        if confidence > 1.0 and confidence <= 100.0:
            confidence /= 100.0
        normalized["confidence"] = max(0.0, min(1.0, confidence))
    except (TypeError, ValueError):
        normalized["confidence"] = 0.85

    flag = normalized.get("is_evergreen")
    if isinstance(flag, str):
        normalized["is_evergreen"] = flag.strip().lower() in {"true", "1", "yes"}

    # Build a caption only from fields already present in the response/retrieved
    # metadata. This avoids rejecting an otherwise factual response just because
    # a free model omitted the formatting field.
    if not normalized.get("whatsapp_caption") and headline:
        label = "CNEST Learning Corner" if evergreen else "CNEST Daily Insight"
        parts = [f"*{label}*", "", f"*{headline}*"]
        if normalized.get("summary"):
            parts += ["", str(normalized["summary"])]
        if normalized.get("why_it_matters"):
            parts += ["", "💡 *Why it matters:*", str(normalized["why_it_matters"])]
        if normalized.get("takeaway"):
            parts += ["", "🎯 *Takeaway:*", str(normalized["takeaway"])]
        if normalized.get("source_name") and not evergreen:
            parts += ["", f"🔗 Source: {normalized['source_name']}"]
        if normalized.get("hashtags"):
            parts += ["", " ".join(str(x) for x in normalized["hashtags"][:6])]
        normalized["whatsapp_caption"] = "\n".join(parts)

    return normalized


# ── Client ────────────────────────────────────────────────────────────────────

class GeminiClient:
    """
    OpenRouter-backed LLM client.

    The class name is intentionally kept as GeminiClient for compatibility
    with the existing CNEST AutoEngage pipeline.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "openrouter/free",
        temperature: float = 0.5,
        max_output_tokens: int = 1600,
        retry_attempts: int = 3,
    ):
        self.api_key = api_key
        self.model_name = model
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.retry_attempts = retry_attempts

        self.endpoint = "https://openrouter.ai/api/v1/chat/completions"

        logger.info(f"OpenRouter client ready | model={model}")

    def generate_from_articles(
        self,
        candidates: List[Article],
        preferred_category: str,
    ) -> Optional[GeminiContent]:
        prompt = _news_prompt(candidates, preferred_category)

        # Keep source fallback tied to retrieved articles only. The LLM may
        # choose a different candidate, so use the first ranked article only as
        # a last-resort metadata fallback, never as generated factual copy.
        # Never guess source metadata when multiple articles were supplied.
        # If exactly one article is present, its source metadata is safe to use
        # as a formatting fallback because there is no ambiguity.
        fallback = candidates[0] if len(candidates) == 1 else None
        return self._call(
            prompt,
            preferred_category=preferred_category,
            fallback_source_name=(fallback.source_name if fallback else ""),
            fallback_source_url=(fallback.url if fallback else ""),
            fallback_source_date=(str(fallback.published_at or "") if fallback else ""),
            evergreen=False,
        )

    def generate_evergreen(
        self,
        topic: str,
        preferred_category: str,
    ) -> Optional[GeminiContent]:
        prompt = _evergreen_prompt(topic, preferred_category)
        return self._call(
            prompt,
            preferred_category=preferred_category,
            fallback_source_name="CNEST Learning Corner",
            fallback_source_url="",
            fallback_source_date="",
            evergreen=True,
        )

    def pick_evergreen_topic(self, used_topics: List[str]) -> str:
        used_set = {t.lower() for t in used_topics}

        for topic in EVERGREEN_TOPICS:
            if topic.lower() not in used_set:
                return topic

        logger.info("All evergreen topics used — recycling from start")
        return EVERGREEN_TOPICS[0]

    def _call(
        self,
        prompt: str,
        *,
        preferred_category: str = "STARTUP_NEWS",
        fallback_source_name: str = "",
        fallback_source_url: str = "",
        fallback_source_date: str = "",
        evergreen: bool = False,
    ) -> Optional[GeminiContent]:
        """
        Call OpenRouter Free Router with exponential backoff.

        Returns GeminiContent for compatibility with existing schemas.
        Returns None after all retries fail.
        """

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://klecnest.org/",
            "X-Title": "CNEST AutoEngage",
        }
        model_chain = [
            self.model_name,
            "nex-agi/nex-n2.5-pro:free",
        ]

        model_chain = list(dict.fromkeys(model_chain))
        payload = {
    # IMPORTANT:
    # OpenRouter will try these models in order.
    # If Qwen is rate-limited, Nex becomes the automatic fallback.
            "models": model_chain,

            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are the CNEST content generator. "
                        "Return ONLY the requested JSON object. "
                        "Do not output reasoning, analysis, markdown, "
                        "code fences, or commentary outside the JSON."
                    ),
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],

            "temperature": 0.3,

            "max_tokens": max(
                self.max_output_tokens,
                1600,
            ),

            # Both selected free models support JSON-schema structured output.
            "response_format": _OPENROUTER_RESPONSE_SCHEMA,

            "provider": {
                "require_parameters": True,
                "allow_fallbacks": True,
            },
        }

        for attempt in range(1, self.retry_attempts + 1):
            try:
                logger.info(
                    f"OpenRouter call attempt "
                    f"{attempt}/{self.retry_attempts}"
                )

                response = requests.post(
                    self.endpoint,
                    headers=headers,
                    json=payload,
                    timeout=90,
                )

                if response.status_code != 200:
                    raise RuntimeError(
                        f"OpenRouter HTTP {response.status_code}: "
                        f"{response.text[:500]}"
                    )

                result = response.json()

                choices = result.get("choices", [])

                if not choices:
                    raise ValueError(
                        f"OpenRouter returned no choices: {result}"
                    )

                choice = choices[0] if isinstance(choices[0], dict) else {}
                message = choice.get("message", {})
                raw_text = _extract_message_text(message)

                # A few OpenAI-compatible providers put plain text directly on
                # the choice object rather than inside message.content.
                if not raw_text:
                    direct_text = choice.get("text", "")
                    if isinstance(direct_text, str):
                        raw_text = direct_text.strip()

                if not raw_text:
                    finish_reason = choice.get("finish_reason", "unknown")
                    raise ValueError(
                        "OpenRouter returned no usable assistant text "
                        f"(finish_reason={finish_reason})"
                    )

                logger.info(
                    f"OpenRouter model used: "
                    f"{result.get('model', self.model_name)}"
                )

                data = _parse_json(raw_text)

                if data is None:
                    preview = re.sub(r"\\s+", " ", raw_text).strip()[:240]
                    raise ValueError(
                        "Could not parse JSON from OpenRouter response "
                        f"| preview={preview!r}"
                    )

                data = _normalize_response_data(
                    data,
                    preferred_category=preferred_category,
                    fallback_source_name=fallback_source_name,
                    fallback_source_url=fallback_source_url,
                    fallback_source_date=fallback_source_date,
                    evergreen=evergreen,
                )

                content = GeminiContent.from_dict(data)

                if not content.validate():
                    present = sorted(
                        key for key, value in data.items()
                        if value not in (None, "", [], {})
                    )
                    raise ValueError(
                        "Validation failed after normalization "
                        f"| present_fields={present}"
                    )

                logger.info(
                    f"OpenRouter OK | "
                    f"[{content.category}] "
                    f"{content.headline[:50]}"
                )

                return content

            except Exception as e:
                logger.warning(
                    f"OpenRouter attempt {attempt} failed: {e}"
                )

                if attempt < self.retry_attempts:
                    retry_delays = {
                        1: 15,
                        2: 45,
                        3: 90,
                    }
                    wait = retry_delays.get(
                        attempt,
                        90,
                    )

                    logger.info(
                        f"Retrying in {wait}s..."
                    )

                    time.sleep(wait)

        logger.error(
            "All OpenRouter retries exhausted."
        )

        return None