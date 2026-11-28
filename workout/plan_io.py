"""
Import og eksport av flerukers treningsplaner som frittstående JSON-filer,
slik at planer kan deles mellom brukere av appen uten at mottakeren
trenger å ha de samme øktene i biblioteket sitt fra før.

Formatet bærer selve øktinnholdet (rå .zwo-XML) med seg for hver økt i
planen, ikke bare navnereferanser - filen er dermed selvstendig og kan
importeres på en helt tom installasjon.

Versjon 2 av formatet tar også med økter uten .zwo (løp, svøm, styrke),
flere økter samme dag og en valgfri startdato for planen. Versjon 1-filer
kan fortsatt importeres.
"""
import json
import xml.etree.ElementTree as ET
from datetime import date

from data import library_db
from workout.parser import parse_zwo_string

FORMAT_ID = "ergtrener-plan-v2"
SUPPORTED_FORMATS = ("ergtrener-plan-v1", FORMAT_ID)


def export_plan(plan_id: int) -> dict:
    """Bygger en frittstående dict (klar for json.dump) for én plan,
    inkludert full .zwo-XML for hver økt i planen."""
    plans = {p.id: p for p in library_db.list_plans()}
    plan = plans.get(plan_id)
    if not plan:
        raise ValueError(f"Fant ingen plan med id={plan_id}")

    sessions_out = []
    for session in library_db.get_plan_sessions(plan_id):
        entry = {
            "week_number": session.week_number,
            "day_of_week": session.day_of_week,
            "sport": session.sport,
            "order_in_day": session.order_in_day,
            "note": session.note,
        }
        if session.title:
            entry["title"] = session.title
        if session.duration_min:
            entry["duration_min"] = session.duration_min
        if session.details:
            entry["details"] = session.details
        if session.steps_json:
            entry["garmin_steps"] = json.loads(session.steps_json)
        if session.workout_id:
            workout = library_db.get_workout(session.workout_id)
            if workout:
                entry["workout_name"] = workout.name
                entry["workout_category"] = workout.category
                entry["zwo_content"] = workout.zwo_content
        if "zwo_content" not in entry and not session.title:
            continue  # tom/ødelagt rad uten innhold
        sessions_out.append(entry)

    return {
        "format": FORMAT_ID,
        "name": plan.name,
        "description": plan.description,
        "total_weeks": plan.total_weeks,
        "start_date": plan.start_date,
        "sessions": sessions_out,
    }


def _find_or_create_workout(workout_name: str, category: str, zwo_content: str) -> int:
    """Gjenbruker en eksisterende økt med samme navn OG samme innhold
    (samme prinsipp som mappeimport av .zwo-filer). Finnes navnet med et
    annet innhold - f.eks. "U1 Tir – VO2" fra en eldre plan - legges den
    nye inn med et tall bak navnet, så den gamle ikke blir brukt ved en feil."""
    existing = {w.name: w for w in library_db.list_workouts()}
    name = workout_name
    suffix = 2
    while name in existing:
        if existing[name].zwo_content.strip() == zwo_content.strip():
            return existing[name].id
        name = f"{workout_name} ({suffix})"
        suffix += 1

    parsed = parse_zwo_string(zwo_content)
    try:
        description = (ET.fromstring(zwo_content).findtext("description") or "").strip()
    except ET.ParseError:
        description = ""
    if category not in library_db.VALID_CATEGORIES:
        category = "egen"
    return library_db.add_workout(
        name=name,
        category=category,
        duration_s=parsed.total_duration_s,
        description=description or "Importert som del av en delt treningsplan.",
        source="importert",
        zwo_content=zwo_content,
    )


_STEP_TYPES = {"warmup", "interval", "recovery", "rest", "cooldown", "other", "repeat"}


def _check_pace(value: str, where: str) -> None:
    try:
        minutes, seconds = str(value).split(":")
        if int(minutes) < 0 or not 0 <= int(seconds) < 60 or int(minutes) * 60 + int(seconds) <= 0:
            raise ValueError
    except ValueError:
        raise ValueError(f"{where}: ugyldig pace {value!r} - bruk min:sek per km, f.eks. \"4:50\"")


def _check_steps(steps, where: str) -> None:
    if not isinstance(steps, list) or not steps:
        raise ValueError(f"{where}: garmin_steps må være en ikke-tom liste")
    for i, step in enumerate(steps, 1):
        here = f"{where}, steg {i}"
        kind = step.get("type") if isinstance(step, dict) else None
        if kind not in _STEP_TYPES:
            raise ValueError(f"{here}: ukjent stegtype {kind!r}")
        if kind == "repeat":
            if int(step.get("count", 0)) < 1:
                raise ValueError(f"{here}: repeat mangler gyldig count")
            _check_steps(step.get("steps"), here)
            continue
        if int(step.get("duration_s", 0)) <= 0:
            raise ValueError(f"{here}: mangler duration_s (sekunder)")
        pace = step.get("pace")
        if pace is not None:
            if not isinstance(pace, list) or not 1 <= len(pace) <= 2:
                raise ValueError(f"{here}: pace må være en liste, f.eks. [\"4:40\", \"4:35\"]")
            for p in pace:
                _check_pace(p, here)
        hr = step.get("hr")
        if hr is not None:
            try:
                ok = isinstance(hr, list) and 1 <= len(hr) <= 2 and all(60 <= int(v) <= 230 for v in hr)
            except (TypeError, ValueError):
                ok = False
            if not ok:
                raise ValueError(f"{here}: hr må være en liste med puls, f.eks. [150, 162]")


