"""
Kjører en Workout i sanntid: regner ut målt effekt hvert sekund basert
på brukerens FTP, sender ERG-kommando til trainer, og varsler UI/recorder.
"""
import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Callable, Optional

from connectivity.ble_client import TrainerBLEClient
from workout.parser import Workout

logger = logging.getLogger(__name__)

# Fri modus (ERG av, eller FreeRide-steg som i FTP-testen): traineren settes
# i simuleringsmodus med fast helning, slik Zwift gjør det. Uten dette får
# mange ruller ingen kommando og står uten motstand. Kommandoen gjentas
# jevnlig fordi enkelte trainere slipper motstanden uten nye kommandoer.
FREE_MODE_GRADE_PERCENT = 1.0
FREE_MODE_REFRESH_S = 2.0
FREE_MODE_CRR = 0.004

# Effekt som sendes til traineren mens en økt er satt på pause (lett
# motstand slik at man kan trille/hvile uten å "stå i veggen").
PAUSE_POWER_W = 40

# Etter pause trappes motstanden gradvis opp til måleffekten over noen
# sekunder, så du rekker å få opp kadensen før full motstand slår inn.
RESUME_RAMP_S = 5.0

# Intensitet (prosent av planlagt effekt) kan justeres innenfor disse grensene.
MIN_INTENSITY = 0.50
MAX_INTENSITY = 1.50

# Pulsstyring: effekten justeres sakte for å holde en målpuls. Pulsen
# reagerer tregt (30-90 s), derfor små steg med lange mellomrom.
HR_ADJUST_INTERVAL_S = 15.0
HR_GAIN_W_PER_BPM = 0.5
HR_MAX_STEP_W = 5
HR_DEADBAND_BPM = 2
HR_MIN_FTP_FRACTION = 0.30
HR_MAX_FTP_FRACTION = 1.00

# Tekstmeldinger fra .zwo (textevent) vises så lenge etter tidspunktet sitt.
MESSAGE_SHOW_S = 10


@dataclass
class EngineTick:
    elapsed_s: float
    target_power_w: int
    total_duration_s: int
    finished: bool
    segment_index: int
    segment_count: int
    segment_start_s: float
    segment_duration_s: float
    segment_elapsed_s: float
    segment_remaining_s: float
    erg_enabled: bool
    free_ride: bool
    power_offset_w: int
    distance_m: float
    paused: bool = False
    intensity_percent: int = 100
    next_power_w: Optional[int] = None      # None = ingen neste steg, eller fri kjøring
    next_duration_s: int = 0                # 0 = ingen neste steg
    next_free_ride: bool = False
    cadence_target: Optional[int] = None
    message: str = ""
    hr_target_bpm: Optional[int] = None     # satt når pulsstyring er aktiv
    trainer_ready: bool = True              # False mens BLE-forbindelsen er nede


