"""OpenRouter LLM client for CNEST AutoEngage content generation.

The legacy filename/class name are intentionally retained for compatibility.
"""
import json
import requests
import logging
import re
import time
import html
import os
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


# ── Local reliability layer ──────────────────────────────────────────────────

# Evergreen content is local on purpose: zero API calls, zero rate-limit risk.
# Values: (category, headline, summary, why_it_matters, takeaway)
_LOCAL_EVERGREEN = {
    EVERGREEN_TOPICS[0]: ("STARTUP_TERM", "Product-Market Fit: The Signal That Matters", "Product-market fit is the point where a product solves a real problem well enough that a clear group of customers wants to keep using or paying for it. It is evidence of demand, not just founder enthusiasm.", "Without real demand, adding more features or spending more on growth can simply scale the wrong idea.", "Talk to users, watch repeat usage, and look for consistent customer pull before trying to scale."),
    EVERGREEN_TOPICS[1]: ("INCUBATION", "What a Startup Incubator Actually Does", "A startup incubator helps early founders develop an idea through mentoring, expert guidance, peer learning, networks, and access to useful startup resources. Support varies between incubators.", "Students can use an incubator to test assumptions, improve business skills, meet mentors, and build with more structure.", "Before applying, define the problem, target user, and progress you have already made."),
    EVERGREEN_TOPICS[2]: ("STARTUP_LESSON", "Bootstrapping: Build With What You Have", "Bootstrapping means starting and growing a business mainly with the founders' own resources and revenue instead of depending immediately on outside investors.", "It pushes founders to focus on customers, costs, and early revenue while keeping greater control over decisions.", "Start small, solve one valuable problem, charge real customers when appropriate, and reinvest carefully."),
    EVERGREEN_TOPICS[3]: ("STARTUP_TERM", "MVP: Test the Core Idea First", "A minimum viable product is the smallest usable version of a solution that lets real users test the core value. It is built to learn, not to look finished.", "A focused MVP can reveal whether users care about the problem before the team spends months building extra features.", "Choose one painful user problem, build the simplest testable solution, and collect feedback before expanding."),
    EVERGREEN_TOPICS[4]: ("STARTUP_TERM", "Startup Equity and Cap Tables Made Simple", "Startup equity represents ownership in a company. A cap table records who owns shares or options and how that ownership changes when new equity is issued.", "Founders should understand ownership before promising equity to co-founders, employees, or investors.", "Track every ownership promise carefully and understand dilution before agreeing to a new equity deal."),
    EVERGREEN_TOPICS[5]: ("STARTUP_LESSON", "Validate the Problem Before Building", "Idea validation means testing whether a real group of people has the problem you want to solve and whether your proposed solution creates enough value for them.", "Early validation reduces the risk of spending time on a product that people do not need.", "Interview potential users, test a simple prototype, and look for behaviour rather than polite compliments."),
    EVERGREEN_TOPICS[6]: ("BUSINESS_LESSON", "Five Startup Risks Founders Can Control", "Common startup problems include weak customer validation, poor cash discipline, unclear distribution, team misalignment, and building too much before learning from users.", "These risks are easier to manage when founders measure them early instead of waiting for a crisis.", "Review customers, cash, distribution, team roles, and learning speed regularly and act on warning signs early."),
    EVERGREEN_TOPICS[7]: ("STARTUP_LESSON", "Customer Interviews: Ask Better Questions", "Good customer interviews focus on real behaviour, current workarounds, frustrations, and past decisions instead of asking whether someone likes your idea.", "Behaviour-based answers give founders stronger evidence than compliments or hypothetical promises.", "Ask what the person did the last time the problem occurred, then listen for repeated pain and workarounds."),
    EVERGREEN_TOPICS[8]: ("STARTUP_TERM", "CAC: What It Costs to Win a Customer", "Customer Acquisition Cost, or CAC, is the amount a business spends to acquire customers over a period compared with the number of new customers gained.", "A startup needs to know whether its growth method is economically sensible, not just whether sign-ups are increasing.", "Track acquisition spending and new customers consistently, then compare channels instead of chasing growth blindly."),
    EVERGREEN_TOPICS[9]: ("STARTUP_TERM", "LTV: Understand Long-Term Customer Value", "Lifetime Value, or LTV, estimates the value a customer contributes during their relationship with a business. The exact formula depends on the business model.", "LTV helps founders think beyond the first sale and understand retention and repeat value.", "Measure retention and repeat purchasing before making major decisions based only on new-customer revenue."),
    EVERGREEN_TOPICS[10]: ("STARTUP_TERM", "Burn Rate and Runway: Know Your Time", "Burn rate describes how quickly a startup is using cash, while runway estimates how long available cash can support the business at the current pace.", "Knowing both helps founders make hiring, spending, fundraising, and revenue decisions before cash becomes critical.", "Review cash balance and monthly net outflow regularly and plan decisions before runway becomes short."),
    EVERGREEN_TOPICS[11]: ("STARTUP_LESSON", "What a Strong Startup Pitch Deck Explains", "A startup pitch deck should communicate the problem, target customer, solution, market context, business model, evidence of progress, team, and the specific ask.", "A clear deck forces founders to explain the business logically instead of relying only on enthusiasm.", "Make every slide answer one important question and support claims with evidence you can defend."),
    EVERGREEN_TOPICS[12]: ("INNOVATION", "Patents: Protecting Qualifying Inventions", "A patent can provide legal protection for a qualifying invention when required conditions are met. Patentability, filing strategy, scope, and costs depend on the invention and jurisdiction.", "Technology founders should think about intellectual property before publicly disclosing an invention or signing major deals.", "Document the invention and seek qualified patent guidance before important filing or disclosure decisions."),
    EVERGREEN_TOPICS[13]: ("FUNDING", "Pre-Seed, Seed and Series A Explained", "Funding-stage labels describe broad phases of startup development. Pre-seed often supports early validation, seed supports building and proving the business, and Series A usually expects stronger evidence of a repeatable growth opportunity.", "Understanding the stage helps founders approach investors with evidence appropriate to the maturity of the startup.", "Raise for a clear milestone, not simply because a funding round sounds like the next step."),
    EVERGREEN_TOPICS[14]: ("FUNDING", "How Venture Capital Thinks About Startups", "Venture capital investors typically examine the problem, market, team, product, evidence of demand, business model, and potential for significant growth before deciding whether a startup fits their strategy.", "Founders prepare better when they understand that investors evaluate both the opportunity and the evidence behind it.", "Build proof around customers, product, and execution before focusing on fundraising language."),
    EVERGREEN_TOPICS[15]: ("INDIA_STARTUP_ECOSYSTEM", "DPIIT Startup Recognition: Know the Basics", "DPIIT Startup Recognition is an official Startup India recognition available to eligible entities. Eligibility, benefits, and application requirements can change over time.", "Eligible founders may gain access to startup-specific programmes or benefits, but they should rely on current official rules.", "Check the latest eligibility and application details on the official Startup India portal before applying."),
    EVERGREEN_TOPICS[16]: ("INDIA_STARTUP_ECOSYSTEM", "Startup India: Use the Official Ecosystem", "Startup India is a Government of India initiative that brings together startup information, recognition pathways, programmes, resources, and ecosystem support. Specific benefits depend on current rules and eligibility.", "Student founders can use official information to understand available support instead of depending only on social-media claims.", "Use the official Startup India portal to verify current programmes, eligibility, and application steps."),
    EVERGREEN_TOPICS[17]: ("STUDENT_ENTREPRENEURSHIP", "Hackathons: Solve First, Impress Second", "A strong startup hackathon entry usually begins with a clearly defined problem, a focused prototype, evidence that the solution is useful, and a simple explanation of how it can grow.", "Teams often lose clarity when they add too many features instead of proving one important use case.", "Build one convincing end-to-end flow, test it, and make the demo easy for judges to understand."),
    EVERGREEN_TOPICS[18]: ("TECH_TREND", "Deep Tech: Innovation Built on Hard Science", "Deep-tech startups build around significant scientific or engineering advances, often requiring longer development, specialised talent, testing, and technical validation.", "Students working in AI, robotics, biotech, materials, electronics, or similar fields can turn technical research into startup opportunities.", "Start with a technically meaningful problem and validate both the science and the customer need."),
    EVERGREEN_TOPICS[19]: ("INDIA_STARTUP_ECOSYSTEM", "Company Registration: Budget Before You File", "Company registration costs in India vary with entity type, state, filing choices, professional support, and current government fees. A single fixed price should not be assumed.", "Choosing the wrong legal structure or budgeting only for filing fees can create avoidable problems later.", "Compare suitable entity types and verify current official fees and compliance requirements before registering."),
    EVERGREEN_TOPICS[20]: ("STARTUP_LESSON", "Why Co-Founder Agreements Matter Early", "A co-founder agreement records expectations such as roles, ownership, decision-making, responsibilities, departures, and how major disagreements will be handled.", "Early clarity can reduce confusion when the startup begins to face money, ownership, or workload decisions.", "Discuss difficult scenarios while the relationship is healthy and document the agreement with appropriate professional advice."),
    EVERGREEN_TOPICS[21]: ("STARTUP_TERM", "ESOPs: Ownership Incentives for Employees", "Employee stock options can give eligible employees the right to acquire company shares under defined terms. Vesting, exercise rules, tax treatment, and plan design depend on the company and applicable law.", "Startups often use equity-based incentives to align long-term employee and company interests.", "Understand vesting, exercise conditions, dilution, and tax implications before treating an ESOP grant like cash compensation."),
    EVERGREEN_TOPICS[22]: ("BUSINESS_LESSON", "Growth Hacking: Fast Experiments, Real Metrics", "Growth hacking is a disciplined process of running small experiments across product, marketing, onboarding, and distribution to discover repeatable ways to grow.", "The useful part is rapid learning from measurable experiments, not random viral tricks.", "Choose one growth bottleneck, run one measurable experiment, and keep only what produces repeatable results."),
    EVERGREEN_TOPICS[23]: ("STARTUP_TERM", "Startup Pivot: Change Direction, Keep Learning", "A pivot is a meaningful change in a startup's product, customer, business model, or strategy after evidence shows that the current approach is not working well enough.", "Changing direction can be rational when it is based on evidence rather than panic or boredom.", "Identify what your experiments disproved, preserve what still works, and test the new direction with clear success criteria."),
    EVERGREEN_TOPICS[24]: ("STARTUP_TERM", "Moat: Why Your Advantage Must Be Hard to Copy", "A business moat is a durable advantage that makes it harder for competitors to copy or replace a company's value. It can come from technology, data, distribution, brand, network effects, cost, or other defensible strengths.", "A useful product can attract competitors, so founders should understand what can become stronger as the company grows.", "Ask what your startup can build over time that a well-funded competitor cannot reproduce quickly."),
    EVERGREEN_TOPICS[25]: ("FUNDING", "Angel Investors: Early Capital Plus Experience", "Angel investors are individuals who invest their own money in startups, often at early stages. Their interests, cheque sizes, involvement, and investment criteria vary widely.", "The right investor relationship can bring useful experience and networks alongside capital.", "Approach investors whose interests fit your startup and be ready to explain the problem, evidence, team, and use of funds."),
    EVERGREEN_TOPICS[26]: ("STUDENT_ENTREPRENEURSHIP", "Building a Founding Team That Can Execute", "A founding team works best when members bring complementary skills, share commitment to the problem, communicate openly, and understand who owns each major responsibility.", "Skill gaps and unclear responsibility become expensive when a startup moves from an idea to real customers.", "Choose co-founders for complementary ability, trust, and working style, not only friendship."),
    EVERGREEN_TOPICS[27]: ("FUNDING", "Term Sheets: Understand the Deal Before Signing", "A term sheet summarises important proposed investment terms such as valuation, ownership, investor rights, governance, and other deal conditions before final legal documents are completed.", "Two investment offers with similar headline amounts can have very different effects on founders and the company.", "Read every major economic and control term carefully and obtain appropriate professional advice before signing."),
    EVERGREEN_TOPICS[28]: ("INCUBATION", "Incubator vs Accelerator: Know the Difference", "Incubators generally help very early ideas develop through guidance and resources, while accelerators usually run more time-bound programmes aimed at helping selected startups progress quickly. Programmes vary widely.", "Choosing support that matches your startup stage is more useful than applying to every programme available.", "Compare programme stage, duration, support, expectations, and eligibility before applying."),
    EVERGREEN_TOPICS[29]: ("INDIA_STARTUP_ECOSYSTEM", "Using the NASSCOM Startup Ecosystem", "NASSCOM supports India's technology ecosystem through initiatives, networks, events, knowledge, and startup-focused programmes. Available programmes and application routes can change.", "Technology founders can use established ecosystem networks to learn, connect, and discover relevant opportunities.", "Check NASSCOM's current official startup programmes and eligibility before planning an application."),
}

