"""
Lokalt treningsøkt-bibliotek lagret som SQLite (library.db, ved siden av
main.py). Holder både innebygde programmer (terskel/VO2maks/utholdenhet/
anaerob) og økter du selv importerer fra .zwo-filer, i samme tabell -
skilt på kolonnen 'source'.

Selve XML-en (.zwo-innholdet) lagres rått i databasen, slik at vi kan
re-parse med eksisterende parser uten å holde styr på separate filstier.
"""
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from config.app_paths import get_data_dir
from workout.parser import parse_zwo_file

DB_PATH = os.path.join(get_data_dir(), "library.db")

VALID_CATEGORIES = ("terskel", "vo2maks", "utholdenhet", "anaerob", "restitusjon", "test", "egen")


@dataclass
class WorkoutRecord:
    id: int
    name: str
    category: str
    duration_s: int
    description: str
    source: str  # "innebygd" eller "importert"
    zwo_content: str
    imported_at: str


def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS workouts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            duration_s INTEGER NOT NULL,
            description TEXT,
            source TEXT NOT NULL,
            zwo_content TEXT NOT NULL,
            imported_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            total_weeks INTEGER NOT NULL,
            source TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS plan_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_id INTEGER NOT NULL,
            week_number INTEGER NOT NULL,
            day_of_week INTEGER NOT NULL,
            workout_id INTEGER,
            note TEXT,
            completed INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(plan_id) REFERENCES plans(id),
            FOREIGN KEY(workout_id) REFERENCES workouts(id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            session_name TEXT NOT NULL,
            session_type TEXT NOT NULL,
            duration_s INTEGER NOT NULL,
            avg_power_w REAL,
            max_power_w INTEGER,
            avg_heart_rate REAL,
            avg_cadence REAL,
            ftp_at_time INTEGER NOT NULL,
            is_ftp_test INTEGER NOT NULL DEFAULT 0,
            computed_ftp INTEGER,
            fit_file_path TEXT
        )
        """
    )
    _migrate_plan_columns(conn)
    conn.commit()
    return conn


# Kolonner lagt til etter første versjon. Legges til med ALTER TABLE på
# eksisterende databaser, slik at gamle planer og fremdrift beholdes.
_PLAN_SESSION_EXTRA_COLUMNS = {
    "sport": "TEXT NOT NULL DEFAULT 'sykkel'",   # sykkel/løp/svøm/styrke/annet
    "title": "TEXT",                              # tittel for økter uten .zwo
    "duration_min": "INTEGER",                    # planlagt varighet uten .zwo
    "details": "TEXT",                            # full beskrivelse (intervaller, pace osv.)
    "order_in_day": "INTEGER NOT NULL DEFAULT 0", # rekkefølge ved flere økter samme dag
    "steps_json": "TEXT",                         # strukturerte steg for Garmin-klokka (løp)
    "garmin_workout_id": "TEXT",                  # id i Garmin Connect når økta er sendt dit
    "garmin_date": "TEXT",                        # datoen økta ligger på i Garmin-kalenderen
}
_HISTORY_EXTRA_COLUMNS = {
    "normalized_power_w": "INTEGER",  # NP
    "intensity_factor": "REAL",       # IF = NP / FTP
    "tss": "REAL",                    # treningsbelastning
    "work_kj": "REAL",
    # Tid i intensitetssoner (sekunder, tremodell rel. FTP - se data/metrics.py).
    # NULL = ikke regnet ut (ingen effektdata, eller eldre økt ikke etterfylt).
    "zone_low_s": "INTEGER",
    "zone_mod_s": "INTEGER",
    "zone_high_s": "INTEGER",
    "rpe": "INTEGER",                 # opplevd anstrengelse 1-10, NULL = ikke satt
    "note": "TEXT",                   # kort notat om økta
}
_PLAN_EXTRA_COLUMNS = {
    "start_date": "TEXT",  # ISO-dato for mandag i uke 1, valgfri
}


def _migrate_plan_columns(conn: sqlite3.Connection) -> None:
    for table, columns in (
        ("plan_sessions", _PLAN_SESSION_EXTRA_COLUMNS),
        ("plans", _PLAN_EXTRA_COLUMNS),
        ("session_history", _HISTORY_EXTRA_COLUMNS),
    ):
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def add_workout(
    name: str,
    category: str,
    duration_s: int,
    description: str,
    source: str,
    zwo_content: str,
) -> int:
    conn = _get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO workouts (name, category, duration_s, description, source, zwo_content, imported_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                category,
                duration_s,
                description,
                source,
                zwo_content,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def list_workouts(category: Optional[str] = None) -> list[WorkoutRecord]:
    conn = _get_connection()
    try:
        if category and category != "alle":
            rows = conn.execute(
                "SELECT id, name, category, duration_s, description, source, zwo_content, imported_at "
                "FROM workouts WHERE category = ? ORDER BY name",
                (category,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, name, category, duration_s, description, source, zwo_content, imported_at "
                "FROM workouts ORDER BY category, name"
            ).fetchall()
        return [WorkoutRecord(*row) for row in rows]
    finally:
        conn.close()


def get_workout(workout_id: int) -> Optional[WorkoutRecord]:
    conn = _get_connection()
    try:
        row = conn.execute(
            "SELECT id, name, category, duration_s, description, source, zwo_content, imported_at "
            "FROM workouts WHERE id = ?",
            (workout_id,),
        ).fetchone()
        return WorkoutRecord(*row) if row else None
    finally:
        conn.close()


def delete_workout(workout_id: int) -> None:
    conn = _get_connection()
    try:
        conn.execute("DELETE FROM workouts WHERE id = ?", (workout_id,))
        conn.commit()
    finally:
        conn.close()


def workout_name_exists(name: str) -> bool:
    conn = _get_connection()
    try:
        row = conn.execute("SELECT 1 FROM workouts WHERE name = ? LIMIT 1", (name,)).fetchone()
        return row is not None
    finally:
        conn.close()


@dataclass
class PlanRecord:
    id: int
    name: str
    description: str
    total_weeks: int
    source: str
    start_date: Optional[str] = None  # ISO-dato (mandag i uke 1)


SPORTS = ("sykkel", "løp", "svøm", "styrke", "annet")


@dataclass
class PlanSessionRecord:
    id: int
    plan_id: int
    week_number: int
    day_of_week: int  # 0 = mandag ... 6 = søndag
    workout_id: Optional[int]
    workout_name: Optional[str]
    workout_duration_s: Optional[int]
    note: str
    completed: bool
    sport: str = "sykkel"
    title: Optional[str] = None
    duration_min: Optional[int] = None
    details: str = ""
    order_in_day: int = 0
    steps_json: Optional[str] = None
    garmin_workout_id: Optional[str] = None
    garmin_date: Optional[str] = None

    @property
    def display_title(self) -> str:
        return self.workout_name or self.title or self.sport.capitalize()

    @property
    def minutes(self) -> int:
        if self.workout_duration_s:
            return self.workout_duration_s // 60
        return self.duration_min or 0


def plan_name_exists(name: str) -> bool:
    conn = _get_connection()
    try:
        row = conn.execute("SELECT 1 FROM plans WHERE name = ? LIMIT 1", (name,)).fetchone()
        return row is not None
    finally:
        conn.close()


def create_plan(
    name: str, description: str, total_weeks: int, source: str = "innebygd",
    start_date: Optional[str] = None,
) -> int:
    conn = _get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO plans (name, description, total_weeks, source, start_date) VALUES (?, ?, ?, ?, ?)",
            (name, description, total_weeks, source, start_date),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def add_plan_session(
    plan_id: int, week_number: int, day_of_week: int, workout_id: Optional[int], note: str = "",
    sport: str = "sykkel", title: Optional[str] = None, duration_min: Optional[int] = None,
    details: str = "", order_in_day: int = 0, steps_json: Optional[str] = None,
) -> int:
    conn = _get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO plan_sessions (plan_id, week_number, day_of_week, workout_id, note, completed,
                                       sport, title, duration_min, details, order_in_day, steps_json)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
            """,
            (plan_id, week_number, day_of_week, workout_id, note,
             sport, title, duration_min, details, order_in_day, steps_json),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def list_plans() -> list[PlanRecord]:
    conn = _get_connection()
    try:
        rows = conn.execute(
            "SELECT id, name, description, total_weeks, source, start_date FROM plans ORDER BY name"
        ).fetchall()
        return [PlanRecord(*row) for row in rows]
    finally:
        conn.close()


