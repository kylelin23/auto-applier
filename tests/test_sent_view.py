"""The "What was sent" panel and the View in browser page."""
import os
import stat

from jobhub import config, db, sent_view
from jobhub.desktop.theme import PALETTES

APP = {
    "id": 7, "title": "Engineer <b>", "company": "Example Co", "status": "applied",
    "resume_path": "/tmp/x/sam_doe_resume.pdf", "url": "https://example.test/jobs/1",
    "log": [
        "10:00:01 [greenhouse] open https://example.test/jobs/1",
        "10:00:02 Pass 1: 3 fields to consider",
        "10:00:03 Filled text: First Name (rule)",
        "10:00:04 Filled file: Resume/CV (rule)",
        "10:00:05 Filled combobox: Travel? (user)",
        "10:00:06 Submitting application once",
        "10:00:07 Result: applied: Application submitted.",
    ],
    "screenshots": [],
    "draft_questions": [
        {"label": "First Name", "kind": "text", "answer": "Sam", "source": "profile", "required": True},
        {"label": "Resume/CV", "kind": "file", "answer": "Resume for this role", "source": "file"},
        {"label": "Travel?", "kind": "select", "answer": "Some", "options": ["None", "Some"], "source": "saved"},
        {"label": "Cover Letter", "kind": "file", "answer": "", "source": "none"},
        {"label": "<script>x</script>", "kind": "text", "answer": "a & b", "source": "autofill"},
    ],
}


def test_answers_come_from_the_draft_with_readable_sources():
    rows = {r["label"]: r for r in sent_view.answers(APP)}
    assert rows["First Name"]["answer"] == "Sam" and rows["First Name"]["source"] == "From your profile"
    assert rows["Resume/CV"]["answer"] == "sam_doe_resume.pdf"
    assert rows["Cover Letter"]["answer"] == ""
    assert rows["Travel?"]["source"] == "Saved answer"


def test_answers_fall_back_to_logged_field_names_without_a_draft():
    rows = sent_view.answers({**APP, "draft_questions": []})
    assert [r["label"] for r in rows] == ["First Name", "Resume/CV", "Travel?"]
    assert all(r["answer"] is None for r in rows)


def test_timeline_collapses_fills_and_names_the_result():
    steps = sent_view.timeline(APP)
    texts = [s["text"] for s in steps]
    assert texts[0] == "Opened the Greenhouse form"
    assert "Filled 3 fields" in texts
    assert not any(t.startswith("Pass ") for t in texts)
    assert steps[-1]["tone"] == "green" and steps[-1]["text"].startswith("Applied")
    broken = sent_view.timeline({"log": ["Traceback (most recent call last):\n  File x\nValueError: bad"]})
    assert broken == [{"time": "", "text": "Stopped with an error: ValueError: bad", "tone": "red"}]


def test_employer_text_is_escaped_everywhere():
    panel = sent_view.evidence_html(APP, PALETTES["Light"])
    page = sent_view.page_html(APP)
    for text in (panel, page):
        assert "<script>x</script>" not in text and "&lt;script&gt;" in text
        assert "a &amp; b" in text
    assert "Engineer &lt;b&gt;" in page
    assert "Left blank" in panel


def test_choice_answers_highlight_the_chosen_option():
    page = sent_view.page_html(APP)
    assert "<span class='opt on'>Some</span>" in page and "<span class='opt'>None</span>" in page


def test_page_is_private_and_shows_screenshots(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SCREENSHOTS", tmp_path)
    (tmp_path / "job_a_01_filled.png").write_bytes(b"png")
    app = {**APP, "screenshots": ["job_a_01_filled.png", "gone_02_success.png"]}
    assert [s["title"] for s in sent_view.screenshots(app)] == ["Form as filled"]
    path = sent_view.write_page(app, tmp_path / "views")
    assert "job_a_01_filled.png" in path.read_text()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert sent_view.has_view(app) and not sent_view.has_view({"log": []})


def test_applications_carry_their_draft_answers(tmp_path, monkeypatch):
    for name, value in (("DATA", tmp_path), ("DB_PATH", tmp_path / "t.db"), ("RESUMES", tmp_path / "r"),
                        ("TAILORED", tmp_path / "t"), ("SCREENSHOTS", tmp_path / "s")):
        monkeypatch.setattr(config, name, value)
    db.close()
    db.init()
    try:
        with db.conn() as c:
            c.execute("INSERT INTO applications (job_id, status, method) VALUES ('j1', 'applied', 'browser')")
            app_id = c.execute("SELECT id FROM applications").fetchone()[0]
            c.execute("INSERT INTO drafts (job_id, status, questions, application_id) VALUES ('j1', 'sent', ?, ?)",
                      ('[{"label": "First Name", "answer": "Sam"}]', app_id))
        assert db.get_application(app_id)["draft_questions"][0]["answer"] == "Sam"
        assert db.list_applications()[0]["draft_questions"][0]["label"] == "First Name"
    finally:
        db.close()
