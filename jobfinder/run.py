"""Daily run: fetch, score, save for the web page, email the new matches.

    python -m jobfinder.run              # full run, sends email if secrets are set
    python -m jobfinder.run --dry-run    # no email, no state saved, prints the digest
    python -m jobfinder.run --sample     # offline demo with tests/sample_jobs.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import sources
from .emailer import render_email, send_email
from .score import score_job, verdict

try:
    from zoneinfo import ZoneInfo
    BERLIN = ZoneInfo("Europe/Berlin")
except Exception:  # noqa: BLE001
    BERLIN = timezone.utc  # falls back to UTC if the runner has no tzdata

ROOT = Path(__file__).resolve().parent.parent
SEEN = ROOT / "data" / "seen.json"
KW_STATS = ROOT / "data" / "keyword_stats.json"
DIGEST_GUARD = ROOT / "data" / "last_digest_date.txt"
OUT = ROOT / "docs" / "data" / "jobs.json"
KEEP_DAYS = 30

# The workflow runs every 30 minutes so new postings reach you quickly. Most of those runs
# only email when they find a genuinely new match, so you are not sent an empty "nothing
# new" message every half hour. But you asked for a guaranteed message once a day even on a
# quiet day: the first run past 05:00 Berlin time that has not already sent one today does
# that, whatever time it actually lands at if GitHub's scheduler is running late.
DIGEST_HOUR_BERLIN = 5

# Terms an energy posting might ask for. Anything here that is not in my_skills is shown
# as a gap on the job card, so you can decide honestly whether to address it.
VOCAB = ["python", "sql", "pyomo", "gurobi", "highs", "cplex", "milp", "modelica", "dymola",
         "simulink", "matlab", "fmu", "docker", "kubernetes", "aws", "azure", "gcp", "terraform",
         "spark", "kafka", "airflow", "dbt", "snowflake", "databricks", "power bi", "tableau",
         "java", "c++", "c#", "rust", "go", "typescript", "react", "fastapi", "django",
         "postgresql", "timescaledb", "pypsa", "plexos", "powerfactory", "pandapower", "scada",
         "iec 61850", "modbus", "opc ua", "machine learning", "pytorch", "tensorflow", "forecasting",
         "linux", "ci/cd", "git", "sap", "excel", "vba", "energyplus", "trnsys", "ansys", "comsol"]
MY_SKILLS = {"python", "sql", "pyomo", "gurobi", "highs", "milp", "modelica", "dymola", "simulink",
             "fmu", "docker", "azure", "power bi", "typescript", "fastapi", "postgresql", "pypsa",
             "modbus", "machine learning", "tensorflow", "forecasting", "ci/cd", "git", "excel",
             "energyplus", "linux"}


def load_yaml(name: str) -> dict:
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


def norm_key(j: dict) -> str:
    t = re.sub(r"\(.*?\)|[^a-z0-9äöüß ]", " ", (j["title"] + " " + j["company"]).lower())
    return " ".join(t.split())


def cv_tips(job: dict, result: dict) -> dict:
    """Resume Worded style checklist for one job, from the posting text and your skills."""
    text = (job["title"] + " " + job.get("description", "")).lower()
    asked = [v for v in VOCAB if re.search(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9])", text)]
    return {
        "mirror": [m for m in result["matched"]][:8],
        "gaps": [a for a in asked if a not in MY_SKILLS][:6],
        "checklist": [
            "Use the posting's own job title in your CV tagline, if it is honest",
            "Put the top three matched terms in your first HEXOS or thesis bullets",
            "Every bullet has a named tool and an outcome you measured",
            "Spell out each acronym once, for example mixed-integer linear programming (MILP)",
            "German B1 stated plainly. Work authorisation goes in the cover letter",
            "Two pages, single column, dates as MM/YYYY",
        ],
    }


def run(dry_run: bool = False, sample: bool = False) -> int:
    profile = load_yaml("profile.yaml")
    cfg = load_yaml("sources.yaml")
    health = sources.Health()
    now = datetime.now(timezone.utc)

    if sample:
        raw = json.loads((ROOT / "tests" / "sample_jobs.json").read_text(encoding="utf-8"))
        health.add("Sample", "offline demo data", len(raw))
    else:
        raw = []
        if cfg.get("arbeitsagentur", {}).get("enabled"):
            raw += [j for j in sources.fetch_arbeitsagentur(cfg["arbeitsagentur"], health)
                    if sources.recent(j, cfg["arbeitsagentur"].get("max_age_days", 14))]
        if cfg.get("arbeitnow", {}).get("enabled"):
            raw += [j for j in sources.fetch_arbeitnow(cfg["arbeitnow"], health) if sources.recent(j, 7)]
        if cfg.get("adzuna", {}).get("enabled"):
            raw += sources.fetch_adzuna(cfg["adzuna"], health)
        raw += sources.fetch_companies(cfg.get("companies", []), health)
    watch_raw = [] if sample else sources.fetch_watch(cfg.get("watch", []), health)

    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() and not sample else set()

    # Dedupe: same id, or same title at the same company from two boards
    by_key: dict[str, dict] = {}
    queries_for: dict[str, set] = {}
    for j in raw:
        k = norm_key(j)
        queries_for.setdefault(k, set()).add(f"{j.get('src_group', j['source'])}: {j['query']}")
        if k not in by_key:
            by_key[k] = j
    new = [j for k, j in by_key.items() if j["id"] not in seen and k not in seen]

    # Open the full Arbeitsagentur description only for jobs that look promising on the title
    budget = cfg.get("arbeitsagentur", {}).get("fetch_details", 60)
    for j in new:
        if budget <= 0:
            break
        if len(j.get("description", "")) < 80 and (j["source"] == "Arbeitsagentur" or j.get("sr")):
            pre = score_job(j, profile)
            if not pre["excluded"]:
                fetch = sources.ba_details if j["source"] == "Arbeitsagentur" else sources.sr_details
                j["description"] = fetch(j) or j["description"]
                budget -= 1

    scored = []
    for j in new:
        r = score_job(j, profile)
        if r["excluded"]:
            continue
        j.update(score=r["score"], verdict=verdict(r["score"], profile), reasons=r["reasons"],
                 flags=r["flags"], matched=r["matched"], found=now.date().isoformat(),
                 queries=sorted(queries_for.get(norm_key(j), [])))
        j["cv"] = cv_tips(j, r)
        scored.append(j)

    if profile.get("ai_scoring", False):
        from .llm import ai_rescore
        ai_rescore(scored, profile)

    watch_new = [j for j in watch_raw if j["id"] not in seen]

    scored.sort(key=lambda x: x["score"], reverse=True)
    shown = [j for j in scored if j["verdict"] != "Skip"]

    # Keyword report: which queries brought in jobs worth reading
    kw: dict[str, dict] = {}
    for row in health.rows:
        kw[f"{row['source']}: {row['label']}"] = {"fetched": row["count"], "good": 0, "apply": 0}
    for j in scored:
        for q in j["queries"]:
            d = kw.setdefault(q, {"fetched": 0, "good": 0, "apply": 0})
            d["good"] += j["verdict"] != "Skip"
            d["apply"] += j["verdict"] == "Apply"

    subject, body_html, body_text = render_email(shown, health.rows, kw, profile, now, watch_new)

    if dry_run or sample:
        print(body_text)
        return 0

    # Save state: everything fetched counts as seen, so tomorrow only shows new jobs
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    seen |= {j["id"] for j in raw} | set(by_key) | {j["id"] for j in watch_raw}
    SEEN.write_text(json.dumps(sorted(seen)[-20000:], ensure_ascii=False))
    _update_kw_stats(kw, now)
    _write_page_data(shown, kw, health.rows, now, merge=True, profile=profile)

    is_digest, today_berlin = _due_for_daily_digest(now)
    if shown or watch_new or is_digest:
        send_email(subject, body_html, body_text)
        if is_digest:
            DIGEST_GUARD.write_text(today_berlin)
    return 0


def _due_for_daily_digest(now: datetime) -> tuple[bool, str]:
    """True once per Berlin calendar day, on the first run from 05:00 Berlin onward, so one
    email always goes out even with zero matches, whatever time GitHub's cron actually fires."""
    now_berlin = now.astimezone(BERLIN)
    today = now_berlin.date().isoformat()
    if now_berlin.hour < DIGEST_HOUR_BERLIN:
        return False, today
    last = DIGEST_GUARD.read_text().strip() if DIGEST_GUARD.exists() else ""
    return last != today, today


