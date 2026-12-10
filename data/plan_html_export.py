"""
Skriver treningsplanen som én selvstendig HTML-fil (Treningsplan.html) i
datamappa. Ligger datamappa i iCloud Drive (eller OneDrive/Dropbox), kan
fila åpnes på telefonen i Filer-appen uten at Mac/PC trenger å være på.

Fila har ingen JavaScript og ingen eksterne ressurser (Filer-appens
forhåndsvisning kjører ikke skript). Detaljer for hver økt ligger i
<details>, som virker uten skript. Fila overskrives ved hver oppdatering.

Innhold: aktiv plan og planer som starter senere (og en plan som sluttet
siste uka), med dato, sport, varighet, notat, Fullført-hake og detaljer.
For sykkeløkter vises stegene med watt ut fra gjeldende FTP.
"""
import html
import os
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from typing import Optional

from data import library_db
from workout import plan_today as pt

FILE_NAME = "Treningsplan.html"
SPORT_ICON = {"sykkel": "🚴", "løp": "🏃", "svøm": "🏊", "styrke": "💪", "annet": "📌"}


def _esc(text) -> str:
    return html.escape(str(text or ""), quote=True)


def _mins(seconds: float) -> str:
    seconds = int(round(seconds))
    m, s = divmod(seconds, 60)
    if s == 0:
        return f"{m} min"
    return f"{m}:{s:02d} min" if m else f"{s} sek"


def _pct(fraction: float, ftp: Optional[int]) -> str:
    pct = f"{round(fraction * 100)} %"
    return f"{pct} ({int(fraction * ftp + 0.5)} W)" if ftp else pct


def zwo_steps(zwo_content: str, ftp: Optional[int]) -> tuple[str, list[str]]:
    """(beskrivelse, liste med stegtekster) fra .zwo-innhold."""
    try:
        root = ET.fromstring(zwo_content)
    except ET.ParseError:
        return "", []
    desc = (root.findtext("description") or "").strip()
    workout = root.find("workout")
    steps: list[str] = []
    for el in (workout if workout is not None else []):
        tag = el.tag
        dur = float(el.get("Duration", 0) or 0)
        cad = f", kadens {el.get('Cadence')}" if el.get("Cadence") else ""
        if tag == "SteadyState":
            steps.append(f"{_mins(dur)} på {_pct(float(el.get('Power', 0)), ftp)}{cad}")
        elif tag in ("Warmup", "Cooldown", "Ramp"):
            lo = float(el.get("PowerLow", el.get("Power", 0)))
            hi = float(el.get("PowerHigh", el.get("Power", 0)))
            label = {"Warmup": "oppvarming", "Cooldown": "nedtrapping", "Ramp": "rampe"}[tag]
            steps.append(f"{_mins(dur)} {label} {round(lo * 100)}→{round(hi * 100)} %{cad}")
        elif tag == "IntervalsT":
            rep = int(el.get("Repeat", 1))
            on = float(el.get("OnDuration", 0))
            off = float(el.get("OffDuration", 0))
            steps.append(f"{rep} x {_mins(on)} på {_pct(float(el.get('OnPower', 0)), ftp)}{cad}, "
                         f"{_mins(off)} rolig ({round(float(el.get('OffPower', 0)) * 100)} %) mellom")
        elif tag == "FreeRide":
            steps.append(f"{_mins(dur)} fri kjøring (uten ERG)")
    return desc, steps


def plans_to_show(plans: list, today: date) -> list:
    """Aktive og kommende planer, pluss en som sluttet for under en uke siden.
    Har ingen plan dato i det vinduet, vises standardplanen."""
    shown = []
    for p in plans:
        start = pt.parse_date(p.start_date)
        if not start:
            continue
        end = start + timedelta(weeks=p.total_weeks)
        if end > today - timedelta(days=7):
            shown.append((start, p))
    if shown:
        return [p for _, p in sorted(shown, key=lambda x: x[0])]
    default_id = pt.default_plan_id(plans, today)
    return [p for p in plans if p.id == default_id]


