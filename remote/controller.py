"""
Bro mellom mobil-webserveren og hovedvinduet. Alt kjører i samme tråd
(Qt + asyncio via qasync), så metodene kan kalle MainWindow direkte.

Holder seg til offentlige handlinger som også tastene i GUI bruker
(start/pause/stopp/hopp over/±watt/ERG), slik at mobil og Mac alltid
oppfører seg likt.
"""
import time
from typing import Any

from data import library_db
from workout.step_info import describe_step

DAY_NAMES = ["Man", "Tir", "Ons", "Tor", "Fre", "Lør", "Søn"]
MAX_ADJUST_W = 10


def _ok(message: str = "") -> dict:
    return {"ok": True, "message": message}


def _err(message: str) -> dict:
    return {"ok": False, "message": message}


class RemoteController:
    def __init__(self, window):
        self.w = window

    # ---------- tilstand ----------

    def _engine_running(self) -> bool:
        e = self.w.engine
        return bool(e and e.is_running)

    def _route_running(self) -> bool:
        e = self.w.route_engine
        return bool(e and e.is_running)

    def state(self) -> dict:
        w = self.w
        if self._engine_running():
            mode = "workout"
        elif self._route_running():
            mode = "route"
        else:
            mode = "idle"

        trainer_connected = bool(w.ble_client and w.ble_client.connected_name)
        data: dict[str, Any] = {
            "mode": mode,
            "trainer_connected": trainer_connected,
            "trainer_name": w.ble_client.connected_name if trainer_connected else None,
            "hr_connected": bool(w.hr_belt_connected),
            "power": w.latest_power,
            "cadence": round(w.latest_cadence) if w.latest_cadence is not None else None,
            "hr": w.latest_hr,
            "workout_loaded": w.workout.name if w.workout else None,
            "workout_loaded_min": (w.workout.total_duration_s // 60) if w.workout else None,
            "route_loaded": w.route.name if w.route else None,
            "ftp": w.ftp_input.value(),
            "notice": w.remote_notice(),
            "group": self._group_state(),
            # «Hvordan var økta?» etter at økta er stoppet og lagret
            "feedback": self._feedback_state() if mode == "idle" else None,
        }

        tick = w._last_engine_tick
        if mode == "workout" and tick is not None:
            data.update({
                "paused": bool(w.engine.is_paused),
                "name": w.workout.name if w.workout else "",
                "target": tick.target_power_w,
                "erg": tick.erg_enabled,
                "free_ride": tick.free_ride,
                "offset_w": tick.power_offset_w,
                "elapsed_s": round(tick.elapsed_s),
                "total_s": tick.total_duration_s,
                "remaining_s": max(0, round(tick.total_duration_s - tick.elapsed_s)),
                "step": tick.segment_index + 1,
                "step_count": tick.segment_count,
                "step_role": (describe_step(w.workout, tick.segment_index) if w.workout else ""),
                "step_elapsed_s": round(tick.segment_elapsed_s),
                "step_duration_s": round(tick.segment_duration_s),
                "step_remaining_s": round(tick.segment_remaining_s),
                "distance_km": round(tick.distance_m / 1000, 2),
                "speed_kmh": round(w._workout_speed_kmh(), 1),
            })
        rtick = w._last_route_tick
        if mode == "route" and rtick is not None:
            data.update({
                "paused": bool(w.route_engine.is_paused),
                "name": w.route.name if w.route else "",
                "elapsed_s": round(rtick.elapsed_s),
                "distance_km": round(rtick.ridden_m / 1000, 2),
                "position_km": round(rtick.distance_m / 1000, 2),
                "reversed": bool(rtick.reversed),
                "route_total_km": round(rtick.total_distance_m / 1000, 2),
                "grade": rtick.grade_percent,
                "speed_kmh": round(rtick.speed_kmh, 1),
                "elevation_m": round(rtick.elevation_m),
            })
        return data

    def _feedback_state(self):
        getter = getattr(self.w, "remote_feedback", None)
        try:
            return getter() if getter else None
        except Exception:
            return None

    # ---------- Sykle sammen ----------

    def _group(self):
        return getattr(self.w, "group", None)

    def _group_state(self) -> dict:
        g = self._group()
        return g.remote_state() if g is not None else {"active": False}

    def _others_3d(self, route) -> list[dict]:
        """De andre i gruppa på samme løype (bare i løypemodus)."""
        g = self._group()
        if g is None or route is None or route is not self.w.route:
            return []
        return [{k: o[k] for k in ("id", "name", "color", "distance_m", "reversed", "leader", "speed_kmh")}
                for o in g.others()]

    # ---------- 3D-visning ----------

    def _route_for_3d(self):
        """GPX-løypa i løypemodus, eller kartløypa når en strukturert økt
        vises i Kart/3D-visning (se MainWindow.route_for_3d)."""
        getter = getattr(self.w, "route_for_3d", None)
        return getter() if getter else self.w.route

    def route_3d(self) -> dict:
        """Løypa som lon/lat/høyde-punkter for 3D-siden."""
        route = self._route_for_3d()
        if not route or not route.points:
            return {"ok": True, "route": None}
        return {
            "ok": True,
            "route": {
                "id": f"{id(route)}-{route.revision}",
                "name": route.name,
                "total_m": route.total_distance_m,
                "gain_m": round(route.total_elevation_gain_m),
                "coords": [[round(p.lon, 6), round(p.lat, 6), round(p.elevation_m, 1)]
                           for p in route.points],
                "dist": [round(p.distance_m, 1) for p in route.points],
                "flat": [[round(a, 1), round(b, 1)] for a, b in route.flat_spans],
            },
        }

    def position_3d(self) -> dict:
        """Hentes av 3D-siden hvert sekund. Avstanden langs løypa er nok,
        siden siden selv har løypa og regner ut posisjon og retning."""
        w = self.w
        route = self._route_for_3d()
        route_id = f"{id(route)}-{route.revision}" if route else None

        # Strukturert økt som sykles langs en kartløype (Kart/3D-visning)
        map_pos = w.workout_map_position() if hasattr(w, "workout_map_position") else None
        if (map_pos is not None and not self._route_running()
                and route is not None and route is getattr(w, "workout_map_route", None)):
            etick = w._last_engine_tick
            return {
                "ok": True,
                "route_id": route_id,
                "running": True,
                "paused": bool(w.engine.is_paused),
                "distance_m": map_pos.distance_m,
                "reversed": False,
                "speed_kmh": round(map_pos.speed_kmh, 1),
                "grade": map_pos.grade_percent,
                "elevation_m": round(map_pos.elevation_m),
                "elapsed_s": round(etick.elapsed_s) if etick else 0,
                "power": w.latest_power,
                "cadence": round(w.latest_cadence) if w.latest_cadence is not None else None,
                "hr": w.latest_hr,
                "time": time.time(),
                "others": [],
            }

        tick = w._last_route_tick
        running = self._route_running()
        return {
            "others": self._others_3d(route),
            "ok": True,
            "route_id": route_id,
            "running": running,
            "paused": bool(running and w.route_engine.is_paused),
            "distance_m": tick.distance_m if (running and tick) else 0.0,
            "reversed": bool(running and tick and tick.reversed),
            "speed_kmh": round(tick.speed_kmh, 1) if (running and tick) else 0.0,
            "grade": tick.grade_percent if (running and tick) else None,
            "elevation_m": round(tick.elevation_m) if (running and tick) else None,
            "elapsed_s": round(tick.elapsed_s) if (running and tick) else 0,
            "power": w.latest_power,
            "cadence": round(w.latest_cadence) if w.latest_cadence is not None else None,
            "hr": w.latest_hr,
            "time": time.time(),
        }

    # ---------- lister ----------

    def workouts(self) -> list[dict]:
        return [
            {"id": r.id, "name": r.name, "category": r.category, "minutes": r.duration_s // 60}
            for r in library_db.list_workouts()
        ]

    def plans(self) -> list[dict]:
        """Neste ikke-fullførte økt i hver treningsplan."""
        out = []
        for plan in library_db.list_plans():
            nxt = next(
                (s for s in library_db.get_plan_sessions(plan.id)
                 if not s.completed and s.workout_id is not None),
                None,
            )
            if nxt:
                out.append({
                    "plan": plan.name,
                    "week": nxt.week_number,
                    "day": DAY_NAMES[nxt.day_of_week] if 0 <= nxt.day_of_week <= 6 else "",
                    "workout_id": nxt.workout_id,
                    "name": nxt.workout_name,
                    "minutes": (nxt.workout_duration_s or 0) // 60,
                    "note": nxt.note,
                })
        return out

    # ---------- kommandoer ----------

    def command(self, cmd: str, params: dict) -> dict:
        w = self.w
        try:
            if cmd == "start":
                return self._start()
            if cmd == "stop":
                if self._engine_running():
                    w._on_stop_clicked()
                    return _ok("Økt stoppet og lagret")
                if self._route_running():
                    w._on_stop_route_clicked()
                    return _ok("Løype stoppet og lagret")
                return _err("Ingen økt pågår")
            if cmd in ("pause", "resume"):
                return self._pause(resume=(cmd == "resume"))
            if cmd == "turn":
                if not self._route_running():
                    return _err("Ingen løype pågår")
                if getattr(w, "route_following", lambda: False)():
                    return _err("Lederen bestemmer retningen mens du holder følge")
                w._on_turn_route_clicked()
                return _ok("Snudd – kjører motsatt vei" if w.route_engine.is_reversed
                           else "Snudd – kjører fremover igjen")
            if cmd == "skip":
                if not self._engine_running():
                    return _err("Ingen strukturert økt pågår")
                w._on_skip_step_clicked()
                return _ok("Hoppet til neste steg")
            if cmd == "adjust":
                if not self._engine_running():
                    return _err("Ingen strukturert økt pågår")
                delta = int(params.get("delta", 0))
                if delta == 0 or abs(delta) > MAX_ADJUST_W:
                    return _err("Ugyldig justering")
                w._on_adjust_power_offset(delta)
                return _ok(f"{delta:+d} W")
            if cmd == "erg":
                if not self._engine_running():
                    return _err("Ingen strukturert økt pågår")
                w.erg_checkbox.setChecked(bool(params.get("enabled")))
                return _ok("ERG " + ("på" if params.get("enabled") else "av"))
            if cmd == "follow":
                g = self._group()
                if g is None or not g.active:
                    return _err("Du er ikke med i en gruppe")
                if g.is_leader:
                    return _err("Du er leder – de andre følger deg")
                g.set_hold(bool(params.get("enabled")))
                return _ok("Hold følge " + ("på" if g.hold else "av"))
            if cmd == "load":
                return self._load(int(params.get("workout_id")))
            if cmd == "rpe":
                return self._rpe(int(params.get("value")))
        except (TypeError, ValueError):
            return _err("Ugyldig forespørsel")
        return _err(f"Ukjent kommando: {cmd}")

    def _start(self) -> dict:
        w = self.w
        if self._engine_running() or self._route_running():
            return _err("En økt pågår allerede")
        if not w.ble_client:
            return _err("Rulla er ikke tilkoblet (koble til på datamaskinen først)")
        if w.current_ride_mode() == "route" and w.route and w.start_route_button.isEnabled():
            w._on_start_route_clicked()
            return _ok("Løype startet")
        if w.workout and w.start_button.isEnabled():
            w._on_start_clicked()
            return _ok("Økt startet")
        return _err("Last en økt først")

    def _pause(self, resume: bool) -> dict:
        w = self.w
        if self._engine_running():
            if resume == w.engine.is_paused:
                w._on_pause_clicked()
            return _ok("Fortsetter" if resume else "Pauset")
        if self._route_running():
            if resume == w.route_engine.is_paused:
                w._on_pause_route_clicked()
            return _ok("Fortsetter" if resume else "Pauset")
        return _err("Ingen økt pågår")

    def _load(self, workout_id: int) -> dict:
        w = self.w
        if self._engine_running() or self._route_running():
            return _err("Stopp pågående økt før du laster en ny")
        if library_db.get_workout(workout_id) is None:
            return _err("Fant ikke økten")
        w._load_workout_by_id(workout_id)
        if not w.workout:
            return _err("Kunne ikke laste økten")
        return _ok(f"Lastet: {w.workout.name}")

    def _rpe(self, value: int) -> dict:
        """Opplevd anstrengelse (1-10) på sist lagrede økt."""
        if not 1 <= value <= 10:
            return _err("Velg et tall fra 1 til 10")
        if self._engine_running() or self._route_running():
            return _err("Stopp økta først")
        setter = getattr(self.w, "set_session_rpe", None)
        if setter is None or not self.w.remote_feedback():
            return _err("Ingen nylig lagret økt")
        if not setter(value, from_remote=True):
            return _err("Kunne ikke lagre")
        return _ok(f"Anstrengelse {value} lagret")
