"""
Finner «dagens» treningsplan, uke og økter. Brukes av «I dag»-siden i
hovedvinduet og av ukekalenderen (ui/plan_dialog.py), slik at begge velger
plan og uke på nøyaktig samme måte.

Regler (uendret fra ukekalenderen):
* En plan er AKTIV når den har startdato og dagens dato ligger innenfor
  planperioden (startdato + antall uker). Er flere aktive, brukes den
  første i lista (samme rekkefølge som list_plans()).
* Standardplan (ukekalenderen åpner på den): aktiv plan, ellers planen med
  nyest startdato, ellers den første i lista.
* Uke for en dato telles fra startdatoen (mandag i uke 1) og holdes
  innenfor 1..antall uker.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from data import library_db

DAY_SHORT = ["Man", "Tir", "Ons", "Tor", "Fre", "Lør", "Søn"]
DAY_LONG = ["mandag", "tirsdag", "onsdag", "torsdag", "fredag", "lørdag", "søndag"]
MONTHS = ["jan", "feb", "mar", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "des"]


def parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def is_active(plan: library_db.PlanRecord, today: date) -> bool:
    start = parse_date(plan.start_date)
    return bool(start and start <= today < start + timedelta(weeks=plan.total_weeks))


def active_plan(plans: list, today: Optional[date] = None) -> Optional[library_db.PlanRecord]:
    """Planen som pågår nå (dagens dato innenfor planperioden), ellers None."""
    today = today or date.today()
    return next((p for p in plans if is_active(p, today)), None)


def default_plan_id(plans: list, today: Optional[date] = None) -> Optional[int]:
    """Aktiv plan, ellers den med nyest startdato, ellers den første i lista."""
    if not plans:
        return None
    today = today or date.today()
    plan = active_plan(plans, today)
    if plan:
        return plan.id
    dated = [(p, parse_date(p.start_date)) for p in plans if parse_date(p.start_date)]
    if dated:
        return max(dated, key=lambda x: x[1])[0].id
    return plans[0].id


def week_for_date(plan: Optional[library_db.PlanRecord], when: Optional[date] = None) -> Optional[int]:
    """Planuke for datoen (1..antall uker), eller None uten startdato."""
    if plan is None:
        return None
    start = parse_date(plan.start_date)
    if not start:
        return None
    when = when or date.today()
    week = (when - start).days // 7 + 1
    return max(1, min(plan.total_weeks, week))


def day_date(plan: library_db.PlanRecord, week: int, day_of_week: int) -> Optional[date]:
    start = parse_date(plan.start_date)
    if not start:
        return None
    return start + timedelta(weeks=week - 1, days=day_of_week)


def session_date(plan: library_db.PlanRecord, session) -> Optional[date]:
    return day_date(plan, session.week_number, session.day_of_week)


def format_date(d: date) -> str:
    return f"{d.day}. {MONTHS[d.month - 1]}"


@dataclass
class TodayInfo:
    plan: library_db.PlanRecord
    week: int
    day_index: int                       # 0 = mandag
    today: date
    today_sessions: list = field(default_factory=list)
    week_sessions: list = field(default_factory=list)
    next_session: object = None          # neste ikke-fullførte økt etter i dag (i planen)


def today_info(today: Optional[date] = None) -> Optional[TodayInfo]:
    """Dagens økter i den aktive planen, eller None hvis ingen plan er aktiv."""
    today = today or date.today()
    plan = active_plan(library_db.list_plans(), today)
    if plan is None:
        return None
    week = week_for_date(plan, today)
    start = parse_date(plan.start_date)
    day_index = (today - start).days % 7
    all_sessions = library_db.get_plan_sessions(plan.id)
    week_sessions = [s for s in all_sessions if s.week_number == week]
    today_sessions = [s for s in week_sessions if s.day_of_week == day_index]
    later = [
        s for s in all_sessions
        if (s.week_number, s.day_of_week) > (week, day_index) and not s.completed
    ]
    return TodayInfo(
        plan=plan, week=week, day_index=day_index, today=today,
        today_sessions=today_sessions, week_sessions=week_sessions,
        next_session=later[0] if later else None,
    )
