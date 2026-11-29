"""
Klient for «Sykle sammen»: kobler til reléet (Cloudflare Worker, se relay/)
med WebSocket og utveksler posisjon langs løypa med de andre i gruppa.

Kjører i qasync-løkka (vanlig asyncio). Ren Python uten Qt, slik at den kan
testes mot et lokalt relé uten GUI. Hovedvinduet kobler seg på via
callback-ene on_roster/on_route/on_event/on_status.

Personvern: bare visningsnavnet brukeren selv skriver inn sendes, pluss en
tilfeldig økt-id (cid) som lages på nytt for hver gruppe.
"""
import asyncio
import json
import logging
import os
import secrets
import time
from typing import Callable, Optional

import aiohttp

logger = logging.getLogger(__name__)

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LEN = 6
STATE_INTERVAL_S = 1.0
# Eldre tilstand regnes som borte (vises ikke, følges ikke). Dekker relétes
# nådetid for lederen (20 s): følgerne fortsetter på anslått posisjon imens.
STALE_STATE_S = 25.0
MAX_PREDICT_S = 25.0        # anslår aldri mer enn så langt fram i tid
MAX_ROUTE_BYTES = 900 * 1024
BACKOFF_S = (1, 2, 4, 8, 15, 30)


def relay_url() -> str:
    """Adressen til reléet. ERGTRENER_RELAY_URL overstyrer (lokal test)."""
    env = os.environ.get("ERGTRENER_RELAY_URL", "").strip()
    if env:
        return env.rstrip("/")
    from version import GROUP_RELAY_URL
    return GROUP_RELAY_URL.rstrip("/")


def generate_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))


def normalize_code(text: str) -> str:
    return "".join(c for c in (text or "").upper() if not c.isspace() and c != "-")


def is_valid_code(code: str) -> bool:
    return len(code) == CODE_LEN and all(c in CODE_ALPHABET for c in code)


def predict_position(pos: float, reversed_: bool, speed_kmh: float, age_s: float,
                     total_m: float, moving: bool = True) -> float:
    """Anslått posisjon nå: siste posisjon + fart · alder i kjøreretningen,
    begrenset til løypa. Alderen begrenses så et brudd ikke gir lange hopp."""
    d = float(pos or 0.0)
    if moving and speed_kmh:
        age = max(0.0, min(MAX_PREDICT_S, age_s))
        d += (-1.0 if reversed_ else 1.0) * float(speed_kmh) / 3.6 * age
    if total_m > 0:
        d = max(0.0, min(total_m, d))
    return max(0.0, d)


def route_payload(route) -> dict:
    """Løypa som melding til reléet: punkter (lat, lon, høyde) og strekk der
    høyden er rettet for bro/tunnel. Tynnes ut hvis den blir for stor."""
    pts = [[round(p.lat, 6), round(p.lon, 6), round(p.elevation_m, 1)] for p in route.points]
    flat = [[round(a, 1), round(b, 1)] for a, b in route.flat_spans]
    while True:
        body = json.dumps({"pts": pts, "flat": flat}, separators=(",", ":"))
        if len(body) < MAX_ROUTE_BYTES - 2048 or len(pts) < 200:
            break
        # Behold første og siste punkt, ta annethvert av resten
        pts = pts[:1] + pts[1:-1:2] + pts[-1:]
    # id = «løypa» (bare lat/lon) + «høydene»: samme løype med rettede
    # broer har samme første del, så posisjonene kan sammenlignes
    import hashlib
    geo = hashlib.sha1(json.dumps([p[:2] for p in pts]).encode("utf-8")).hexdigest()[:10]
    full = hashlib.sha1(body.encode("utf-8")).hexdigest()[:6]
    rid = f"{geo}-{full}"
    return {"t": "route", "id": rid, "name": (route.name or "Løype")[:80], "pts": pts, "flat": flat}


