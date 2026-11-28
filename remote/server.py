"""
Liten webserver (aiohttp) som lar deg styre økten fra mobilen på samme
wifi. Kjører i appens egen asyncio-løkke. Beskyttet med PIN (6 siffer) og
en cookie-token som huskes på telefonen; feil PIN låser innlogging
midlertidig. All trafikk er vanlig HTTP på lokalnettet - bruk ikke
mobilstyringen på åpne/delte nettverk.
"""
import hmac
import logging
import socket
import subprocess
import sys
import time

from aiohttp import web

from config import remote_settings
from remote.page import INDEX_HTML
from remote.page3d import PAGE_3D_HTML

logger = logging.getLogger(__name__)

COOKIE = "ergtoken"
MAX_FAILS = 5
LOCKOUT_S = 60
ACTIVE_WINDOW_S = 15
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def local_ip() -> str:
    """LAN-adressen til denne Mac-en (uten å sende noe ut på nett)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def bonjour_name() -> str:
    name = ""
    if sys.platform == "darwin":
        try:
            name = subprocess.run(
                ["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=2
            ).stdout.strip()
        except Exception:
            name = ""
    if not name:
        name = socket.gethostname().split(".")[0]
    return f"{name}.local"


class RemoteServer:
    def __init__(self, controller):
        self.controller = controller
        self.last_seen = 0.0
        self.error: str | None = None
        self.running = False      # mobilstyring tilgjengelig på nettverket
        self.serving = False      # serveren kjører (evt. bare lokalt for 3D-visning)
        self.local_only = False
        self.port = remote_settings.DEFAULT_PORT
        self._runner: web.AppRunner | None = None
        self._tokens: set[str] = set()
        self._fails: dict[str, tuple[int, float]] = {}

    # ---------- livssyklus ----------

    def recently_active(self) -> bool:
        """True hvis en telefon har hentet status de siste sekundene.
        Brukes til å unngå modale dialoger på Mac-en mens du sykler."""
        return self.running and (time.monotonic() - self.last_seen) < ACTIVE_WINDOW_S

    def view_3d_url(self) -> str | None:
        return f"http://127.0.0.1:{self.port}/3d" if self.serving else None

    def urls(self) -> list[str]:
        return [f"http://{local_ip()}:{self.port}", f"http://{bonjour_name()}:{self.port}"]

    async def start(self) -> None:
        settings = remote_settings.load_settings()
        self.port = settings.port
        self._tokens = set(settings.tokens)
        self.error = None
        # Med mobilstyring slått av kjører serveren likevel, men bare på
        # denne maskinen (127.0.0.1), slik at 3D-visningen virker.
        self.local_only = not settings.enabled
        host = "127.0.0.1" if self.local_only else "0.0.0.0"
        if self.local_only:
            logger.info("Mobilstyring er slått av - serveren kjører bare lokalt for 3D-visning")

        app = web.Application(middlewares=[self._auth_middleware])
        app.router.add_get("/", self._index)
        app.router.add_get("/favicon.ico", self._no_content)
        app.router.add_post("/api/login", self._login)
        app.router.add_get("/api/state", self._state)
        app.router.add_get("/api/workouts", self._workouts)
        app.router.add_get("/api/plans", self._plans)
        app.router.add_post("/api/cmd", self._cmd)
        app.router.add_get("/3d", self._page_3d)
        app.router.add_get("/api/3d/route", self._route_3d)
        app.router.add_get("/api/3d/pos", self._pos_3d)

        self._runner = web.AppRunner(app, access_log=None)
        try:
            await self._runner.setup()
            await web.TCPSite(self._runner, host, self.port).start()
            self.serving = True
            self.running = not self.local_only
            if self.running:
                logger.info(f"Mobilstyring kjører på {self.urls()}")
        except OSError as e:
            self.error = f"Kunne ikke starte på port {self.port}: {e}"
            logger.error(self.error)
            await self._runner.cleanup()
            self._runner = None

    async def stop(self) -> None:
        self.running = False
        self.serving = False
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    async def restart(self) -> None:
        await self.stop()
        await self.start()

    def reload_tokens(self) -> None:
        self._tokens = set(remote_settings.load_settings().tokens)

    # ---------- autentisering ----------

    def _is_authed(self, request: web.Request) -> bool:
        token = request.cookies.get(COOKIE, "")
        return bool(token) and any(hmac.compare_digest(token, t) for t in self._tokens)

    @web.middleware
    async def _auth_middleware(self, request: web.Request, handler):
        if request.path.startswith("/api/") and request.path != "/api/login":
            # 3D-visningen viser bare posisjon og verdier, og kan åpnes uten
            # PIN fra denne maskinen. Andre enheter må logge inn som vanlig.
            local_3d = request.path.startswith("/api/3d/") and request.remote in LOOPBACK
            if self.local_only and not request.path.startswith("/api/3d/"):
                return web.json_response({"ok": False, "message": "Mobilstyring er slått av"}, status=403)
            if not local_3d and not self._is_authed(request):
                return web.json_response({"ok": False, "message": "Ikke innlogget"}, status=401)
        return await handler(request)

    async def _login(self, request: web.Request) -> web.Response:
        ip = request.remote or "?"
        fails, locked_until = self._fails.get(ip, (0, 0.0))
        if time.monotonic() < locked_until:
            return web.json_response({"ok": False, "message": "For mange forsøk - vent litt"}, status=429)
        try:
            pin = str((await request.json()).get("pin", ""))
        except Exception:
            pin = ""
        if hmac.compare_digest(pin, remote_settings.load_settings().pin):
            self._fails.pop(ip, None)
            token = remote_settings.add_token()
            self.reload_tokens()
            resp = web.json_response({"ok": True})
            resp.set_cookie(COOKIE, token, max_age=180 * 24 * 3600, httponly=True, samesite="Strict")
            return resp
        fails += 1
        self._fails[ip] = (fails, time.monotonic() + LOCKOUT_S if fails >= MAX_FAILS else 0.0)
        if fails >= MAX_FAILS:
            self._fails[ip] = (0, time.monotonic() + LOCKOUT_S)
        return web.json_response({"ok": False, "message": "Feil PIN"}, status=403)

    # ---------- endepunkter ----------

    async def _index(self, request: web.Request) -> web.Response:
        return web.Response(text=INDEX_HTML, content_type="text/html")

    async def _page_3d(self, request: web.Request) -> web.Response:
        return web.Response(text=PAGE_3D_HTML, content_type="text/html",
                            headers={"Cache-Control": "no-store"})

    async def _route_3d(self, request: web.Request) -> web.Response:
        return web.json_response(self.controller.route_3d())

    async def _pos_3d(self, request: web.Request) -> web.Response:
        return web.json_response(self.controller.position_3d())

    async def _no_content(self, request: web.Request) -> web.Response:
        return web.Response(status=204)

    async def _state(self, request: web.Request) -> web.Response:
        self.last_seen = time.monotonic()
        return web.json_response(self.controller.state())

    async def _workouts(self, request: web.Request) -> web.Response:
        return web.json_response(self.controller.workouts())

    async def _plans(self, request: web.Request) -> web.Response:
        return web.json_response(self.controller.plans())

    async def _cmd(self, request: web.Request) -> web.Response:
        try:
            data = await request.json()
        except Exception:
            return web.json_response({"ok": False, "message": "Ugyldig forespørsel"}, status=400)
        self.last_seen = time.monotonic()
        result = self.controller.command(str(data.get("cmd", "")), data)
        return web.json_response(result)