def _session_html(s, ftp: Optional[int], open_details: bool, zwo_by_id: dict) -> str:
    icon = SPORT_ICON.get(s.sport, "📌")
    minutes = s.minutes
    meta = [f"{minutes} min"] if minutes else []
    if s.note and s.note.strip() != f"{minutes} min":
        meta.append(_esc(s.note))
    body = []
    if s.workout_id and s.workout_id in zwo_by_id:
        desc, steps = zwo_steps(zwo_by_id[s.workout_id], ftp)
        if desc:
            body.append(f"<p>{_esc(desc)}</p>")
        if steps:
            body.append("<ol>" + "".join(f"<li>{_esc(x)}</li>" for x in steps) + "</ol>")
    if s.details:
        body.append("<p>" + "<br>".join(_esc(x) for x in s.details.splitlines()) + "</p>")
    done = '<span class="done">✓</span>' if s.completed else ""
    head = (f'<span class="ic">{icon}</span><span class="t">{_esc(s.display_title)}</span>{done}'
            f'<span class="m">{" · ".join(meta)}</span>')
    cls = "s done-s" if s.completed else "s"
    if not body:
        return f'<div class="{cls}"><div class="h">{head}</div></div>'
    opened = " open" if open_details else ""
    return f'<details class="{cls}"{opened}><summary class="h">{head}</summary><div class="b">{"".join(body)}</div></details>'


