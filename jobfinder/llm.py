"""Optional AI second opinion on the best matches. Off by default.

Turn on with `ai_scoring: true` in config/profile.yaml and an ANTHROPIC_API_KEY GitHub secret.
Only jobs that already scored 5 or more are sent, at most `ai_max_jobs` a day, so the cost
stays at cents a day. The keyword score is kept; the AI score is shown next to it.
"""
from __future__ import annotations

import json
import os
import re

import requests


def ai_rescore(jobs: list, profile: dict):
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        print("ai_scoring is on but ANTHROPIC_API_KEY is not set, skipped.")
        return
    model = profile.get("ai_model", "claude-haiku-5-5")
    todo = [j for j in jobs if j["score"] >= profile.get("consider_at", 5.0)][: profile.get("ai_max_jobs", 15)]
    for j in todo:
        prompt = (
            "Rate how well this candidate fits this job, 0 to 10, for an entry-level application. "
            "Penalise hard requirements the candidate lacks (German above B1, PhD, years of experience). "
            'Reply with JSON only: {"score": number, "why": "one sentence"}.\n\n'
            f"CANDIDATE:\n{profile['summary']}\n\nJOB: {j['title']} at {j['company']}, {j['location']}\n"
            f"{j.get('description', '')[:6000]}"
        )
        try:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": model, "max_tokens": 200, "messages": [{"role": "user", "content": prompt}]},
                timeout=60,
            )
            r.raise_for_status()
            text = r.json()["content"][0]["text"]
            d = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
            j["ai_score"] = round(float(d["score"]), 1)
            j["reasons"].insert(0, f"AI view {j['ai_score']}/10: {d.get('why', '')}")
        except Exception as e:  # noqa: BLE001
            print(f"AI scoring failed for {j['title']}: {e}")
