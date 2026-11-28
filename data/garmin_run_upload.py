"""
Sender løpeøkter fra ukeplanen til Garmin Connect som strukturerte
treningsøkter, og legger dem i Garmin-kalenderen på riktig dato. Når
klokka synkroniserer, ligger økta under Trening -> Treningsøkter / Kalender
med steg, varighet og pacemål.

Bruker det uoffisielle python-garminconnect-biblioteket (samme pålogging
som opplasting av .fit-filer, se data/garmin_upload.py). Bygger rå JSON
selv i stedet for bibliotekets typed-modeller, så appen ikke trenger
pydantic som ny avhengighet.

Stegformatet i planfila (felt "garmin_steps"):

    {"type": "warmup",   "duration_s": 900}
    {"type": "interval", "duration_s": 180, "pace": ["4:40", "4:35"]}
    {"type": "recovery", "duration_s": 120}
    {"type": "cooldown", "duration_s": 600}
    {"type": "repeat",   "count": 5, "steps": [ ...steg... ]}

"pace" er min/km som [tregeste, raskeste]. "hr" er puls som [lav, høy]
(slag/min) - brukes i stedet for pace der pace er upålitelig, f.eks. på
tredemølle eller i kupert terreng. Steg uten mål får ingen alarmer. Er det ingen steg, sendes økta som ett steg med planlagt varighet.

VIKTIG: Pacemålet er bygget etter Garmin Connects kjente JSON-struktur
(målverdi i m/s, targetType "pace.zone"), men er ikke verifisert mot en
ekte klokke ennå. Sjekk første opplastede økt i Garmin Connect.
"""
import logging
from typing import Any, Optional

from garminconnect import Garmin

logger = logging.getLogger(__name__)

