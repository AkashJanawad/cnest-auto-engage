"""Source-backed news digest and a deterministic, API-free startup vocabulary card."""
import html
import re
from datetime import date, datetime, timezone, timedelta
from difflib import SequenceMatcher
from urllib.parse import urlsplit, urlunsplit

from dateutil.parser import parse

from .duplicate_detector import generate_fingerprint


# Stable day-based rotation: retries pick the same word; no usage-history writes.
TERMS = (
    ("MVP", "Minimum Viable Product: the simplest usable version of your idea that helps you learn from real users."),
    ("Bootstrapping", "Building a business using your own resources and customer revenue, instead of relying on outside investors."),
    ("Product-Market Fit", "When a clear group of customers finds your product useful enough to keep using or paying for it."),
    ("Runway", "How long your startup can keep operating with its available cash at its current spending pace."),
    ("Burn Rate", "How quickly a startup uses its cash. Net burn is cash spent minus cash coming in over a period."),
    ("Pivot", "Changing an important part of your startup's approach after learning that the current one is not working."),
    ("Pitch", "A short explanation of the problem you solve, who needs your solution, and why your team can deliver it."),
    ("Incubator", "An organisation that helps early founders develop ideas with mentoring, networks and practical resources."),
    ("Accelerator", "A structured programme that helps selected startups make progress over a fixed period."),
    ("Seed Funding", "Early investment used to develop a product, understand customers and test whether a business can work."),
    ("Equity", "An ownership share in a company. Holding equity means owning part of that business."),
    ("Dilution", "A reduction in your ownership percentage when a company issues new shares."),
    ("Cap Table", "A record showing who owns shares or options in a company and how much each person holds."),
    ("Angel Investor", "An individual who invests their own money in a startup, often at an early stage."),
    ("Venture Capital", "Investment in startups that investors believe could grow significantly, usually in exchange for ownership."),
    ("Value Proposition", "A clear reason why a customer should choose your solution: the useful benefit it gives them."),
    ("Customer Discovery", "Learning about potential customers' problems and behaviour before deciding what to build."),
    ("Prototype", "An early model of a solution used to test an idea. It does not need every feature of a finished product."),
    ("Traction", "Evidence that your startup is making progress, such as repeat users, paying customers or growing demand."),
    ("Revenue", "Money a business earns from selling its products or services, before subtracting expenses."),
    ("Profit", "What remains from revenue after the relevant business expenses have been subtracted."),
    ("CAC", "Customer Acquisition Cost: acquisition spending divided by the number of new customers gained in that period."),
    ("Retention", "How well a product keeps customers coming back over time."),
    ("Churn", "The share of customers who stop using or paying for a product during a period."),
    ("Business Model", "How a business creates value for customers, delivers that value and earns money from it."),
    ("B2B", "Business-to-Business: selling a product or service to other businesses."),
    ("B2C", "Business-to-Consumer: selling a product or service directly to individual customers."),
    ("SaaS", "Software as a Service: software customers access online, commonly through a subscription."),
    ("Moat", "An advantage that makes it difficult for competitors to copy or replace your business."),
    ("Unit Economics", "The revenue and costs associated with one unit, such as one order or customer."),
    ("Go-to-Market", "Your plan for reaching the right customers and helping them start using or buying your product."),
)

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


def weekly_quiz(sunday):
    """Quiz on a term from the preceding week; deterministic across retries/year boundaries."""
    index = (sunday - timedelta(days=3) - date(2026, 1, 1)).days % len(TERMS)
    term, meaning = TERMS[index]
    options = [term, TERMS[(index + 7) % len(TERMS)][0], TERMS[(index + 17) % len(TERMS)][0]]
    rotation = (sunday.toordinal() // 7) % 3
    options = options[rotation:] + options[:rotation]
    return {"term": term, "meaning": meaning, "options": options,
            "answer": "ABC"[options.index(term)]}


def engagement_lines(day, question):
    if day.weekday() == 6:
        quiz = weekly_quiz(day)
        return ["", "🧠 *SUNDAY STARTUP MINI-QUIZ*", "Which startup term matches this meaning?",
                f"_{quiz['meaning']}_", "",
                *[f"*{letter})* {option}" for letter, option in zip("ABC", quiz['options'])],
                "", "💬 Reply with *A, B or C*. _Answer in Monday's update!_"]
    if day.weekday() == 0:
        sunday = day - timedelta(days=1)
        quiz = weekly_quiz(sunday)
        return ["", f"✅ *QUIZ ANSWER | {sunday.strftime('%d %b').upper()}*",
                f"*{quiz['answer']}) {quiz['term']}* — {quiz['meaning']}"]
    return ["", f"💬 *Your turn:* {question}"]


def build_digest(articles, day):
    """Use feed facts verbatim/extractively; never manufacture news to fill five slots."""
    day = date.fromisoformat(day) if isinstance(day, str) else day
    index = (day - date(2026, 1, 1)).days
    term, meaning = TERMS[index % len(TERMS)]
    insight, action, question = INSIGHTS[index % len(INSIGHTS)]
    ordinal = 'TH' if 10 <= day.day % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(day.day % 10, 'TH')
    heading = f"🚀 *STARTUP NEWS | {day.day}{ordinal} {day.strftime('%B %Y').upper()}*"
    lines = [heading]
    if len(articles) < 5:
        lines += [f"_{len(articles)} fresh updates available today._"]
    numbers = ('1️⃣', '2️⃣', '3️⃣', '4️⃣', '5️⃣')
    for number, article in zip(numbers, articles[:5]):
        title = shorten(article.title, 125)
        text = plain(article.description)
        # A compact excerpt from the feed, not an invented AI summary.
        summary = shorten(re.split(r"(?<=[.!?])\s+", text)[0], 180) if text else ""
        emoji = '💰' if re.search(r'fund|rais|invest', title, re.I) else '🚀'
        lines += ["", f"{number} {emoji} *{title}*"]
        if summary and summary.lower().rstrip('.') != title.lower().rstrip('.'):
            lines.append(summary)
        lines += [f"🔗 Read more — {plain(article.source_name)}", article.url]
    if not articles:
        lines += ["", "No fresh articles passed today's checks. Here is your daily learning takeaway."]
    lines += ["", "💡 *STARTUP INSIGHT OF THE DAY*", insight,
              "", f"_For student founders:_ {action}"]
    lines += engagement_lines(day, question)
    lines += ["", "#CNEST #StudentFounders #StartupLearning"]
    return {
        "term": term, "meaning": meaning, "caption": "\n".join(lines),
        "articles": [{"title": a.title, "source": a.source_name, "url": a.url,
                      "published_at": a.published_at, "fingerprint": generate_fingerprint(a)} for a in articles[:5]],
    }
