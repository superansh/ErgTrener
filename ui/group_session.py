"""
Logikken bak «Sykle sammen» i hovedvinduet: kobler GroupClient (nett) til
løypa, RouteEngine (Hold følge) og visningene (side, panel, kart, 3D, mobil).

* Lederen deler løypa automatisk (ved oppstart av gruppa og når en ny løype
  lastes eller høydene rettes for broer).
* Deltakerne får løypa som w.route (uten å hente broer på nytt - høydene
  kommer fra lederen) og kan ikke laste egne løyper så lenge de er med.
* Hold følge: RouteEngine får et følgemål (lederens anslåtte posisjon).
* Start sammen: lederens «Start løype» gir 5 s nedtelling hos dem som holder
  følge og har rulla tilkoblet, og de starter på lederens posisjon.
"""
import asyncio
import logging
import time
from typing import Optional

from PyQt6.QtCore import QObject, QTimer

from config import app_settings
from connectivity import group_client as gc
from connectivity.group_client import GroupClient

logger = logging.getLogger(__name__)

COUNTDOWN_S = 5
NOTICE_S = 8.0
TOGETHER_M = 5.0      # vises som «samlet» innenfor dette


def _rid(route_id: Optional[str]) -> str:
    """Løypas identitet uten høydene (samme løype selv om broer rettes)."""
    return (route_id or "").split("-")[0]


