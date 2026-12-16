"""The candidate's own posting rubric, as deterministic rules (settings ``rubric``).

A posting gets a 1–10 rating, the way the candidate rates by hand:

1. Hard blocks: an active clearance required, current graduate enrollment required, the
   wrong field, a country restriction that excludes the US, or far more experience than the
   candidate has. A blocked posting rates 2 when the work is still product engineering
   (category A, B, or C), else 1.
2. Work category (judged from the title and the responsibilities) sets the base:
   A full-stack 8, B forward deployed 7, C frontend or backend 7, D internal tools 5,
   E tooling or infrastructure 4, F technical sales 6, G QA, IT, or analytics 3,
   H systems or embedded 2, I non-engineering 1.
3. Stack: High +1 (most of the resume's stack, no required gap), Medium 0, Unknown -1
   (no technology named), Low -2 (a required skill the candidate lacks).
4. Bonuses and penalties: building with LLMs or agents +1, an early-stage startup with
   ownership +1 (A–C), relocation outside the home area -3, 1/2/3-year minimums -1/-2/-3,
   heavy travel -1 (not for forward deployed work), and the candidate's rank-higher (+1)
   and rank-lower (-2) title words.

Graduation timing is deliberately not part of these rules (no graduation-window block, no
enrollment or start-date modifiers): internships follow the ordinary settings.

The rules read wording, so they approximate a careful reader. Before an unattended send,
Luna reads the posting with the candidate's full rubric text (``luna.rate_postings``), and
that reading replaces this one (``scoring.score_job``'s ``review``).
"""
from __future__ import annotations

import re
from typing import Any

from .models import Job

BASES = {"A": 8, "B": 7, "C": 7, "D": 5, "E": 4, "F": 6, "G": 3, "H": 2, "I": 1}
CATEGORY_NAMES = {
    "A": "Full-stack product engineering", "B": "Forward deployed engineering",
    "C": "Frontend or backend engineering", "D": "Internal tools or enterprise apps",
    "E": "Tooling or infrastructure", "F": "Technical sales", "G": "QA, IT, or analytics",
    "H": "Systems or embedded", "I": "Non-engineering",
}
BLOCK_NAMES = {
    "B1": "Active security clearance required", "B2": "Current graduate enrollment required",
    "B4": "Wrong field", "B5": "Country or residency restriction excludes the US",
    "B6": "Far more experience required",
}

ENGINEERING_TITLE_RE = re.compile(r"engineer|developer|software|programmer|technical|\bswe\b|\bsde\b|scientist|"
                                  r"architect|devops|\bsre\b|technologist|coder|full[- ]?stack|front[- ]?end|"
                                  r"back[- ]?end|development|embedded|systems|computer|\bweb\b|\bai\b|\bml\b|"
                                  r"robotics|cyber|\bdata\b", re.I)

# ------------------------------------------------------------------ blocks
_ACTIVE_CLEARANCE_RE = re.compile(
    r"(?:must|required to|need to|will)\s+(?:currently\s+)?(?:hold|have|possess|maintain)\s+(?:an?\s+)?"
    r"(?:active|current)\s+[\w/ ]{0,25}clearance|"
    r"active\s+(?:ts/sci|top secret|secret|ts)[\w/ ]{0,25}clearance(?:\s+is)?\s+required|"
    r"(?:requires?|required)\s*:?\s+(?:an?\s+)?(?:active|current)\s+[\w/ ]{0,25}clearance", re.I)
_CLEARED_TITLE_RE = re.compile(r"\bcleared\b|\bts/sci\b|top secret|\bsecret clearance|\bclearance required", re.I)
_NOT_REQUIRED_RE = re.compile(r"prefer|a plus|nice to have|bonus|ability to obtain|eligible (?:for|to obtain)|"
                              r"obtain and maintain|be sponsored|willing(?:ness)? to obtain", re.I)
_GRAD_ONLY_RE = re.compile(
    r"currently\s+(?:pursuing|enrolled in)\s+(?:an?\s+)?(?:m\.?s\.?|master'?s|ph\.?\s?d\.?|graduate|doctoral)\b|"
    r"enrolled\s+in\s+an?\s+(?:graduate|master'?s|ph\.?\s?d\.?|doctoral)\s+(?:degree\s+)?program|"
    r"\bph\.?\s?d\.?\s+(?:students?\s+)?only\b|graduate\s+students?\s+only|graduate coursework required", re.I)
