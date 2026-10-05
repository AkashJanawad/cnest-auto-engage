"""Source-backed news digest and a deterministic, API-free startup vocabulary card."""
import html
import re
from datetime import date, datetime, timezone, timedelta
from difflib import SequenceMatcher
from urllib.parse import urlsplit, urlunsplit

from dateutil.parser import parse

from .duplicate_detector import generate_fingerprint


from .startup_words import load_words

TERMS = load_words()

INSIGHTS = (
    ("Validate before you build. Customer behaviour gives stronger evidence than compliments about an idea.",
     "Ask one potential user how they handled the problem last time.",
     "What campus problem would you solve first?"),
    ("Funding is one resource. Customer understanding, a focused product and useful partnerships also help a startup progress.",
     "Identify one skill or partner your idea needs before more money.",
     "Which would help your idea most: a mentor, a teammate or a first customer?"),
    ("A small product that solves one real problem can teach you more than a large product built on assumptions.",
     "Write down the single feature your first user actually needs.",
     "What would you remove from your idea to launch a simpler version?"),
    ("Repeat use is a useful signal. Getting someone to try a product is only the beginning of understanding its value.",
     "Ask what would make a user come back next week.",
     "Which app keeps you coming back, and why?"),
    ("A strong team combines different skills with clear responsibilities and honest communication.",
     "Agree who owns the next customer interview, prototype and demo.",
     "Which skill would you bring to a student startup team?"),
    ("An opportunity is useful only when it fits your stage. Check eligibility, deadlines and commitments at the original source.",
     "Compare one programme's requirements with your current progress.",
     "Would you join a hackathon to test your startup idea?"),
    ("Revenue and profit answer different questions. Understanding costs helps founders judge whether growth is sustainable.",
     "Estimate the cost and selling price of one unit of your idea.",
     "What is the biggest cost your idea would face?"),
)


def plain(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    # Feed formatting must not break WhatsApp's surrounding bold/italic markup.
    return re.sub(r"\s+", " ", re.sub(r"[*_~`]", "", text)).strip()


def shorten(text, limit):
    text = plain(text)
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def valid_url(value):
    try:
        parts = urlsplit(value)
        return parts.scheme in {"https", "http"} and bool(parts.hostname) and not parts.username and not re.search(r"\s", value)
    except (ValueError, TypeError):
        return False


def select_updates(ranked, now=None, freshness_hours=72, count=5):
    """Require dated, fresh, linked articles; remove URL and near-title duplicates."""
    now = now or datetime.now(timezone.utc)
    selected, urls, titles = [], set(), []
    for article in ranked:
        if not valid_url(article.url) or not plain(article.title):
            continue
        try:
            published = parse(article.published_at or "")
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            age = (now - published).total_seconds() / 3600
            if age < -1 or age > freshness_hours:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        parts = urlsplit(article.url)
        # Keep query strings: some sites identify articles using ?id=.
        canonical = urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip('/'), parts.query, ''))
        title = plain(article.title).lower()
        if canonical in urls or any(SequenceMatcher(None, title, old).ratio() >= .82 for old in titles):
            continue
        selected.append(article)
        urls.add(canonical)
        titles.append(title)
        if len(selected) == count:
            break
    return selected


def weekly_quiz(sunday, word_index=0):
    """Quiz on a term from the preceding week; deterministic across retries/year boundaries."""
    index = max(0, word_index - 3) % len(TERMS)
    term, meaning = TERMS[index]
    options = [term, TERMS[(index + 7) % len(TERMS)][0], TERMS[(index + 17) % len(TERMS)][0]]
    rotation = (sunday.toordinal() // 7) % 3
    options = options[rotation:] + options[:rotation]
    return {"term": term, "meaning": meaning, "options": options,
            "answer": "ABC"[options.index(term)]}


def engagement_lines(day, question, word_index=0, previous_quiz=None):
    if day.weekday() == 6:
        quiz = weekly_quiz(day, word_index)
        return ["", "🧠 *SUNDAY STARTUP MINI-QUIZ*", "Which startup term matches this meaning?",
                f"_{quiz['meaning']}_", "",
                *[f"*{letter})* {option}" for letter, option in zip("ABC", quiz['options'])],
                "", "💬 Reply with *A, B or C*. _Answer in Monday's update!_"]
    if day.weekday() == 0 and previous_quiz and previous_quiz.get("date") == (day - timedelta(days=1)).isoformat():
        sunday = day - timedelta(days=1)
        quiz = previous_quiz
        return ["", f"✅ *QUIZ ANSWER | {sunday.strftime('%d %b').upper()}*",
                f"*{quiz['answer']}) {quiz['term']}* — {quiz['meaning']}"]
    return ["", f"💬 *Your turn:* {question}"]


def build_digest(articles, day, word_index=0, previous_quiz=None):
    """Use feed facts verbatim/extractively; never manufacture news to fill five slots."""
    day = date.fromisoformat(day) if isinstance(day, str) else day
    index = (day - date(2026, 1, 1)).days
    term, meaning = TERMS[word_index % len(TERMS)]
    insight, action, question = INSIGHTS[index % len(INSIGHTS)]
    ordinal = 'TH' if 10 <= day.day % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(day.day % 10, 'TH')
    heading = f"🚀 *STARTUP NEWS | {day.day}{ordinal} {day.strftime('%B %Y').upper()}*"
    lines = [heading]
    if len(articles) < 5:
        lines += [f"_{len(articles)} fresh updates available today._"]
    numbers = ('1️⃣', '2️⃣', '3️⃣', '4️⃣', '5️⃣')
    for number, article in zip(numbers, articles[:5]):
        title = shorten(article.title, 125)
        emoji = '💰' if re.search(r'fund|rais|invest', title, re.I) else '🚀'
        lines += ["", f"{number} {emoji} *{title}*"]
        lines += [f"🔗 {plain(article.source_name)}: {article.url}"]
    if not articles:
        lines += ["", "No fresh articles passed today's checks. Here is your daily learning takeaway."]
    lines += ["", "💡 *STARTUP INSIGHT OF THE DAY*", insight.split(". ")[0].rstrip(".") + "."]
    lines += engagement_lines(day, question, word_index, previous_quiz)
    return {
        "word_index": word_index,
        "quiz": {**weekly_quiz(day, word_index), "date": day.isoformat()} if day.weekday() == 6 else None,
        "term": term, "meaning": meaning, "caption": "\n".join(lines),
        "articles": [{"title": a.title, "source": a.source_name, "url": a.url,
                      "published_at": a.published_at, "fingerprint": generate_fingerprint(a)} for a in articles[:5]],
    }
