"""
Logger treningsdata sekund for sekund mens økten kjører, slik at den
kan eksporteres til .fit etterpå.

Krasjsikring: hvert punkt skrives også fortløpende til en journalfil
(én JSON-linje per punkt). Journalen slettes først når økta er trygt
lagret som .fit. Ligger det en journal igjen ved oppstart (krasj,
strømbrudd, appen ble lukket), kan økta gjenopprettes fra den.
"""
import json
import logging
import os
import time
from dataclasses import dataclass, field, asdict

logger = logging.getLogger(__name__)

JOURNAL_SUFFIX = ".opptak.jsonl"
_FSYNC_EVERY_S = 15


@dataclass
class DataPoint:
    timestamp: float  # unix time
    elapsed_s: float
    power_w: int | None
    target_power_w: int | None
    cadence_rpm: float | None
    heart_rate_bpm: int | None
    distance_m: float | None = None
    speed_kmh: float | None = None
    segment_index: int | None = None  # steg i økta - gir runder i .fit
    lat: float | None = None          # virtuell posisjon på løypa (GPX-modus)
    lon: float | None = None
    altitude_m: float | None = None


@dataclass
class SessionRecorder:
    points: list[DataPoint] = field(default_factory=list)
    _start_time: float | None = None
    journal_path: str | None = None
    _journal: object = None
    _last_fsync: float = 0.0

    def start(self, journal_dir: str | None = None, meta: dict | None = None):
        """Starter et nytt opptak. Med journal_dir skrives opptaket også
        fortløpende til disk. meta (navn, type, FTP) lagres først i
        journalen og brukes ved gjenoppretting."""
        self.close_journal()
        self._start_time = time.time()
        self.points = []
        self.journal_path = None
        if journal_dir:
            try:
                os.makedirs(journal_dir, exist_ok=True)
                name = time.strftime("%Y-%m-%d_%H%M%S") + JOURNAL_SUFFIX
                self.journal_path = os.path.join(journal_dir, name)
                self._journal = open(self.journal_path, "a", encoding="utf-8")
                header = {"meta": dict(meta or {}, start=self._start_time)}
                self._journal.write(json.dumps(header, ensure_ascii=False) + "\n")
                self._journal.flush()
            except OSError as e:
                logger.warning(f"Kunne ikke opprette opptaksjournal: {e}")
                self._journal = None
                self.journal_path = None

    def record(
        self,
        elapsed_s: float,
        power_w: int | None,
        target_power_w: int | None,
        cadence_rpm: float | None,
        heart_rate_bpm: int | None,
        distance_m: float | None = None,
        speed_kmh: float | None = None,
        segment_index: int | None = None,
        lat: float | None = None,
        lon: float | None = None,
        altitude_m: float | None = None,
    ):
        point = DataPoint(
            timestamp=time.time(),
            elapsed_s=elapsed_s,
            power_w=power_w,
            target_power_w=target_power_w,
            cadence_rpm=cadence_rpm,
            heart_rate_bpm=heart_rate_bpm,
            distance_m=distance_m,
            speed_kmh=speed_kmh,
            segment_index=segment_index,
            lat=lat,
            lon=lon,
            altitude_m=altitude_m,
        )
        self.points.append(point)
        if self._journal:
            try:
                self._journal.write(json.dumps(asdict(point)) + "\n")
                self._journal.flush()
                if point.timestamp - self._last_fsync >= _FSYNC_EVERY_S:
                    os.fsync(self._journal.fileno())
                    self._last_fsync = point.timestamp
            except (OSError, ValueError) as e:
                logger.warning(f"Kunne ikke skrive til opptaksjournal: {e}")
                self._journal = None

    def close_journal(self):
        if self._journal:
            try:
                self._journal.close()
            except OSError:
                pass
        self._journal = None

    def discard_journal(self):
        """Kalles når økta er trygt lagret - journalen trengs ikke lenger."""
        self.close_journal()
        if self.journal_path:
            try:
                os.remove(self.journal_path)
            except OSError:
                pass
        self.journal_path = None

    @property
    def average_power(self) -> float:
        valid = [p.power_w for p in self.points if p.power_w is not None]
        return sum(valid) / len(valid) if valid else 0.0

    @property
    def average_heart_rate(self) -> float:
        valid = [p.heart_rate_bpm for p in self.points if p.heart_rate_bpm is not None]
        return sum(valid) / len(valid) if valid else 0.0

    @property
    def max_heart_rate(self) -> int:
        valid = [p.heart_rate_bpm for p in self.points if p.heart_rate_bpm is not None]
        return max(valid) if valid else 0

    @property
    def max_power(self) -> int:
        valid = [p.power_w for p in self.points if p.power_w is not None]
        return max(valid) if valid else 0

    @property
    def average_cadence(self) -> float:
        valid = [p.cadence_rpm for p in self.points if p.cadence_rpm is not None]
        return sum(valid) / len(valid) if valid else 0.0

    def power_in_range(self, start_s: float, end_s: float) -> list[int]:
        """Effektverdier registrert innenfor et gitt tidsvindu (elapsed_s) -
        brukes til å regne ut snitteffekt for et spesifikt segment, f.eks.
        selve testdraget i en FTP-test, ikke hele økten."""
        return [
            p.power_w for p in self.points
            if start_s <= p.elapsed_s < end_s and p.power_w is not None
        ]


def find_journals(journal_dir: str, exclude: str | None = None) -> list[str]:
    """Journaler som ligger igjen etter økter som ikke ble lagret."""
    try:
        names = sorted(n for n in os.listdir(journal_dir) if n.endswith(JOURNAL_SUFFIX))
    except OSError:
        return []
    paths = [os.path.join(journal_dir, n) for n in names]
    return [p for p in paths if p != exclude]


def load_journal(path: str) -> tuple[dict, SessionRecorder]:
    """Leser en journal tilbake til (meta, opptak). Tåler en avkuttet
    siste linje (appen kan ha blitt drept midt i en skriving)."""
    meta: dict = {}
    recorder = SessionRecorder()
    known = set(DataPoint.__dataclass_fields__)
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            if "meta" in data:
                meta = data["meta"] or {}
                continue
            try:
                recorder.points.append(DataPoint(**{k: v for k, v in data.items() if k in known}))
            except TypeError:
                continue
    return meta, recorder