_UNDERGRAD_RE = re.compile(r"bachelor|\bb\.?s\.?\b|undergrad", re.I)
_GRAD_TITLE_RE = re.compile(r"\bph\.?\s?d\b|graduate student|\bmasters?\s+(?:student|intern)|doctoral", re.I)
_WRONG_FIELD_TITLE_RE = re.compile(
    r"investment bank|\bquant(?:itative)?\b|\btrader\b|\btrading\b|accountant|accounting|marketing|"
    r"communications|\baudit|\btax\b|actuar|underwrit|wealth management|private equity|venture capital", re.I)
_SALES_TITLE_RE = re.compile(r"\bsales\b|account executive|business development|\bbdr\b|\bsdr\b", re.I)
_FOREIGN = (r"canada|canadian|united kingdom|\buk\b|england|london|india|bangalore|bengaluru|hyderabad|pune|"
            r"germany|berlin|munich|france|paris|spain|madrid|netherlands|amsterdam|ireland|dublin, ireland|poland|"
            r"australia|sydney|melbourne|singapore|japan|tokyo|china|shanghai|beijing|mexico|brazil|argentina|"
            r"israel|tel aviv|toronto|vancouver|montreal|ontario|british columbia|philippines|vietnam|korea|"
            r"seoul|taiwan|taipei|hong kong|switzerland|zurich|sweden|stockholm|portugal|lisbon|europe|emea|latam|apac")
_FOREIGN_RE = re.compile(_FOREIGN, re.I)
_RESIDENCY_RE = re.compile(
    rf"(?:residents?|citizens?|based|located)\s+(?:of|in)\s+(?:the\s+)?(?:{_FOREIGN})\s+only|"
    rf"must\s+(?:reside|live|be\s+(?:located|based))\s+in\s+(?:the\s+)?(?:{_FOREIGN})", re.I)
_US_RE = re.compile(r"united states|\busa?\b|\bu\.s\.|remote\s*[-–(,]?\s*us\b|anywhere in the us|"
                    r"\b(?:ca|ny|wa|tx|ma|il|co|ga|nc|va|or|az|fl|pa|nj|mi|mn|ut|md|dc)\b", re.I)
SENIOR_RE = re.compile(r"\b(senior|sr\.?|staff|principal|lead|manager|director|head|distinguished|vp)\b", re.I)

# ------------------------------------------------------------------ categories (title first)
_TITLE_CATEGORIES = (
    ("F", re.compile(r"pre[- ]?sales|solutions?\s+(?:architect|consultant|engineer)|sales\s+engineer|"
                     r"technical account|customer success engineer", re.I)),
    ("B", re.compile(r"forward[- ]deployed|\bfde\b|customer[- ]embedded|deployment\s+(?:engineer|strategist)|"
                     r"implementation engineer|customer engineer", re.I)),
    ("G", re.compile(r"\bqa\b|quality\s+(?:assurance|engineer)|\btest(?:ing)?\s+engineer|\bsdet\b|validation|"
                     r"\bit\s+(?:support|intern|analyst|specialist|technician)|help ?desk|service desk|"
                     r"support\s+(?:engineer|specialist|technician)|data analyst|business analyst|analytics|"
                     r"project manager|program manager|\bpmo\b|technician", re.I)),
    ("H", re.compile(r"embedded|firmware|kernel|fpga|asic|\brtl\b|verilog|hardware|graphics|shader|unreal|"
                     r"\bunity\b|robotics|controls?\s+engineer|\bc\+\+|\.net\b|\bwpf\b|desktop|battery|"
                     r"electrical|mechanical|silicon|chip|avionics|\bgnc\b|perception|autonomy", re.I)),
    ("A", re.compile(r"full[- ]?stack|product engineer|founding (?:software )?engineer", re.I)),
    ("C", re.compile(r"front[- ]?end|back[- ]?end|\bui\s+engineer|web\s+(?:developer|engineer)|\bmobile\b|"
                     r"\bios\b|\bandroid\b|\breact\b|\bapi\s+engineer|application engineer", re.I)),
    ("E", re.compile(r"devops|infrastructure|platform|\bsre\b|site reliability|tooling|developer\s+(?:tools|"
                     r"experience|productivity)|\bbuild\b|data engineer|ml\s?ops|machine learning engineer|"
                     r"\bml engineer|automation engineer|cloud engineer|security engineer|network engineer|"
                     r"systems engineer|simulation|research engineer|ai engineer", re.I)),
    ("D", re.compile(r"internal tools|\berp\b|business systems|salesforce|\bit\s+(?:applications|developer)|"
                     r"enterprise applications|\bcrm\b|\bsap\b|servicenow|power\s+(?:bi|apps)|reporting|"
                     r"integration engineer|corporate applications", re.I)),
)
_FRONT_RE = re.compile(r"\breact\b|front[- ]?end|\bui\b|user interfaces?|typescript|javascript|\bcss\b|next\.?js|"
                       r"\bvue\b|angular|web app", re.I)
