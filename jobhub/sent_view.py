"""What an application sent, made readable: its answers, screenshots, and a short timeline.

Pure functions (no Qt), used by the Applications detail panel (``evidence_html``) and by
"View in browser" (``write_page``), which writes a private HTML page into the data folder:
the answers laid out like the form, beside the screenshot of the filled form taken just
before Submit. Every value is escaped; employer text is data, never markup.
"""
from __future__ import annotations

import html
import re
from collections.abc import Mapping
from pathlib import Path

from . import config

FILL_RE = re.compile(r"^Filled (\w+): (.+) \(([\w ,+-]+)\)$")
TIME_RE = re.compile(r"^(\d\d:\d\d:\d\d) (.*)$", re.S)
OPEN_RE = re.compile(r"^\[(\w+)\] open (\S+)")
RESULT_RE = re.compile(r"^Result: (\w+): (.*)$", re.S)

SOURCES = {
    "rule": "From your profile", "profile": "From your profile", "resume": "From your resume",
    "saved": "Saved answer", "user": "Your answer", "you": "Your answer", "approved": "Your answer",
    "luna": "Drafted by Luna", "autofill": "AI Autofill", "declined": "Declined", "file": "Attached",
    "none": "Left open",
}
ATS = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workday": "Workday"}
RESULTS = {"applied": ("Applied", "green"), "failed": ("Failed", "red"), "needs_human": ("Needs you", "amber"),
           "dry_run": ("Practice run", "indigo"), "skipped": ("Skipped", "muted")}
SHOT_NAMES = {"filled": "Form as filled", "success": "Confirmation page", "error": "Where it stopped",
              "review": "Review page", "submitted": "After Submit"}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def screenshot_path(name: str) -> Path:
    path = Path(str(name)).expanduser()
    return path if path.is_absolute() else config.SCREENSHOTS / path


def screenshots(application: Mapping) -> list[dict]:
    """Saved screenshots that still exist, with a readable name for each."""
    found = []
    for name in application.get("screenshots") or []:
        path = screenshot_path(name)
        if not path.is_file():
            continue
        tag = path.stem.rsplit("_", 1)[-1]
        found.append({"path": path, "title": SHOT_NAMES.get(tag, tag.replace("-", " ").capitalize()), "tag": tag})
    return found


def _fills(application: Mapping) -> list[tuple[str, str, str]]:
    """(kind, label, source) for each "Filled …" line in the log, in order."""
    rows = []
    for line in application.get("log") or []:
        text = TIME_RE.match(str(line))
        match = FILL_RE.match(text.group(2) if text else str(line))
        if match:
            rows.append((match.group(1), match.group(2).strip(), match.group(3)))
    return rows


def _answer_text(question: Mapping, application: Mapping) -> str:
    answer = question.get("answer")
    if isinstance(answer, (list, tuple)):
        answer = ", ".join(str(a) for a in answer if str(a).strip())
    answer = str(answer or "").strip()
    if question.get("kind") == "file" or question.get("source") == "file":
        resume = application.get("resume_path")
        if resume and re.search(r"resume|\bcv\b", str(question.get("label")), re.I):
            return Path(str(resume)).name
        return Path(answer).name if "/" in answer else answer
    return answer


def answers(application: Mapping) -> list[dict]:
    """Each question with the answer that was entered.

    The prepared draft holds the answers; without one (an attempt that was never prepared),
    the field names come from the log with no value.
    """
    questions = application.get("draft_questions") or []
    if questions:
        rows = []
        for question in questions:
            label = str(question.get("label") or question.get("name") or "").strip()
            if not label:
                continue
            source = str(question.get("source") or "")
            rows.append({
                "label": label, "answer": _answer_text(question, application), "source": SOURCES.get(source, ""),
                "kind": str(question.get("kind") or "text"), "required": bool(question.get("required")),
                "options": [str(o) for o in question.get("options") or [] if str(o).strip()],
                "declined": source == "declined",
            })
        return rows
    return [{"label": label, "answer": None, "source": SOURCES.get(source, source), "kind": kind,
             "required": False, "options": [], "declined": False}
            for kind, label, source in _fills(application)]


def _last_line(text: str) -> str:
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[-1] if lines else ""


