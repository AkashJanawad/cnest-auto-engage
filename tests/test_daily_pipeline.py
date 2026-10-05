import json
import pytest
from src.python.daily_digest import TERMS
from datetime import datetime, timezone

from src.python import main as pipeline
from src.python.schemas import Article


@pytest.mark.parametrize("cursor", [None, 1, 364, 365])
def test_dry_pipeline_writes_handoff_without_changing_firebase(monkeypatch, tmp_path, cursor):
    monkeypatch.chdir(tmp_path)
    for key in ('FIREBASE_DATABASE_URL', 'FIREBASE_SERVICE_ACCOUNT_JSON'):
        monkeypatch.setenv(key, 'test-only')
    monkeypatch.setenv('DRY_RUN', 'true')
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    cfg = {'firebase': {'base_path': 'test'},
           'content': {'duplicate_history_days': 30, 'freshness_hours': 72, 'min_relevance_score': .55},
           'poster': {'template_dir': 'templates', 'font_dir': 'fonts', 'output_dir': 'output', 'width': 1080, 'height': 1350}}
    monkeypatch.setattr(pipeline, '_load_yaml', lambda _: cfg)
    monkeypatch.setattr(pipeline, '_today_ist', lambda: '2026-10-03')

    class Firebase:
        def __init__(self, *args):
            pass

        def _ref(self, path):
            class Ref:
                def get(self):
                    if path == 'system/next_word_index':
                        return cursor
                    return {} if path == 'settings' else None
            return Ref()

        def get_recent_fingerprints(self, days):
            return []

        def get_last_template(self):
            return None

    class Poster:
        def __init__(self, *args):
            pass

        def select_template(self, last):
            return 'Template1.png'

        def generate(self, template, category, title, meaning, *args):
            assert category == 'STARTUP_TERM'
            assert title and meaning
            return 'output/post.png'

    monkeypatch.setattr(pipeline, 'FirebaseClient', Firebase)
    monkeypatch.setattr(pipeline, 'PosterGenerator', Poster)
    article = Article('Indian student startup wins Karnataka hackathon funding',
                      'College founders in Belagavi win a startup grant.', 'Example', 'https://example.com/story',
                      datetime.now(timezone.utc).isoformat())
    monkeypatch.setattr(pipeline, '_collect_articles', lambda _: ([article], {'Example': .9}))
    pipeline.main()
    handoff = json.loads((tmp_path / 'output/today_post.json').read_text(encoding='utf-8'))
    assert handoff['dry_run'] is True
    assert handoff['word_index'] == (cursor or 0)
    assert handoff['term'] == TERMS[(cursor or 0) % len(TERMS)][0]
    assert len(handoff['articles']) == 1
    assert 'https://example.com/story' in handoff['caption']
    assert handoff['term'] not in article.title