_STEP_TYPES = {
    "warmup":   (1, "warmup"),
    "cooldown": (2, "cooldown"),
    "interval": (3, "interval"),
    "recovery": (4, "recovery"),
    "rest":     (5, "rest"),
    "other":    (7, "other"),
}
_NO_TARGET = {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target", "displayOrder": 1}
_PACE_TARGET = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone", "displayOrder": 6}
_HR_TARGET = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone", "displayOrder": 4}
_TIME_CONDITION = {"conditionTypeId": 2, "conditionTypeKey": "time", "displayOrder": 2, "displayable": True}
_RUNNING = {"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1}


def pace_to_mps(pace: str) -> float:
    """'4:35' (min/km) -> meter per sekund."""
    minutes, seconds = pace.strip().split(":")
    total_s = int(minutes) * 60 + int(seconds)
    if total_s <= 0:
        raise ValueError(f"Ugyldig pace: {pace!r}")
    return 1000.0 / total_s


class _Counter:
    def __init__(self):
        self.value = 0

    def next(self) -> int:
        self.value += 1
        return self.value


def _build_step(step: dict, order: _Counter) -> dict[str, Any]:
    kind = step.get("type", "interval")

    if kind == "repeat":
        count = int(step.get("count", 1))
        repeat_order = order.next()
        children = [_build_step(child, order) for child in step.get("steps", [])]
        return {
            "type": "RepeatGroupDTO",
            "stepOrder": repeat_order,
            "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6},
            "numberOfIterations": count,
            "smartRepeat": False,
            "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations",
                             "displayOrder": 7, "displayable": False},
            "endConditionValue": float(count),
            "workoutSteps": children,
        }

    type_id, type_key = _STEP_TYPES.get(kind, _STEP_TYPES["other"])
    out: dict[str, Any] = {
        "type": "ExecutableStepDTO",
        "stepOrder": order.next(),
        "stepType": {"stepTypeId": type_id, "stepTypeKey": type_key, "displayOrder": type_id},
        "endCondition": dict(_TIME_CONDITION),
        "endConditionValue": float(step["duration_s"]),
        "targetType": dict(_NO_TARGET),
    }
    pace = step.get("pace")
    if pace:
        slow, fast = (pace[0], pace[1]) if len(pace) > 1 else (pace[0], pace[0])
        low, high = sorted((pace_to_mps(slow), pace_to_mps(fast)))
        out["targetType"] = dict(_PACE_TARGET)
        out["targetValueOne"] = round(low, 4)   # tregeste fart (m/s)
        out["targetValueTwo"] = round(high, 4)  # raskeste fart (m/s)
    hr = step.get("hr")
    if hr and not pace:
        low, high = sorted((int(hr[0]), int(hr[-1])))
        out["targetType"] = dict(_HR_TARGET)
        out["targetValueOne"] = low    # slag/min
        out["targetValueTwo"] = high
    if step.get("note"):
        out["description"] = step["note"]
    return out


def _duration_s(steps: list[dict]) -> int:
    total = 0
    for step in steps:
        if step.get("type") == "repeat":
            total += int(step.get("count", 1)) * _duration_s(step.get("steps", []))
        else:
            total += int(step.get("duration_s", 0))
    return total


def build_running_workout(name: str, description: str, steps: Optional[list[dict]],
                          fallback_minutes: int = 0) -> dict[str, Any]:
    """Bygger Garmin-JSON for en løpeøkt. Uten steg blir det ett
    tidsbasert steg på planlagt varighet."""
    if not steps:
        if not fallback_minutes:
            raise ValueError("Økta har verken steg eller varighet - kan ikke lage Garmin-økt.")
        steps = [{"type": "interval", "duration_s": fallback_minutes * 60}]
    order = _Counter()
    return {
        "workoutName": name[:80],
        "description": (description or "")[:1000],
        "sportType": dict(_RUNNING),
        "estimatedDurationInSecs": _duration_s(steps),
        "workoutSegments": [{
            "segmentOrder": 1,
            "sportType": dict(_RUNNING),
            "workoutSteps": [_build_step(s, order) for s in steps],
        }],
    }


def send_jobs(email: str, password: str, jobs: list[dict]) -> list[dict]:
    """Sender én eller flere løpeøkter til Garmin med én pålogging.
    Kjøres i egen tråd fra UI-et.

    Hver jobb: {"session_id", "workout" (fra build_running_workout),
    "date" (YYYY-MM-DD eller None), "replace_id" (Garmin-id for en
    tidligere sendt versjon av samme økt, eller None)}.

    Er replace_id satt, slettes den gamle økta i Garmin først, slik at det
    ikke blir duplikater når en økt sendes på nytt eller flyttes til en
    annen dag. Returnerer ett resultat per jobb:
    {"session_id", "ok", "workout_id", "date", "message"}."""
    client = Garmin(email, password)
    client.login()
    can_schedule = hasattr(client, "schedule_workout")
    results = []
    for job in jobs:
        name = job["workout"]["workoutName"]
        try:
            if job.get("replace_id"):
                try:
                    client.delete_workout(job["replace_id"])
                except Exception as e:  # allerede slettet i Garmin e.l.
                    logger.warning(f"Kunne ikke slette gammel Garmin-økt {job['replace_id']}: {e}")
            result = client.upload_workout(job["workout"])
            workout_id = result.get("workoutId") if isinstance(result, dict) else None
            if not workout_id:
                raise RuntimeError("Garmin returnerte ingen id for økta")
            scheduled = None
            if job.get("date") and can_schedule:
                client.schedule_workout(workout_id, job["date"])
                scheduled = job["date"]
            logger.info(f"Sendt til Garmin: {name} id={workout_id} dato={scheduled}")
            results.append({"session_id": job["session_id"], "ok": True, "workout_id": str(workout_id),
                            "date": scheduled, "message": name})
        except Exception as e:
            logger.exception(f"Feil ved sending av {name} til Garmin")
            results.append({"session_id": job["session_id"], "ok": False, "workout_id": None,
                            "date": None, "message": f"{name}: {e}"})
    if job_needs_upgrade(jobs, can_schedule):
        results.append({"session_id": None, "ok": False, "workout_id": None, "date": None,
                        "message": "Denne versjonen av garminconnect kan ikke legge økter i kalenderen. "
                                   "Oppdater med 'pip install -U garminconnect'."})
    return results


def job_needs_upgrade(jobs: list[dict], can_schedule: bool) -> bool:
    return not can_schedule and any(j.get("date") for j in jobs)
