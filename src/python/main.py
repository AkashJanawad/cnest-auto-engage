"""Daily startup vocabulary poster and source-backed WhatsApp news digest."""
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
from src.python.daily_digest import build_digest, select_updates
from src.python.relevance          import rank_articles
from src.python.duplicate_detector import filter_duplicates
from src.python.poster_generator   import PosterGenerator
from src.python.sources.rss        import RSSSource
from src.python.sources.hackernews import HackerNewsSource


# ── Config helpers ─────────────────────────────────────────────────────────────

def _load_yaml(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _today_ist() -> str:
    return datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%Y-%m-%d")


# ── Preflight check ────────────────────────────────────────────────────────────

def _preflight() -> bool:
    required = [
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
    """Generate a startup term card plus up to five source-backed news updates."""
    handoff_path = Path("output/today_post.json")
    handoff_path.unlink(missing_ok=True)  # Never leave yesterday's handoff eligible.
    if not _preflight():
        sys.exit(1)
    cfg = _load_yaml("config/settings.yaml")
    today = _today_ist()
    firebase = FirebaseClient(os.environ["FIREBASE_DATABASE_URL"],
                              os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"],
                              cfg["firebase"]["base_path"])
    # Critical control reads must fail closed, not silently use permissive defaults.
    settings = firebase._ref("settings").get() or {}
    dry_run = (os.getenv("DRY_RUN", "true").lower() == "true"
               or settings.get("dry_run", False) is True
               or settings.get("auto_send", True) is False)
    if settings.get("enabled", True) is False:
        logger.info("System disabled; no handoff produced.")
        return
    status = firebase._ref(f"posts/{today}/status").get()
    if not dry_run and status in {"sent", "sending", "send_unverified"}:
        logger.info("Today's post is %s; no automatic resend.", status)
        return

    articles, credibility = _collect_articles(_load_yaml("config/sources.yaml"))
    history = firebase.get_recent_fingerprints(cfg["content"]["duplicate_history_days"])
    unique = filter_duplicates(articles, history)
    threshold = float(settings.get("minimum_relevance", cfg["content"]["min_relevance_score"]))
    ranked = rank_articles(unique, credibility, cfg["content"]["freshness_hours"], min_score=threshold)
    selected = select_updates(ranked, freshness_hours=cfg["content"]["freshness_hours"])
    word_index = firebase._ref("system/next_word_index").get()
    if word_index is None:
        word_index = 0
    if isinstance(word_index, bool) or not isinstance(word_index, int) or word_index < 0:
        raise ValueError("Invalid startup word cursor in Firebase")
    previous_quiz = firebase._ref("system/weekly_quiz").get()
    digest = build_digest(selected, today, word_index, previous_quiz)
    logger.info("Digest: %s fresh updates; startup term: %s", len(selected), digest["term"])

    pcfg = cfg["poster"]
    generator = PosterGenerator(pcfg["template_dir"], pcfg["font_dir"], pcfg["output_dir"],
                                pcfg["width"], pcfg["height"])
    template = generator.select_template(firebase.get_last_template())
    poster = generator.generate(template, "STARTUP_TERM", digest["term"], digest["meaning"],
                                datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%d %B %Y"),
                                "CNEST Learning Corner")
    if not poster:
        raise RuntimeError("Poster generation failed")

    handoff = {"poster_path": poster, "caption": digest["caption"], "date": today,
               "category": "STARTUP_TERM", "term": digest["term"], "meaning": digest["meaning"],
               "template": template, "articles": digest["articles"], "dry_run": dry_run,
               "word_index": digest["word_index"], "quiz": digest["quiz"]}
    # Dry/test generation never consumes history, overwrites a live post or rotates state.
    if not dry_run:
        def save_generated(current):
            if current and current.get("status") in {"sent", "sending", "send_unverified"}:
                return current
            return {**handoff, "status": "generated", "generated_at": firebase._utc_now()}
        record = firebase._ref(f"posts/{today}").transaction(save_generated)
        if record.get("status") != "generated":
            logger.info("Another run claimed this date; no handoff produced.")
            return
    handoff_path.parent.mkdir(exist_ok=True)
    handoff_path.write_text(json.dumps(handoff, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Handoff ready: %s", handoff_path)


if __name__ == "__main__":
    main()
