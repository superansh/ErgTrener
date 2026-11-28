"""
Henter restitusjons- og helsedata (HRV, søvn, hvilepuls, Body Battery,
stress) og aktiviteter fra Garmins offisielle Personal API, og lager en
rapport som kan brukes i analysen før neste treningsblokk.

Bruker en liten innebygd klient (data/garmin_personal_client.py) med de
samme kallene som Garmins egen Python-pakke, slik at det ikke trengs noen
ekstra installasjon. API-et er kun for lesing - det kan IKKE sende
økter til klokka. Det gjør fortsatt data/garmin_run_upload.py via
python-garminconnect.

Om dataformatet: Garmin dokumenterer ikke JSON-feltene. Tolkningen under
bygger på feltnavnene Garmin Connect bruker ellers (hrvSummaries,
lastNightAvg, sleepTimeSeconds, restingHeartRate osv.) og leter etter
flere mulige navn. Rådataene lagres alltid i rapporten, slik at ingenting
går tapt om et felt heter noe annet enn forventet.

Kjøres i egen tråd fra UI-et, siden alle kall er blokkerende HTTP.
"""
import json
import logging
import os
import statistics
from datetime import date, datetime, timedelta
from typing import Any, Optional

from config.app_paths import get_app_dir

logger = logging.getLogger(__name__)

KEY_PAGE_URL = "https://connect.garmin.com/app/settings/personalApiToken"
REPORT_DIR = os.path.join(get_app_dir(), "rapporter")

BASELINE_DAYS = 42   # grunnlag for "normalnivå"
RECENT_DAYS = 7      # snitt som sammenlignes mot normalnivået
TABLE_DAYS = 14      # dager som vises i tabellen / tilsvarer en 2-ukers blokk
_CHUNK_DAYS = 28     # Garmin avviser for lange datointervaller i ett kall


# ----------------------------------------------------------------- hjelpere
def _first(d: Any, *keys, default=None):
    """Første ikke-tomme verdi blant flere mulige feltnavn. Støtter
    nøstede nøkler skrevet som 'a.b.c'."""
    if not isinstance(d, dict):
        return default
    for key in keys:
        value: Any = d
        for part in key.split("."):
            value = value.get(part) if isinstance(value, dict) else None
            if value is None:
                break
        if value not in (None, "", []):
            return value
    return default


def _as_list(response: Any, *list_keys) -> list:
    """Garmin svarer enten med en liste eller et objekt som inneholder
    en liste (f.eks. {"hrvSummaries": [...]} eller {"data": [...]})."""
    if response is None:
        return []
    if isinstance(response, list):
        return response
    if isinstance(response, dict):
        for key in list_keys:
            if isinstance(response.get(key), list):
                return response[key]
        lists = [v for v in response.values() if isinstance(v, list)]
        if len(lists) == 1:
            return lists[0]
        return [response]
    return []


def _find_key(obj: Any, names: set, depth: int = 0):
    """Leter rekursivt etter første tallverdi under et av feltnavnene
    (uten hensyn til store/små bokstaver). Garmin legger samme verdi på
    ulike nivåer i ulike svar."""
    if depth > 4:
        return None
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in names and isinstance(v, (int, float)) and v > 0:
                return v
        for v in obj.values():
            found = _find_key(v, names, depth + 1)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj[:5]:
            found = _find_key(v, names, depth + 1)
            if found is not None:
                return found
    return None


def _rhr_of(entry: dict):
    """Hvilepuls fra et dagssvar. Personal API-et legger den under
    heartRate.restingValue i dagsoppsummeringen."""
    return _first(entry, "heartRate.restingValue", "restingHeartRate") or _find_key(entry, _RHR_KEYS)


_RHR_KEYS = {"restingheartrate", "restingheartratevalue", "restinghr", "rhr", "restingheartrateinbeatsperminute"}


def _day_of(entry: dict) -> Optional[str]:
    value = _first(entry, "calendarDate", "date", "summaryDate", "dailySleepDTO.calendarDate",
                   "startTimeLocal", "startDate")
    return str(value)[:10] if value else None


def _num(value) -> Optional[float]:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _windows(start: date, end: date, size: int = _CHUNK_DAYS):
    cur = start
    while cur <= end:
        stop = min(end, cur + timedelta(days=size - 1))
        yield cur, stop
        cur = stop + timedelta(days=1)


