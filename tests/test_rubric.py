"""The candidate's own rubric (rubric.py): blocks, work category, stack, modifiers, Luna's review."""
from jobhub.config import DEFAULT_SETTINGS
from jobhub.models import Job, Profile
from jobhub.scoring import description_hash, score_job

RESUME = """Ada Example
Experience
  Software Engineer Intern|React, TypeScript, Node.js, PostgreSQL
  - Built full-stack features in React and TypeScript on Node.js with PostgreSQL on AWS.
  - Shipped a full-stack dashboard with React, TypeScript, and AWS Lambda.
Projects
  - Full-stack web app on AWS with React, Python, and Flask.
Technical Skills
  Languages: TypeScript, Python
"""
PROFILE = Profile(first_name="Ada", email="ada@example.test", raw_text=RESUME,
                  skills=["TypeScript", "Python", "React", "Node.js", "Flask", "AWS Lambda", "PostgreSQL"])
SETTINGS = DEFAULT_SETTINGS | {
    "target_titles": ["software engineer", "full stack engineer"], "preferred_locations": ["United States"],
    "include_internships": True,
    "rubric": {"enabled": True, "home_area": ["San Francisco", "San Jose"], "gap_skills": ["C++", "Java", "LLM"],
               "text": "", "luna_review": False, "luna_min": 6},
}
STACK = ("Responsibilities:\nBuild features end to end across our React frontend and Node.js APIs.\n"
         "Requirements:\nExperience with TypeScript, React, Node.js, PostgreSQL, and AWS.\n")


def job(title="Full Stack Engineer", description=STACK, location="San Francisco, CA", **kw):
    return Job(source="greenhouse", ats="greenhouse", company="Acme", title=title, location=location,
               url=f"https://x.test/{abs(hash((title, description, location)))}", description=description, **kw)


def rated(posting, settings=SETTINGS, review=None):
    score, detail = score_job(posting, PROFILE, settings, review)
    return score, detail, detail["rubric"]


def test_full_stack_role_with_the_resume_stack_in_the_home_area_rates_high():
    score, detail, r = rated(job())
    assert r["category"] == "A" and r["stack"] == "High" and r["rating"] >= 9
    assert 90 <= score <= 100 and detail["auto_apply_eligible"]


def test_score_is_the_rating_times_ten_so_sixty_means_six():
    for title, location in (("Full Stack Engineer", "Austin, TX"), ("Software Engineer", "San Francisco, CA")):
        score, _, r = rated(job(title=title, location=location))
        assert r["rating"] * 10 <= score < r["rating"] * 10 + 10 or score == 100


def test_hard_blocks():
    active = job(description=STACK + "You must hold an active TS/SCI clearance.\n")
    obtain = job(description=STACK + "Ability to obtain and maintain a Secret clearance.\n")
    assert "Active security clearance required" in rated(active)[2]["block_reasons"]
    assert not rated(obtain)[2]["blocked"]
    grad = job(title="Software Engineer Intern",
               description=STACK + "You are currently pursuing a Ph.D. in Computer Science.\n")
    assert rated(grad)[2]["blocked"]
    _, detail, quant = rated(job(title="Quantitative Developer"))
    assert quant["blocked"] and quant["rating"] <= 2 and not detail["auto_apply_eligible"]
    assert rated(job(title="Senior Full Stack Engineer"))[2]["rating"] == 2


def test_graduation_timing_is_not_part_of_the_rules():
    window = job(title="Software Engineer Intern",
                 description=STACK + "Must be graduating between December 2027 and June 2028.\n"
                                     "Rising seniors returning to school after the internship.\n")
    r = rated(window)[2]
    assert not r["blocked"] and r["rating"] >= 8


def test_work_category_and_stack_follow_the_posting():
    embedded = job(title="Embedded Software Engineer",
                   description="Requirements:\nExperience writing C++ for microcontrollers and firmware.\n")
    r = rated(embedded)[2]
    assert r["category"] == "H" and r["stack"] == "Low" and r["rating"] <= 2
    java = rated(job(title="Java Full Stack Engineer"))[2]
    assert java["stack"] == "Low" and "Java" in java["stack_gaps_required"]
    either = rated(job(description=STACK + "Requirements:\nExperience with Java or Python.\n"))[2]
    assert "Java" not in either["stack_gaps_required"]
    bare = rated(job(title="Software Engineer", description="Join our team."))[2]
    assert bare["stack"] == "Unknown"


