"""
Beskriver hvilket steg i økta du er i, med ord: «Drag 2 av 4»,
«Pause før drag 3 av 4», «Oppvarming», «Nedtrapping».

Et DRAG er et flatt steg på minst 80 % av FTP som varer minst 30 sek,
eller et fri kjøring-steg på minst ett minutt (f.eks. testdrag). Det
gjør at både IntervalsT-blokker og drag skrevet som enkeltstående
SteadyState-steg telles likt. Alt annet er pause/rolig.
"""
from workout.parser import Workout, WorkoutSegment

WORK_MIN_FRACTION = 0.80
WORK_MIN_S = 30
FREE_RIDE_WORK_MIN_S = 60


def is_work(seg: WorkoutSegment) -> bool:
    if seg.is_free_ride:
        return seg.duration_s >= FREE_RIDE_WORK_MIN_S
    return (seg.duration_s >= WORK_MIN_S
            and abs(seg.power_high - seg.power_low) < 1e-6
            and seg.power_low >= WORK_MIN_FRACTION)


def describe_step(workout: Workout, index: int) -> str:
    """Kort tekst om steget med gitt index. Tom streng hvis ukjent."""
    segs = workout.segments
    if not segs or not 0 <= index < len(segs):
        return ""
    work_idx = [i for i, s in enumerate(segs) if is_work(s)]
    total = len(work_idx)
    seg = segs[index]
    if index in work_idx:
        n = work_idx.index(index) + 1
        return f"Drag {n} av {total}" if total > 1 else "Drag"
    before = [i for i in work_idx if i < index]
    after = [i for i in work_idx if i > index]
    if not before:
        if seg.power_high > seg.power_low and index == 0:
            return "Oppvarming"
        return "Oppvarming" if after else ""
    if not after:
        ramp_down = seg.power_high < seg.power_low
        return "Nedtrapping" if ramp_down or index == len(segs) - 1 else "Rolig etter dragene"
    nxt = work_idx.index(after[0]) + 1
    return f"Pause før drag {nxt} av {total}"
