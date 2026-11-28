"""
Kjører en GPX-løype i sanntid: leser fart rapportert fra traineren,
regner ut hvor langt rytteren har beveget seg langs løypa, og sender
oppdatert helning til traineren fortløpende. Traineren selv simulerer
riktig treghet/motstand ut fra innstilt totalvekt (satt via
TrainerBLEClient.configure_rider() før økten starter).
"""
import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Callable, Optional

from connectivity.ble_client import TrainerBLEClient
from workout.gpx_parser import Route

logger = logging.getLogger(__name__)


@dataclass
class RouteTick:
    elapsed_s: float
    distance_m: float
    total_distance_m: float
    elevation_m: float
    grade_percent: float
    speed_kmh: float
    finished: bool
    paused: bool = False
    # Posisjon langs løypa er distance_m. Når rytteren har snudd går den
    # nedover igjen, mens ridden_m (syklet totalt) alltid øker.
    ridden_m: float = 0.0
    reversed: bool = False


class RouteEngine:
    def __init__(
        self,
        ble_client: TrainerBLEClient,
        route: Route,
        get_speed_kmh: Callable[[], Optional[float]],
        on_tick: Callable[[RouteTick], None],
        rolling_resistance: float = 0.004,
        update_interval_s: float = 1.0,
    ):
        self._ble = ble_client
        self._route = route
        self._get_speed = get_speed_kmh
        self._on_tick = on_tick
        self._rolling_resistance = rolling_resistance
        self._update_interval = update_interval_s

        self._distance_m = 0.0   # posisjon langs løypa
        self._ridden_m = 0.0     # syklet totalt (går aldri ned)
        self._direction = 1      # 1 = fremover, -1 = snudd
        self._has_turned = False
        self._elapsed_s = 0.0
        self._paused = False
        self._pause_pending = False
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._last_sent_grade: Optional[float] = None

    def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def is_reversed(self) -> bool:
        return self._direction < 0

    def turn_around(self):
        """Snur på stedet: videre kjøring går motsatt vei langs løypa, og
        helningen får motsatt fortegn (oppoverbakke blir nedoverbakke).
        Etter første snu avslutter ikke løypa av seg selv ved enden -
        man blir stående der til man snur igjen eller trykker Avslutt."""
        self._direction = -self._direction
        self._has_turned = True
        self._last_sent_grade = None

    def pause(self):
        """Stopper klokka/distansen og setter flat motstand (0 % helning)
        mens pausen varer."""
        if self._paused:
            return
        self._paused = True
        self._pause_pending = True

    def resume(self):
        if not self._paused:
            return
        self._paused = False
        self._pause_pending = False
        self._last_sent_grade = None  # send gjeldende helning på nytt

    async def stop(self):
        self._running = False
        task = self._task
        self._task = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _send_grade(self, grade: float) -> bool:
        try:
            await self._ble.set_grade(grade, self._rolling_resistance)
            return True
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"Kunne ikke sende helning til trainer: {e}")
            return False

    async def _run_loop(self):
        last_time = time.monotonic()

        try:
            while self._running:
                now = time.monotonic()
                dt = now - last_time
                last_time = now

                speed_kmh = self._get_speed() or 0.0
                total = self._route.total_distance_m
                if not self._paused:
                    step = speed_kmh / 3.6 * dt
                    before = self._distance_m
                    self._distance_m = max(0.0, min(total, before + self._direction * step))
                    self._ridden_m += abs(self._distance_m - before)
                    self._elapsed_s += dt

                finished = (not self._has_turned) and self._distance_m >= total

                # Ved en ende man ikke kan kjøre videre fra: flatt
                at_end = (self._direction > 0 and self._distance_m >= total) or (
                    self._direction < 0 and self._distance_m <= 0.0)
                if at_end and not finished:
                    grade = 0.0
                else:
                    grade = round(self._direction * self._route.grade_at_distance(self._distance_m), 1)
                if grade == 0.0:
                    grade = 0.0  # unngå -0.0
                elevation = self._route.elevation_at_distance(self._distance_m)

                # Under et BLE-brudd sendes ingenting; helningen sendes på nytt
                # straks traineren er klar igjen. En sendefeil stopper aldri løkka.
                ready = getattr(self._ble, "is_ready", True)
                if not ready:
                    self._last_sent_grade = None
                    self._pause_pending = self._paused

                if ready and self._paused and self._pause_pending:
                    if await self._send_grade(0.0):
                        self._pause_pending = False

                if ready and grade != self._last_sent_grade and not self._paused:
                    if await self._send_grade(grade):
                        self._last_sent_grade = grade

                tick = RouteTick(
                    elapsed_s=self._elapsed_s,
                    distance_m=self._distance_m,
                    total_distance_m=self._route.total_distance_m,
                    elevation_m=elevation,
                    grade_percent=grade,
                    speed_kmh=speed_kmh,
                    finished=finished,
                    paused=self._paused,
                    ridden_m=self._ridden_m,
                    reversed=self._direction < 0,
                )
                try:
                    self._on_tick(tick)
                except Exception:
                    logger.exception("Feil i tick-mottaker (løypa fortsetter)")

                if finished:
                    self._running = False
                    break

                await asyncio.sleep(self._update_interval)

        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Feil i route-loop")