def test_relocation_experience_and_ai_work():
    near = rated(job())[2]["rating"]
    far = rated(job(location="Austin, TX"))[2]
    assert ["Relocation outside your home area", -3] in far["modifiers"] and far["rating"] == near - 3
    assert rated(job(location="Remote - US", remote=True))[2]["rating"] == near
    two = rated(job(description=STACK + "2+ years of professional experience.\n"))[2]
    assert ["2+ years required", -2] in two["modifiers"]
    ai = rated(job(title="Software Engineer",
                   description=STACK + "You will build AI agents with LLM tool-calling for our customers.\n"))[2]
    assert ["Builds with LLMs or agents", 1] in ai["modifiers"]


def test_lunas_review_replaces_the_rules_rating_for_the_text_it_read():
    posting = job()
    review = {"hash": description_hash(posting.description), "rating": 4, "blocked": False, "summary": "Sales-adjacent"}
    score, detail, r = rated(posting, review=review)
    assert r["source"] == "luna" and r["rating"] == 4 and 40 <= score < 50
    assert not detail["auto_apply_eligible"]
    stale = dict(review, hash="different")
    assert rated(posting, review=stale)[2]["source"] == "rules"


def test_rubric_off_keeps_the_resume_score():
    _, detail = score_job(job(), PROFILE, SETTINGS | {"rubric": dict(SETTINGS["rubric"], enabled=False)})
    assert "rubric" not in detail


def test_luna_reviews_once_before_jarvis_sends_and_a_low_rating_holds_it(tmp_path, monkeypatch):
    from jobhub import config, db, luna, scheduler
    db.close()
    for name, value in {"DATA": tmp_path, "DB_PATH": tmp_path / "test.db", "RESUMES": tmp_path / "r",
                        "TAILORED": tmp_path / "t", "SCREENSHOTS": tmp_path / "s"}.items():
        monkeypatch.setattr(config, name, value)
    db.init()
    try:
        settings = SETTINGS | {"rubric": dict(SETTINGS["rubric"], luna_review=True, text="Rate it.")}
        monkeypatch.setattr(scheduler, "enrich_job", lambda j: j)       # tests never contact employers
        good, weak = job(title="Full Stack Engineer"), job(title="Software Engineer, Billing")
        db.upsert_jobs([good, weak])
        calls = []
        monkeypatch.setattr(luna, "rate_posting", lambda j, s: calls.append(j.id) or (
            {"rating": 8, "blocked": False, "summary": "A, High"} if j.id == good.id
            else {"rating": 4, "blocked": False, "summary": "internal reporting"}))
        assert scheduler.rubric_review(db.get_job(good.id), settings, PROFILE) is True
        assert scheduler.rubric_review(db.get_job(weak.id), settings, PROFILE) is False
        assert scheduler.rubric_review(db.get_job(good.id), settings, PROFILE) is True
        assert calls == [good.id, weak.id]                                # each posting read once
        stored = db.get_job(weak.id)
        assert stored.score_json["rubric"]["source"] == "luna" and stored.score < 60

        off = SETTINGS | {"rubric": dict(SETTINGS["rubric"], luna_review=False, text="Rate it.")}
        assert scheduler.rubric_review(db.get_job(weak.id), off, PROFILE) is True
    finally:
        db.close()


def test_autofill_leaves_optional_conditional_and_twitter_questions_blank(monkeypatch):
    from jobhub import luna
    asked = []
    monkeypatch.setattr(luna, "complete", lambda prompt, settings, **kw: asked.append(prompt) or '{"answers": []}')
    questions = [
        {"id": "v", "label": "Please provide visa status and expiration if applicable.", "kind": "text", "required": False},
        {"id": "o", "label": "If other, please explain", "kind": "text", "required": False},
        {"id": "t", "label": "Twitter URL", "kind": "text", "required": False},
        {"id": "w", "label": "Why do you want to work here?", "kind": "textarea", "required": True},
    ]
    luna.autofill_answers(job(), PROFILE, SETTINGS, questions)
    prompt = "\n".join(asked)
    assert "Why do you want to work here?" in prompt
    assert "visa status" not in prompt and "If other" not in prompt and "Twitter" not in prompt


def test_autofill_leaves_website_questions_blank(monkeypatch):
    from jobhub import luna
    asked = []
    monkeypatch.setattr(luna, "complete", lambda prompt, settings, **kw: asked.append(prompt) or '{"answers": []}')
    questions = [
        {"id": "s", "label": "Personal website", "kind": "text", "required": True},
        {"id": "p", "label": "Portfolio URL", "kind": "text", "required": False},
        {"id": "w", "label": "Why do you want to work here?", "kind": "textarea", "required": True},
    ]
    luna.autofill_answers(job(), PROFILE, SETTINGS, questions)
    prompt = "\n".join(asked)
    assert "Why do you want to work here?" in prompt
    assert "Personal website" not in prompt and "Portfolio URL" not in prompt
