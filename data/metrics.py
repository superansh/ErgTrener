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