def get_plan_sessions(plan_id: int, week_number: Optional[int] = None) -> list[PlanSessionRecord]:
    conn = _get_connection()
    try:
        query = """
            SELECT ps.id, ps.plan_id, ps.week_number, ps.day_of_week, ps.workout_id,
                   w.name, w.duration_s, ps.note, ps.completed,
                   ps.sport, ps.title, ps.duration_min, ps.details, ps.order_in_day, ps.steps_json,
                   ps.garmin_workout_id, ps.garmin_date
            FROM plan_sessions ps
            LEFT JOIN workouts w ON ps.workout_id = w.id
            WHERE ps.plan_id = ?
        """
        params: list = [plan_id]
        if week_number is not None:
            query += " AND ps.week_number = ?"
            params.append(week_number)
        query += " ORDER BY ps.week_number, ps.day_of_week, ps.order_in_day, ps.id"

        rows = conn.execute(query, params).fetchall()
        return [
            PlanSessionRecord(
                id=row[0],
                plan_id=row[1],
                week_number=row[2],
                day_of_week=row[3],
                workout_id=row[4],
                workout_name=row[5],
                workout_duration_s=row[6],
                note=row[7] or "",
                completed=bool(row[8]),
                sport=row[9] or "sykkel",
                title=row[10],
                duration_min=row[11],
                details=row[12] or "",
                order_in_day=row[13] or 0,
                steps_json=row[14],
                garmin_workout_id=row[15],
                garmin_date=row[16],
            )
            for row in rows
        ]
    finally:
        conn.close()


