"""
Eksport av treningsdata til en Obsidian-mappe (vanlige .md-filer), slik at
en KI-assistent (f.eks. Claude) som leser mappa har oppdaterte tall.

ErgTrener skriver KUN i undermappa <valgt mappe>/ErgTrener/, og kun disse
filene:

* Månedsoversikt.md        - én rad per måned (nyeste først)
* Økter/ÅÅÅÅ-MM.md         - alle økter i måneden
* ErgTrener-fakta.md       - FTP, vekt, FTP-historikk, aktiv plan, siste 4 uker
* Restitusjon.md           - kun når restitusjonsdata er slått på

Hver fil starter med YAML-frontmatter med «generert_av: ErgTrener». En fil
uten denne markøren er brukerens egen og blir ALDRI overskrevet eller
slettet (hoppes over og logges). Skriving skjer atomisk (midlertidig fil +
os.replace) i UTF-8. Filer der bare «oppdatert»-datoen ville endret seg,
skrives ikke på nytt (mindre støy i iCloud/Obsidian).

Ingen Qt her. Soner og hardøkt-regel: se data/metrics.py.
"""
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional

from data.metrics import (
    HARD_HIGH_ZONE_MIN_S, HARD_IF_MIN, ZONE_HIGH_MIN, ZONE_LOW_MAX, is_hard_session,
)

logger = logging.getLogger(__name__)

SUBDIR = "ErgTrener"
SESSIONS_SUBDIR = "Økter"
OVERVIEW_FILE = "Månedsoversikt.md"
FACTS_FILE = "ErgTrener-fakta.md"
RECOVERY_FILE = "Restitusjon.md"
MARKER_KEY = "generert_av"
MARKER_VALUE = "ErgTrener"

MONTH_NAMES = ["januar", "februar", "mars", "april", "mai", "juni", "juli",
               "august", "september", "oktober", "november", "desember"]
RECENT_DAYS = 28
RECOVERY_TABLE_DAYS = 14
UPCOMING_PLAN_SESSIONS = 7

_MARKER_RE = re.compile(r"^\s*generert_av\s*:\s*[\"']?ErgTrener[\"']?\s*$")
_UPDATED_RE = re.compile(r"^oppdatert\s*:.*$")

# Én eksport om gangen (automatisk etter økt og «Eksporter nå» kan overlappe;
# de deler de midlertidige filnavnene).
_EXPORT_LOCK = threading.Lock()

HRV_STATUS = {"BALANCED": "balansert", "UNBALANCED": "ubalansert", "LOW": "lav", "POOR": "svært lav"}

RPE_SCALE_TEXT = "1–2 svært lett · 3–4 lett · 5–6 moderat · 7–8 hardt · 9–10 maks"


# --------------------------------------------------------------------- resultat
@dataclass
class ExportResult:
    folder: str = ""
    written: list = field(default_factory=list)
    unchanged: list = field(default_factory=list)
    skipped: list = field(default_factory=list)   # brukerens egne filer - ikke rørt
    removed: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    backfilled: int = 0

    def summary(self) -> str:
        parts = [f"{len(self.written)} fil(er) oppdatert"]
        if self.unchanged:
            parts.append(f"{len(self.unchanged)} uendret")
        if self.backfilled:
            parts.append(f"soner etterfylt for {self.backfilled} økt(er)")
        if self.removed:
            parts.append(f"fjernet {', '.join(self.removed)}")
        text = ", ".join(parts) + "."
        if self.skipped:
            text += ("\nHoppet over (mangler «generert_av: ErgTrener», regnes som dine egne filer): "
                     + ", ".join(self.skipped))
        if self.errors:
            text += "\nFeil: " + "; ".join(self.errors)
        return text


@dataclass
class PlanSnapshot:
    name: str
    week: int
    total_weeks: int
    upcoming: list = field(default_factory=list)  # [(date, sport, tittel, minutter, fullført)]


@dataclass
class FactsInput:
    ftp_watts: int
    weight_kg: float
    plan: Optional[PlanSnapshot] = None