_VALID_CATEGORIES = {
    "STARTUP_NEWS", "FOUNDER_STORY", "STARTUP_LESSON", "FUNDING",
    "INCUBATION", "OPPORTUNITY", "INNOVATION", "TECH_TREND",
    "STUDENT_ENTREPRENEURSHIP", "STARTUP_TERM", "BUSINESS_LESSON",
    "KARNATAKA_ECOSYSTEM", "INDIA_STARTUP_ECOSYSTEM",
}

_CATEGORY_EMOJI = {
    "STARTUP_NEWS": "🚀", "FOUNDER_STORY": "👤", "STARTUP_LESSON": "📚",
    "FUNDING": "💰", "INCUBATION": "🏢", "OPPORTUNITY": "🎯",
    "INNOVATION": "💡", "TECH_TREND": "⚙️", "STUDENT_ENTREPRENEURSHIP": "🎓",
    "STARTUP_TERM": "📘", "BUSINESS_LESSON": "🧠",
    "KARNATAKA_ECOSYSTEM": "📍", "INDIA_STARTUP_ECOSYSTEM": "🇮🇳",
}


def _plain(value) -> str:
    text = "" if value is None else str(value)
    text = html.unescape(text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _category(value: str, fallback: str = "STARTUP_NEWS") -> str:
    value = _plain(value).upper().replace(" ", "_")
    if value in _VALID_CATEGORIES:
        return value
    fallback = _plain(fallback).upper().replace(" ", "_")
    return fallback if fallback in _VALID_CATEGORIES else "STARTUP_NEWS"


def _chars(text: str, limit: int) -> str:
    text = _plain(text)
    if len(text) <= limit:
        return text
    cut = text[: max(1, limit - 1)].rsplit(" ", 1)[0].strip()
    return (cut or text[: max(1, limit - 1)]).rstrip(" ,.;:-") + "…"


def _words(text: str, limit: int) -> str:
    words = _plain(text).split()
    if len(words) <= limit:
        return " ".join(words)
    return " ".join(words[:limit]).rstrip(" ,.;:-") + "…"


def _first_sentences(text: str, count: int = 2) -> str:
    text = _plain(text)
    if not text:
        return ""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    return " ".join(parts[:count]) if parts else text


def _tags(category: str, evergreen: bool) -> List[str]:
    base = ["#CNEST", "#StartupLearning", "#Entrepreneurship"] if evergreen else ["#CNEST", "#Startups", "#Innovation"]
    extra = {
        "FUNDING": ["#StartupFunding"], "INCUBATION": ["#Incubation"],
        "TECH_TREND": ["#Technology"], "STUDENT_ENTREPRENEURSHIP": ["#StudentFounders"],
        "INDIA_STARTUP_ECOSYSTEM": ["#StartupIndia"], "KARNATAKA_ECOSYSTEM": ["#KarnatakaStartups"],
    }.get(category, [])
    return list(dict.fromkeys(base + extra))[:6]


def _caption(data: dict, evergreen: bool) -> str:
    title = _plain(data.get("headline"))
    summary = _plain(data.get("summary"))
    why = _plain(data.get("why_it_matters"))
    takeaway = _plain(data.get("takeaway"))
    category = _category(data.get("category"))
    if evergreen:
        parts = ["📚 *CNEST Learning Corner*", "", f"*{title}*", "", summary, "", "💡 *Why founders must know this:*", why, "", "🎯 *Key takeaway:*", takeaway]
    else:
        parts = [f"{_CATEGORY_EMOJI.get(category, '🚀')} *CNEST Daily Insight*", "", f"*{title}*", "", summary, "", "💡 *Why it matters:*", why, "", "🎯 *Takeaway:*", takeaway]
        if _plain(data.get("source_name")):
            parts += ["", f"🔗 Source: {_plain(data.get('source_name'))}"]
        if _plain(data.get("source_url")):
            parts.append(_plain(data.get("source_url")))
    if data.get("hashtags"):
        parts += ["", " ".join(str(x) for x in data["hashtags"][:6])]
    return "\n".join(parts).strip()


def _make_content(data: dict) -> Optional[GeminiContent]:
    try:
        content = GeminiContent.from_dict(data)
        if content.validate():
            return content
        logger.error("Local content validation failed | headline=%s summary=%s", bool(data.get("headline")), bool(data.get("summary")))
    except Exception as exc:
        logger.error("Could not build GeminiContent: %s", exc)
    return None


# ── Client ────────────────────────────────────────────────────────────────────

class GeminiClient:
    """API-optional content engine. Legacy class name kept for compatibility."""

    def __init__(
        self,
        api_key: str,
        model: str = "openrouter/free",
        temperature: float = 0.3,
        max_output_tokens: int = 500,
        retry_attempts: int = 1,
    ):
        self.api_key = (api_key or "").strip()
        self.model_name = (model or "openrouter/free").strip()
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.retry_attempts = retry_attempts  # retained for compatibility; production uses one attempt
        self.endpoint = "https://openrouter.ai/api/v1/chat/completions"
        self.enable_news_enhancement = os.getenv("OPENROUTER_ENHANCE_NEWS", "true").strip().lower() not in {"0", "false", "no", "off"}
        logger.info(
            "CNEST content engine ready | OpenRouter=%s | news enhancement=%s | evergreen=LOCAL",
            self.model_name, self.enable_news_enhancement,
        )

    def generate_from_articles(self, candidates: List[Article], preferred_category: str) -> Optional[GeminiContent]:
        if not candidates:
            logger.warning("No article candidates supplied.")
            return None

        article = max(candidates, key=lambda a: float(getattr(a, "relevance_score", 0.0) or 0.0))
        title = _plain(getattr(article, "title", ""))
        description = _plain(getattr(article, "description", ""))
        source_name = _plain(getattr(article, "source_name", "")) or "Original source"
        source_url = _plain(getattr(article, "url", ""))
        source_date = _plain(getattr(article, "published_at", ""))
        if not title:
            logger.warning("Top article has no usable title; refusing to invent one.")
            return None

        category = _category(preferred_category, "STARTUP_NEWS")
        summary = _first_sentences(description, 2) or f"{title}. Read the original source for the complete details of this update."
        summary = _chars(summary, 520)
        hook = _chars(_first_sentences(summary, 1) or title, 180)
        local_why, local_takeaway = self._local_news_framing(category)

        # ONE optional API attempt. Any failure immediately falls back locally.
        insight = self._try_openrouter_news_insight(title=title, summary=summary, category=category)
        why = _chars(_plain((insight or {}).get("why_it_matters")) or local_why, 300)
        takeaway = _chars(_plain((insight or {}).get("takeaway")) or local_takeaway, 240)
        if insight:
            logger.info("Fresh-news framing enhanced by OpenRouter.")
        else:
            logger.info("Fresh-news post using deterministic local framing.")

        poster_source = summary if len(summary.split()) >= 20 else f"{summary} {why}"
        relevance = float(getattr(article, "relevance_score", 0.75) or 0.75)
        data = {
            "category": category,
            "headline": _chars(title, 60),
            "hook": hook,
            "summary": summary,
            "why_it_matters": why,
            "takeaway": takeaway,
            "poster_title": _words(title, 8),
            "poster_body": _words(poster_source, 45),
            "whatsapp_caption": "",
            "hashtags": _tags(category, False),
            "source_name": source_name,
            "source_url": source_url,
            "source_date": source_date,
            "confidence": max(0.65, min(0.95, relevance)),
            "is_evergreen": False,
        }
        data["whatsapp_caption"] = _caption(data, False)
        content = _make_content(data)
        if content:
            logger.info("News content ready | [%s] %s | source=%s", category, data["headline"][:50], source_name)
        return content

    def generate_evergreen(self, topic: str, preferred_category: str) -> Optional[GeminiContent]:
        # Intentionally ZERO OpenRouter calls.
        logger.info("Evergreen mode: LOCAL content bank — zero API calls.")
        item = _LOCAL_EVERGREEN.get(topic)
        if item:
            category, headline, summary, why, takeaway = item
        else:
            logger.warning("Unknown evergreen topic; using safe generic local fallback: %s", topic)
            category = _category(preferred_category, "STARTUP_LESSON")
            headline = _chars(topic, 60)
            summary = "This CNEST learning topic helps student founders understand an important startup concept before applying it in a real project."
            why = "Founders make stronger decisions when they understand the concept, test assumptions, and verify details before acting."
            takeaway = "Use this as a starting point, then verify current details with reliable sources before making important decisions."

        category = _category(category, preferred_category or "STARTUP_LESSON")
        headline = _chars(headline, 60)
        poster_source = summary if len(summary.split()) >= 20 else f"{summary} {why}"
        data = {
            "category": category,
            "headline": headline,
            "hook": _chars(_first_sentences(summary, 1), 180),
            "summary": _plain(summary),
            "why_it_matters": _plain(why),
            "takeaway": _plain(takeaway),
            "poster_title": _words(headline, 8),
            "poster_body": _words(poster_source, 45),
            "whatsapp_caption": "",
            "hashtags": _tags(category, True),
            "source_name": "CNEST Learning Corner",
            "source_url": "",
            "source_date": "",
            "confidence": 0.95,
            "is_evergreen": True,
        }
        data["whatsapp_caption"] = _caption(data, True)
        content = _make_content(data)
        if content:
            logger.info("Local evergreen ready | [%s] %s", category, headline[:50])
        return content

    def pick_evergreen_topic(self, used_topics: List[str]) -> str:
        used_set = {_plain(t).lower() for t in (used_topics or [])}
        for topic in EVERGREEN_TOPICS:
            if topic.lower() not in used_set:
                return topic
        logger.info("All evergreen topics used — recycling from start")
        return EVERGREEN_TOPICS[0]

    @staticmethod
    def _local_news_framing(category: str):
        mapping = {
            "FUNDING": (
                "For student founders, funding news is a real-world example of how startups communicate progress, market opportunity, and growth plans.",
                "Read the original report and identify what progress or market signal made the company worth covering.",
            ),
            "INNOVATION": (
                "This gives student founders a current example of how a technology or business idea is being applied to a real market problem.",
                "Study the problem, target user, and practical value behind the innovation before focusing on the technology itself.",
            ),
            "TECH_TREND": (
                "Technology trends matter when they change what founders can build, how customers behave, or how businesses operate.",
                "Ask what real customer problem this trend solves and what evidence would show meaningful adoption.",
            ),
            "OPPORTUNITY": (
                "Opportunities are most useful when founders understand eligibility, timing, expectations, and the value of participating.",
                "Read the original source carefully and verify current requirements before applying or committing resources.",
            ),
            "INCUBATION": (
                "Incubation updates can help student founders discover structured support, mentors, networks, and startup-learning opportunities.",
                "Compare the programme with your startup stage and verify current eligibility and application details.",
            ),
        }
        return mapping.get(category, (
            "For student founders, this update is a useful current example to study through the lens of problem, customer, execution, and market evidence.",
            "Read the original source and identify the problem, target customer, and strongest evidence behind the update.",
        ))

    def _try_openrouter_news_insight(self, *, title: str, summary: str, category: str) -> Optional[dict]:
        if not self.enable_news_enhancement:
            logger.info("OpenRouter news enhancement disabled; using local framing.")
            return None
        if not self.api_key:
            logger.info("OpenRouter key unavailable; using local framing.")
            return None

        prompt = (
            "Using ONLY the factual article information below, return one JSON object with exactly two string fields: "
            "why_it_matters and takeaway. Do not add names, numbers, funding amounts, statistics, dates, products, or claims "
            "that are not already present. Keep each field to 1-2 short sentences for Indian college students interested in startups.\n\n"
            f"Category: {category}\nTitle: {title}\nArticle summary: {summary}\n\n"
            'Return only: {"why_it_matters":"...","takeaway":"..."}'
        )
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": "Return concise JSON only. Do not expose reasoning."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": min(max(int(self.max_output_tokens or 300), 220), 500),
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://klecnest.org/",
            "X-Title": "CNEST AutoEngage",
        }
        try:
            logger.info("OpenRouter OPTIONAL news enhancement | one attempt | model=%s", self.model_name)
            response = requests.post(self.endpoint, headers=headers, json=payload, timeout=25)
            if response.status_code != 200:
                logger.warning("OpenRouter optional enhancement skipped | HTTP %s", response.status_code)
                return None
            result = response.json()
            choices = result.get("choices") or []
            if not choices or not isinstance(choices[0], dict):
                return None
            raw = _extract_message_text(choices[0].get("message") or {})
            data = _parse_json(raw) if raw else None
            if not isinstance(data, dict):
                logger.warning("OpenRouter optional enhancement unusable; local fallback selected.")
                return None
            why = _plain(data.get("why_it_matters"))
            takeaway = _plain(data.get("takeaway"))
            if not why or not takeaway:
                return None
            logger.info("OpenRouter optional enhancement accepted | model=%s", result.get("model", self.model_name))
            return {"why_it_matters": why, "takeaway": takeaway}
        except Exception as exc:
            logger.warning("OpenRouter optional enhancement failed: %s | local fallback selected.", exc)
            return None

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
        """Legacy private method retained only for compatibility."""
        logger.warning("Legacy GeminiClient._call() invoked; public production methods no longer depend on it.")
        return None