def timeline(application: Mapping) -> list[dict]:
    """Readable steps: fills collapse into one line, results get a tone, tracebacks their last line."""
    steps: list[dict] = []
    fills = 0
    fill_index = -1
    for raw in application.get("log") or []:
        raw = str(raw)
        match = TIME_RE.match(raw)
        when, text = (match.group(1)[:5], match.group(2)) if match else ("", raw)
        if FILL_RE.match(text):
            fills += 1
            if fill_index < 0:
                fill_index = len(steps)
                steps.append({"time": when, "text": "", "tone": "muted"})
            continue
        tone = "muted"
        if "\n" in text or text.startswith("Traceback"):
            text, tone = "Stopped with an error: " + _last_line(text)[:200], "red"
        elif opened := OPEN_RE.match(text):
            text = f"Opened the {ATS.get(opened.group(1), opened.group(1).capitalize())} form"
        elif result := RESULT_RE.match(text):
            name, tone = RESULTS.get(result.group(1), (result.group(1).replace("_", " ").capitalize(), "muted"))
            text = f"{name} · {result.group(2).strip()}"
        elif re.match(r"Pass \d+:", text):
            continue
        elif re.search(r"\bSubmit", text) and not re.search(r"waiting", text, re.I):
            tone = "accent"
        elif re.search(r"could not|unavailable|failed|refused|error", text, re.I):
            tone = "red"
        elif re.search(r"waiting|handed the form|security check", text, re.I):
            tone = "amber"
        steps.append({"time": when, "text": text, "tone": tone})
    if fill_index >= 0:
        steps[fill_index]["text"] = f"Filled {fills} field{'s' if fills != 1 else ''}"
    return steps


# --------------------------------------------------------------------------- in-app panel
def _tone(colors: Mapping[str, str], tone: str) -> str:
    return {"green": colors["green"], "red": colors["red"], "amber": colors["amber"],
            "accent": colors["accent"], "indigo": colors["indigo"]}.get(tone, colors["text_subtle"])


def evidence_html(application: Mapping, colors: Mapping[str, str]) -> str:
    """Rich text for the detail panel's QTextBrowser (Qt's HTML subset: tables, colors, links)."""
    text, muted, subtle = colors["text"], colors["text_muted"], colors["text_subtle"]

    def heading(title: str, count: int | None = None) -> str:
        extra = f"&nbsp;&nbsp;<span style='color:{subtle}; font-weight:normal'>{count}</span>" if count else ""
        return (f"<p style='margin:14px 0 6px 0; color:{muted}; font-size:11px; font-weight:600; "
                f"letter-spacing:0.6px'>{esc(title.upper())}{extra}</p>")

    parts: list[str] = []
    shots = screenshots(application)
    if shots:
        parts.append(heading("Screenshots"))
        links = "&nbsp;&nbsp;·&nbsp;&nbsp;".join(
            f"<a href='{esc(shot['path'].as_uri())}' style='color:{colors['accent']}; text-decoration:none'>"
            f"{esc(shot['title'])}</a>" for shot in shots)
        parts.append(f"<p style='margin:0'>{links}</p>")

    rows = answers(application)
    if rows:
        parts.append(heading("Answers", len(rows)))
        cells = []
        for row in rows:
            if row["answer"] is None:
                answer = f"<span style='color:{subtle}'>Filled</span>"
            elif row["declined"]:
                answer = f"<span style='color:{subtle}'>Declined to answer</span>"
            elif not row["answer"]:
                answer = f"<span style='color:{subtle}'>Left blank</span>"
            else:
                answer = esc(row["answer"]).replace("\n", "<br>")
            source = (f"&nbsp;&nbsp;<span style='color:{subtle}; font-size:11px'>{esc(row['source']).replace(' ', '&nbsp;')}</span>"
                      if row["source"] and row["answer"] else "")
            cells.append(
                f"<tr><td style='padding:5px 0 7px 0'>"
                f"<span style='color:{muted}; font-size:11px'>{esc(row['label'])}"
                f"{' *' if row['required'] else ''}</span><br>"
                f"<span style='color:{text}; font-size:13px'>{answer}</span>{source}</td></tr>")
        parts.append("<table width='100%' cellspacing='0' cellpadding='0'>" + "".join(cells) + "</table>")

    steps = timeline(application)
    if steps:
        parts.append(heading("Timeline"))
        cells = []
        for step in steps:
            color = _tone(colors, step["tone"])
            weight = "600" if step["tone"] in ("green", "red") else "normal"
            body = text if step["tone"] != "muted" else muted
            cells.append(
                f"<tr><td width='48' style='color:{subtle}; font-size:11px; padding:3px 0'>{esc(step['time'])}</td>"
                f"<td width='16' style='color:{color}; padding:3px 0'>●</td>"
                f"<td style='color:{body}; font-weight:{weight}; padding:3px 0'>{esc(step['text'])}</td></tr>")
        parts.append("<table width='100%' cellspacing='0' cellpadding='0'>" + "".join(cells) + "</table>")

    unanswered = [q for q in application.get("unanswered") or [] if str(q).strip()]
    if application.get("error") and unanswered:
        parts.append(heading("Result details"))
        parts.append(f"<p style='margin:0; color:{muted}'>{esc(application['error'])}</p>")
    if not parts:
        return f"<p style='color:{subtle}'>No activity or captured evidence is available.</p>"
    return f"<div style='font-size:12px'>{''.join(parts)}</div>"


