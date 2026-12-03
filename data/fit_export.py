"""
Eksporterer en fullført økt til .fit-format, som Strava/Garmin Connect
og de fleste andre treningsplattformer kan importere direkte.

Bruker fit-tool-biblioteket (pip install fit-tool).
"""
from dataclasses import dataclass
from datetime import datetime, timezone

from fit_tool.fit_file_builder import FitFileBuilder
from fit_tool.profile.messages.file_id_message import FileIdMessage
from fit_tool.profile.messages.device_info_message import DeviceInfoMessage
from fit_tool.profile.messages.event_message import EventMessage
from fit_tool.profile.messages.record_message import RecordMessage
from fit_tool.profile.messages.session_message import SessionMessage
from fit_tool.profile.messages.activity_message import ActivityMessage
from fit_tool.profile.messages.lap_message import LapMessage
from fit_tool.profile.profile_type import (
    FileType, Sport, SubSport, Manufacturer, GarminProduct, Event, EventType,
)

from data.recorder import SessionRecorder
from data.metrics import compute_metrics


def _avg(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _split_laps(points) -> list[list]:
    """Deler opptaket i runder: én per steg i økta (segment_index).
    Uten steg-informasjon (GPX-løyper, eldre opptak) blir alt én runde."""
    laps: list[list] = []
    for point in points:
        if laps and laps[-1][-1].segment_index == point.segment_index:
            laps[-1].append(point)
        else:
            laps.append([point])
    return laps


def _find_pauses(points) -> list[tuple[int, int]]:
    """Indekspar (i-1, i) der veggklokka har gått > 2 s mer enn øktklokka.
    Appen tar ikke opp punkter under pause, så en pause ser ut som et hull
    mellom to punkter (veggtid 30 s, økttid 1 s) - eller som punkter der
    øktklokka står stille."""
    pauses = []
    for i in range(1, len(points)):
        prev, cur = points[i - 1], points[i]
        if (cur.timestamp - prev.timestamp) - (cur.elapsed_s - prev.elapsed_s) > 2:
            pauses.append((i - 1, i))
    return pauses


def _lap_kcal(lap_points, next_point) -> int:
    """Kalorier ≈ arbeid i kJ: effekt · tid over rundas punkter (pauser teller ikke)."""
    seq = list(lap_points) + ([next_point] if next_point is not None else [])
    joules = 0.0
    for a, b in zip(seq, seq[1:]):
        dt = b.elapsed_s - a.elapsed_s
        if dt > 0 and a.power_w is not None:
            joules += max(0, a.power_w) * dt
    return round(joules / 1000)


def _timer_event(event_type, ts_ms: int) -> EventMessage:
    ev = EventMessage()
    ev.event = Event.TIMER
    ev.event_type = event_type
    ev.timestamp = ts_ms
    return ev


def export_session_to_fit(
    recorder: SessionRecorder,
    output_path: str,
    workout_name: str = "Treningsøkt",
    ftp_watts: int | None = None,
    as_garmin: bool = False,
    serial_number: int | None = None,
):
    if not recorder.points:
        raise ValueError("Ingen treningsdata å eksportere")

    points = recorder.points
    start_ms = int(points[0].timestamp * 1000)
    end_ms = int(points[-1].timestamp * 1000)

    builder = FitFileBuilder(auto_define=True, min_string_size=50)

    file_id = FileIdMessage()
    file_id.type = FileType.ACTIVITY
    if as_garmin:
        manufacturer = Manufacturer.GARMIN.value
        product = GarminProduct.EDGE_840.value
    else:
        manufacturer = Manufacturer.DEVELOPMENT.value
        product = 0
    file_id.manufacturer = manufacturer
    file_id.product = product
    if as_garmin and serial_number:
        file_id.serial_number = serial_number
    file_id.time_created = start_ms
    builder.add(file_id)

    device_info = DeviceInfoMessage()
    device_info.timestamp = start_ms
    device_info.device_index = 0  # 0 = creator
    device_info.manufacturer = manufacturer
    device_info.product = product
    if as_garmin and serial_number:
        device_info.serial_number = serial_number
    device_info.software_version = 1.0
    builder.add(device_info)

    builder.add(_timer_event(EventType.START, start_ms))

    resume_at = {}  # indeks -> (stopp-ms, start-ms)
    for a, b in _find_pauses(points):
        # Klokka gikk videre i (økt-)tiden mellom punktene før/etter pausen:
        # pausen slutter så mye før neste punkt.
        run_s = max(0.0, points[b].elapsed_s - points[a].elapsed_s)
        resume_ms = int((points[b].timestamp - run_s) * 1000)
        stop_ms = int(points[a].timestamp * 1000)
        resume_at[b] = (stop_ms, max(stop_ms, resume_ms))

    for idx, point in enumerate(points):
        if idx in resume_at:
            builder.add(_timer_event(EventType.STOP_ALL, resume_at[idx][0]))
            builder.add(_timer_event(EventType.START, resume_at[idx][1]))
        record = RecordMessage()
        record.timestamp = int(point.timestamp * 1000)
        if point.power_w is not None:
            record.power = max(0, point.power_w)
        if point.cadence_rpm is not None:
            record.cadence = min(254, max(0, round(point.cadence_rpm)))
        if point.heart_rate_bpm is not None:
            record.heart_rate = point.heart_rate_bpm
        if point.distance_m is not None:
            record.distance = point.distance_m
        if point.speed_kmh is not None:
            record.speed = point.speed_kmh / 3.6  # FIT forventer m/s
        if point.lat is not None and point.lon is not None:
            record.position_lat = point.lat
            record.position_long = point.lon
        if point.altitude_m is not None:
            record.altitude = point.altitude_m
        builder.add(record)

    builder.add(_timer_event(EventType.STOP_ALL, end_ms))

    # Øktklokka (elapsed_s) står stille under pause; veggklokka gjør ikke det.
    timer_s = max(1.0, points[-1].elapsed_s)
    wall_s = max(timer_s, points[-1].timestamp - points[0].timestamp)
    total_distance_m = next(
        (p.distance_m for p in reversed(points) if p.distance_m is not None), None
    )
    metrics = compute_metrics(points, ftp_watts)

    laps = _split_laps(points)
    for i, lap_points in enumerate(laps):
        is_last = i == len(laps) - 1
        lap_start = lap_points[0]
        # Runden varer til neste runde starter (siste: til siste punkt)
        lap_end = lap_points[-1] if is_last else laps[i + 1][0]
        lap = LapMessage()
        lap.message_index = i
        lap.timestamp = int(lap_end.timestamp * 1000)
        lap.start_time = int(lap_start.timestamp * 1000)
        lap_timer = max(1.0, lap_end.elapsed_s - lap_start.elapsed_s)
        lap.total_timer_time = lap_timer
        lap.total_elapsed_time = max(lap_timer, lap_end.timestamp - lap_start.timestamp)
        powers = [p.power_w for p in lap_points if p.power_w is not None]
        if powers:
            lap.avg_power = round(sum(powers) / len(powers))
            lap.max_power = max(0, max(powers))
        hrs = [p.heart_rate_bpm for p in lap_points if p.heart_rate_bpm is not None]
        if hrs:
            lap.avg_heart_rate = round(sum(hrs) / len(hrs))
            lap.max_heart_rate = max(hrs)
        cadence = _avg(p.cadence_rpm for p in lap_points)
        if cadence is not None:
            lap.avg_cadence = min(254, round(cadence))
        if lap_start.distance_m is not None and lap_end.distance_m is not None:
            lap.total_distance = max(0.0, lap_end.distance_m - lap_start.distance_m)
        lap.total_calories = _lap_kcal(lap_points, None if is_last else laps[i + 1][0])
        lap.sport = Sport.CYCLING
        builder.add(lap)

    session = SessionMessage()
    session.timestamp = end_ms
    session.start_time = start_ms
    session.total_elapsed_time = wall_s
    session.total_timer_time = timer_s
    session.sport = Sport.CYCLING
    # Med virtuell posisjon (løype på kart) blir økta en «virtuell tur», som
    # Strava/Garmin viser på kartet uten å blande den med ekte segmenter.
    has_gps = any(p.lat is not None for p in points)
    session.sub_sport = SubSport.VIRTUAL_ACTIVITY if has_gps else SubSport.INDOOR_CYCLING
    session.first_lap_index = 0
    session.num_laps = len(laps)
    session.avg_power = round(recorder.average_power)
    session.max_power = max(0, recorder.max_power)
    if recorder.average_heart_rate:
        session.avg_heart_rate = round(recorder.average_heart_rate)
        session.max_heart_rate = recorder.max_heart_rate
    if recorder.average_cadence:
        session.avg_cadence = min(254, round(recorder.average_cadence))
    if total_distance_m is not None:
        session.total_distance = total_distance_m
    session.total_calories = round(metrics.work_kj)
    session.total_work = round(metrics.work_kj * 1000)  # joule
    if metrics.normalized_power:
        session.normalized_power = metrics.normalized_power
    if ftp_watts:
        session.threshold_power = ftp_watts
    if metrics.intensity_factor is not None:
        session.intensity_factor = round(metrics.intensity_factor, 3)
        session.training_stress_score = round(metrics.tss, 1)
    builder.add(session)

    activity = ActivityMessage()
    activity.timestamp = end_ms
    activity.total_timer_time = timer_s
    activity.num_sessions = 1
    builder.add(activity)

    fit_file = builder.build()
    fit_file.to_file(output_path)
    return output_path


# ---------------------------------------------------------------------------
# Lesing (brukes til å etterfylle sonetider for eldre økter)
# ---------------------------------------------------------------------------

FIT_PAUSE_GAP_S = 5.0  # hull mellom record-meldinger større enn dette = pause


@dataclass
class FitPowerPoint:
    elapsed_s: float
    power_w: int | None


def read_power_points_from_fit(path: str) -> list[FitPowerPoint]:
    """Leser effekt fra record-meldingene i en .fit-fil og lager punkter
    med økttid (elapsed_s), slik at data.metrics.zone_times kan brukes.

    Pauser: appen tar ikke opp punkter under pause, og andre enheter har
    ofte auto-pause - et hull på mer enn FIT_PAUSE_GAP_S sekunder mellom to
    punkter regnes derfor som pause (klokka går 1 s videre, ikke hele
    hullet). Kaster unntak hvis filen ikke kan leses; kalleren håndterer det.
    Leser bare - filen endres aldri."""
    from fit_tool.fit_file import FitFile

    fit = FitFile.from_file(path)
    samples = []
    for rec in fit.records:
        msg = rec.message
        if isinstance(msg, RecordMessage) and msg.timestamp is not None:
            samples.append((msg.timestamp, msg.power))
    samples.sort(key=lambda s: s[0])
    points: list[FitPowerPoint] = []
    elapsed = 0.0
    prev_ts = None
    for ts, power in samples:
        if prev_ts is not None:
            dt = (ts - prev_ts) / 1000.0  # fit-tool gir tidsstempler i ms
            if dt > FIT_PAUSE_GAP_S:
                elapsed += 1.0
            elif dt > 0:
                elapsed += dt
        prev_ts = ts
        points.append(FitPowerPoint(elapsed_s=elapsed, power_w=int(power) if power is not None else None))
    return points