def _mean(values) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return round(statistics.mean(vals), 1) if vals else None


# ------------------------------------------------------------------ henting
def _client(api_key: str):
    from data.garmin_personal_client import PersonalApiClient
    return PersonalApiClient(api_key)


def test_key(api_key: str) -> str:
    """Bytter nøkkelen mot et token og leser profilen. Returnerer en
    bekreftelsestekst; exceptions håndteres av kalleren."""
    with _client(api_key) as client:
        profile = client.get_user_profile_settings()
    name = _first(profile, "userData.displayName", "displayName", "fullName", "userName")
    return f"Nøkkelen virker{f' – innlogget som {name}' if name else ''}."


def fetch_raw(api_key: str, days: int = BASELINE_DAYS, today: Optional[date] = None) -> dict:
    """Henter alt rapporten trenger. Hvert endepunkt hentes for seg, så
    én feil (f.eks. at klokka ikke måler HRV) ikke stopper resten."""
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    raw: dict[str, Any] = {"hrv": [], "sleep": [], "daily": [], "activities": [], "errors": {}}

    with _client(api_key) as client:
        def collect(name, fetch, *list_keys):
            try:
                for a, b in _windows(start, today):
                    raw[name].extend(_as_list(fetch(a, b), *list_keys))
            except Exception as e:  # pragma: no cover - avhenger av Garmin
                logger.exception(f"Henting av {name} fra Garmin feilet")
                raw["errors"][name] = str(e)

        collect("hrv", client.get_daily_hrv_summaries, "hrvSummaries", "summaries")
        collect("sleep", client.get_daily_sleep_summaries, "dailySleepSummaries", "sleepSummaries", "data")
        collect("daily", client.get_daily_summaries, "data", "dailySummaries")

        try:
            # Garmin avviser sider over ca. 60 aktiviteter - hent 50 om gangen
            for page in range(10):
                batch = _as_list(
                    client.search_activities(start=page * 50, limit=50, start_date=start, end_date=today),
                    "activityList", "activities",
                )
                raw["activities"].extend(batch)
                if len(batch) < 50:
                    break
        except Exception as e:  # pragma: no cover
            logger.exception("Henting av aktiviteter fra Garmin feilet")
            raw["errors"]["activities"] = str(e)

        try:
            raw["heart_rate_zones"] = client.get_heart_rate_zones()
        except Exception as e:  # pragma: no cover
            raw["errors"]["heart_rate_zones"] = str(e)

        # Hvilepuls: finnes den ikke i dagsoppsummeringene, hent døgnpuls
        # dag for dag (samme kilde som pulsgrafen i Garmin Connect).
        days_with_rhr = {_day_of(e) for e in raw["daily"] + raw["sleep"]
                         if isinstance(e, dict) and _rhr_of(e)}
        raw["heart_rate"] = []
        d = start
        while d <= today:
            if d.isoformat() not in days_with_rhr:
                try:
                    resp = client.get("/wellness-service/wellness/dailyHeartRate",
                                      params={"date": d.isoformat()})
                    if isinstance(resp, dict):
                        resp.setdefault("calendarDate", d.isoformat())
                        resp.pop("heartRateValues", None)  # minutt-for-minutt - ikke nødvendig
                        raw["heart_rate"].append(resp)
                except Exception as e:  # pragma: no cover
                    raw["errors"]["heart_rate"] = str(e)
                    break
            d += timedelta(days=1)

    raw["period"] = {"start": start.isoformat(), "end": today.isoformat()}
    return raw