def has_view(application: Mapping) -> bool:
    """Whether "View in browser" has anything to show."""
    return bool(answers(application) or screenshots(application))


# --------------------------------------------------------------------------- browser page
_PAGE_CSS = """
:root { --bg:#f4f5f8; --card:#fff; --text:#1d1d1f; --muted:#626267; --subtle:#8e8e93; --line:#e2e4ea;
  --field:#f7f8fa; --accent:#9a7418; --accent-soft:#f6edd3; --green:#0f766e; --red:#b42318; --amber:#9a5700; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#141416; --card:#1f1f23; --text:#f2f2f4; --muted:#a1a1a8; --subtle:#7c7c84; --line:#2f2f35;
    --field:#26262b; --accent:#e0b84f; --accent-soft:#3a3120; --green:#4fd1b5; --red:#ff7b6e; --amber:#f2b45a; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--text); font:14px/1.45 -apple-system, BlinkMacSystemFont,
  "Helvetica Neue", sans-serif; }
header { padding:28px 36px 18px; }
h1 { font-size:24px; margin:0 0 4px; font-weight:650; }
.sub { color:var(--muted); }
.pill { display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px; font-weight:600;
  background:var(--accent-soft); color:var(--accent); margin-left:8px; vertical-align:middle; }
.pill.green { color:var(--green); } .pill.red { color:var(--red); } .pill.amber { color:var(--amber); }
main { display:grid; grid-template-columns:minmax(380px, 560px) minmax(0, 1fr); gap:24px; padding:0 36px 40px; }
@media (max-width: 980px) { main { grid-template-columns:1fr; } }
.card { background:var(--card); border-radius:16px; padding:22px 24px; box-shadow:0 1px 3px rgba(0,0,0,.06); }
h2 { font-size:12px; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); margin:0 0 14px; }
.q { margin:0 0 16px; }
.q label { display:block; font-size:13px; color:var(--muted); margin-bottom:5px; }
.q label .req { color:var(--red); }
.box { background:var(--field); border:1px solid var(--line); border-radius:9px; padding:8px 11px;
  min-height:36px; white-space:pre-wrap; word-wrap:break-word; }
.box.empty { color:var(--subtle); font-style:italic; }
.opts { display:flex; flex-wrap:wrap; gap:6px; }
.opt { border:1px solid var(--line); border-radius:999px; padding:4px 11px; font-size:13px; color:var(--subtle); }
.opt.on { border-color:var(--accent); background:var(--accent-soft); color:var(--accent); font-weight:600; }
.src { font-size:11px; color:var(--subtle); margin-top:4px; }
.shots { position:sticky; top:16px; align-self:start; }
.tabs { display:flex; gap:6px; margin-bottom:12px; }
.tabs button { font:inherit; font-size:13px; border:1px solid var(--line); background:var(--field); color:var(--text);
  border-radius:999px; padding:5px 12px; cursor:pointer; }
.tabs button.on { background:var(--accent); border-color:var(--accent); color:#fff; }
.frame { max-height:calc(100vh - 120px); overflow:auto; border-radius:12px; border:1px solid var(--line); }
.frame img { width:100%; display:block; }
.steps { margin:24px 0 0; }
.step { display:grid; grid-template-columns:56px 14px 1fr; gap:6px; padding:4px 0; color:var(--muted); }
.step .t { color:var(--subtle); font-variant-numeric:tabular-nums; }
.step.green { color:var(--green); font-weight:600; } .step.red { color:var(--red); font-weight:600; }
.step.amber { color:var(--amber); } .step.accent { color:var(--text); }
.none { color:var(--subtle); }
"""