def route_from_payload(msg: dict):
    """Bygger en Route fra en route-melding. Høydene kommer fra lederen
    (allerede rettet for broer), så de hentes ikke på nytt."""
    from workout.gpx_parser import route_from_points
    pts = [(float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0) for p in msg["pts"]]
    route = route_from_points(str(msg.get("name") or "Løype"), pts)
    route.flat_spans = [(float(a), float(b)) for a, b in msg.get("flat") or []]
    return route


class GroupClient:
    def __init__(self, code: str, name: str,
                 get_state: Optional[Callable[[], Optional[dict]]] = None,
                 url: Optional[str] = None, version: str = ""):
        self.code = normalize_code(code)
        self.name = name.strip()[:24]
        self.cid = secrets.token_hex(8)
        self.url = (url or relay_url()).rstrip("/")
        self.version = version
        self.get_state = get_state

        self.members: list[dict] = []          # [{cid, name, color}], eldste først
        self.leader: Optional[str] = None
        self.color: Optional[str] = None
        self.states: dict[str, tuple[dict, float]] = {}   # cid -> (tilstand, mottatt monotonic)
        self.route: Optional[dict] = None
        self.connected = False
        self.status = "Kobler til …"
        self.fatal_error: Optional[str] = None

        self.on_roster: Optional[Callable[[], None]] = None
        self.on_route: Optional[Callable[[dict], None]] = None
        self.on_event: Optional[Callable[[dict], None]] = None
        self.on_status: Optional[Callable[[str], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None

        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._task: Optional[asyncio.Task] = None
        self._closing = False
        self._pending_route: Optional[dict] = None

    # ---------- livsløp ----------

    def start(self):
        if self._task is None:
            self._task = asyncio.ensure_future(self._run())

    async def close(self):
        self._closing = True
        ws = self._ws
        if ws is not None and not ws.closed:
            try:
                await ws.close()
            except Exception:
                pass
        task = self._task
        self._task = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self.connected = False

    @property
    def is_leader(self) -> bool:
        return self.leader is not None and self.leader == self.cid

    def member(self, cid: str) -> Optional[dict]:
        return next((m for m in self.members if m["cid"] == cid), None)

    def fresh_state(self, cid: str) -> Optional[tuple[dict, float]]:
        """(tilstand, alder i s) hvis den er fersk nok, ellers None."""
        entry = self.states.get(cid)
        if not entry:
            return None
        age = time.monotonic() - entry[1]
        if age > STALE_STATE_S:
            return None
        return entry[0], age

    def predicted_position(self, cid: str, total_m: float) -> Optional[float]:
        fs = self.fresh_state(cid)
        if fs is None:
            return None
        st, age = fs
        moving = bool(st.get("run")) and not st.get("paused")
        return predict_position(st.get("pos") or 0.0, bool(st.get("rev")), st.get("spd") or 0.0,
                                age, total_m, moving)

    # ---------- sending ----------

    async def _send(self, obj: dict) -> bool:
        ws = self._ws
        if ws is None or ws.closed:
            return False
        try:
            await ws.send_str(json.dumps(obj, separators=(",", ":")))
            return True
        except Exception as e:
            logger.debug(f"Gruppe: sending feilet: {e}")
            return False

    def send_route(self, payload: dict):
        """Deler løypa (kun leder). Sendes på nytt etter gjenoppkobling."""
        self._pending_route = payload
        if self.connected and self.is_leader:
            asyncio.ensure_future(self._send(payload))

    def send_event(self, kind: str, **fields):
        if self.connected:
            msg = {"t": "event", "kind": kind}
            msg.update(fields)
            asyncio.ensure_future(self._send(msg))

    # ---------- løkker ----------

    def _set_status(self, text: str):
        self.status = text
        if self.on_status:
            try:
                self.on_status(text)
            except Exception:
                logger.exception("Feil i on_status")

    async def _run(self):
        attempt = 0
        timeout = aiohttp.ClientTimeout(total=None, connect=15, sock_connect=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            while not self._closing:
                self._set_status("Kobler til …" if attempt == 0 else "Kobler til på nytt …")
                try:
                    async with session.ws_connect(f"{self.url}/rom/{self.code}", heartbeat=25,
                                                  max_msg_size=4 * 1024 * 1024) as ws:
                        self._ws = ws
                        await self._send({"t": "hello", "name": self.name, "cid": self.cid,
                                          "ver": self.version})
                        sender = asyncio.ensure_future(self._state_loop())
                        try:
                            async for msg in ws:
                                if msg.type == aiohttp.WSMsgType.TEXT:
                                    if self._handle(msg.data):
                                        attempt = 0
                                elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE):
                                    break
                        finally:
                            sender.cancel()
                            self._ws = None
                            self.connected = False
                except asyncio.CancelledError:
                    raise
                except aiohttp.WSServerHandshakeError as e:
                    if e.status == 400:
                        self.fatal_error = "Ugyldig gruppekode"
                    else:
                        logger.info(f"Gruppe: tilkobling avvist ({e.status})")
                except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as e:
                    logger.info(f"Gruppe: tilkobling feilet: {e}")
                except Exception:
                    logger.exception("Gruppe: uventet feil")
                if self.fatal_error:
                    self._set_status(self.fatal_error)
                    if self.on_error:
                        self.on_error(self.fatal_error)
                    return
                if self._closing:
                    break
                wait = BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)]
                attempt += 1
                self._set_status(f"Mistet forbindelsen – prøver igjen om {wait} s")
                if self.on_roster:
                    self.on_roster()
                await asyncio.sleep(wait)
        self._set_status("Frakoblet")

    async def _state_loop(self):
        while True:
            await asyncio.sleep(STATE_INTERVAL_S)
            if not self.connected or self.get_state is None:
                continue
            try:
                st = self.get_state()
            except Exception:
                logger.exception("Gruppe: feil ved henting av egen tilstand")
                st = None
            if st:
                msg = {"t": "state"}
                msg.update(st)
                await self._send(msg)

    def _handle(self, text: str) -> bool:
        """Behandler én melding. True når vi er ferdig hilst (velkommen)."""
        try:
            msg = json.loads(text)
        except ValueError:
            return False
        t = msg.get("t")
        try:
            if t == "welcome":
                self.connected = True
                self.leader = msg.get("leader")
                self.color = msg.get("color")
                self._set_status("Tilkoblet")
                if self.is_leader and self._pending_route:
                    asyncio.ensure_future(self._send(self._pending_route))
                return True
            if t == "roster":
                self.members = list(msg.get("members") or [])
                self.leader = msg.get("leader")
                present = {m["cid"] for m in self.members}
                for cid in list(self.states):
                    # Lederen i nådetid står ikke i lista, men følges fortsatt
                    if cid not in present and cid != self.leader:
                        del self.states[cid]
                me = self.member(self.cid)
                if me:
                    self.color = me.get("color")
                if self.on_roster:
                    self.on_roster()
            elif t == "state":
                cid = msg.get("from")
                if cid and cid != self.cid:
                    self.states[cid] = (msg, time.monotonic())
            elif t == "route":
                self.route = msg
                if self.on_route:
                    self.on_route(msg)
            elif t == "event":
                cid = msg.get("from")
                # Snu fra lederen: oppdater kjent tilstand med en gang, så
                # følgerne snur uten å vente på neste state-melding
                if msg.get("kind") == "turn" and cid in self.states:
                    st, _at = self.states[cid]
                    st = dict(st)
                    st["rev"] = bool(msg.get("rev"))
                    if isinstance(msg.get("pos"), (int, float)):
                        st["pos"] = float(msg["pos"])
                    self.states[cid] = (st, time.monotonic())
                if self.on_event:
                    self.on_event(msg)
            elif t == "error":
                text_ = str(msg.get("msg") or "Feil fra reléet")
                logger.info(f"Gruppe: {text_}")
                if msg.get("fatal"):
                    self.fatal_error = text_
                if self.on_error:
                    self.on_error(text_)
        except Exception:
            logger.exception(f"Gruppe: feil ved behandling av {t}")
        return False