def set_session_completed(session_id: int, completed: bool) -> None:
    conn = _get_connection()
    try:
        conn.execute(
            "UPDATE plan_sessions SET completed = ? WHERE id = ?", (1 if completed else 0, session_id)
        )
        conn.commit()
    finally:
        conn.close()


def move_plan_session(session_id: int, day_of_week: int) -> None:
    """Flytter en økt til en annen dag i samme uke, sist i rekkefølgen den dagen."""
    conn = _get_connection()
    try:
        row = conn.execute(
            "SELECT plan_id, week_number FROM plan_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not row:
            return
        max_order = conn.execute(
            "SELECT COALESCE(MAX(order_in_day), -1) FROM plan_sessions "
            "WHERE plan_id = ? AND week_number = ? AND day_of_week = ? AND id != ?",
            (row[0], row[1], day_of_week, session_id),
        ).fetchone()[0]
        conn.execute(
            "UPDATE plan_sessions SET day_of_week = ?, order_in_day = ? WHERE id = ?",
            (day_of_week, max_order + 1, session_id),
        )
        conn.commit()
    finally:
        conn.close()


def set_session_garmin(session_id: int, garmin_workout_id: Optional[str], garmin_date: Optional[str]) -> None:
    conn = _get_connection()
    try:
        conn.execute(
            "UPDATE plan_sessions SET garmin_workout_id = ?, garmin_date = ? WHERE id = ?",
            (garmin_workout_id, garmin_date, session_id),
        )
        conn.commit()
    finally:
        conn.close()


def set_plan_start_date(plan_id: int, start_date: Optional[str]) -> None:
    conn = _get_connection()
    try:
        conn.execute("UPDATE plans SET start_date = ? WHERE id = ?", (start_date, plan_id))
        conn.commit()
    finally:
        conn.close()


def delete_plan(plan_id: int) -> None:
    """Sletter en plan og alle øktene i den. Selve treningsøktene i
    biblioteket (workouts) beholdes."""
    conn = _get_connection()
    try:
        conn.execute("DELETE FROM plan_sessions WHERE plan_id = ?", (plan_id,))
        conn.execute("DELETE FROM plans WHERE id = ?", (plan_id,))
        conn.commit()
    finally:
        conn.close()


def import_folder(folder_path: str, category: str = "egen") -> tuple[int, list[str]]:
    """Importerer alle .zwo-filer i en mappe (ikke undermapper) inn i
    biblioteket. Hopper over filer med navn som allerede finnes i
    databasen, for å unngå duplikater ved gjentatt import av samme mappe.

    Returnerer (antall faktisk importert, liste med feil-/hopp-meldinger).
    """
    imported = 0
    messages: list[str] = []

    try:
        filenames = sorted(os.listdir(folder_path))
    except OSError as e:
        return 0, [f"Kunne ikke lese mappen: {e}"]

    for filename in filenames:
        if not filename.lower().endswith(".zwo"):
            continue
        full_path = os.path.join(folder_path, filename)
        try:
            workout = parse_zwo_file(full_path)
            if workout_name_exists(workout.name):
                messages.append(f"{filename}: hoppet over (finnes allerede som '{workout.name}')")
                continue
            with open(full_path, "r", encoding="utf-8") as f:
                content = f.read()
            add_workout(
                name=workout.name,
                category=category,
                duration_s=workout.total_duration_s,
                description=workout.description or f"Importert fra {filename}",
                source="importert",
                zwo_content=content,
            )
            imported += 1
        except Exception as e:
            messages.append(f"{filename}: feil ved import - {e}")

    return imported, messages


@dataclass
class SessionHistoryRecord:
    id: int
    timestamp: str
    session_name: str
    session_type: str  # "strukturert" eller "gpx"
    duration_s: int
    avg_power_w: float
    max_power_w: int
    avg_heart_rate: float
    avg_cadence: float
    ftp_at_time: int
    is_ftp_test: bool
    computed_ftp: Optional[int]
    fit_file_path: str
    normalized_power_w: Optional[int] = None
    intensity_factor: Optional[float] = None
    tss: Optional[float] = None
    work_kj: Optional[float] = None
    zone_low_s: Optional[int] = None
    zone_mod_s: Optional[int] = None
    zone_high_s: Optional[int] = None
    rpe: Optional[int] = None
    note: Optional[str] = None

    @property
    def has_zones(self) -> bool:
        return None not in (self.zone_low_s, self.zone_mod_s, self.zone_high_s)


def add_session_history(
    session_name: str,
    session_type: str,
    duration_s: int,
    avg_power_w: float,
    max_power_w: int,
    avg_heart_rate: float,
    avg_cadence: float,
    ftp_at_time: int,
    is_ftp_test: bool,
    computed_ftp: Optional[int],
    fit_file_path: str,
    normalized_power_w: Optional[int] = None,
    intensity_factor: Optional[float] = None,
    tss: Optional[float] = None,
    work_kj: Optional[float] = None,
    timestamp: Optional[str] = None,
    zone_low_s: Optional[int] = None,
    zone_mod_s: Optional[int] = None,
    zone_high_s: Optional[int] = None,
) -> int:
    conn = _get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO session_history (
                timestamp, session_name, session_type, duration_s, avg_power_w,
                max_power_w, avg_heart_rate, avg_cadence, ftp_at_time,
                is_ftp_test, computed_ftp, fit_file_path,
                normalized_power_w, intensity_factor, tss, work_kj,
                zone_low_s, zone_mod_s, zone_high_s
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp or datetime.now(timezone.utc).isoformat(),
                session_name, session_type, duration_s, avg_power_w,
                max_power_w, avg_heart_rate, avg_cadence, ftp_at_time,
                1 if is_ftp_test else 0, computed_ftp, fit_file_path,
                normalized_power_w, intensity_factor, tss, work_kj,
                zone_low_s, zone_mod_s, zone_high_s,
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


_HISTORY_COLUMNS = (
    "id, timestamp, session_name, session_type, duration_s, avg_power_w, max_power_w, "
    "avg_heart_rate, avg_cadence, ftp_at_time, is_ftp_test, computed_ftp, fit_file_path, "
    "normalized_power_w, intensity_factor, tss, work_kj, zone_low_s, zone_mod_s, zone_high_s, rpe, note"
)


def _history_record(row) -> SessionHistoryRecord:
    return SessionHistoryRecord(
        id=row[0], timestamp=row[1], session_name=row[2], session_type=row[3],
        duration_s=row[4], avg_power_w=row[5] or 0.0, max_power_w=row[6] or 0,
        avg_heart_rate=row[7] or 0.0, avg_cadence=row[8] or 0.0,
        ftp_at_time=row[9], is_ftp_test=bool(row[10]), computed_ftp=row[11],
        fit_file_path=row[12] or "",
        normalized_power_w=row[13], intensity_factor=row[14], tss=row[15], work_kj=row[16],
        zone_low_s=row[17], zone_mod_s=row[18], zone_high_s=row[19], rpe=row[20], note=row[21],
    )


def list_session_history(limit: Optional[int] = None) -> list[SessionHistoryRecord]:
    conn = _get_connection()
    try:
        query = f"SELECT {_HISTORY_COLUMNS} FROM session_history ORDER BY timestamp"
        if limit:
            query += f" DESC LIMIT {int(limit)}"
        rows = conn.execute(query).fetchall()
        records = [_history_record(row) for row in rows]
        if limit:
            records.reverse()  # var DESC for a fa siste N, snu tilbake til kronologisk
        return records
    finally:
        conn.close()


def get_session_history(session_id: int) -> Optional[SessionHistoryRecord]:
    conn = _get_connection()
    try:
        row = conn.execute(
            f"SELECT {_HISTORY_COLUMNS} FROM session_history WHERE id = ?", (session_id,)
        ).fetchone()
        return _history_record(row) if row else None
    finally:
        conn.close()


_UNCHANGED = object()


def set_session_feedback(session_id: int, rpe=_UNCHANGED, note=_UNCHANGED) -> None:
    """Setter opplevd anstrengelse (RPE 1-10 eller None) og/eller notat på
    en økt. Felt som ikke oppgis, beholdes som de er."""
    sets, params = [], []
    if rpe is not _UNCHANGED:
        if rpe is not None:
            rpe = int(rpe)
            if not 1 <= rpe <= 10:
                raise ValueError("RPE må være mellom 1 og 10")
        sets.append("rpe = ?")
        params.append(rpe)
    if note is not _UNCHANGED:
        note = (note or "").strip() or None
        sets.append("note = ?")
        params.append(note)
    if not sets:
        return
    conn = _get_connection()
    try:
        conn.execute(f"UPDATE session_history SET {', '.join(sets)} WHERE id = ?", (*params, session_id))
        conn.commit()
    finally:
        conn.close()


def set_session_zones(session_id: int, low_s: int, mod_s: int, high_s: int) -> None:
    """Lagrer etterfylte sonetider. Overskriver bare rader som mangler soner,
    slik at verdier regnet ut ved lagring aldri byttes ut."""
    conn = _get_connection()
    try:
        conn.execute(
            "UPDATE session_history SET zone_low_s = ?, zone_mod_s = ?, zone_high_s = ? "
            "WHERE id = ? AND (zone_low_s IS NULL OR zone_mod_s IS NULL OR zone_high_s IS NULL)",
            (int(low_s), int(mod_s), int(high_s), session_id),
        )
        conn.commit()
    finally:
        conn.close()
