"""Job sources. Each fetcher returns a list of job dicts and never raises: a failing
source is recorded in `health` so the email can report it instead of the run crashing.

Job dict keys: id, title, company, location, url, description, posted, source, query
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

UA = {"User-Agent": "energy-job-finder/1.0 (personal daily job digest)"}
TIMEOUT = 30


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<(br|p|li|div|h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", html.unescape(text)).strip()


class Health:
    """Per-source counts and errors, shown in the email footer."""

    def __init__(self):
        self.rows: list[dict] = []

    def add(self, source: str, label: str, count: int, error: str | None = None):
        self.rows.append({"source": source, "label": label, "count": count, "error": error})


# --------------------------------------------------------------------------- Arbeitsagentur
BA_BASE = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
BA_HEADERS = {**UA, "X-API-Key": "jobboerse-jobsuche"}


def fetch_arbeitsagentur(cfg: dict, health: Health) -> list[dict]:
    jobs: list[dict] = []
    for q in cfg.get("queries", []):
        params = {
            "was": q,
            "veroeffentlichtseit": cfg.get("days", 3),
            "size": cfg.get("per_query", 50),
            "page": 1,
            "angebotsart": 1,  # Arbeit (employment), not Ausbildung
        }
        try:
            data, items, tried = None, [], []
            for path in ("/pc/v6/jobs", "/pc/v4/jobs"):
                r = requests.get(BA_BASE + path, params=params, headers=BA_HEADERS, timeout=TIMEOUT)
                tried.append(f"{path} {r.status_code}")
                if not r.ok:
                    continue
                data = r.json()
                items = data.get("stellenangebote") or data.get("ergebnisliste") or []
                if items or data.get("maxErgebnisse") in (0, "0"):
                    break
            if data is None:
                raise RuntimeError("; ".join(tried))
            for it in items:
                ref = it.get("refnr") or it.get("referenznummer") or it.get("stellenangebotsId") or it.get("id")
                if not ref:
                    continue
                ort = it.get("arbeitsort") or ((it.get("stellenlokationen") or [{}])[0] or {}).get("adresse") or {}
                ag = it.get("arbeitgeber") or it.get("firma") or ""
                if isinstance(ag, dict):
                    ag = ag.get("name") or ag.get("bezeichnung") or ""
                beruf = it.get("beruf") or " ".join(it.get("alleBerufe") or it.get("weitereBerufe") or [])
                jobs.append({
                    "id": f"ba:{ref}",
                    "refnr": ref,
                    "title": it.get("titel") or it.get("stellenangebotsTitel") or it.get("beruf") or "",
                    "company": ag,
                    "location": ", ".join(x for x in [ort.get("ort"), ort.get("region"), ort.get("land")] if x),
                    "url": it.get("externeUrl") or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}",
                    "description": (it.get("stellenangebotsBeschreibung") or it.get("stellenbeschreibung") or "") + " " + beruf,
                    "posted": it.get("aktuelleVeroeffentlichungsdatum") or it.get("datumErsteVeroeffentlichung") or it.get("eintrittsdatum") or "",
                    "source": "Arbeitsagentur",
                    "query": q,
                })
            health.add("Arbeitsagentur", q, len(items))
            if not items and q == cfg["queries"][0]:
                print(f"[BA debug] {tried} keys={list(data)[:8]}")
        except Exception as e:  # noqa: BLE001
            health.add("Arbeitsagentur", q, 0, str(e)[:120])
    return jobs


def ba_details(job: dict) -> str:
    """Full description for one BA job. Returns '' if the detail endpoint refuses."""
    enc = base64.b64encode(job["refnr"].encode()).decode()
    for path in (f"/pc/v4/jobdetails/{enc}", f"/pc/v3/jobdetails/{enc}"):
        try:
            r = requests.get(BA_BASE + path, headers=BA_HEADERS, timeout=TIMEOUT)
            if r.ok:
                d = r.json()
                return strip_html(d.get("stellenangebotsBeschreibung") or d.get("stellenbeschreibung") or "")
        except Exception:  # noqa: BLE001
            pass
    return ""


# --------------------------------------------------------------------------- Arbeitnow
def fetch_arbeitnow(cfg: dict, health: Health) -> list[dict]:
    jobs: list[dict] = []
    try:
        for page in range(1, cfg.get("pages", 3) + 1):
            r = requests.get("https://www.arbeitnow.com/api/job-board-api", params={"page": page},
                             headers=UA, timeout=TIMEOUT)
            r.raise_for_status()
            items = r.json().get("data") or []
            for it in items:
                ts = it.get("created_at")
                posted = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat() if isinstance(ts, (int, float)) else ""
                jobs.append({
                    "id": f"arbeitnow:{it.get('slug')}",
                    "title": it.get("title") or "",
                    "company": it.get("company_name") or "",
                    "location": it.get("location") or "",
                    "url": it.get("url") or "",
                    "description": strip_html(it.get("description")) + " " + " ".join(it.get("tags") or []),
                    "posted": posted,
                    "source": "Arbeitnow",
                    "query": "latest jobs",
                })
            if not items:
                break
        health.add("Arbeitnow", "latest jobs", len(jobs))
    except Exception as e:  # noqa: BLE001
        health.add("Arbeitnow", "latest jobs", len(jobs), str(e)[:120])
    return jobs


# --------------------------------------------------------------------------- Adzuna
def fetch_adzuna(cfg: dict, health: Health) -> list[dict]:
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        health.add("Adzuna", "skipped", 0, "no ADZUNA_APP_ID / ADZUNA_APP_KEY secret (optional)")
        return []
    jobs: list[dict] = []
    countries = cfg.get("countries") or [cfg.get("country", "de")]
    for country in countries:
        for q in cfg.get("queries", []):
            label = f"{q} ({country})"
            try:
                r = requests.get(
                    f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
                    params={"app_id": app_id, "app_key": app_key, "what": q, "max_days_old": cfg.get("days", 3),
                            "results_per_page": 50, "content-type": "application/json"},
                    headers=UA, timeout=TIMEOUT)
                r.raise_for_status()
                items = r.json().get("results") or []
                for it in items:
                    jobs.append({
                        "id": f"adzuna:{country}:{it.get('id')}",
                        "title": strip_html(it.get("title")),
                        "company": (it.get("company") or {}).get("display_name", ""),
                        "location": (it.get("location") or {}).get("display_name", ""),
                        "url": it.get("redirect_url") or "",
                        "description": strip_html(it.get("description")),
                        "posted": (it.get("created") or "")[:10],
                        "source": "Adzuna",
                        "query": label,
                    })
                health.add("Adzuna", label, len(items))
            except Exception as e:  # noqa: BLE001
                health.add("Adzuna", label, 0, str(e)[:120])
    return jobs


# --------------------------------------------------------------------------- Company boards
def _personio(c: dict) -> list[dict]:
    last = None
    for tld in ("de", "com"):
        try:
            r = requests.get(f"https://{c['slug']}.jobs.personio.{tld}/xml", headers=UA, timeout=TIMEOUT)
            if not r.ok:
                last = f"HTTP {r.status_code}"
                continue
            root = ET.fromstring(r.content)
            out = []
            for p in root.findall("position"):
                pid = (p.findtext("id") or "").strip()
                desc = " ".join(strip_html(d.findtext("value")) for d in p.iter("jobDescription"))
                out.append({
                    "id": f"personio:{c['slug']}:{pid}",
                    "title": (p.findtext("name") or "").strip(),
                    "company": c["name"],
                    "location": (p.findtext("office") or "").strip(),
                    "url": f"https://{c['slug']}.jobs.personio.{tld}/job/{pid}",
                    "description": desc + " " + (p.findtext("department") or ""),
                    "posted": (p.findtext("createdAt") or "")[:10],
                })
            return out
        except ET.ParseError:
            last = "not a Personio feed"
    raise RuntimeError(last or "unreachable")


def _greenhouse(c: dict) -> list[dict]:
    r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{c['slug']}/jobs",
                     params={"content": "true"}, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    return [{
        "id": f"greenhouse:{c['slug']}:{j['id']}",
        "title": j.get("title", ""),
        "company": c["name"],
        "location": (j.get("location") or {}).get("name", ""),
        "url": j.get("absolute_url", ""),
        "description": strip_html(html.unescape(j.get("content") or "")),
        "posted": (j.get("updated_at") or "")[:10],
    } for j in r.json().get("jobs", [])]


def _lever(c: dict) -> list[dict]:
    r = requests.get(f"https://api.lever.co/v0/postings/{c['slug']}", params={"mode": "json"},
                     headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for j in r.json():
        ts = j.get("createdAt")
        out.append({
            "id": f"lever:{c['slug']}:{j['id']}",
            "title": j.get("text", ""),
            "company": c["name"],
            "location": (j.get("categories") or {}).get("location", ""),
            "url": j.get("hostedUrl", ""),
            "description": j.get("descriptionPlain") or strip_html(j.get("description")),
            "posted": datetime.fromtimestamp(ts / 1000, tz=timezone.utc).date().isoformat() if ts else "",
        })
    return out


def _smartrecruiters(c: dict) -> list[dict]:
    r = requests.get(f"https://api.smartrecruiters.com/v1/companies/{c['slug']}/postings",
                     params={"limit": 100}, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for j in r.json().get("content", []):
        loc = j.get("location") or {}
        out.append({
            "id": f"smartrecruiters:{c['slug']}:{j['id']}",
            "title": j.get("name", ""),
            "company": c["name"],
            "location": ", ".join(x for x in [loc.get("city"), loc.get("country")] if x),
            "url": f"https://jobs.smartrecruiters.com/{c['slug']}/{j['id']}",
            "sr": [c["slug"], j["id"]],
            "description": " ".join(filter(None, [(j.get("department") or {}).get("label"),
                                                 (j.get("function") or {}).get("label")])),
            "posted": (j.get("releasedDate") or "")[:10],
        })
    return out


ATS = {"personio": _personio, "greenhouse": _greenhouse, "lever": _lever, "smartrecruiters": _smartrecruiters}


def fetch_companies(companies: list[dict], health: Health) -> list[dict]:
    jobs: list[dict] = []
    for c in companies:
        fn = ATS.get(c.get("ats"))
        if not fn:
            health.add("Company", c["name"], 0, f"unknown board type {c.get('ats')}")
            continue
        try:
            got = fn(c)
            for j in got:
                j.update(source=f"{c['name']} careers", src_group="Company", query=c["name"], energy_company=True)
            jobs += got
            health.add("Company", c["name"], len(got))
        except Exception as e:  # noqa: BLE001
            health.add("Company", c["name"], 0, str(e)[:120])
    return jobs


def recent(job: dict, days: int) -> bool:
    """True if posted within `days`, or if the source gives no usable date."""
    p = (job.get("posted") or "")[:10]
    try:
        d = datetime.fromisoformat(p).date()
    except ValueError:
        return True
    return d >= (datetime.now(timezone.utc) - timedelta(days=days)).date()


# --------------------------------------------------------------------------- Watchlist (Workday)
def fetch_watch(watch: list[dict], health: Health) -> list[dict]:
    jobs: list[dict] = []
    for w in watch:
        try:
            if w.get("ats") != "workday":
                raise RuntimeError(f"unsupported board type {w.get('ats')}")
            base = f"https://{w['host']}"
            r = requests.post(f"{base}/wday/cxs/{w['tenant']}/{w['site']}/jobs",
                              json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": w["search"]},
                              headers={**UA, "Content-Type": "application/json", "Accept": "application/json"},
                              timeout=TIMEOUT)
            r.raise_for_status()
            items = r.json().get("jobPostings") or []
            tmust = [t.lower() for t in w.get("title_must_include", [])]
            lmust = [t.lower() for t in w.get("location_must_include", [])]
            kept = 0
            for it in items:
                title, loc = it.get("title", ""), it.get("locationsText", "")
                if tmust and not any(t in title.lower() for t in tmust):
                    continue
                if lmust and not any(t in loc.lower() for t in lmust):
                    continue
                kept += 1
                path = it.get("externalPath", "")
                jobs.append({
                    "id": f"watch:{w['tenant']}:{path}",
                    "title": title, "company": w["name"], "location": loc,
                    "url": f"{base}/{w['site']}{path}", "description": "",
                    "posted": it.get("postedOn", ""), "source": "Watchlist", "query": w["name"],
                })
            health.add("Watchlist", w["name"], kept)
        except Exception as e:  # noqa: BLE001
            health.add("Watchlist", w["name"], 0, str(e)[:120])
    return jobs


def sr_details(job: dict) -> str:
    """Full SmartRecruiters job ad. Returns '' on failure."""
    slug, pid = job["sr"]
    try:
        r = requests.get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{pid}", headers=UA, timeout=TIMEOUT)
        r.raise_for_status()
        secs = ((r.json().get("jobAd") or {}).get("sections") or {})
        return " ".join(strip_html((v or {}).get("text")) for v in secs.values())
    except Exception:  # noqa: BLE001
        return ""