class GroupSession(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.w = window
        settings = app_settings.load_settings()
        self.hold = bool(settings.group_hold)
        self.client: Optional[GroupClient] = None
        self.route_id: Optional[str] = None      # id på gruppeløypa (full, med høyde-hash)
        self._route_obj = None                   # Route-objektet som hører til route_id
        self._pending_route: Optional[dict] = None
        self._countdown_left = 0
        self._notice: tuple[str, float] | None = None
        self._start_pos: Optional[tuple[float, bool]] = None

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._countdown_tick)

    # ---------- tilstand ----------

    @property
    def active(self) -> bool:
        return self.client is not None

    @property
    def is_leader(self) -> bool:
        return bool(self.client and self.client.is_leader)

    @property
    def code(self) -> str:
        return self.client.code if self.client else ""

    def _route_running(self) -> bool:
        e = self.w.route_engine
        return bool(e and e.is_running)

    def _own_rid(self) -> str:
        """Gruppeløypas id hvis det er den som er lastet, ellers tom."""
        if self.route_id and self.w.route is not None and self.w.route is self._route_obj:
            return _rid(self.route_id)
        return ""

    def blocks_route_loading(self) -> bool:
        """Deltakere (ikke leder) kan ikke laste egen løype mens gruppa har en."""
        return self.active and not self.is_leader and self.route_id is not None

    def notice(self, text: str):
        logger.info(f"Gruppe: {text}")
        self._notice = (text, time.monotonic())
        try:
            self.w.set_remote_notice(text)
        except Exception:
            pass
        self.refresh()

    def _current_notice(self) -> str:
        if self._countdown_left > 0:
            leader = self.client.member(self.client.leader) if self.client else None
            who = leader["name"] if leader else "lederen"
            return f"Starter sammen med {who} om {self._countdown_left} …"
        if self._notice and time.monotonic() - self._notice[1] < NOTICE_S:
            return self._notice[0]
        return ""

    # ---------- lag / bli med / forlat ----------

    def _check_name(self, name: str) -> Optional[str]:
        if not name:
            return "Skriv inn et navn først – det er det de andre ser."
        return None

    def create(self, name: str):
        err = self._check_name(name)
        if err:
            self.w.group_page.show_join_error(err)
            return
        self._join(gc.generate_code(), name)

    def join(self, name: str, code: str):
        err = self._check_name(name)
        if err:
            self.w.group_page.show_join_error(err)
            return
        code = gc.normalize_code(code)
        if not gc.is_valid_code(code):
            self.w.group_page.show_join_error(
                f"Koden må være {gc.CODE_LEN} tegn (bokstaver og tall, uten O, I, L, 0 og 1).")
            return
        self._join(code, name)

    def _join(self, code: str, name: str):
        if self.client:
            return
        try:
            app_settings.save_option("group_name", name)
        except Exception:
            logger.exception("Kunne ikke lagre gruppenavn")
        from version import VERSION
        client = GroupClient(code, name, get_state=self.own_state, version=VERSION)
        client.on_roster = self._on_roster
        client.on_route = self._on_route
        client.on_event = self._on_event
        client.on_status = lambda _s: self.refresh()
        client.on_error = self._on_error
        self.client = client
        self.route_id = None
        self._route_obj = None
        self._pending_route = None
        client.start()
        self._timer.start()
        self.w.group_page.set_in_group(True, code)
        self.w.group_panel.setVisible(True)
        self.refresh()

    def leave(self):
        client = self.client
        if client is None:
            return
        self.client = None
        self._cancel_countdown()
        self._timer.stop()
        self.route_id = None
        self._route_obj = None
        self._pending_route = None
        self._notice = None
        asyncio.ensure_future(client.close())
        self.w.group_page.set_in_group(False)
        self.w.group_panel.setVisible(False)
        self.w.route_map_widget.set_others([])
        logger.info("Gruppe: forlot gruppa")

    async def close(self):
        """Ved avslutning av appen."""
        client = self.client
        self.client = None
        if client:
            await client.close()

    def set_hold(self, on: bool):
        self.hold = bool(on)
        try:
            app_settings.save_option("group_hold", self.hold)
        except Exception:
            logger.exception("Kunne ikke lagre Hold følge")
        self.w.group_page.set_hold(self.hold)
        self.w.group_panel.set_hold(self.hold)
        if not self.hold:
            self._cancel_countdown()
        self.refresh()

    # ---------- meldinger fra reléet ----------

    def _on_error(self, text: str):
        if self.client is None:
            return  # allerede ute av gruppa
        if self.client.fatal_error:
            # Kunne ikke bli med (full gruppe, ugyldig kode): tilbake til start
            fatal = self.client.fatal_error
            self.leave()
            self.w.group_page.show_join_error(fatal)
            return
        self.notice(text)

    def _on_roster(self):
        # Ny leder (eller vi lagde gruppa): del løypa vi har hvis den ikke er delt
        if self.is_leader and self.w.route is not None and self.w.route is not self._route_obj:
            self.share_route(self.w.route)
        self.refresh()

    def _on_route(self, msg: dict):
        if not self.client or msg.get("from") == self.client.cid:
            return
        if msg.get("id") and msg.get("id") == self.route_id:
            return  # samme løype som vi har
        if self._route_running() or self._workout_running():
            same = _rid(msg.get("id")) == _rid(self.route_id)
            if not same:
                self._pending_route = msg
                self.notice("Lederen har delt en ny løype – den lastes når du avslutter.")
            return  # samme løype med rettede høyder: behold den vi sykler på
        self._apply_route(msg)

    def _workout_running(self) -> bool:
        e = self.w.engine
        return bool(e and e.is_running)

    def _apply_route(self, msg: dict):
        try:
            route = gc.route_from_payload(msg)
        except Exception:
            logger.exception("Gruppe: ugyldig løype fra lederen")
            self.notice("Fikk en ugyldig løype fra lederen.")
            return
        self.route_id = msg.get("id") or ""
        self._route_obj = route
        self._pending_route = None
        self.w._use_route(route, fetch_structures=False)
        self.notice(f"Løype fra lederen: {route.name}")

    def _on_event(self, msg: dict):
        if not self.client or msg.get("from") != self.client.leader:
            return
        kind = msg.get("kind")
        if kind == "start":
            self._maybe_start_together()
        elif kind == "stop":
            self.notice("Lederen har avsluttet løypa.")

    # ---------- Start sammen ----------

    def _can_start_together(self) -> bool:
        w = self.w
        return (self.active and not self.is_leader and self.hold
                and self._own_rid() != "" and w.ble_client is not None
                and not self._route_running() and not self._workout_running()
                and not w._session_busy())

    def _maybe_start_together(self):
        if not self._can_start_together():
            if self.active and not self.is_leader:
                self.notice("Lederen har startet løypa.")
            return
        self._countdown_left = COUNTDOWN_S
        self._countdown_timer.start()
        self.refresh()

    def _cancel_countdown(self):
        self._countdown_left = 0
        self._countdown_timer.stop()

    def _countdown_tick(self):
        self._countdown_left -= 1
        if self._countdown_left > 0:
            self.refresh()
            return
        self._cancel_countdown()
        if not self._can_start_together():
            self.refresh()
            return
        target = self.follow_target()
        self._start_pos = (target[0], target[1]) if target else None
        self.w._on_start_route_clicked()
        self.refresh()

    def prepare_engine(self, engine):
        """Kalles når en løype startes: følgemål, ev. startposisjon, og
        lederen forteller de andre at det er start."""
        engine.set_follow_target(self.follow_target)
        if self._start_pos is not None:
            pos, rev = self._start_pos
            engine.set_start_position(pos, rev)
            self._start_pos = None
        if self.is_leader and self._own_rid():
            self.client.send_event("start", pos=0.0, rev=False)

    def on_turn(self, reversed_: bool, pos: float):
        if self.is_leader:
            self.client.send_event("turn", pos=float(pos), rev=bool(reversed_))

    def on_route_stopped(self):
        self._start_pos = None
        if self.is_leader:
            self.client.send_event("stop")
        if self._pending_route is not None and self.active:
            msg = self._pending_route
            QTimer.singleShot(500, lambda: self._apply_pending(msg))

    def _apply_pending(self, msg: dict):
        if self._pending_route is msg and not self._route_running():
            self._apply_route(msg)

    def on_route_tick(self, tick):
        if tick.follow_jumped:
            self.notice("Hoppet rett til lederen (dere var over 2 km fra hverandre).")

    # ---------- løypedeling (leder) ----------

    def share_route(self, route):
        if not self.client or route is None or not route.points:
            return
        payload = gc.route_payload(route)
        if payload["id"] == self.route_id and route is self._route_obj:
            return
        self.route_id = payload["id"]
        self._route_obj = route
        self.client.send_route(payload)
        logger.info(f"Gruppe: deler løype {route.name} ({len(payload['pts'])} punkter)")

    def on_route_loaded(self, route):
        """Kalles av hovedvinduet når en løype lastes (eller høydene rettes)."""
        if self.is_leader:
            self.share_route(route)

    # ---------- til motoren og reléet ----------

    def own_state(self) -> Optional[dict]:
        w = self.w
        tick = w._last_route_tick
        running = self._route_running() and tick is not None
        return {
            "pos": round(tick.distance_m, 1) if running else 0.0,
            "ridden": round(tick.ridden_m, 1) if running else 0.0,
            "rev": bool(running and tick.reversed),
            "spd": round(tick.speed_kmh, 2) if running and not tick.paused else 0.0,
            "pw": w.latest_power,
            "hr": w.latest_hr,
            "cad": round(w.latest_cadence) if w.latest_cadence is not None else None,
            "hold": bool(self.hold and not self.is_leader),
            "run": bool(running),
            "paused": bool(running and tick.paused),
            "rid": self._own_rid(),
        }

    def follow_target(self):
        """Følgemål for RouteEngine: (lederens posisjon nå, snudd, fart m/s)
        eller None (Hold følge av, man er leder, lederen kjører ikke ...)."""
        c = self.client
        if c is None or not self.hold or c.is_leader or not c.leader:
            return None
        rid = self._own_rid()
        if not rid or self.w.route is None:
            return None
        fs = c.fresh_state(c.leader)
        if fs is None:
            return None
        st, _age = fs
        if st.get("rid") != rid or not st.get("run"):
            return None
        total = self.w.route.total_distance_m
        pos = c.predicted_position(c.leader, total)
        if pos is None:
            return None
        speed = 0.0 if st.get("paused") else float(st.get("spd") or 0.0) / 3.6
        return pos, bool(st.get("rev")), speed

    # ---------- visning ----------

    def others(self) -> list[dict]:
        """De andre på samme løype med anslått posisjon (for kart og 3D)."""
        c = self.client
        rid = self._own_rid()
        if c is None or not rid or self.w.route is None:
            return []
        total = self.w.route.total_distance_m
        out = []
        for m in c.members:
            if m["cid"] == c.cid:
                continue
            fs = c.fresh_state(m["cid"])
            if fs is None:
                continue
            st, _age = fs
            if st.get("rid") != rid or not st.get("run"):
                continue
            pos = c.predicted_position(m["cid"], total)
            if pos is None:
                continue
            out.append({
                "id": m["cid"], "name": m["name"], "color": m["color"],
                "distance_m": round(pos, 1), "reversed": bool(st.get("rev")),
                "leader": m["cid"] == c.leader,
                "speed_kmh": 0.0 if st.get("paused") else float(st.get("spd") or 0.0),
            })
        return out

    def _own_position(self) -> Optional[tuple[float, bool]]:
        tick = self.w._last_route_tick
        if self._route_running() and tick is not None:
            return tick.distance_m, tick.reversed
        return None

    def _rows(self) -> list[dict]:
        c = self.client
        if c is None:
            return []
        rid = self._own_rid()
        total = self.w.route.total_distance_m if self.w.route is not None else 0.0
        mine = self._own_position()
        rows = []
        for m in c.members:
            you = m["cid"] == c.cid
            row = {"name": m["name"], "color": m["color"], "leader": m["cid"] == c.leader, "you": you}
            if you:
                pw = self.w.latest_power
                row["watt"] = f"{pw} W" if pw is not None else ""
                row["rel"] = "" if mine else "venter"
                row["hold"] = ("leder" if c.is_leader else
                               ("holder følge" if self.hold else "eget tempo"))
                rows.append(row)
                continue
            fs = c.fresh_state(m["cid"])
            if fs is None:
                row.update(watt="", rel="–", hold="")
                rows.append(row)
                continue
            st, _age = fs
            pw = st.get("pw")
            row["watt"] = f"{round(pw)} W" if isinstance(pw, (int, float)) else ""
            if m["cid"] == c.leader:
                row["hold"] = "leder"
            else:
                row["hold"] = "holder følge" if st.get("hold") else "eget tempo"
            if not st.get("run"):
                row["rel"] = "venter"
            elif st.get("rid") != rid or not rid:
                row["rel"] = "annen løype"
            else:
                pos = c.predicted_position(m["cid"], total) or 0.0
                if st.get("paused"):
                    row["hold"] = "pause"
                if mine is None:
                    row["rel"] = f"{pos / 1000:.2f} km".replace(".", ",")
                else:
                    ahead = (pos - mine[0]) * (-1 if mine[1] else 1)
                    if abs(ahead) <= TOGETHER_M:
                        row["rel"] = "samlet"
                    elif ahead > 0:
                        row["rel"] = f"{ahead:.0f} m foran"
                    else:
                        row["rel"] = f"{-ahead:.0f} m bak"
            rows.append(row)
        return rows

    def _status_text(self) -> str:
        c = self.client
        if c is None:
            return ""
        if not c.connected:
            return c.status
        n = len(c.members)
        if n <= 1:
            return "Tilkoblet – venter på at andre blir med. Del koden!"
        return f"Tilkoblet · {n} i gruppa"

    def _role_text(self) -> str:
        c = self.client
        if c is None:
            return ""
        if c.is_leader:
            if self.w.route is None:
                return "Du er leder. Last en løype på «Løyper»-siden – den deles med gruppa."
            return (f"Du er leder og har delt «{self.w.route.name}». Trykk «Start løype» – "
                    "de som holder følge starter samtidig.")
        leader = c.member(c.leader) if c.leader else None
        who = leader["name"] if leader else "lederen"
        if self.route_id is None:
            return f"{who} er leder og har ikke valgt løype ennå."
        return f"{who} er leder og bestemmer løypa."

    def refresh(self):
        c = self.client
        w = self.w
        if c is None:
            return
        rows = self._rows()
        status = self._status_text()
        notice = self._current_notice()
        w.group_page.update_view(status, self._role_text(), rows, notice, is_leader=c.is_leader)
        w.group_panel.update_view(c.code, status, rows, notice, hold_enabled=not c.is_leader)
        w.route_map_widget.set_others(self.others())

    def remote_state(self) -> dict:
        c = self.client
        if c is None:
            return {"active": False}
        return {"active": True, "code": c.code, "hold": self.hold, "leader": c.is_leader,
                "members": len(c.members), "connected": c.connected}
