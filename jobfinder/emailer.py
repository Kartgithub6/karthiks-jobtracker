"""Daily digest email through Gmail SMTP with an app password (free)."""
from __future__ import annotations

import html
import os
import smtplib
import ssl
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

TEAL, AMBER, GREY = "#0F4C5C", "#F4A259", "#F7F5F2"


def _e(s) -> str:
    return html.escape(str(s or ""))


def render_email(jobs: list, health: list, kw: dict, profile: dict, now: datetime, watch: list | None = None):
    watch = watch or []
    apply = [j for j in jobs if j["verdict"] == "Apply"]
    maybe = [j for j in jobs if j["verdict"] == "Worth a look"]
    day = now.strftime("%a %d %b")
    wtxt = f"{len(watch)} watchlist, " if watch else ""
    subject = wtxt + (f"{len(apply)} to apply, {len(maybe)} worth a look · energy jobs {day}"
               if jobs else f"No new energy matches today · {day}")
    page = os.getenv("PAGE_URL", "")

    def card(j):
        flags = "".join(f'<span style="background:#fbe3d0;color:#8a4b10;border-radius:10px;padding:1px 8px;margin-right:4px;font-size:12px">{_e(f)}</span>' for f in j["flags"])
        mirror = ", ".join(j["cv"]["mirror"][:6])
        gaps = ", ".join(j["cv"]["gaps"])
        return f"""
<tr><td style="padding:12px 14px;border-top:1px solid #e4dfd8">
 <table width="100%" cellpadding="0" cellspacing="0"><tr>
  <td style="width:54px;vertical-align:top"><div style="background:{TEAL if j['verdict']=='Apply' else AMBER};color:#fff;border-radius:8px;text-align:center;font:700 18px/1 sans-serif;padding:10px 0">{j['score']:.1f}</div></td>
  <td style="padding-left:12px;font:14px/1.45 sans-serif;color:#1d2426">
   <a href="{_e(j['url'])}" style="color:{TEAL};font-weight:700;font-size:15px;text-decoration:none">{_e(j['title'])}</a><br>
   {_e(j['company'])} · {_e(j['location'])} · <span style="color:#5f6b6e">{_e(j['source'])}{', posted ' + _e(j['posted'][:10]) if j.get('posted') else ''}</span><br>
   <span style="color:#5f6b6e;font-size:13px">{_e('; '.join(j['reasons'][:4]))}</span><br>
   {flags}
   {f'<div style="font-size:13px;margin-top:4px"><b>Mirror in your CV:</b> {_e(mirror)}</div>' if mirror else ''}
   {f'<div style="font-size:13px"><b>Asked for, not on your CV:</b> {_e(gaps)}</div>' if gaps else ''}
  </td></tr></table></td></tr>"""

    def section(title, items):
        if not items:
            return ""
        return f'<tr><td style="padding:16px 14px 4px;font:700 13px sans-serif;color:{TEAL};text-transform:uppercase;letter-spacing:.04em">{title} ({len(items)})</td></tr>' + "".join(card(j) for j in items)

    useful = sorted(((q, d) for q, d in kw.items() if d["fetched"] or d["good"]), key=lambda x: (-x[1]["apply"], -x[1]["good"]))
    kw_rows = "".join(f"<tr><td>{_e(q)}</td><td align=right>{d['fetched']}</td><td align=right>{d['good']}</td><td align=right>{d['apply']}</td></tr>" for q, d in useful[:25])
    errors = [h for h in health if h["error"]]
    err_rows = "".join(f"<li>{_e(h['source'])} {_e(h['label'])}: {_e(h['error'])}</li>" for h in errors)

    body_html = f"""<!doctype html><html><body style="margin:0;background:{GREY}">
<table width="100%" cellpadding="0" cellspacing="0" style="background:{GREY}"><tr><td align="center" style="padding:16px">
<table width="640" cellpadding="0" cellspacing="0" style="max-width:640px;background:#fff;border-radius:10px;overflow:hidden">
<tr><td style="background:{TEAL};color:#fff;padding:16px 18px;font:700 19px sans-serif">Career Force · energy jobs<div style="font:400 13px sans-serif;opacity:.85">{day} · {len(jobs)} new matches scored out of 10</div></td></tr>
{('<tr><td style="padding:16px 14px 4px;font:700 13px sans-serif;color:' + TEAL + ';text-transform:uppercase">Watchlist, just opened</td></tr>' + ''.join(f'<tr><td style="padding:6px 14px;font:14px sans-serif"><a href="{_e(w["url"])}" style="color:{TEAL};font-weight:700">{_e(w["title"])}</a> · {_e(w["company"])} · {_e(w["location"])}</td></tr>' for w in watch)) if watch else ''}
{section('Apply', apply)}
{section('Worth a look', maybe)}
{'' if jobs else '<tr><td style="padding:18px;font:14px sans-serif">Nothing new scored 5 or more today. The searches still ran; see below.</td></tr>'}
{f'<tr><td style="padding:14px;font:14px sans-serif"><a href="{_e(page)}" style="color:{TEAL};font-weight:700">Open the tracker</a> to save jobs to your board.</td></tr>' if page else ''}
<tr><td style="padding:14px;font:12px/1.4 sans-serif;color:#5f6b6e;border-top:1px solid #e4dfd8">
<b>Which searches worked today</b> (fetched · scored 5+ · scored {profile.get('recommend_at', 6.5)}+)
<table width="100%" style="font:12px sans-serif;color:#5f6b6e">{kw_rows}</table>
{f'<b>Sources that failed</b><ul style="margin:4px 0">{err_rows}</ul>' if errors else ''}
Scores come from your profile file, not from AI. Each line above shows where the points came from.
</td></tr></table></td></tr></table></body></html>"""

    lines = [subject, ""] + [f"WATCHLIST: {w['title']} · {w['company']} · {w['url']}" for w in watch]
    for j in jobs:
        lines.append(f"[{j['score']:.1f}] {j['verdict']}: {j['title']} · {j['company']} · {j['location']}")
        lines.append(f"      {j['url']}")
        lines.append(f"      {'; '.join(j['reasons'][:4])}")
        if j["flags"]:
            lines.append(f"      flags: {', '.join(j['flags'])}")
    lines += ["", "Searches (fetched / 5+ / apply):"]
    lines += [f"  {q}: {d['fetched']} / {d['good']} / {d['apply']}" for q, d in useful[:25]]
    if errors:
        lines += ["", "Failed sources:"] + [f"  {h['source']} {h['label']}: {h['error']}" for h in errors]
    return subject, body_html, "\n".join(lines)


def send_email(subject: str, body_html: str, body_text: str):
    user, pw = os.getenv("GMAIL_ADDRESS"), os.getenv("GMAIL_APP_PASSWORD")
    to = os.getenv("EMAIL_TO") or user
    if not (user and pw):
        print("GMAIL_ADDRESS / GMAIL_APP_PASSWORD not set, email skipped.\n")
        print(body_text)
        return
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    msg.attach(MIMEText(body_text, "plain", "utf-8"))
    msg.attach(MIMEText(body_html, "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
        s.login(user, pw.replace(" ", ""))
        s.sendmail(user, [to], msg.as_string())
    print(f"Email sent: {subject}")
