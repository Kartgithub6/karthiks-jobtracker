"""Fit score out of 10, computed from config/profile.yaml. No AI, no cost.

    skill fit      up to 6   (term groups: optimisation, simulation, energy data, software, assets)
    energy domain  up to 2   (how clearly the job is about energy)
    seniority      up to 1.5 (entry level best, senior less, lead/manager none)
    language       up to 0.5 (lost when the posting asks for German above B1)
    internship     minus 1.5

Every point awarded is listed in `reasons`, so the score can be checked by eye.
"""
from __future__ import annotations

import re
from functools import lru_cache


@lru_cache(maxsize=None)
def _pattern(term: str) -> re.Pattern:
    t = re.escape(term.lower().strip())
    if term.startswith(" "):  # a leading space in the config means "plain substring"
        return re.compile(re.escape(term.lower()))
    if len(term.strip()) <= 4:
        return re.compile(rf"(?<![a-zäöüß0-9]){t}(?![a-zäöüß0-9])")
    return re.compile(rf"(?<![a-zäöüß0-9]){t}")


def hits(text: str, terms: list[str]) -> list[str]:
    return [t for t in terms if _pattern(t).search(text)]


def region_check(job: dict, profile: dict) -> tuple[float, str]:
    """Returns (penalty, flag). flag is 'excluded', 'central', 'other_europe_uk', 'india' or
    'check' (location present but not recognised, kept rather than dropped)."""
    loc = " " + (job.get("location") or "").lower() + " "
    if not loc.strip():
        return 0.0, "central"
    if any(m in loc for m in profile.get("excluded_markers", [])):
        return 0.0, "excluded"
    if any(m in loc for m in profile.get("central_europe_markers", [])):
        return 0.0, "central"
    if any(m in loc for m in profile.get("india_markers", [])):
        return profile.get("india_penalty", 0.4), "india"
    if any(m in loc for m in profile.get("other_europe_uk_markers", [])):
        return profile.get("other_europe_uk_penalty", 0.4), "other_europe_uk"
    return profile.get("other_europe_uk_penalty", 0.4), "check"


def score_job(job: dict, profile: dict) -> dict:
    title = (job.get("title") or "").lower()
    body = (job.get("description") or "").lower()
    text = f"{title}\n{body}"
    reasons: list[str] = []
    flags: list[str] = []

    excl = hits(title, profile["exclude_title"])
    if excl:
        return {"score": 0.0, "excluded": f"title: {excl[0]}", "reasons": [], "flags": [], "matched": []}

    need = profile.get("require_title_any")
    if need and not hits(title, need) and not any(n in title for n in need):
        return {"score": 0.0, "excluded": "not a technical title", "reasons": [], "flags": [], "matched": []}

    energy = hits(text, profile["energy_terms"])
    if not (hits(title, profile["energy_terms"]) or len(set(energy)) >= 2 or job.get("energy_company")):
        return {"score": 0.0, "excluded": "no energy link", "reasons": [], "flags": [], "matched": []}

    region_penalty, region_flag = region_check(job, profile)
    if region_flag == "excluded":
        return {"score": 0.0, "excluded": "outside wanted regions", "reasons": [], "flags": [], "matched": []}

    # Skill fit
    skill = 0.0
    matched: list[str] = []
    core_hit = False
    for name, g in profile["skill_groups"].items():
        h = hits(text, g["terms"])
        if not h:
            continue
        pts = g["points"] * (1.0 if len(h) >= 2 else 0.6)
        skill += pts
        matched += h
        core_hit |= bool(g.get("core"))
        reasons.append(f"{name.replace('_', ' ')} +{pts:.1f} ({', '.join(h[:4])})")
    title_core = [t for name, g in profile["skill_groups"].items() if g.get("core") for t in hits(title, g["terms"])]
    if title_core:
        skill += 0.5
        reasons.append(f"skill in title +0.5 ({title_core[0]})")
    skill = min(skill, profile.get("skill_cap", 6.0))

    # Energy domain
    n = len(set(energy))
    dom = 2.0 if n >= 3 else 1.0  # one or two terms, or a known energy company, count as 1
    reasons.append(f"energy domain +{dom:.0f} ({', '.join(sorted(set(energy))[:3]) or 'energy company'})")

    # Seniority
    s = profile["seniority"]
    if hits(title, s["too_senior"]):
        sen = 0.0
        flags.append("lead or manager level")
    elif hits(title, s["senior"]):
        sen = 0.4
        flags.append("senior title")
    elif hits(title, s["entry"]):
        sen = 1.5
        reasons.append("entry level +1.5")
    else:
        sen = 1.0
        reasons.append("no level stated +1")

    # Language
    de = hits(text, profile["german_required"])
    lang = 0.0 if de else 0.5
    if de:
        flags.append(f"asks for German above B1 ('{de[0]}')")

    total = skill + dom + sen + lang

    if hits(title, profile["internship_terms"]):
        total -= profile.get("internship_penalty", 1.5)
        flags.append("internship")

    if region_penalty:
        total -= region_penalty
    if region_flag == "check":
        flags.append("check location, not recognised")
    elif region_flag == "other_europe_uk":
        flags.append("UK/Europe, not Central Europe")
    elif region_flag == "india":
        flags.append("India")

    sponsor = hits(text, profile.get("sponsorship_terms", []))

    if de:
        total = min(total, profile.get("german_cap", 6.0))
    if sen == 0.4:
        total = min(total, profile.get("senior_cap", 6.4))
    if sen == 0.0:
        total = min(total, profile.get("too_senior_cap", 4.5))

    if not core_hit:
        total = min(total, 4.0)
        flags.append("no core skill match")

    if len(body) < 80:
        flags.append("scored on title only")

    if sponsor:
        flags.append("mentions visa or relocation support")

    return {
        "score": round(max(0.0, min(10.0, total)), 1),
        "excluded": None,
        "reasons": reasons,
        "flags": flags,
        "matched": sorted(set(matched)),
    }


def verdict(score: float, profile: dict) -> str:
    if score >= profile.get("recommend_at", 6.5):
        return "Apply"
    if score >= profile.get("consider_at", 5.0):
        return "Worth a look"
    return "Skip"
