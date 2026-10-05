from datetime import date, datetime, timezone, timedelta

from src.python.daily_digest import build_digest, select_updates, TERMS, weekly_quiz
from src.python.schemas import Article

NOW = datetime(2026, 10, 3, 8, tzinfo=timezone.utc)


def article(title="Campus startup launches", url="https://example.com/news", published="2026-10-03T05:00:00Z"):
    return Article(title, "Students built a tool for local shops. Another sentence.", "Example", url, published)


def test_rejects_stale_future_undated_and_unsafe_links():
    candidates = [article(), article(published="2020-01-01"), article(published=None),
                  article(published="2027-01-01"), article(url="javascript:alert(1)")]
    assert select_updates(candidates, NOW) == candidates[:1]


def test_five_distinct_updates_with_exact_source_links_and_formatting():
    titles = ["Campus founders launch a tool", "Robotics company expands factory", "Angel network invests in agriculture",
              "New incubator programme opens", "Healthcare app reaches rural clinics", "Solar venture wins award"]
    candidates = [article(t, f"https://example.com/?id={i}") for i, t in enumerate(titles)]
    selected = select_updates(candidates, NOW)
    assert len(selected) == 5
    digest = build_digest(selected, "2026-10-03")
    assert "*STARTUP NEWS | 3RD OCTOBER 2026*" in digest['caption']
    assert digest['caption'].count('🔗 ') == 5
    assert '💡 *STARTUP INSIGHT OF THE DAY*' in digest['caption']
    assert 'Students built a tool' not in digest['caption']
    assert len(digest['caption']) < 1200
    assert all(a.url in digest['caption'] for a in selected)
    assert len(digest['articles']) == 5


def test_near_duplicate_news_is_not_repeated():
    assert len(select_updates([article(), article("Campus startup launches!", "https://other.com/story")], NOW)) == 1


def test_shortage_does_not_fabricate_updates():
    digest = build_digest([], "2026-10-03")
    assert '0 fresh updates' in digest['caption']
    assert 'Read more' not in digest['caption']
    assert digest['term'] and digest['meaning']


def test_workbook_sequence_uses_cursor_not_calendar():
    assert len(TERMS) == 365
    assert build_digest([], "2026-10-03", 0)['term'] == 'Idea'
    assert build_digest([], "2026-10-09", 0)['term'] == 'Idea'
    assert build_digest([], "2026-10-09", 1)['term'] == TERMS[1][0]
    assert build_digest([], "2026-10-09", 364)['term'] == 'Tax'
    assert build_digest([], "2026-10-09", 365)['term'] == 'Idea'


def test_sunday_quiz_and_persisted_monday_answer_match():
    sunday = date(2026, 10, 11)
    digest = build_digest([], sunday, 6)
    quiz = digest['quiz']
    answer = build_digest([], sunday + timedelta(days=1), 7, quiz)['caption']
    assert 'SUNDAY STARTUP MINI-QUIZ' in digest['caption']
    assert quiz['term'] == TERMS[3][0]
    assert len(set(quiz['options'])) == 3
    assert f"*{quiz['answer']}) {quiz['term']}*" in answer
    assert 'QUIZ ANSWER' not in build_digest([], sunday + timedelta(days=1), 7)['caption']
    assert 'QUIZ ANSWER' not in build_digest([], sunday + timedelta(days=8), 7, quiz)['caption']


def test_weekdays_do_not_include_extra_quiz_or_answer():
    caption = build_digest([], '2026-10-07')['caption']
    assert 'Your turn:' in caption
    assert 'MINI-QUIZ' not in caption
    assert 'QUIZ ANSWER' not in caption