_BACK_RE = re.compile(r"\bapis?\b|back[- ]?end|databases?|postgres|\bsql\b|server[- ]side|\bnode(?:\.?js)?\b|"
                      r"microservices?|\bpython\b|services", re.I)
_END_TO_END_RE = re.compile(r"full[- ]?stack|end[- ]to[- ]end|across the stack|frontend and backend|"
                            r"front[- ]end and back[- ]end", re.I)
_SYSTEMS_RE = re.compile(r"embedded|firmware|kernel|fpga|microcontroller|\bc\+\+|\brtos\b|device drivers?|"
                         r"\bcan bus\b|shaders?|\bunreal\b|real-time systems", re.I)
_ANALYTICS_RE = re.compile(r"dashboards?|reporting|data analysis|\bexcel\b|tableau|power bi|test cases|"
                           r"test scripts|validation|manual testing|help ?desk|ticket", re.I)

# ------------------------------------------------------------------ bonuses and penalties
_AI_WORK_RE = re.compile(
    r"\b(?:build|building|develop|developing|design|designing|ship|shipping|create|creating|work on|working on|"
    r"integrate|integrating|evaluate|evaluating|train|training|fine-tune|deploy|deploying)\b[^.\n]{0,70}"
    r"\b(?:llms?|large language models?|ai agents?|agentic|agents|rag\b|retrieval[- ]augmented|\bmcp\b|"
    r"tool[- ]calling|language models?|generative ai|gen ?ai|ai[- ]powered|ai features|evals?\b)", re.I)
_AI_TITLE_RE = re.compile(r"\b(?:ai|llm|agents?|agentic|gen ?ai|machine learning|ml)\b", re.I)
_STARTUP_RE = re.compile(
    r"founding\s+(?:engineer|team|member)|\bseed\b|series a\b|early[- ]stage|"
    r"work(?:ing)?\s+directly\s+with\s+(?:the\s+|our\s+)?(?:founders?|ceo|cto)|small team of|"
    r"first (?:engineering|engineer) hire|y ?combinator|\byc\b|\(yc [swfx]\d{2}\)", re.I)
_TRAVEL_RE = re.compile(r"(\d{2})\s*%\s*(?:of\s+(?:the\s+)?time\s+)?(?:travel|travelling|traveling)|"
                        r"travel[^.\n]{0,30}?(\d{2})\s*%", re.I)
_NO_CALIFORNIA_RE = re.compile(r"(?:cannot|can ?not|may not|unable to|not able to)\s+[^.\n]{0,50}california|"
                               r"excluding\s+california|except\s+california|not\s+(?:available|open)\s+[^.\n]{0,20}"
                               r"california", re.I)
_YEARS_RE = re.compile(r"(\d+)\+?\s*(?:-\s*\d+\s*)?(?:years|yrs)", re.I)

# ------------------------------------------------------------------ requirement sections
_PREF_WORDS_RE = re.compile(r"prefer|nice[- ]to[- ]have|bonus|a plus|\bplus\b|desired|ideally|extra credit|"
                            r"familiarity", re.I)
_REQ_HEAD_RE = re.compile(r"requirements|qualifications|what you(?:'ll)?\s+(?:need|bring)|you (?:have|bring)|"
                          r"must[- ]haves?|minimum|basic|who you are|what we(?:'re| are) looking for|"
                          r"about you|skills|experience", re.I)
_OTHER_HEAD_RE = re.compile(r"benefits|about (?:us|the (?:company|team))|compensation|perks|why join|"
                            r"what we offer|salary|equal (?:employment )?opportunity|pay range", re.I)
_LLM_REQUIRED_RE = re.compile(r"(?:experience|hands-on|proficien\w*)\s+(?:\w+\s+){0,3}(?:with|in|building)\s+"
                              r"(?:llms?|large language models|rag\b|ai agents|agentic)", re.I)


