"""Resume-based scoring: weighted stack, skill spellings, role type, rank-higher/lower words."""
from jobhub.config import DEFAULT_SETTINGS, validate_settings, merge_settings
from jobhub.models import Experience, Job, Profile
from jobhub.scoring import score_job, skill_terms

RESUME = """Ada Example
Summary
  Builds production full-stack web applications with React, TypeScript, and AWS.
Experience
  Example Co  2025 - Present
  Software Engineer Intern|React, TypeScript, Node.js, PostgreSQL
  - Built full-stack features in React and TypeScript on Node.js with PostgreSQL.
  - Shipped a full-stack dashboard; deployed services on AWS Lambda and Amazon S3.
Projects
  Side Project|React, Python, Flask, Docker
  - Full-stack web app on AWS with React and Flask.
Technical Skills
  Languages: TypeScript, Python, Java, Swift, Kotlin
  Frameworks: React, Node.js, Flask
  Cloud: AWS Lambda, Amazon S3, Docker, PostgreSQL
"""
PROFILE = Profile(first_name="Ada", email="ada@example.test", raw_text=RESUME,
                  skills=["TypeScript", "Python", "Java", "Swift", "Kotlin", "React", "Node.js", "Flask",
                          "AWS Lambda", "Amazon S3", "Docker", "PostgreSQL"],
                  experience=[Experience(company="Example Co", title="Software Engineer Intern")])
SETTINGS = DEFAULT_SETTINGS | {"target_titles": ["software engineer", "full stack engineer"],
                               "preferred_locations": ["San Francisco"]}
STACK = ("We build with React, TypeScript, and Node.js on AWS, with Postgres. " * 3) + "Entry level, 0-2 years."
MOBILE = ("We build native apps in Swift and Kotlin for iOS and Android. Java a plus. " * 3) + "Entry level."


def job(title, description):
    return Job(source="greenhouse", ats="greenhouse", company="Acme", title=title, location="San Francisco, CA",
               url=f"https://x/{abs(hash(title + description))}", description=description)


def test_skill_spellings_cover_what_postings_write():
    assert {"aws lambda", "lambda"} <= set(skill_terms("AWS Lambda"))
    assert {"node.js", "nodejs", "node"} <= set(skill_terms("Node.js"))
    assert "postgres" in skill_terms("PostgreSQL")
    assert {"html", "css"} <= set(skill_terms("HTML/CSS"))
    assert "tailwind" in skill_terms("Tailwind CSS")
    assert "next" not in skill_terms("Next.js") and "express" not in skill_terms("Express.js")


def test_the_stack_the_resume_uses_outranks_skills_it_only_lists():
    _, stack = score_job(job("Software Engineer", STACK), PROFILE, SETTINGS)
    _, listed = score_job(job("Software Engineer", MOBILE), PROFILE, SETTINGS)
    assert stack["skills_fit"] > listed["skills_fit"] + 5 and listed["skills_fit"] >= 15
    assert "AWS" in stack["matched_skills"] and "PostgreSQL" in stack["matched_skills"]


def test_role_type_follows_the_resume_and_preference_words():
    full, _ = score_job(job("Full Stack Engineer", STACK), PROFILE, SETTINGS)
    generic, _ = score_job(job("Software Engineer", STACK), PROFILE, SETTINGS)
    mobile, detail = score_job(job("Software Engineer, iOS", STACK), PROFILE, SETTINGS)
    assert full > generic > mobile
    assert detail["role_type"] == "mobile"

    lower = SETTINGS | {"rank_lower_title_words": ["mobile", "ios"]}
    ranked_down, detail = score_job(job("Software Engineer, iOS", STACK), PROFILE, lower)
    assert detail["role_fit"] == -10 and ranked_down < mobile

    higher = SETTINGS | {"rank_higher_title_words": ["full stack"]}
    _, detail = score_job(job("Full-Stack Software Engineer", STACK), PROFILE, higher)
    assert detail["role_fit"] == 15


def test_scores_stay_within_zero_to_hundred_without_a_resume():
    score, detail = score_job(job("Software Engineer", STACK), Profile(), SETTINGS)
    assert 0 <= score <= 100 and detail["skills_fit"] == 15
    floor, _ = score_job(job("Mobile Sales Lead", ""), Profile(), SETTINGS | {"rank_lower_title_words": ["mobile"]})
    assert floor >= 0


def test_preference_words_are_valid_settings():
    saved = validate_settings(merge_settings(DEFAULT_SETTINGS, {"rank_higher_title_words": ["full stack"],
                                                                "rank_lower_title_words": ["mobile"]}))
    assert saved["rank_lower_title_words"] == ["mobile"]


def test_a_short_overview_naming_no_tools_is_neutral_not_penalized():
    _, vague = score_job(job("Full-Stack Software Engineer", "Build product interfaces with our team."), PROFILE, SETTINGS)
    assert vague["skills_fit"] == 15
    assert vague["auto_apply_eligible"] is True