# ----------------------------------------------------------------- formatering
def _local(ts: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(ts).astimezone()
    except (TypeError, ValueError):
        return None


def _num(value, decimals: int = 0) -> str:
    if value is None:
        return "–"
    text = f"{value:.{decimals}f}"
    return text.replace(".", ",")


def _hours(seconds) -> str:
    return _num((seconds or 0) / 3600.0, 1)


def _pct(part, whole) -> str:
    if not whole:
        return "–"
    return f"{round(100.0 * part / whole)} %"


def _cell(text) -> str:
    """Tekst trygg for en markdown-tabellcelle."""
    if text is None:
        return ""
    text = str(text).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    return " ".join(text.split())


def _frontmatter(now: datetime, extra: str = "") -> str:
    lines = ["---", f"{MARKER_KEY}: {MARKER_VALUE}", f"oppdatert: {now.strftime('%Y-%m-%d %H:%M')}"]
    if extra:
        lines.append(extra)
    lines.append("---")
    return "\n".join(lines) + "\n"


def _session_type_label(s) -> str:
    label = {"strukturert": "Strukturert", "gpx": "Løype"}.get(s.session_type, s.session_type or "")
    return label + (" (FTP-test)" if s.is_ftp_test else "")


def session_is_hard(s) -> Optional[bool]:
    return is_hard_session(s.intensity_factor, s.zone_high_s)


# ---------------------------------------------------------------- aggregering
@dataclass
class Totals:
    sessions: int = 0
    duration_s: int = 0
    zone_low_s: int = 0
    zone_mod_s: int = 0
    zone_high_s: int = 0
    zone_sessions: int = 0     # økter med soner
    hard: int = 0
    kj: float = 0.0
    tss: float = 0.0
    rpes: list = field(default_factory=list)

    @property
    def zone_total_s(self) -> int:
        return self.zone_low_s + self.zone_mod_s + self.zone_high_s

    @property
    def missing_zones(self) -> int:
        return self.sessions - self.zone_sessions

    @property
    def avg_rpe(self) -> Optional[float]:
        return sum(self.rpes) / len(self.rpes) if self.rpes else None


def totals(sessions) -> Totals:
    t = Totals()
    for s in sessions:
        t.sessions += 1
        t.duration_s += s.duration_s or 0
        if s.has_zones:
            t.zone_sessions += 1
            t.zone_low_s += s.zone_low_s
            t.zone_mod_s += s.zone_mod_s
            t.zone_high_s += s.zone_high_s
        if session_is_hard(s):
            t.hard += 1
        t.kj += s.work_kj or 0.0
        t.tss += s.tss or 0.0
        if s.rpe:
            t.rpes.append(s.rpe)
    return t


def _by_month(sessions) -> dict:
    months: dict[str, list] = {}
    for s in sessions:
        when = _local(s.timestamp)
        if when is None:
            continue
        months.setdefault(when.strftime("%Y-%m"), []).append(s)
    for items in months.values():
        items.sort(key=lambda s: _local(s.timestamp))
    return months


def _month_title(key: str) -> str:
    year, month = key.split("-")
    return f"{MONTH_NAMES[int(month) - 1]} {year}"


def _zone_line(t: Totals) -> str:
    if not t.zone_total_s:
        return "soner: –"
    return (f"lav {_pct(t.zone_low_s, t.zone_total_s)} / moderat {_pct(t.zone_mod_s, t.zone_total_s)} / "
            f"høy {_pct(t.zone_high_s, t.zone_total_s)} ({_hours(t.zone_high_s)} t)")


def _definitions() -> str:
    return (
        f"**Soner** (effekt, tremodell relativt til FTP på øktdagen): lav < {round(ZONE_LOW_MAX * 100)} % FTP · "
        f"moderat {round(ZONE_LOW_MAX * 100)}–{round(ZONE_HIGH_MIN * 100)} % FTP · "
        f"høy > {round(ZONE_HIGH_MIN * 100)} % FTP. Tid = økttid (pauser teller ikke). "
        "Sone-prosentene er regnet av tiden med effektmåling.\n\n"
        f"**Hardøkt**: IF ≥ {_num(HARD_IF_MIN, 2)} eller minst {HARD_HIGH_ZONE_MIN_S // 60} min i høy sone.\n\n"
        "**NP** normalisert effekt · **IF** = NP / FTP · **TSS** = timer × IF² × 100 · "
        "**kJ** utført arbeid.\n\n"
        f"**RPE**: opplevd anstrengelse registrert etter økta ({RPE_SCALE_TEXT}).\n"
    )


# ------------------------------------------------------------------ byggere
def build_month_overview(sessions, now: datetime) -> str:
    months = _by_month(sessions)
    out = [_frontmatter(now), "# Månedsoversikt – trening i ErgTrener\n"]
    out.append(
        "> Denne fila lages automatisk av ErgTrener og blir overskrevet ved neste økt. "
        "Skriv egne notater i andre filer (utenfor mappa ErgTrener/).\n"
    )
    out.append(
        "Gjelder bare økter kjørt i ErgTrener (innendørs på rulla) – utendørs økter, løping o.l. "
        "registrert andre steder er ikke med. Tall har desimalkomma. "
        f"Detaljer per økt ligger i {SESSIONS_SUBDIR}/ÅÅÅÅ-MM.md (lenke i første kolonne).\n"
    )
    out.append(_definitions())
    out.append("| Måned | Økter | Timer | Lav % | Moderat % | Høy % (+ timer) | Hardøkter | kJ | TSS | Snitt RPE | FTP (siste i måneden) |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|")
    notes = []
    for key in sorted(months, reverse=True):
        items = months[key]
        t = totals(items)
        star = "*" if t.missing_zones and t.zone_sessions else ""
        if t.zone_total_s:
            low = _pct(t.zone_low_s, t.zone_total_s) + star
            mod = _pct(t.zone_mod_s, t.zone_total_s) + star
            high = f"{_pct(t.zone_high_s, t.zone_total_s)} ({_hours(t.zone_high_s)} t){star}"
        else:
            low = mod = high = "–"
        if t.missing_zones:
            notes.append(f"- {key}: soner mangler for {t.missing_zones} av {t.sessions} økter "
                         "(ingen effektdata, eller eldre økt som ikke er etterfylt).")
        out.append(
            f"| [[{SESSIONS_SUBDIR}/{key}\\|{key}]] | {t.sessions} | {_hours(t.duration_s)} | {low} | {mod} | {high} | "
            f"{t.hard} | {round(t.kj)} | {round(t.tss)} | {_num(t.avg_rpe, 1)} | {items[-1].ftp_at_time} W |"
        )
    if not months:
        out.append("| – | 0 | 0,0 | – | – | – | 0 | 0 | 0 | – | – |")
    if notes:
        out.append("\n\\* Sone-prosent regnet bare av øktene som har soner.\n")
        out.extend(notes)
    return "\n".join(out).rstrip() + "\n"


def _zone_minutes(s) -> str:
    if not s.has_zones:
        return "–"
    return f"{round(s.zone_low_s / 60)}/{round(s.zone_mod_s / 60)}/{round(s.zone_high_s / 60)}"


def build_month_sessions(key: str, sessions, now: datetime) -> str:
    items = sorted(sessions, key=lambda s: _local(s.timestamp))
    t = totals(items)
    out = [_frontmatter(now, f"måned: \"{key}\""), f"# Økter {_month_title(key)}\n"]
    out.append("> Lages automatisk av ErgTrener og blir overskrevet. Egne notater hører hjemme i andre filer. "
               f"Forklaring av soner, hardøkt og RPE: [[{OVERVIEW_FILE[:-3]}]].\n")
    out.append(
        f"**Sum:** {t.sessions} økter · {_hours(t.duration_s)} t · {_zone_line(t)} · "
        f"{t.hard} hardøkter · {round(t.kj)} kJ · TSS {round(t.tss)} · snitt RPE {_num(t.avg_rpe, 1)}\n"
    )
    out.append("| Dato | Økt | Type | Varighet (min) | Snitt W | NP | IF | TSS | kJ | Snittpuls | FTP | "
               "Lav/Mod/Høy (min) | Hardøkt | RPE | Notat |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s in items:
        when = _local(s.timestamp)
        hard = session_is_hard(s)
        out.append(
            f"| {when.strftime('%Y-%m-%d %H:%M')} | {_cell(s.session_name)} | {_session_type_label(s)} | "
            f"{round((s.duration_s or 0) / 60)} | {_num(s.avg_power_w) if s.avg_power_w else '–'} | "
            f"{s.normalized_power_w or '–'} | {_num(s.intensity_factor, 2)} | {_num(s.tss)} | "
            f"{_num(s.work_kj)} | {_num(s.avg_heart_rate) if s.avg_heart_rate else '–'} | {s.ftp_at_time} | "
            f"{_zone_minutes(s)} | {'–' if hard is None else ('ja' if hard else 'nei')} | "
            f"{s.rpe or '–'} | {_cell(s.note)} |"
        )
    return "\n".join(out).rstrip() + "\n"


def ftp_history(sessions, current_ftp: Optional[int] = None) -> list[tuple[str, str]]:
    """[(dato, hendelse)] i kronologisk rekkefølge: FTP-endringer (sett ved
    at FTP på øktdagen endrer seg mellom økter) og FTP-tester."""
    events: list[tuple[str, str]] = []
    prev_ftp = None
    dated = [(_local(s.timestamp), s) for s in sessions]
    for when, s in sorted((x for x in dated if x[0] is not None), key=lambda x: x[0]):
        day = when.strftime("%Y-%m-%d")
        if prev_ftp is None:
            events.append((day, f"FTP {s.ftp_at_time} W (første registrerte økt)"))
        elif s.ftp_at_time != prev_ftp:
            events.append((day, f"FTP endret {prev_ftp} → {s.ftp_at_time} W"))
        if s.is_ftp_test and s.computed_ftp:
            events.append((day, f"FTP-test «{_cell(s.session_name)}»: beregnet {s.computed_ftp} W "
                                f"(FTP da: {s.ftp_at_time} W)"))
        prev_ftp = s.ftp_at_time
    if current_ftp and prev_ftp is not None and current_ftp != prev_ftp:
        events.append(("etter siste økt", f"FTP endret {prev_ftp} → {current_ftp} W i innstillingene"))
    return events


def build_facts(sessions, facts: FactsInput, now: datetime) -> str:
    out = [_frontmatter(now), "# ErgTrener – fakta\n"]
    out.append("> Lages automatisk av ErgTrener og blir overskrevet. Egne notater hører hjemme i andre filer.\n")
    out.append(f"Sist oppdatert: {now.strftime('%Y-%m-%d %H:%M')}\n")

    out.append("## Nå")
    out.append(f"- FTP: {facts.ftp_watts} W")
    out.append(f"- Totalvekt (rytter + sykkel, brukt til fartsberegning): {_num(facts.weight_kg, 1)} kg")
    out.append("")

    out.append(f"## Siste {RECENT_DAYS // 7} uker")
    cutoff = (now - timedelta(days=RECENT_DAYS - 1)).date()
    recent = [s for s in sessions if (_local(s.timestamp) and _local(s.timestamp).date() >= cutoff)]
    t = totals(recent)
    out.append(f"Fra {cutoff.isoformat()} til {now.date().isoformat()}:")
    out.append(f"- Økter: {t.sessions} · timer: {_hours(t.duration_s)} · hardøkter: {t.hard}")
    out.append(f"- Sonefordeling: {_zone_line(t)}"
               + (f" (soner mangler for {t.missing_zones} økter)" if t.missing_zones else ""))
    out.append(f"- Arbeid: {round(t.kj)} kJ · TSS {round(t.tss)} · snitt RPE {_num(t.avg_rpe, 1)}")
    out.append("")
    out.append("Per uke (ISO-uke):\n")
    out.append("| Uke | Økter | Timer | Hardøkter | TSS |")
    out.append("|---|---|---|---|---|")
    weeks: dict[tuple, list] = {}
    for s in recent:
        iso = _local(s.timestamp).isocalendar()
        weeks.setdefault((iso[0], iso[1]), []).append(s)
    for (year, week) in sorted(weeks, reverse=True):
        wt = totals(weeks[(year, week)])
        out.append(f"| {year}-U{week:02d} | {wt.sessions} | {_hours(wt.duration_s)} | {wt.hard} | {round(wt.tss)} |")
    if not weeks:
        out.append("| – | 0 | 0,0 | 0 | 0 |")
    out.append("")

    out.append("## Aktiv treningsplan")
    plan = facts.plan
    if plan is None:
        out.append("Ingen aktiv treningsplan i ErgTrener nå.")
    else:
        out.append(f"- Plan: {_cell(plan.name)}")
        out.append(f"- Uke {plan.week} av {plan.total_weeks}")
        if plan.upcoming:
            out.append("- Neste økter:")
            for day, sport, title, minutes, done in plan.upcoming:
                day_text = f"{day.isoformat()} ({['man', 'tir', 'ons', 'tor', 'fre', 'lør', 'søn'][day.weekday()]})" if day else "?"
                mins = f", {minutes} min" if minutes else ""
                status = " – fullført" if done else ""
                out.append(f"  - {day_text}: {_cell(title)} ({sport}{mins}){status}")
        else:
            out.append("- Ingen gjenstående økter i planen.")
    out.append("")

    out.append("## FTP-historikk")
    history = ftp_history(sessions, facts.ftp_watts)
    if history:
        out.append("| Dato | Hendelse |")
        out.append("|---|---|")
        for day, text in history:
            out.append(f"| {day} | {text} |")
    else:
        out.append("Ingen økter registrert ennå.")
    out.append("")
    out.append("## Definisjoner")
    out.append(_definitions())
    return "\n".join(out).rstrip() + "\n"


def build_recovery(report: dict, now: datetime) -> str:
    a = report.get("assessment") or {}
    out = [_frontmatter(now), "# Restitusjon (Garmin)\n"]
    out.append("> Lages automatisk av ErgTrener fra sist hentede Garmin-data og blir overskrevet. "
               "Helseopplysninger – kan slås av i ErgTrener under Verktøy → Eksport til Obsidian/Claude.\n")
    fetched = str(report.get("generated_at") or "")[:16].replace("T", " ")
    out.append(f"Data hentet fra Garmin: {fetched or 'ukjent'}\n")
    out.append("## Vurdering (veiledende, ikke medisinsk)")
    out.append(f"- Dagsform: {a.get('level', 'ukjent')} – {a.get('text', '')}")
    for flag in a.get("flags") or []:
        out.append(f"- {flag}")
    out.append(f"- HRV siste natt: {_num(a.get('hrv_last'))} ms · snitt 7 d: {_num(a.get('hrv_recent_7d'))} ms · "
               f"normalnivå: {_num(a.get('hrv_baseline'))} ms")
    out.append(f"- Hvilepuls siste: {_num(a.get('rhr_last'))} · snitt 7 d: {_num(a.get('rhr_recent_7d'))} · "
               f"normalnivå: {_num(a.get('rhr_baseline'))}")
    out.append(f"- Søvn snitt 7 d: {_num(a.get('sleep_recent_7d_h'), 1)} t · søvnscore: "
               f"{_num(a.get('sleep_score_recent_7d'))}")
    out.append("")
    out.append(f"## Siste {RECOVERY_TABLE_DAYS} dager")
    out.append("| Dato | HRV (ms) | HRV-status | Hvilepuls | Søvn (t) | Søvnscore |")
    out.append("|---|---|---|---|---|---|")
    for d in list(report.get("days") or [])[-RECOVERY_TABLE_DAYS:][::-1]:
        out.append(f"| {d.get('date', '')} | {_num(d.get('hrv_night'))} | {_cell(HRV_STATUS.get(str(d.get('hrv_status') or '').upper(), d.get('hrv_status') or '–'))} | "
                   f"{_num(d.get('rhr'))} | {_num(d.get('sleep_h'), 1)} | {_num(d.get('sleep_score'))} |")
    return "\n".join(out).rstrip() + "\n"


# ------------------------------------------------------------------ skriving
def is_generated_by_ergtrener(text: str) -> bool:
    """True når teksten starter med YAML-frontmatter som har
    «generert_av: ErgTrener»."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            return False
        if _MARKER_RE.match(line):
            return True
    return False


def _without_updated(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not _UPDATED_RE.match(line))


def _atomic_write(path: str, content: str) -> None:
    folder, name = os.path.split(path)
    tmp = os.path.join(folder, f".{name}.tmp")   # skjult - Obsidian viser den ikke
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def write_generated_file(path: str, content: str) -> str:
    """Skriver content til path, men bare hvis filen ikke finnes eller er
    laget av ErgTrener. Returnerer "written", "unchanged" eller "skipped"."""
    if os.path.lexists(path):
        if os.path.islink(path) or not os.path.isfile(path):
            logger.warning(f"Obsidian-eksport: hopper over {path} (ikke en vanlig fil)")
            return "skipped"
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                old = f.read()
        except OSError as e:
            logger.warning(f"Obsidian-eksport: kunne ikke lese {path} ({e}) - hopper over")
            return "skipped"
        if not is_generated_by_ergtrener(old):
            logger.warning(f"Obsidian-eksport: hopper over {path} - mangler «{MARKER_KEY}: {MARKER_VALUE}»")
            return "skipped"
        if _without_updated(old) == _without_updated(content):
            return "unchanged"
    _atomic_write(path, content)
    return "written"


def remove_generated_file(path: str) -> bool:
    """Sletter filen bare hvis den er laget av ErgTrener."""
    if not os.path.isfile(path) or os.path.islink(path):
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if not is_generated_by_ergtrener(f.read()):
                logger.warning(f"Obsidian-eksport: lar {path} stå (ikke laget av ErgTrener)")
                return False
        os.remove(path)
        return True
    except OSError as e:
        logger.warning(f"Obsidian-eksport: kunne ikke fjerne {path}: {e}")
        return False


def export_to_folder(
    base_dir: str,
    sessions,
    facts: FactsInput,
    health_report: Optional[dict] = None,
    include_health: bool = False,
    now: Optional[datetime] = None,
) -> ExportResult:
    """Skriver alle filene til <base_dir>/ErgTrener/. base_dir må finnes
    (den lages ikke - typisk en Obsidian-mappe), undermappene lages."""
    with _EXPORT_LOCK:
        return _export_to_folder(base_dir, sessions, facts, health_report, include_health, now)


def _export_to_folder(base_dir, sessions, facts, health_report, include_health, now) -> ExportResult:
    now = now or datetime.now().astimezone()
    if not base_dir or not os.path.isdir(base_dir):
        raise FileNotFoundError(f"Fant ikke mappen: {base_dir or '(ikke valgt)'}")
    root = os.path.join(base_dir, SUBDIR)
    sessions_dir = os.path.join(root, SESSIONS_SUBDIR)
    for folder in (root, sessions_dir):
        if os.path.islink(folder) or (os.path.exists(folder) and not os.path.isdir(folder)):
            raise OSError(f"{folder} er ikke en vanlig mappe")
        os.makedirs(folder, exist_ok=True)
    result = ExportResult(folder=root)

    jobs: list = [
        (os.path.join(root, OVERVIEW_FILE), OVERVIEW_FILE, lambda: build_month_overview(sessions, now)),
        (os.path.join(root, FACTS_FILE), FACTS_FILE, lambda: build_facts(sessions, facts, now)),
    ]
    for key, items in _by_month(sessions).items():
        jobs.append((os.path.join(sessions_dir, f"{key}.md"), f"{SESSIONS_SUBDIR}/{key}.md",
                     lambda k=key, i=items: build_month_sessions(k, i, now)))
    if include_health and health_report:
        jobs.append((os.path.join(root, RECOVERY_FILE), RECOVERY_FILE,
                     lambda: build_recovery(health_report, now)))

    for path, label, build in jobs:
        try:
            status = write_generated_file(path, build())
        except Exception as e:
            logger.exception(f"Obsidian-eksport: feil ved {label}")
            result.errors.append(f"{label}: {e}")
            continue
        {"written": result.written, "unchanged": result.unchanged, "skipped": result.skipped}[status].append(label)

    if not include_health and remove_generated_file(os.path.join(root, RECOVERY_FILE)):
        result.removed.append(RECOVERY_FILE)
    logger.info(f"Obsidian-eksport til {root}: " + result.summary().replace("\n", " "))
    return result


# --------------------------------------------------------------- app-lim
# (leser database/innstillinger, men ingen Qt)

def gather_facts(settings, today: Optional[date] = None) -> FactsInput:
    from data import library_db
    from workout import plan_today

    today = today or date.today()
    plan_snapshot = None
    try:
        plan = plan_today.active_plan(library_db.list_plans(), today)
        if plan is not None:
            upcoming = []
            for s in library_db.get_plan_sessions(plan.id):
                day = plan_today.session_date(plan, s)
                if day is None or day < today or s.completed:
                    continue
                upcoming.append((day, s.order_in_day, s))
            upcoming.sort(key=lambda x: (x[0], x[1]))
            plan_snapshot = PlanSnapshot(
                name=plan.name,
                week=plan_today.week_for_date(plan, today) or 1,
                total_weeks=plan.total_weeks,
                upcoming=[(day, s.sport, s.display_title, s.minutes, s.completed)
                          for day, _, s in upcoming[:UPCOMING_PLAN_SESSIONS]],
            )
    except Exception:
        logger.exception("Obsidian-eksport: kunne ikke lese treningsplanen")
    return FactsInput(ftp_watts=settings.ftp_watts, weight_kg=settings.total_weight_kg, plan=plan_snapshot)


def _resolve_fit_path(path: str) -> Optional[str]:
    """Stien som er lagret, eller samme filnavn i datamappens fit_filer/
    (økta kan være lagret på en annen Mac med annen sti)."""
    if path and os.path.isfile(path):
        return path
    if path:
        from config.app_paths import get_data_dir
        candidate = os.path.join(get_data_dir(), "fit_filer", os.path.basename(path))
        if os.path.isfile(candidate):
            return candidate
    return None


def zones_from_fit(path: str, ftp: int):
    """Sonetider fra en .fit-fil (kun lesing). None hvis filen mangler,
    ikke kan leses eller ikke har effekt."""
    from data.fit_export import read_power_points_from_fit
    from data.metrics import zone_times

    resolved = _resolve_fit_path(path)
    if not resolved:
        return None
    try:
        points = read_power_points_from_fit(resolved)
    except Exception as e:
        logger.warning(f"Etterfylling av soner: kunne ikke lese {resolved}: {e}")
        return None
    return zone_times(points, ftp)


def backfill_zones(sessions) -> int:
    """Regner ut soner fra .fit-filene for økter som mangler dem. Tåler
    manglende/ødelagte filer. Returnerer antall økter som ble fylt."""
    from data import library_db

    filled = 0
    for s in sessions:
        if s.has_zones or not s.avg_power_w or not s.ftp_at_time or not s.fit_file_path:
            continue
        try:
            zones = zones_from_fit(s.fit_file_path, s.ftp_at_time)
            if zones is None or zones.total_s == 0:
                continue
            library_db.set_session_zones(s.id, zones.low_s, zones.mod_s, zones.high_s)
            filled += 1
        except Exception:
            logger.exception(f"Etterfylling av soner feilet for økt {s.id}")
    return filled


def export_from_app(backfill: bool = False) -> ExportResult:
    """Eksporterer med innstillingene i appen. Kaster unntak ved feil
    (kalleren logger - en mislykket eksport skal aldri stoppe noe annet)."""
    from config import app_settings
    from data import library_db

    settings = app_settings.load_settings()
    if not settings.obsidian_dir:
        raise ValueError("Ingen mappe er valgt for eksport")
    sessions = library_db.list_session_history()
    filled = 0
    if backfill:
        filled = backfill_zones(sessions)
        if filled:
            sessions = library_db.list_session_history()
    report = None
    if settings.obsidian_include_health:
        try:
            from data import garmin_health
            report = garmin_health.load_latest_report()
        except Exception:
            logger.exception("Obsidian-eksport: kunne ikke lese restitusjonsdata")
    result = export_to_folder(
        settings.obsidian_dir, sessions, gather_facts(settings),
        health_report=report, include_health=settings.obsidian_include_health,
    )
    result.backfilled = filled
    return result