def build_html(plans: list, sessions_by_plan: dict, zwo_by_id: dict, ftp: Optional[int],
               today: date, generated: datetime) -> str:
    parts = []
    for plan in plans:
        start = pt.parse_date(plan.start_date)
        sessions = sessions_by_plan.get(plan.id, [])
        parts.append(f'<h2>{_esc(plan.name)}</h2>')
        if plan.description:
            parts.append(f'<p class="desc">{_esc(plan.description)}</p>')
        for week in range(1, plan.total_weeks + 1):
            week_sessions = [s for s in sessions if s.week_number == week]
            if start:
                ws = start + timedelta(weeks=week - 1)
                we = ws + timedelta(days=6)
                label = f"Uke {week} · {pt.format_date(ws)}–{pt.format_date(we)}"
                past_week = we < today
            else:
                label, past_week = f"Uke {week}", False
            total_min = sum(s.minutes for s in week_sessions)
            done_n = sum(1 for s in week_sessions if s.completed)
            parts.append(f'<section class="wk{" past" if past_week else ""}">'
                         f'<h3>{_esc(label)}<span>{total_min / 60:.1f} t · {done_n}/{len(week_sessions)} fullført</span></h3>')
            for day in range(7):
                day_sessions = [s for s in week_sessions if s.day_of_week == day]
                d = pt.day_date(plan, week, day) if start else None
                is_today = d == today
                is_past = bool(d and d < today)
                day_label = pt.DAY_SHORT[day] + (f" {pt.format_date(d)}" if d else "")
                cls = "day" + (" today" if is_today else "") + (" pastd" if is_past else "")
                anchor = ' id="idag"' if is_today else ""
                parts.append(f'<div class="{cls}"{anchor}><div class="dl">{_esc(day_label)}'
                             f'{"<b>I dag</b>" if is_today else ""}</div><div class="dc">')
                if day_sessions:
                    for s in day_sessions:
                        parts.append(_session_html(s, ftp, is_today, zwo_by_id))
                else:
                    parts.append('<div class="rest">Hvile</div>')
                parts.append("</div></div>")
            parts.append("</section>")
    if not plans:
        parts.append("<p>Ingen treningsplan med startdato.</p>")

    ftp_txt = f" · FTP {ftp} W" if ftp else ""
    stamp = generated.strftime("%d.%m.%Y kl. %H:%M")
    today_link = '<a class="go" href="#idag">Gå til i dag ↓</a>' if any(
        pt.is_active(p, today) for p in plans) else ""
    return f"""<!DOCTYPE html>
<html lang="no"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Treningsplan</title>
<style>
:root{{--bg:#F5F7FA;--card:#fff;--line:#E0E6EA;--text:#263238;--muted:#78909C;--accent:#0288D1;--today:#E3F2FD;--ok:#2E7D32}}
@media (prefers-color-scheme:dark){{:root{{--bg:#11161b;--card:#1b232b;--line:#2b3640;--text:#e8edf1;--muted:#90a4ae;--accent:#4FC3F7;--today:#16324a;--ok:#66BB6A}}}}
*{{box-sizing:border-box}}
body{{margin:0;padding:14px 14px 40px;background:var(--bg);color:var(--text);font:16px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}}
.wrap{{max-width:640px;margin:0 auto}}
h1{{font-size:20px;margin:4px 0 2px}}
.sub{{color:var(--muted);font-size:13px;margin-bottom:10px}}
.go{{display:inline-block;margin:4px 0 8px;color:var(--accent);font-weight:600;text-decoration:none}}
h2{{font-size:18px;margin:18px 0 4px}}
.desc{{color:var(--muted);font-size:14px;margin:0 0 8px}}
.wk{{margin:12px 0}}
.wk.past{{opacity:.6}}
h3{{font-size:15px;margin:0 0 6px;display:flex;justify-content:space-between;gap:8px}}
h3 span{{color:var(--muted);font-weight:400;font-size:13px}}
.day{{display:flex;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:8px 10px;margin-bottom:6px}}
.day.today{{background:var(--today);border:2px solid var(--accent)}}
.day.pastd{{opacity:.75}}
.dl{{width:68px;flex:none;font-size:13px;color:var(--muted);padding-top:2px}}
.dl b{{display:block;color:var(--accent)}}
.dc{{flex:1;min-width:0}}
.s{{padding:3px 0}}
.s+.s{{border-top:1px solid var(--line)}}
.h{{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 6px;cursor:pointer}}
summary.h::-webkit-details-marker{{color:var(--muted)}}
.ic{{flex:none}}
.t{{font-weight:600}}
.m{{width:100%;color:var(--muted);font-size:13px;padding-left:26px}}
.done{{color:var(--ok);font-weight:700}}
.done-s .t{{color:var(--muted)}}
.b{{font-size:14px;padding:4px 0 4px 26px}}
.b p{{margin:4px 0}}
.b ol{{margin:4px 0;padding-left:20px}}
.rest{{color:var(--muted);font-size:14px}}
</style></head>
<body><div class="wrap">
<h1>Treningsplan</h1>
<div class="sub">Fra ErgTrener · oppdatert {stamp}{ftp_txt}</div>
{today_link}
{"".join(parts)}
</div></body></html>
"""


def write_file(path: str, content: str) -> str:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, path)
    return path


def export_from_app(folder: Optional[str] = None, today: Optional[date] = None) -> Optional[str]:
    """Skriver Treningsplan.html i datamappa. Returnerer stien, eller None
    hvis det ikke finnes noen planer."""
    from config import app_settings
    from config.app_paths import get_data_dir

    today = today or date.today()
    plans = library_db.list_plans()
    if not plans:
        return None
    shown = plans_to_show(plans, today)
    sessions = {p.id: library_db.get_plan_sessions(p.id) for p in shown}
    zwo_by_id = {}
    for ss in sessions.values():
        for s in ss:
            if s.workout_id and s.workout_id not in zwo_by_id:
                rec = library_db.get_workout(s.workout_id)
                if rec:
                    zwo_by_id[s.workout_id] = rec.zwo_content
    try:
        ftp = app_settings.load_settings().ftp_watts
    except Exception:
        ftp = None
    content = build_html(shown, sessions, zwo_by_id, ftp, today, datetime.now())
    return write_file(os.path.join(folder or get_data_dir(), FILE_NAME), content)
