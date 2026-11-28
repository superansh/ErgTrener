"""
Henter strukturerte økter fra Garmin Connect (via python-garminconnect)
og konverterer dem til vårt .zwo-format.

VIKTIG Å VITE: dette er IKKE verifisert mot en ekte nedlastet Garmin-økt
ennå - konverteringen er bygget på Garmin Connects offentlig kjente
JSON-struktur for treningsøkter (brukt av flere uavhengige community-
verktøy), men feltnavn/verdier kan avvike noe i praksis. Koden logger
derfor den rå JSON-en ved import, og samler opp varsler for steg den
er usikker på, i stedet for å feile stille eller gjette galt.

Kjøres i egen tråd fra UI-et (asyncio.to_thread), siden garminconnect
gjør blokkerende HTTP-kall.
"""
import logging

from garminconnect import Garmin

from workout.zwo_builder import build_zwo, steady_state_tag, warmup_tag, cooldown_tag

logger = logging.getLogger(__name__)

_FALLBACK_DURATION_S = 60  # brukt når vi ikke kan tolke en steg-varighet
_FALLBACK_POWER_PCT = 50   # brukt når vi ikke finner et effektmål på steget


def list_garmin_workouts(email: str, password: str) -> list[tuple[str, str]]:
    """Returnerer liste med (workout_id, navn) for brukerens lagrede
    Garmin Connect-økter."""
    client = Garmin(email, password)
    client.login()
    workouts = client.get_workouts()
    logger.info(f"Fant {len(workouts)} Garmin-økt(er)")
    return [(str(w.get("workoutId")), w.get("workoutName", "Uten navn")) for w in workouts]


def _extract_power_fraction(step: dict, ftp_watts: int) -> tuple[float, float, list[str]]:
    """Prøver å finne effektmål (lav/høy, som brøkdel av FTP) fra et
    Garmin-steg. Returnerer også eventuelle advarsler om antakelser som
    ble gjort."""
    warnings: list[str] = []
    target_type = (step.get("targetType") or {}).get("workoutTargetTypeKey", "")

    if "power" in target_type:
        low = step.get("targetValueOne")
        high = step.get("targetValueTwo")
        if low is not None and high is not None and low > 0:
            # Antar absolutte watt (custom effektmål) - vanligste tilfelle
            # når økten er laget med konkrete watt-tall.
            return low / ftp_watts, high / ftp_watts, warnings

    warnings.append(
        f"Fant ikke et tolkbart effektmål (targetType={target_type!r}) - brukte {_FALLBACK_POWER_PCT}% FTP"
    )
    fraction = _FALLBACK_POWER_PCT / 100
    return fraction, fraction, warnings


def _extract_duration_s(step: dict) -> tuple[int, list[str]]:
    warnings: list[str] = []
    condition = (step.get("endCondition") or {}).get("conditionTypeKey", "")
    value = step.get("endConditionValue")

    if condition == "time" and value:
        return int(value), warnings

    warnings.append(
        f"Steg med varighetstype '{condition}' (ikke tidsbasert) støttes ikke presist - "
        f"brukte {_FALLBACK_DURATION_S} sekunder som gjetning"
    )
    return _FALLBACK_DURATION_S, warnings


def _step_to_zwo_tags(step: dict, ftp_watts: int, warnings: list[str]) -> list[str]:
    """Konverterer ett Garmin-steg (evt. med nøstede repeat-steg) til en
    liste med ferdige .zwo-XML-tagger."""
    step_type_obj = step.get("type", "")

    if step_type_obj == "RepeatGroupDTO" or "numberOfIterations" in step:
        iterations = int(step.get("numberOfIterations", 1))
        child_steps = step.get("workoutSteps", [])
        tags = []
        for _ in range(iterations):
            for child in child_steps:
                tags.extend(_step_to_zwo_tags(child, ftp_watts, warnings))
        return tags

    step_key = (step.get("stepType") or {}).get("stepTypeKey", "")
    duration_s, dur_warnings = _extract_duration_s(step)
    power_low, power_high, power_warnings = _extract_power_fraction(step, ftp_watts)
    warnings.extend(dur_warnings)
    warnings.extend(power_warnings)

    if step_key == "warmup":
        return [warmup_tag(duration_s, power_low, power_high)]
    elif step_key == "cooldown":
        return [cooldown_tag(duration_s, power_low, power_high)]
    else:
        # interval/recovery/rest/main - alle behandlet som jevn effekt-
        # segmenter (bruker power_low som konstant nivå for hele steget).
        return [steady_state_tag(duration_s, power_low)]


def convert_garmin_workout_to_zwo(workout_json: dict, ftp_watts: int) -> tuple[str, list[str]]:
    """Konverterer rå Garmin-økt-JSON til .zwo-XML. Returnerer
    (zwo_content, advarsler) - advarslene bør vises til brukeren, siden
    de indikerer steg som ikke kunne tolkes helt presist."""
    logger.info(f"Rå Garmin-økt-JSON: {workout_json}")

    name = workout_json.get("workoutName", "Importert fra Garmin")
    warnings: list[str] = []
    all_tags: list[str] = []

    for segment in workout_json.get("workoutSegments", []):
        for step in segment.get("workoutSteps", []):
            all_tags.extend(_step_to_zwo_tags(step, ftp_watts, warnings))

    if not all_tags:
        raise ValueError(
            "Fant ingen tolkbare steg i denne Garmin-økten - "
            "strukturen kan avvike fra det appen forventer."
        )

    body_xml = "\n".join(all_tags)
    zwo_content = build_zwo(
        name=name,
        description=f"Importert fra Garmin Connect (FTP brukt til konvertering: {ftp_watts}W).",
        body_xml=body_xml,
    )
    return zwo_content, warnings


def fetch_and_convert_workout(email: str, password: str, workout_id: str, ftp_watts: int) -> tuple[str, str, list[str]]:
    """Logger inn, henter én økt, og konverterer den. Kjøres i egen
    tråd fra UI-et. Returnerer (navn, zwo_content, advarsler)."""
    client = Garmin(email, password)
    client.login()
    workout_json = client.get_workout_by_id(workout_id)
    zwo_content, warnings = convert_garmin_workout_to_zwo(workout_json, ftp_watts)
    name = workout_json.get("workoutName", "Importert fra Garmin")
    return name, zwo_content, warnings
