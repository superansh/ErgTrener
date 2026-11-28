"""
Gjenkjenner om en gjennomført økt inneholder et FTP-test-drag (et
FreeRide-segment lenge nok til å være selve testeffekten, ikke bare en
kort åpner), og beregner ny FTP fra faktisk registrert effekt i akkurat
det tidsvinduet - ikke hele økten.

Bruker Coggan-protokollens 95%-faktor (samme som forklart i selve
FTP-testøkten i biblioteket): ny FTP = 95% av snitteffekt i 20-minutters
testdraget.
"""
from workout.parser import Workout, WorkoutSegment
from data.recorder import SessionRecorder

MIN_TEST_SEGMENT_DURATION_S = 600  # 10 min - skiller testdraget fra en kort åpner
FTP_FACTOR = 0.95


def find_test_segment(workout: Workout) -> WorkoutSegment | None:
    """Finner det lengste FreeRide-segmentet i økten, hvis noe - antatt å
    være selve testdraget. Returnerer None hvis økten ikke har noe
    FreeRide-segment langt nok til å regnes som en reell test."""
    free_ride_segments = [s for s in workout.segments if s.is_free_ride]
    if not free_ride_segments:
        return None
    longest = max(free_ride_segments, key=lambda s: s.duration_s)
    if longest.duration_s < MIN_TEST_SEGMENT_DURATION_S:
        return None
    return longest


def compute_ftp_from_test(recorder: SessionRecorder, segment: WorkoutSegment) -> int | None:
    """Regner ut ny FTP fra faktisk registrert effekt i testdragets
    tidsvindu. Returnerer None hvis det ikke finnes noen effektdata i
    det vinduet (f.eks. hvis trainer ikke rapporterte effekt der)."""
    powers = recorder.power_in_range(segment.start_s, segment.start_s + segment.duration_s)
    if not powers:
        return None
    avg_power = sum(powers) / len(powers)
    return round(avg_power * FTP_FACTOR)