def validate_plan(data: dict) -> None:
    """Sjekker en planfil før noe legges i databasen, og gir en tydelig
    norsk feilmelding som peker på hvilken økt som er feil. Viktig for
    planer laget av en AI-assistent, der små formatfeil er vanlige."""
    if not isinstance(data, dict):
        raise ValueError("Planfila må være et JSON-objekt.")
    if data.get("format") not in SUPPORTED_FORMATS:
        raise ValueError(
            f"Ukjent planformat: {data.get('format')!r}. "
            f"Forventet en av {SUPPORTED_FORMATS} - filen er kanskje ikke en ErgTrener-planfil."
        )
    if not data.get("name"):
        raise ValueError("Planen mangler navn (\"name\").")
    try:
        total_weeks = int(data.get("total_weeks"))
    except (TypeError, ValueError):
        raise ValueError("\"total_weeks\" mangler eller er ikke et tall.")
    if total_weeks < 1:
        raise ValueError("\"total_weeks\" må være minst 1.")
    if data.get("start_date"):
        try:
            date.fromisoformat(str(data["start_date"])[:10])
        except ValueError:
            raise ValueError(f"Ugyldig start_date {data['start_date']!r} - bruk ÅÅÅÅ-MM-DD.")
    sessions = data.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        raise ValueError("Planen har ingen økter (\"sessions\").")

    for i, session in enumerate(sessions, 1):
        label = session.get("workout_name") or session.get("title") or "uten navn"
        where = f"Økt {i} ({label})"
        try:
            week = int(session.get("week_number"))
            day = int(session.get("day_of_week"))
        except (TypeError, ValueError):
            raise ValueError(f"{where}: week_number og day_of_week må være tall.")
        if not 1 <= week <= total_weeks:
            raise ValueError(f"{where}: week_number {week} er utenfor planen (1-{total_weeks}).")
        if not 0 <= day <= 6:
            raise ValueError(f"{where}: day_of_week må være 0 (mandag) til 6 (søndag).")
        if session.get("zwo_content"):
            try:
                parsed = parse_zwo_string(session["zwo_content"])
            except Exception as e:
                raise ValueError(f"{where}: zwo_content er ikke gyldig .zwo-XML ({e}).")
            if parsed.total_duration_s <= 0:
                raise ValueError(f"{where}: .zwo-økta har ingen steg med varighet.")
        elif not session.get("title"):
            raise ValueError(f"{where}: økter uten zwo_content må ha \"title\".")
        if session.get("garmin_steps") is not None:
            _check_steps(session["garmin_steps"], where)


def import_plan(data: dict) -> int:
    """Importerer en plan fra en dict lest fra en delt JSON-fil. Legger
    til øktene i biblioteket hvis de ikke allerede finnes der, og
    oppretter deretter selve planen med referanser til dem.

    Returnerer id-en til den nyopprettede planen."""
    validate_plan(data)

    name = data["name"]
    if library_db.plan_name_exists(name):
        # Unngå navnekollisjon med eksisterende plan ved gjentatt import
        suffix = 2
        new_name = f"{name} ({suffix})"
        while library_db.plan_name_exists(new_name):
            suffix += 1
            new_name = f"{name} ({suffix})"
        name = new_name

    plan_id = library_db.create_plan(
        name=name,
        description=data.get("description", ""),
        total_weeks=data["total_weeks"],
        source="importert",
        start_date=data.get("start_date"),
    )

    for session in data.get("sessions", []):
        workout_id = None
        if session.get("zwo_content"):
            workout_id = _find_or_create_workout(
                session.get("workout_name") or session.get("title") or "Økt fra plan",
                session.get("workout_category", "egen"),
                session["zwo_content"],
            )
        sport = session.get("sport", "sykkel")
        if sport not in library_db.SPORTS:
            sport = "annet"
        library_db.add_plan_session(
            plan_id=plan_id,
            week_number=session["week_number"],
            day_of_week=session["day_of_week"],
            workout_id=workout_id,
            note=session.get("note", ""),
            sport=sport,
            title=session.get("title"),
            duration_min=session.get("duration_min"),
            details=session.get("details", ""),
            order_in_day=session.get("order_in_day", 0),
            steps_json=json.dumps(session["garmin_steps"], ensure_ascii=False)
            if session.get("garmin_steps") else None,
        )

    return plan_id