# --------------------------------------------------------------- tolkning
def _normalize_days(raw: dict, start: date, end: date) -> list[dict]:
    days: dict[str, dict] = {}
    d = start
    while d <= end:
        days[d.isoformat()] = {"date": d.isoformat()}
        d += timedelta(days=1)

    for e in raw.get("hrv", []):
        day = _day_of(e)
        if day in days:
            days[day].update({
                "hrv_night": _num(_first(e, "lastNightAvg", "lastNightAverage", "hrvValue")),
                "hrv_weekly": _num(_first(e, "weeklyAvg", "weeklyAverage")),
                "hrv_status": _first(e, "status", "hrvStatus"),
                "hrv_base_low": _num(_first(e, "baseline.balancedLow", "baselineLow")),
                "hrv_base_high": _num(_first(e, "baseline.balancedUpper", "baselineHigh")),
            })

    for e in raw.get("sleep", []):
        day = _day_of(e)
        if day in days:
            secs = _num(_first(e, "sleepTimeSeconds", "dailySleepDTO.sleepTimeSeconds", "durationInSeconds"))
            deep = _num(_first(e, "deepSleepSeconds", "dailySleepDTO.deepSleepSeconds"))
            rem = _num(_first(e, "remSleepSeconds", "dailySleepDTO.remSleepSeconds"))
            days[day].update({
                "sleep_avg_hr": _num(_first(e, "avgHeartRate")),
                "sleep_stress": _num(_first(e, "avgSleepStress")),
                "sleep_h": round(secs / 3600, 2) if secs else None,
                "deep_h": round(deep / 3600, 2) if deep else None,
                "rem_h": round(rem / 3600, 2) if rem else None,
                "sleep_score": _num(_first(e, "sleepScores.overall.value", "overallSleepScore.value",
                                           "sleepScore", "dailySleepDTO.sleepScores.overall.value")),
            })
            rhr_sleep = _num(_first(e, "restingHeartRate", "dailySleepDTO.restingHeartRate"))
            if rhr_sleep and not days[day].get("rhr"):
                days[day]["rhr"] = rhr_sleep

    for e in raw.get("heart_rate", []):
        day = _day_of(e)
        if day in days and not days[day].get("rhr"):
            rhr = _num(_find_key(e, _RHR_KEYS))
            if rhr:
                days[day]["rhr"] = rhr

    for e in raw.get("daily", []):
        day = _day_of(e)
        if day in days:
            rhr = _num(_rhr_of(e))
            days[day].update({k: v for k, v in {
                "rhr": rhr or days[day].get("rhr"),
                "bb_high": _num(_first(e, "bodyBattery.maxValue", "bodyBatteryHighestValue")),
                "bb_low": _num(_first(e, "bodyBattery.minValue", "bodyBatteryLowestValue")),
                "bb_charged": _num(_first(e, "bodyBattery.chargedValue", "bodyBatteryChargedValue")),
                "stress_avg": _num(_first(e, "stress.avgLevel", "averageStressLevel")),
                "steps": _num(_first(e, "movement.steps.value", "totalSteps")),
                "respiration_avg": _num(_first(e, "respiration.avgValue")),
            }.items() if v is not None})

    return [days[k] for k in sorted(days)]


def _normalize_activities(raw: dict) -> list[dict]:
    out = []
    for a in raw.get("activities", []):
        if not isinstance(a, dict):
            continue
        duration = _num(_first(a, "duration", "movingDuration", "elapsedDuration"))
        distance = _num(_first(a, "distance"))
        out.append({
            "date": _day_of(a),
            "name": _first(a, "activityName", default=""),
            "type": _first(a, "activityType.typeKey", "activityTypeDTO.typeKey", "sportType", default=""),
            "duration_min": round(duration / 60) if duration else None,
            "distance_km": round(distance / 1000, 2) if distance else None,
            "avg_hr": _num(_first(a, "averageHR", "avgHR", "averageHeartRate")),
            "max_hr": _num(_first(a, "maxHR", "maxHeartRate")),
            "avg_power": _num(_first(a, "avgPower", "averagePower")),
            "norm_power": _num(_first(a, "normPower", "normalizedPower")),
            "training_load": _num(_first(a, "activityTrainingLoad", "trainingLoad")),
            "aerobic_te": _num(_first(a, "aerobicTrainingEffect")),
            "anaerobic_te": _num(_first(a, "anaerobicTrainingEffect")),
            "te_label": _first(a, "trainingEffectLabel"),
            "hr_zone_min": [round((_num(a.get(f"hrTimeInZone_{z}")) or 0) / 60) for z in range(1, 6)],
            "start": _first(a, "startTimeLocal"),
        })
    return sorted(out, key=lambda x: x["date"] or "")