def _update_kw_stats(kw: dict, now: datetime):
    stats = json.loads(KW_STATS.read_text()) if KW_STATS.exists() else {}
    for q, d in kw.items():
        s = stats.setdefault(q, {"days": 0, "fetched": 0, "good": 0, "apply": 0})
        s["days"] += 1
        for k in ("fetched", "good", "apply"):
            s[k] += d[k]
        s["last"] = now.date().isoformat()
    KW_STATS.write_text(json.dumps(stats, indent=1, ensure_ascii=False))


def _write_page_data(shown: list, kw: dict, health: list, now: datetime, merge: bool, profile: dict):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    old = []
    if merge and OUT.exists():
        cutoff = (now.date().toordinal() - KEEP_DAYS)
        old = [j for j in json.loads(OUT.read_text()).get("jobs", [])
               if datetime.fromisoformat(j["found"]).date().toordinal() >= cutoff]
    ids = {j["id"] for j in shown}
    jobs = shown + [j for j in old if j["id"] not in ids]
    stats = json.loads(KW_STATS.read_text()) if KW_STATS.exists() else {
        q: {"days": 1, **d} for q, d in kw.items()}
    OUT.write_text(json.dumps({"updated": now.isoformat(timespec="minutes"), "jobs": jobs,
                               "keywords": stats, "health": health,
                               "profile": {k: v for k, v in profile.items() if k != "summary"}}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sample", action="store_true")
    a = ap.parse_args()
    sys.exit(run(dry_run=a.dry_run, sample=a.sample))
