"""
CNEST AutoEngage — Main Python Orchestrator

Execution flow:
  1. Preflight  — validate env vars
  2. Firebase   — idempotency check (exit if already sent today)
  3. Sources    — collect articles from all enabled RSS / API feeds
  4. Dedup      — remove articles seen in last 30 days
  5. Ranking    — score by relevance; keep top candidates
  6. Gemini     — generate structured content JSON
  7. Evergreen  — fallback if no good fresh articles
  8. Poster     — render CNEST-branded PNG
  9. Handoff    — write output/today_post.json for Node.js sender
"""
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import pytz
import yaml
from dotenv import load_dotenv

# ── Bootstrap ─────────────────────────────────────────────────────────────────
load_dotenv()

logging.basicConfig(
    level   = os.getenv("LOG_LEVEL", "INFO"),
    format  = "[%(levelname)s] %(asctime)s - %(name)s - %(message)s",
    handlers= [logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("cnest.main")

# Allow running as: python src/python/main.py from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.python.firebase_client    import FirebaseClient
from src.python.gemini_client      import GeminiClient
from src.python.relevance          import rank_articles
from src.python.duplicate_detector import filter_duplicates, generate_fingerprint
from src.python.poster_generator   import PosterGenerator
from src.python.sources.rss        import RSSSource
from src.python.sources.hackernews import HackerNewsSource


# ── Config helpers ─────────────────────────────────────────────────────────────

def _load_yaml(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _today_ist() -> str:
    return datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d")


def _preferred_category(categories_cfg: dict) -> str:
    ist     = pytz.timezone("Asia/Kolkata")
    weekday = datetime.now(ist).weekday()   # 0 = Monday
    return categories_cfg.get("day_rotation", {}).get(weekday, "STARTUP_NEWS")


# ── Preflight check ────────────────────────────────────────────────────────────

def _preflight() -> bool:
    required = [
    "OPENROUTER_API_KEY",
    "FIREBASE_DATABASE_URL",
    "FIREBASE_SERVICE_ACCOUNT_JSON",
    ]
    missing = [v for v in required if not os.getenv(v)]
    if missing:
        logger.error(f"Missing required environment variables: {missing}")
        return False
    return True


# ── Source collection ──────────────────────────────────────────────────────────

def _collect_articles(sources_cfg: dict) -> tuple:
    """Return (all_articles, source_credibility_map)."""
    articles  = []
    cred_map  = {}
    defaults  = sources_cfg.get("default_source_settings", {})

    for src in sources_cfg.get("sources", []):
        if not src.get("enabled", True):
            continue

        name    = src["name"]
        kind    = src.get("type", "rss")
        cred    = float(src.get("credibility", 0.8))
        timeout = int(src.get("timeout_sec", defaults.get("timeout_sec", 10)))
        maxart  = int(src.get("max_articles", defaults.get("max_articles", 20)))
        cred_map[name] = cred

        try:
            if kind == "rss":
                source = RSSSource(name, src["url"], cred, timeout, maxart)
            elif kind == "hackernews":
                source = HackerNewsSource(
                    name, cred, timeout,
                    src.get("min_score", 100), maxart,
                )
            else:
                logger.warning(f"Unknown source type '{kind}' for {name} — skipped")
                continue

            fetched = source.safe_fetch()
            articles.extend(fetched)

        except Exception as e:
            logger.error(f"Source setup error [{name}]: {e}")

    logger.info(f"Sources collected: {len(articles)} total articles")
    return articles, cred_map


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    logger.info("=" * 60)
    logger.info("CNEST AutoEngage — Daily Post Generator")
    logger.info("=" * 60)

    dry_run = os.getenv("DRY_RUN", "false").lower() == "true"
    if dry_run:
        logger.info("🔵 DRY RUN MODE — no WhatsApp message will be sent")

    # 0. Preflight
    if not _preflight():
        sys.exit(1)

    # 1. Load configs
    cfg          = _load_yaml("config/settings.yaml")
    sources_cfg  = _load_yaml("config/sources.yaml")
    cats_cfg     = _load_yaml("config/categories.yaml")
    llm_model = os.getenv(
    "OPENROUTER_MODEL",
    cfg["llm"]["model"]
)

    today_str = _today_ist()
    logger.info(f"Date (IST): {today_str}")

    # 2. Firebase
    firebase = FirebaseClient(
        database_url         = os.getenv("FIREBASE_DATABASE_URL"),
        service_account_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON"),
        base_path            = cfg["firebase"]["base_path"],
    )

    # 2a. Settings override from Firebase
    fb_settings = firebase.get_settings()
    if not fb_settings.get("enabled", True):
        logger.info("System disabled via Firebase settings. Exiting cleanly.")
        sys.exit(0)

    # 2b. Idempotency — NEVER post twice for same day
    existing_status = firebase.get_post_status(today_str)
    if existing_status == "sent":
        logger.info("✅ Today's post already sent (status=sent). Nothing to do.")
        sys.exit(0)
    if existing_status == "sending":
        logger.warning("Post is in 'sending' state — may be in progress. Exiting safely.")
        sys.exit(0)

    # 2c. Create initial pending record
    preferred_cat = _preferred_category(cats_cfg)
    logger.info(f"Preferred category today: {preferred_cat}")

    firebase.create_post_record(today_str, {
        "status":          "pending",
        "category":        preferred_cat,
        "workflow_run_id": os.getenv("GITHUB_RUN_ID", "local"),
        "dry_run":         dry_run,
    })

    # 3. Collect articles
    firebase.update_post_status(today_str, "generating")
    all_articles, cred_map = _collect_articles(sources_cfg)

    # 4. Remove duplicates
    existing_fps = firebase.get_recent_fingerprints(
        cfg["content"]["duplicate_history_days"]
    )
    fresh = filter_duplicates(all_articles, existing_fps)
    logger.info(f"Unique articles after dedup: {len(fresh)}")

    # 5. Rank
    min_rel       = float(fb_settings.get("minimum_relevance",
                                           cfg["content"]["min_relevance_score"]))
    fresh_hours   = int(cfg["content"]["freshness_hours"])
    ranked        = rank_articles(fresh, cred_map, fresh_hours, min_score=min_rel)
    logger.info(f"Articles above threshold ({min_rel}): {len(ranked)}")
    if ranked:
        logger.info(f"Top candidate score: {ranked[0].relevance_score:.3f} — {ranked[0].title[:60]}")

    # 6. Gemini content generation
    gemini = GeminiClient(
    api_key           = os.getenv("OPENROUTER_API_KEY"),
    model             = llm_model,
    temperature       = float(cfg["llm"]["temperature"]),
    max_output_tokens = int(cfg["llm"]["max_output_tokens"]),
    retry_attempts    = int(cfg["llm"]["retry_attempts"]),
)

    content      = None
    is_evergreen = False

    if ranked:
        top_n   = int(cfg["content"]["max_candidates_to_gemini"])
        logger.info(
    f"Sending top {min(len(ranked), top_n)} candidates to OpenRouter"
)
        content = gemini.generate_from_articles(ranked[:top_n], preferred_cat)

    # 7. Evergreen fallback
    if content is None and cfg["content"].get("fallback_to_evergreen", True):
        logger.info("No fresh content passed threshold — falling back to evergreen")
        used_topics  = firebase.get_used_evergreen_topics()
        used_strings = [
            t.get("topic", "") if isinstance(t, dict) else str(t)
            for t in used_topics
        ]
        topic    = gemini.pick_evergreen_topic(used_strings)
        logger.info(f"Evergreen topic: {topic}")
        content  = gemini.generate_evergreen(topic, preferred_cat)
        is_evergreen = True
        if content:
            firebase.add_evergreen_topic(topic)

    if content is None:
        logger.error("Content generation completely failed.")
        firebase.mark_failed(today_str, "Content generation failed after all retries")
        firebase.record_failure("Content generation failed")
        firebase.increment_stat("total_failed")
        sys.exit(1)

    logger.info(f"Generated: [{content.category}] {content.headline}")
    logger.info(f"Confidence: {content.confidence}")

    # 8. Poster generation
    poster_cfg = cfg["poster"]
    poster_gen = PosterGenerator(
        template_dir = poster_cfg["template_dir"],
        font_dir     = poster_cfg["font_dir"],
        output_dir   = poster_cfg["output_dir"],
        width        = int(poster_cfg["width"]),
        height       = int(poster_cfg["height"]),
    )

    last_template = firebase.get_last_template()
    template_name = poster_gen.select_template(last_template)
    logger.info(f"Template: {template_name}")

    ist      = pytz.timezone("Asia/Kolkata")
    disp_date = datetime.now(ist).strftime("%d %B %Y")

    poster_path = poster_gen.generate(
        template_name = template_name,
        category      = content.category,
        poster_title  = content.poster_title,
        poster_body   = content.poster_body,
        date_str      = disp_date,
        source_name   = "CNEST Learning Corner" if is_evergreen else content.source_name,
    )

    if poster_path is None:
        logger.error("Poster generation failed.")
        firebase.mark_failed(today_str, "Poster generation failed")
        sys.exit(1)

    logger.info(f"Poster: {poster_path}")
    firebase.set_last_template(template_name)

    # 9. Save post record to Firebase
    firebase.update(f"posts/{today_str}", {
        "title":          content.headline,
        "summary":        content.summary,
        "caption":        content.whatsapp_caption,
        "source_url":     content.source_url,
        "source_name":    content.source_name,
        "source_date":    content.source_date,
        "relevance_score": float(content.confidence),
        "template":       template_name,
        "is_evergreen":   is_evergreen,
        "poster_path":    poster_path,
        "generated_at":   datetime.now(ist).isoformat(),
        "status":         "generated",
    })

    # Record fingerprint for news articles (not evergreen)
    if not is_evergreen and ranked:
        fp = generate_fingerprint(ranked[0])
        firebase.add_fingerprint(fp, {
            "title":  content.headline,
            "source": content.source_name,
            "date":   today_str,
        })

    firebase.increment_stat("total_generated")

    # 10. Write handoff file for Node.js sender
    handoff = {
        "poster_path": poster_path,
        "caption":     content.whatsapp_caption,
        "date":        today_str,
        "category":    content.category,
        "dry_run":     dry_run,
    }
    Path("output").mkdir(exist_ok=True)
    with open("output/today_post.json", "w", encoding="utf-8") as f:
        json.dump(handoff, f, ensure_ascii=False, indent=2)

    logger.info("Handoff file written → output/today_post.json")
    logger.info("=" * 60)
    logger.info("Python orchestrator complete. ✅")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