def _sections(description: str) -> tuple[list[str], list[str]]:
    """The posting's required lines and preferred lines (headings decide; preferred wording overrides)."""
    required, preferred, section, saw_required = [], [], None, False
    for raw in description.splitlines():
        line = raw.strip(" \t-•*·")
        if not line:
            continue
        short = len(line) <= 80
        if short and _PREF_WORDS_RE.search(line) and not re.search(r"\.\s|,", line):
            section = "pref"
            continue
        if short and _OTHER_HEAD_RE.search(line) and not line.endswith("."):
            section = "other"
            continue
        if short and _REQ_HEAD_RE.search(line) and (line.endswith(":") or line.isupper() or len(line) <= 40):
            section, saw_required = "req", True
            continue
        if section == "pref" or _PREF_WORDS_RE.search(line):
            preferred.append(line)
        elif section == "req":
            required.append(line)
        elif section is None:
            required.append(line)
    if saw_required:
        return required, preferred
    # No requirements heading: requirement-like lines only.
    return [line for line in required if re.search(r"experience|proficien|required|must|knowledge of|"
                                                   r"familiar|skills? in|years", line, re.I)], preferred


def _matches(terms_by_name: dict[str, tuple[str, ...]], text: str) -> set[str]:
    from .scoring import _skill_pattern
    text = text.lower()
    return {name for name, terms in terms_by_name.items() if any(_skill_pattern(t).search(text) for t in terms)}


def _gap_terms(gaps: list[str]) -> dict[str, tuple[str, ...]]:
    from .scoring import skill_terms
    out: dict[str, tuple[str, ...]] = {}
    for gap in gaps:
        key = gap.strip()
        low = key.lower()
        if not low:
            continue
        if low in ("go", "golang"):
            out[key] = ("golang",)
        elif low in ("llm", "llms", "rag", "agents", "mcp"):
            continue                         # read as "experience with LLMs required" (_LLM_REQUIRED_RE)
        else:
            out[key] = tuple(t for t in skill_terms(key) if len(t) > 1)
    return out


def category(job: Job) -> tuple[str, str]:
    """(category letter, why), judged by the title, then the responsibilities for generic titles."""
    title = job.title
    desc = job.description or ""
    if not ENGINEERING_TITLE_RE.search(title) and (_WRONG_FIELD_TITLE_RE.search(title)
                                                   or _SALES_TITLE_RE.search(title)
                                                   or re.search(r"\bintern\b|analyst|associate|coordinator|"
                                                                r"specialist|manager", title, re.I)):
        return "I", "title is not an engineering role"
    for letter, rx in _TITLE_CATEGORIES:
        if rx.search(title):
            # A full-stack or frontend/backend title is still judged by its work below when the
            # description is mostly systems or analytics work.
            if letter in ("A", "C") and len(_SYSTEMS_RE.findall(desc)) >= 4:
                return "H", "the work is systems or embedded"
            return letter, "title"
    systems = len(_SYSTEMS_RE.findall(desc))
    analytics = len(_ANALYTICS_RE.findall(desc))
    front = len(_FRONT_RE.findall(desc))
    back = len(_BACK_RE.findall(desc))
    if systems >= 3 and systems > front:
        return "H", "the work is systems or embedded"
    if analytics >= 3 and analytics > front + back:
        return "G", "the work is analytics, QA, or IT"
    if front and back and (_END_TO_END_RE.search(desc) or (front >= 2 and back >= 2)):
        return "A", "the work spans frontend and backend"
    if front or back:
        return "C", "the work is frontend or backend"
    return "C", "general software engineering (responsibilities not specific)"


