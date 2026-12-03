"""
Belastningstall for en økt, regnet ut fra opptaket:

* NP (normalisert effekt): 30 sekunders glidende snitt, opphøyd i fjerde,
  snitt, fjerderot. Vekter harde drag tyngre enn vanlig snitt.
* IF (intensitetsfaktor) = NP / FTP
* TSS (treningsbelastning) = timer * IF² * 100
* Arbeid i kJ

Opptaket har omtrent ett punkt per sekund. Punktene legges på et jevnt
1-sekunders rutenett (etter øktklokka, som står stille under pause) før
utregning, slik at ujevne mellomrom ikke forskyver tallene.
"""
from dataclasses import dataclass
from typing import Optional

NP_WINDOW_S = 30


@dataclass
class SessionMetrics:
    duration_s: int = 0
    normalized_power: Optional[int] = None
    intensity_factor: Optional[float] = None
    tss: Optional[float] = None
    work_kj: float = 0.0


def _power_per_second(points) -> list[float]:
    series: list[float] = []
    for p in points:
        second = int(p.elapsed_s)
        power = float(p.power_w or 0)
        while len(series) < second:          # fyll hull med forrige verdi
            series.append(series[-1] if series else power)
        if len(series) == second:
            series.append(power)
        else:
            series[second] = power
    return series


def normalized_power(points) -> Optional[int]:
    series = _power_per_second(points)
    if len(series) < NP_WINDOW_S:
        return None
    window_sum = sum(series[:NP_WINDOW_S])
    total = (window_sum / NP_WINDOW_S) ** 4
    count = 1
    for i in range(NP_WINDOW_S, len(series)):
        window_sum += series[i] - series[i - NP_WINDOW_S]
        total += (window_sum / NP_WINDOW_S) ** 4
        count += 1
    return round((total / count) ** 0.25)


def compute_metrics(points, ftp_watts: Optional[int]) -> SessionMetrics:
    if not points:
        return SessionMetrics()
    series = _power_per_second(points)
    m = SessionMetrics(duration_s=len(series), work_kj=sum(series) / 1000.0)
    m.normalized_power = normalized_power(points)
    if m.normalized_power and ftp_watts:
        m.intensity_factor = m.normalized_power / ftp_watts
        m.tss = (m.duration_s / 3600.0) * m.intensity_factor ** 2 * 100
    return m


# ---------------------------------------------------------------------------
# Intensitetssoner (tremodell) og hardøkt
#
# Effektbasert tremodell relativt til FTP på øktdagen (ftp_at_time):
#   * lav:      effekt <  75 % av FTP
#   * moderat:  75 % <= effekt <= 100 % av FTP
#   * høy:      effekt > 100 % av FTP
# Tiden er økttid: 1-sekunds effekt lagt på samme rutenett som NP (etter
# øktklokka, som står stille under pause), så pauser teller ikke. Sekunder
# uten effektmåling (utfall fra rulla) telles ikke i noen sone. Har økta
# ingen effektdata i det hele tatt, regnes ingen soner (None).
#
# Hardøkt: IF >= 0,85 ELLER minst 8 minutter i høy sone.
# ---------------------------------------------------------------------------

ZONE_LOW_MAX = 0.75     # under dette (andel av FTP) = lav
ZONE_HIGH_MIN = 1.00    # over dette = høy
HARD_IF_MIN = 0.85
HARD_HIGH_ZONE_MIN_S = 8 * 60


@dataclass
class ZoneTimes:
    low_s: int = 0
    mod_s: int = 0
    high_s: int = 0

    @property
    def total_s(self) -> int:
        return self.low_s + self.mod_s + self.high_s


def _optional_power_per_second(points) -> list[Optional[float]]:
    """Som _power_per_second, men sekunder uten effekt beholdes som None
    (hull mellom punkter fylles med forrige verdi, som for NP)."""
    series: list[Optional[float]] = []
    for p in points:
        second = int(p.elapsed_s)
        if second < 0:
            continue
        power = float(p.power_w) if p.power_w is not None else None
        while len(series) < second:
            series.append(series[-1] if series else power)
        if len(series) == second:
            series.append(power)
        else:
            series[second] = power
    return series


def zone_times(points, ftp: Optional[int]) -> Optional[ZoneTimes]:
    """Sekunder i lav/moderat/høy sone (se modellen over). points er
    opptakspunkter med elapsed_s og power_w (data.recorder.DataPoint eller
    tilsvarende). Returnerer None uten FTP eller uten effektdata."""
    if not points or not ftp or ftp <= 0:
        return None
    if not any(p.power_w is not None for p in points):
        return None
    low_limit = ZONE_LOW_MAX * ftp
    high_limit = ZONE_HIGH_MIN * ftp
    zones = ZoneTimes()
    for power in _optional_power_per_second(points):
        if power is None:
            continue
        if power < low_limit:
            zones.low_s += 1
        elif power > high_limit:
            zones.high_s += 1
        else:
            zones.mod_s += 1
    return zones


def is_hard_session(intensity_factor: Optional[float], zone_high_s: Optional[int]) -> Optional[bool]:
    """Hardøkt: IF >= 0,85 eller >= 8 min i høy sone. None når begge mangler."""
    if intensity_factor is None and zone_high_s is None:
        return None
    if intensity_factor is not None and intensity_factor >= HARD_IF_MIN:
        return True
    return bool(zone_high_s is not None and zone_high_s >= HARD_HIGH_ZONE_MIN_S)
