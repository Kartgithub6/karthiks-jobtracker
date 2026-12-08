import json
from pathlib import Path

import yaml

from jobfinder.score import score_job, verdict

ROOT = Path(__file__).resolve().parent.parent
PROFILE = yaml.safe_load((ROOT / "config" / "profile.yaml").read_text(encoding="utf-8"))
JOBS = {j["id"]: j for j in json.loads((ROOT / "tests" / "sample_jobs.json").read_text(encoding="utf-8"))}


def s(i):
    return score_job(JOBS[i], PROFILE)


def test_strong_optimisation_role_is_apply():
    r = s("s1")
    assert verdict(r["score"], PROFILE) == "Apply"
    assert "mentions visa or relocation support" in r["flags"]


def test_german_requirement_is_flagged():
    assert any("German above B1" in f for f in s("s2")["flags"])


def test_plain_python_job_without_energy_is_dropped():
    assert s("s4")["excluded"] == "no energy link"


def test_student_and_sales_roles_are_dropped():
    assert s("s5")["excluded"]
    assert s("s6")["excluded"]


def test_head_of_scores_below_junior():
    assert s("s7")["score"] < s("s1")["score"]
    assert "lead or manager level" in s("s7")["flags"]


def test_short_terms_match_whole_words_only():
    job = {"title": "PVC pipe engineer energy", "description": "pvc"}
    assert "pv" not in score_job(job, PROFILE)["matched"]