class WorkoutEngine:
    def __init__(
        self,
        ble_client: TrainerBLEClient,
        workout: Workout,
        ftp_watts: int,
        on_tick: Callable[[EngineTick], None],
        get_speed_kmh: Optional[Callable[[], Optional[float]]] = None,
        update_interval_s: float = 1.0,
        erg_enabled: bool = True,
        free_mode_grade_percent: float = FREE_MODE_GRADE_PERCENT,
        get_heart_rate: Optional[Callable[[], Optional[int]]] = None,
    ):
        self._ble = ble_client
        self._workout = workout
        self._ftp = ftp_watts
        self._on_tick = on_tick
        self._get_speed = get_speed_kmh
        self._update_interval = update_interval_s

        self._elapsed_s = 0.0
        self._distance_m = 0.0
        self._paused = False
        self._pause_pending = False
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._last_sent_power: Optional[int] = None
        self._erg_enabled = erg_enabled
        self._free_mode_grade = free_mode_grade_percent
        self._free_mode_active = False
        self._last_free_mode_send = 0.0
        self._power_offset_w = 0
        self._intensity = 1.0
        self._ramp_pending = False
        self._ramp_start: Optional[float] = None
        self._get_hr = get_heart_rate
        self._hr_target: Optional[int] = None
        self._hr_power_w: Optional[int] = None
        self._last_hr_adjust = 0.0

    def adjust_intensity(self, delta_percent: int):
        """Skalerer hele økta opp/ned i prosent av planlagt effekt (f.eks.
        -5 % på en tung dag). Gjelder resten av økta."""
        self._intensity = min(MAX_INTENSITY, max(MIN_INTENSITY, self._intensity + delta_percent / 100))
        self._last_sent_power = None

    def set_hr_target(self, bpm: Optional[int]):
        """Slår pulsstyring på (bpm) eller av (None). Når på: i stedet for
        øktas wattmål justeres effekten sakte for å holde målpulsen.
        Gjelder bare i ERG-modus og ikke i FreeRide-steg."""
        if bpm != self._hr_target and bpm is None:
            self._hr_power_w = None
        self._hr_target = bpm
        self._last_sent_power = None

    def _hr_controlled_watts(self, now: float, plan_watts: int) -> int:
        lo = round(HR_MIN_FTP_FRACTION * self._ftp)
        hi = round(HR_MAX_FTP_FRACTION * self._ftp)
        if self._hr_power_w is None:
            start = plan_watts if plan_watts > 0 else round(0.5 * self._ftp)
            self._hr_power_w = min(hi, max(lo, start))
            self._last_hr_adjust = now
        elif not self._paused and now - self._last_hr_adjust >= HR_ADJUST_INTERVAL_S:
            self._last_hr_adjust = now
            hr = self._get_hr() if self._get_hr else None
            if hr:
                error = self._hr_target - hr
                if abs(error) > HR_DEADBAND_BPM:
                    step = round(error * HR_GAIN_W_PER_BPM)
                    step = min(HR_MAX_STEP_W, max(-HR_MAX_STEP_W, step))
                    self._hr_power_w = min(hi, max(lo, self._hr_power_w + step))
        return self._hr_power_w

    async def _send(self, func, *args) -> bool:
        """Sender en kommando til traineren. En feil (typisk BLE-brudd)
        skal aldri stoppe økt-løkka - klokka og opptaket går videre, og
        kommandoen sendes på nytt ved neste tick."""
        try:
            await func(*args)
            return True
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"Kunne ikke sende kommando til trainer ({func.__name__}): {e}")
            return False

    def adjust_power_offset(self, delta_watts: int):
        """Justerer måleffekten manuelt opp/ned med et fast antall watt,
        på toppen av det økten selv sier (nyttig når en økt føles for
        tung/lett en gitt dag). Justeringen gjelder resten av økten til
        den evt. endres igjen, og nullstilles ved neste økt-start."""
        self._power_offset_w += delta_watts
        # Nullstill sist sendte verdi slik at endringen sendes til
        # trainer umiddelbart i neste tick, ikke først når profilen
        # naturlig endrer seg.
        self._last_sent_power = None

    def set_erg_enabled(self, enabled: bool):
        """Slår ERG-styring av/på mens økten kjører. Når av: traineren
        beholder bare sin nåværende motstand - nyttig for fri kjøring
        (oppvarming, testing) uten automatisk regulering."""
        self._erg_enabled = enabled
        if not enabled:
            # Nullstill slik at neste gang ERG slås på igjen, sendes
            # oppdatert måleffekt umiddelbart i stedet for å vente på endring.
            self._last_sent_power = None

    def skip_to_next_segment(self):
        """Hopper rett til starten av neste steg i økten - nyttig hvis et
        intervall/steg føles unødvendig en gitt dag. Hopper man forbi
        siste steg, avsluttes økten naturlig på neste tick (samme som om
        den var fullført på vanlig vis)."""
        seg_index = self._workout.segment_index_at(self._elapsed_s)
        if not self._workout.segments:
            return
        segment = self._workout.segments[seg_index]
        self._elapsed_s = segment.start_s + segment.duration_s
        # Nullstill slik at ny måleffekt for neste steg sendes umiddelbart,
        # ikke først når den naturlig ville endret seg.
        self._last_sent_power = None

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

    def pause(self):
        """Stopper klokka og distansen, og setter lett motstand på
        traineren (kun i ERG-modus) mens pausen varer."""
        if self._paused:
            return
        self._paused = True
        self._pause_pending = True

    def resume(self):
        if not self._paused:
            return
        self._paused = False
        self._pause_pending = False
        # Måleffekten sendes på nytt, trappet opp over RESUME_RAMP_S
        self._last_sent_power = None
        self._ramp_pending = True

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
        await self._send(self._ble.stop)

    async def _run_loop(self):
        total_duration = self._workout.total_duration_s
        last_time = time.monotonic()

        try:
            while self._running:
                now = time.monotonic()
                dt = now - last_time
                last_time = now

                if not self._paused:
                    self._elapsed_s += dt
                    if self._get_speed:
                        speed_kmh = self._get_speed() or 0.0
                        self._distance_m += (speed_kmh / 3.6) * dt

                power_fraction = self._workout.target_power_fraction_at(self._elapsed_s)
                plan_watts = max(
                    0, round(power_fraction * self._ftp * self._intensity) + self._power_offset_w
                )

                seg_index = self._workout.segment_index_at(self._elapsed_s)
                segment = self._workout.segments[seg_index] if self._workout.segments else None
                is_free_ride = segment.is_free_ride if segment else False

                hr_mode = self._hr_target is not None and self._erg_enabled and not is_free_ride
                target_watts = self._hr_controlled_watts(now, plan_watts) if hr_mode else plan_watts

                # Under et BLE-brudd sendes ingenting. Alt nullstilles slik at
                # gjeldende mål (eller pause/fri modus) sendes på nytt straks
                # traineren er klar igjen etter automatisk reconnect.
                ready = getattr(self._ble, "is_ready", True)
                if not ready:
                    self._last_sent_power = None
                    self._free_mode_active = False
                    self._pause_pending = self._paused

                if ready and self._paused and self._pause_pending and self._erg_enabled:
                    if await self._send(self._ble.set_target_power, PAUSE_POWER_W):
                        self._pause_pending = False

                # Fri modus: send helning (simuleringsmodus) ved start og gjenta jevnlig.
                free_mode = (not self._erg_enabled) or is_free_ride
                if ready and free_mode and not self._paused:
                    if (
                        not self._free_mode_active
                        or now - self._last_free_mode_send >= FREE_MODE_REFRESH_S
                    ):
                        if not self._free_mode_active:
                            logger.info(
                                f"Fri modus på (ERG av eller FreeRide): sender simulering "
                                f"{self._free_mode_grade:.1f} % helning til trainer"
                            )
                        self._last_free_mode_send = now
                        if await self._send(self._ble.set_grade, self._free_mode_grade, FREE_MODE_CRR):
                            self._free_mode_active = True
                    # Slik at ERG-målet sendes på nytt når vi går tilbake til ERG
                    self._last_sent_power = None
                    self._ramp_pending = False
                    self._ramp_start = None
                elif ready and self._free_mode_active and not free_mode:
                    logger.info("Fri modus av: går tilbake til ERG-styring")
                    self._free_mode_active = False
                    self._last_sent_power = None

                # Send kun ERG-kommando når: ERG-modus er aktiv, segmentet ikke
                # er FreeRide, økta ikke står på pause, og verdien faktisk endres.
                if ready and self._erg_enabled and not is_free_ride and not self._paused:
                    send_watts = target_watts
                    if self._ramp_pending:
                        self._ramp_pending = False
                        self._ramp_start = now
                    if self._ramp_start is not None:
                        progress = (now - self._ramp_start) / RESUME_RAMP_S
                        if progress >= 1.0 or target_watts <= PAUSE_POWER_W:
                            self._ramp_start = None
                        else:
                            send_watts = round(
                                PAUSE_POWER_W + (target_watts - PAUSE_POWER_W) * progress
                            )
                    if send_watts != self._last_sent_power:
                        if await self._send(self._ble.set_target_power, send_watts):
                            self._last_sent_power = send_watts

                finished = self._elapsed_s >= total_duration

                if segment:
                    segment_elapsed = max(0.0, self._elapsed_s - segment.start_s)
                    segment_remaining = max(0.0, segment.duration_s - segment_elapsed)
                else:
                    segment_elapsed = 0.0
                    segment_remaining = 0.0

                next_seg = (
                    self._workout.segments[seg_index + 1]
                    if segment and seg_index + 1 < len(self._workout.segments) else None
                )
                if next_seg and not next_seg.is_free_ride:
                    next_power = max(
                        0, round(next_seg.power_low * self._ftp * self._intensity) + self._power_offset_w
                    )
                else:
                    next_power = None

                tick = (
                    EngineTick(
                        elapsed_s=self._elapsed_s,
                        target_power_w=target_watts,
                        total_duration_s=total_duration,
                        finished=finished,
                        segment_index=seg_index,
                        segment_count=len(self._workout.segments),
                        segment_start_s=segment.start_s if segment else 0,
                        segment_duration_s=segment.duration_s if segment else 0,
                        segment_elapsed_s=segment_elapsed,
                        segment_remaining_s=segment_remaining,
                        erg_enabled=self._erg_enabled,
                        free_ride=is_free_ride,
                        power_offset_w=self._power_offset_w,
                        distance_m=self._distance_m,
                        paused=self._paused,
                        intensity_percent=round(self._intensity * 100),
                        next_power_w=next_power,
                        next_duration_s=next_seg.duration_s if next_seg else 0,
                        next_free_ride=bool(next_seg and next_seg.is_free_ride),
                        cadence_target=segment.cadence if segment else None,
                        message=self._workout.message_at(self._elapsed_s, MESSAGE_SHOW_S),
                        hr_target_bpm=self._hr_target if hr_mode else None,
                        trainer_ready=bool(ready),
                    )
                )
                # En feil i UI-oppdateringen skal ikke stoppe klokka/styringen.
                try:
                    self._on_tick(tick)
                except Exception:
                    logger.exception("Feil i tick-mottaker (økta fortsetter)")

                if finished:
                    self._running = False
                    await self._send(self._ble.stop)
                    break

                await asyncio.sleep(self._update_interval)

        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Feil i workout-loop")