_PAGE_JS = """
document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('on', x === b));
  document.querySelectorAll('.frame img').forEach(i => i.hidden = i.dataset.shot !== b.dataset.shot);
}));
"""


def _field_html(row: dict) -> str:
    required = " <span class='req'>*</span>" if row["required"] else ""
    head = f"<label>{esc(row['label'])}{required}</label>"
    answer = row["answer"]
    if answer is None:
        body = "<div class='box empty'>Filled (the answer was not recorded)</div>"
    elif row["declined"]:
        body = "<div class='box empty'>Declined to answer</div>"
    elif row["options"] and len(row["options"]) <= 12 and row["kind"] not in ("text", "textarea"):
        chosen = {a.strip().casefold() for a in re.split(r",\s*", answer)} if answer else set()
        if answer.casefold() in {o.casefold() for o in row["options"]}:
            chosen = {answer.casefold()}
        pills = "".join(f"<span class='opt{' on' if o.casefold() in chosen else ''}'>{esc(o)}</span>"
                        for o in row["options"])
        body = f"<div class='opts'>{pills}</div>" + ("" if chosen & {o.casefold() for o in row["options"]}
                                                    else f"<div class='box'>{esc(answer) or 'Left blank'}</div>")
    elif not answer:
        body = "<div class='box empty'>Left blank</div>"
    else:
        body = f"<div class='box'>{esc(answer)}</div>"
    source = f"<div class='src'>{esc(row['source'])}</div>" if row["source"] and answer else ""
    return f"<div class='q'>{head}{body}{source}</div>"


def page_html(application: Mapping) -> str:
    """A standalone page: the answers laid out like the form, beside the filled-form screenshot."""
    title = str(application.get("title") or "Application")
    company = str(application.get("company") or "")
    status = str(application.get("status") or "")
    name, tone = RESULTS.get(status, (status.replace("_", " ").capitalize(), ""))
    when = str(application.get("finished_at") or application.get("started_at") or "")[:16].replace("T", " ")
    sub = " · ".join(esc(p) for p in (company, application.get("location"), when and f"Updated {when}") if p)
    link = (f" · <a href='{esc(application['url'])}' style='color:var(--accent)'>Open posting</a>"
            if str(application.get("url") or "").startswith(("https://", "http://")) else "")

    rows = answers(application)
    fields = "".join(_field_html(row) for row in rows) or "<p class='none'>No answers were recorded.</p>"
    steps = "".join(
        f"<div class='step {esc(s['tone'])}'><span class='t'>{esc(s['time'])}</span><span>●</span>"
        f"<span>{esc(s['text'])}</span></div>" for s in timeline(application))
    shots = screenshots(application)
    if shots:
        first = next((s for s in shots if s["tag"] == "filled"), shots[0])
        tabs = "".join(f"<button data-shot='{i}' class='{'on' if s is first else ''}'>{esc(s['title'])}</button>"
                       for i, s in enumerate(shots))
        images = "".join(f"<img data-shot='{i}' src='{esc(s['path'].as_uri())}' alt='{esc(s['title'])}'"
                         f"{'' if s is first else ' hidden'}>" for i, s in enumerate(shots))
        right = (f"<section class='card shots'><h2>What the employer's form looked like</h2>"
                 f"<div class='tabs'>{tabs}</div><div class='frame'>{images}</div></section>")
    else:
        right = "<section class='card shots'><h2>Screenshots</h2><p class='none'>No screenshots were saved.</p></section>"
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{esc(title)} · {esc(company)}</title><style>{_PAGE_CSS}</style></head><body>"
        f"<header><h1>{esc(title)}<span class='pill {esc(tone)}'>{esc(name)}</span></h1>"
        f"<div class='sub'>{sub}{link}</div></header>"
        f"<main><section class='card'><h2>Answers · {len(rows)}</h2>{fields}"
        f"<div class='steps'><h2>Timeline</h2>{steps or '<p class=none>No activity was recorded.</p>'}</div></section>"
        f"{right}</main><script>{_PAGE_JS}</script></body></html>")


def write_page(application: Mapping, folder: Path | None = None) -> Path:
    """Write the page into the private data folder (owner-only) and return its path."""
    folder = folder or config.DATA / "application_views"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    path = folder / f"application-{int(application.get('id') or 0)}.html"
    path.write_text(page_html(application), encoding="utf-8")
    config.secure_file(path)
    return path