def rate(job: Job, settings: dict, *, strong_ratio: float, strong_names: list[str],
         need_years: int | None) -> dict[str, Any]:
    """The rubric rating for one posting, with its breakdown."""
    rubric = settings.get("rubric") or {}
    title = job.title
    desc = job.description or ""
    years = float(settings.get("years_experience", 0) or 0)
    letter, why = category(job)
    lines = [line for line in desc.splitlines() if line.strip()]

    blocks: list[str] = []
    if _CLEARED_TITLE_RE.search(title) or any(_ACTIVE_CLEARANCE_RE.search(line) and not _NOT_REQUIRED_RE.search(line)
                                              for line in lines):
        blocks.append("B1")
    if _GRAD_TITLE_RE.search(title) or any(_GRAD_ONLY_RE.search(line) and not _UNDERGRAD_RE.search(line)
                                           for line in lines):
        blocks.append("B2")
    if _WRONG_FIELD_TITLE_RE.search(title) or (_SALES_TITLE_RE.search(title) and letter not in "FB"):
        blocks.append("B4")
    location = job.location or ""
    if _RESIDENCY_RE.search(desc) or (location and _FOREIGN_RE.search(location) and not _US_RE.search(location)):
        blocks.append("B5")
    if (SENIOR_RE.search(title) and years < 5) or (need_years is not None and need_years >= max(4, years + 4)):
        blocks.append("B6")

    # Stack (Step 4).
    required, preferred = _sections(desc)
    gaps = _gap_terms(list(rubric.get("gap_skills") or []))
    from .scoring import skill_terms
    strong_terms = {name: skill_terms(name) for name in strong_names}
    # A gap skill in the title ("Java Full Stack Engineer") is required by definition.
    required_gaps: set[str] = _matches(gaps, title.lower())
    for line in required:
        found = _matches(gaps, line)
        if found and not _matches(strong_terms, line):
            required_gaps |= found
    if any(_LLM_REQUIRED_RE.search(line) for line in required):
        required_gaps.add("LLM/agent experience")
    preferred_gaps = set().union(*(_matches(gaps, line) for line in preferred)) - required_gaps if preferred else set()
    named_any = strong_ratio > 0 or required_gaps or preferred_gaps or re.search(
        r"\b(?:sql|programming languages?|python|java|typescript|javascript|c\+\+|go|rust|aws|cloud)\b", desc, re.I)
    if required_gaps:
        stack, stack_mod = "Low", -2
    elif strong_ratio >= 0.6:
        stack, stack_mod = "High", 1
    elif not named_any:
        stack, stack_mod = "Unknown", -1
    else:
        stack, stack_mod = "Medium", 0

    modifiers: list[tuple[str, int]] = [(f"Stack {stack}", stack_mod)]
    if _AI_WORK_RE.search(desc) or (_AI_TITLE_RE.search(title) and _AI_WORK_RE.search(title + " " + desc[:1500])):
        modifiers.append(("Builds with LLMs or agents", 1))
    if letter in "ABC" and (_STARTUP_RE.search(desc) or re.search(r"founding", title, re.I)):
        modifiers.append(("Early-stage startup with ownership", 1))

    # Location (only relocation matters).
    flags: list[str] = []
    home = [h.strip().lower() for h in rubric.get("home_area") or [] if h.strip()]
    loc = location.lower()
    remote = job.remote or "remote" in loc
    if home:
        if remote and _NO_CALIFORNIA_RE.search(desc):
            modifiers.append(("Remote role that excludes California", -3))
        elif any(re.search(r"(?<!\w)" + re.escape(h) + r"(?!\w)", loc) for h in home):
            pass
        elif remote and not (_FOREIGN_RE.search(loc) and not _US_RE.search(loc)):
            pass
        elif not loc.strip() or loc.strip() in ("united states", "us", "usa", "multiple locations"):
            flags.append("check location")
        else:
            modifiers.append(("Relocation outside your home area", -3))

    if need_years is not None and 1 <= need_years <= 3 and "B6" not in blocks:
        modifiers.append((f"{need_years}+ years required", -need_years))
    travel = [int(a or b) for a, b in _TRAVEL_RE.findall(desc)]
    if travel and max(travel) >= 25:
        pct = max(travel)
        penalty = (0 if letter == "B" else -1) + (-1 if pct > 50 else 0)
        if penalty:
            modifiers.append((f"Travel {pct}%", penalty))
    from .scoring import _word_in
    lowered = title.lower()
    if any(_word_in(w, lowered) for w in settings.get("rank_lower_title_words") or []):
        modifiers.append(("Ranked lower by your preferences", -2))
    elif any(_word_in(w, lowered) for w in settings.get("rank_higher_title_words") or []):
        modifiers.append(("Ranked higher by your preferences", 1))

    raw = BASES[letter] + sum(v for _, v in modifiers)
    rating = max(1, min(10, raw))
    if blocks:
        rating = 2 if letter in "ABC" else 1
    if blocks:
        chance = "Very low"
    elif stack == "Low":
        chance = "Low"
    elif stack == "High" and letter in "ABC":
        chance = "High"
    else:
        chance = "Medium"
    return {
        "rating": rating, "source": "rules", "category": letter, "category_name": CATEGORY_NAMES[letter],
        "category_why": why, "base": BASES[letter], "blocked": bool(blocks),
        "block_reasons": [BLOCK_NAMES[b] for b in blocks], "stack": stack,
        "stack_gaps_required": sorted(required_gaps), "stack_gaps_preferred": sorted(preferred_gaps),
        "modifiers": [[reason, value] for reason, value in modifiers], "flags": flags, "chance": chance,
    }
