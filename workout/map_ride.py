"""
Posisjon langs en kartløype mens en STRUKTURERT økt kjører (Kart/3D-visning).

Bare visning: ERG-målet styres som vanlig av WorkoutEngine, og helningen
sendes aldri til traineren. Farten integreres fysisk fra effekt, totalvekt og
helningen der rytteren er på løypa (acceleration_ms2), så den har treghet
(totalvekt + hjul) som utendørs/Zwift: den bygges opp gradvis og det går
tregere opp bakkene. ERG påvirkes ikke. Ved løypeslutt fortsetter man fra
start igjen (runde).
"""
import math
from dataclasses import dataclass

from workout.gpx_parser import Route
from workout.speed_estimator import acceleration_ms2

MAX_STEP_S = 3.0   # større hopp i øktklokka (f.eks. «hopp over steg») telles som ett tick
TICK_S = 1.0
SUBSTEP_S = 0.25   # maks delsteg i fartsintegrasjonen


@dataclass
class MapRideState:
    distance_m: float     # posisjon langs løypa (0..lengde)
    ridden_m: float       # syklet totalt langs kartet
    lap: int              # 1 = første runde
    speed_kmh: float
    grade_percent: float
    elevation_m: float


class MapRide:
    def __init__(self, route: Route):
        self.route = route
        self.reset()

    def reset(self):
        self.distance_m = 0.0
        self.ridden_m = 0.0
        self.laps_done = 0
        self.speed_kmh = 0.0
        self._speed_ms = 0.0
        self._last_elapsed: float | None = None

    def advance(self, elapsed_s: float, power_w: float | None, total_weight_kg: float,
                paused: bool = False) -> MapRideState:
        """Kalles hvert tick med øktklokka (elapsed_s). Tiden som har gått
        regnes fra klokka, så pause (klokka står) gir null fremdrift."""
        dt = 0.0
        if self._last_elapsed is not None and not paused:
            delta = elapsed_s - self._last_elapsed
            if 0.0 <= delta <= MAX_STEP_S:
                dt = delta
            elif delta > MAX_STEP_S:
                dt = TICK_S
        self._last_elapsed = elapsed_s

        total = self.route.total_distance_m
        if dt > 0 and not paused:
            power = power_w or 0.0
            n = max(1, math.ceil(dt / SUBSTEP_S))
            h = dt / n
            for _ in range(n):
                grade = self.route.grade_at_distance(self.distance_m)
                a = acceleration_ms2(self._speed_ms, power, total_weight_kg, grade)
                self._speed_ms = max(0.0, self._speed_ms + a * h)
                step = self._speed_ms * h
                if step > 0 and total > 0:
                    self.ridden_m += step
                    self.distance_m += step
                    while self.distance_m >= total:
                        self.distance_m -= total
                        self.laps_done += 1
        self.speed_kmh = 0.0 if paused else self._speed_ms * 3.6
        return self.state()

    def state(self) -> MapRideState:
        return MapRideState(
            distance_m=self.distance_m,
            ridden_m=self.ridden_m,
            lap=self.laps_done + 1,
            speed_kmh=self.speed_kmh,
            grade_percent=self.route.grade_at_distance(self.distance_m),
            elevation_m=self.route.elevation_at_distance(self.distance_m),
        )