def _assess(days: list[dict]) -> dict:
    """Enkle, forklarbare indikatorer: siste 7 dager mot de 42 dagene før.
    Veiledende - ikke en medisinsk vurdering."""
    recent = days[-RECENT_DAYS:]
    base = days[:-RECENT_DAYS] or days

    def series(rows, key):
        return [r.get(key) for r in rows if r.get(key) is not None]

    hrv_recent = _mean(series(recent, "hrv_night"))
    hrv_base_vals = series(base, "hrv_night")
    hrv_base = _mean(hrv_base_vals)
    hrv_sd = round(statistics.stdev(hrv_base_vals), 1) if len(hrv_base_vals) >= 3 else None
    rhr_recent = _mean(series(recent, "rhr"))
    rhr_base = _mean(series(base, "rhr"))
    sleep_recent = _mean(series(recent, "sleep_h"))
    score_recent = _mean(series(recent, "sleep_score"))

    last = next((r for r in reversed(days) if r.get("hrv_night") or r.get("rhr")), {})
    flags = []
    low = last.get("hrv_base_low") or (hrv_base - hrv_sd if hrv_base and hrv_sd else None)
    if last.get("hrv_night") and low and last["hrv_night"] < low:
        flags.append("HRV i natt er under normalområdet")
    if last.get("rhr") and rhr_base and last["rhr"] >= rhr_base + 5:
        flags.append("Hvilepulsen er minst 5 slag over normalt")
    if hrv_recent and hrv_base and hrv_recent < hrv_base * 0.93:
        flags.append("HRV-snittet siste 7 dager er tydelig lavere enn normalt")
    if sleep_recent and sleep_recent < 6.5:
        flags.append("Under 6,5 timer søvn i snitt siste 7 dager")

    if not (last.get("hrv_night") or last.get("rhr")):
        level, text = "ukjent", "For lite data til å vurdere dagsformen."
    elif len(flags) >= 2:
        level, text = "rød", "Flere tegn på dårlig restitusjon – vurder en rolig dag eller hvile."
    elif flags:
        level, text = "gul", "Ett varselsignal – gjennomfør gjerne, men vær klar til å ta ned intensiteten."
    else:
        level, text = "grønn", "Restitusjonen ser normal ut – klar for planlagt økt."

    return {
        "level": level, "text": text, "flags": flags, "last_day": last.get("date"),
        "hrv_last": last.get("hrv_night"), "hrv_status": last.get("hrv_status"),
        "hrv_recent_7d": hrv_recent, "hrv_baseline": hrv_base, "hrv_baseline_sd": hrv_sd,
        "rhr_last": last.get("rhr"), "rhr_recent_7d": rhr_recent, "rhr_baseline": rhr_base,
        "sleep_recent_7d_h": sleep_recent, "sleep_score_recent_7d": score_recent,
    }


def build_report(raw: dict) -> dict:
    start = date.fromisoformat(raw["period"]["start"])
    end = date.fromisoformat(raw["period"]["end"])
    days = _normalize_days(raw, start, end)
    activities = _normalize_activities(raw)
    return {
        "format": "ergtrener-helserapport-v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "period": raw["period"],
        "assessment": _assess(days),
        "days": days,
        "activities": activities,
        "errors": raw.get("errors", {}),
        "note": ("Data fra Garmin Personal API. Feltnavn er tolket av ErgTrener; "
                 "se 'raw' for Garmins originale svar."),
        "raw": {k: raw.get(k) for k in ("hrv", "sleep", "daily", "heart_rate", "activities", "heart_rate_zones")},
    }


def fetch_report(api_key: str, days: int = BASELINE_DAYS) -> dict:
    """Henter, tolker og lagrer rapporten. Returnerer rapporten med
    'saved_path' satt."""
    report = build_report(fetch_raw(api_key, days))
    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, f"garmin_helse_{date.today().isoformat()}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    report["saved_path"] = path
    return report


def load_latest_report() -> Optional[dict]:
    if not os.path.isdir(REPORT_DIR):
        return None
    files = sorted(f for f in os.listdir(REPORT_DIR) if f.startswith("garmin_helse_") and f.endswith(".json"))
    if not files:
        return None
    path = os.path.join(REPORT_DIR, files[-1])
    try:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
        report["saved_path"] = path
        return report
    except Exception:
        return None
