"""
Kartwidget med ekte kartfliser (Kartverket eller OpenStreetMap), tegnet
direkte med QPainter. Det trengs ingen nettleser-motor (QtWebEngine), som
ville gjort appen over 100 MB større.

* Web Mercator-fliser på 256 px, hentet med QNetworkAccessManager og lagret
  på disk (kartfliser/ i den lokale mappen), så kjente områder også virker
  uten nett.
* Mens fliser lastes, vises et forstørret utsnitt av en grovere flis.
* Tegner løype, tilbakelagt del, veipunkter og en posisjonspil.
* Dra for å flytte, bruk rullehjulet eller +/− for å zoome, og «Følg» for
  å sentrere på rytteren igjen. Et klikk uten å dra sender `clicked(lat, lon)`.

Bruksvilkår: Kartverkets fliser er CC BY 4.0. OpenStreetMaps fliser krever
navngitt User-Agent og forbyr masseforhåndslasting, så forhåndslasting
langs løypa gjøres bare med Kartverket-kildene.
"""
import math
import os
from collections import OrderedDict
from dataclasses import dataclass

from PyQt6.QtCore import QPointF, QRectF, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
)
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QToolButton, QWidget

from config import app_paths

TILE = 256
MAX_PARALLEL = 6
MEMORY_TILES = 600


@dataclass(frozen=True)
class TileSource:
    key: str
    label: str
    url: str  # {z} {x} {y}
    attribution: str
    max_zoom: int
    allow_prefetch: bool


SOURCES: dict[str, TileSource] = {
    s.key: s for s in (
        TileSource(
            "topo", "Kartverket topo",
            "https://cache.kartverket.no/v1/wmts/1.0.0/topo/default/webmercator/{z}/{y}/{x}.png",
            "© Kartverket", 18, True,
        ),
        TileSource(
            "graatone", "Kartverket gråtone",
            "https://cache.kartverket.no/v1/wmts/1.0.0/topograatone/default/webmercator/{z}/{y}/{x}.png",
            "© Kartverket", 18, True,
        ),
        TileSource(
            "osm", "OpenStreetMap",
            "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            "© OpenStreetMap-bidragsytere", 19, False,
        ),
    )
}
DEFAULT_SOURCE = "topo"
OVERZOOM = 2


def lonlat_to_world(lat: float, lon: float) -> tuple[float, float]:
    """Breddegrad/lengdegrad til normaliserte Web Mercator-koordinater (0..1)."""
    lat = max(-85.05112878, min(85.05112878, lat))
    x = (lon + 180.0) / 360.0
    s = math.sin(math.radians(lat))
    y = 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)
    return x, y


def world_to_lonlat(x: float, y: float) -> tuple[float, float]:
    lon = x * 360.0 - 180.0
    n = math.pi - 2.0 * math.pi * y
    lat = math.degrees(math.atan(math.sinh(n)))
    return lat, lon


_NAM: QNetworkAccessManager | None = None


def _network() -> QNetworkAccessManager:
    global _NAM
    if _NAM is None:
        _NAM = QNetworkAccessManager()
    return _NAM


def network_request(url: str) -> QNetworkRequest:
    """Lager en forespørsel med appens User-Agent (kreves av OSM-tjenestene)."""
    from workout.route_builder import USER_AGENT
    req = QNetworkRequest(QUrl(url))
    req.setRawHeader(b"User-Agent", USER_AGENT.encode("ascii", "replace"))
    req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                     QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
    req.setTransferTimeout(20000)
    return req


def network_get(url: str) -> QNetworkReply:
    return _network().get(network_request(url))


class TileMapWidget(QWidget):
    clicked = pyqtSignal(float, float)  # lat, lon
    follow_changed = pyqtSignal(bool)

    def __init__(self, parent=None, source: str = DEFAULT_SOURCE, interactive_clicks: bool = False):
        super().__init__(parent)
        self.setMinimumSize(160, 120)
        self.setMouseTracking(False)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self._source = SOURCES.get(source, SOURCES[DEFAULT_SOURCE])
        self._cache_root = os.path.join(app_paths.get_local_dir(), "kartfliser")

        self._zoom = 13
        self._center = lonlat_to_world(63.4305, 10.3951)  # Trondheim sentrum
        self._interactive_clicks = interactive_clicks

        self._memory: OrderedDict[tuple, QPixmap] = OrderedDict()
        self._pending: dict[tuple, QNetworkReply] = {}
        self._queue: OrderedDict[tuple, bool] = OrderedDict()  # key -> er forhåndslasting
        self._failed: set[tuple] = set()

        self._route_world: list[tuple[float, float]] = []
        self._route_dist: list[float] = []
        self._travelled_m = 0.0
        self._waypoints: list[tuple[float, float, str]] = []
        self._position: tuple[float, float] | None = None
        self._heading = 0.0
        self._follow = True
        # Andre ryttere (Sykle sammen): (verdenskoordinat, navn, farge)
        self._others: list[tuple[tuple[float, float], str, str]] = []

        self._drag_start = None
        self._drag_center = None
        self._dragged = False

        self._btn_in = self._make_button("+", "Zoom inn", lambda: self.zoom_by(1))
        self._btn_out = self._make_button("−", "Zoom ut", lambda: self.zoom_by(-1))
        self._btn_follow = self._make_button("◎", "Følg rytteren", lambda: self.set_follow(True))
        self._btn_follow.setVisible(False)

    # ---------- offentlig API ----------

    def set_source(self, key: str):
        if key not in SOURCES or SOURCES[key] is self._source:
            return
        self._source = SOURCES[key]
        self._abort_all()
        self._memory.clear()
        self._failed.clear()
        self._zoom = min(self._zoom, self._max_view_zoom())
        self.update()

    def _max_view_zoom(self) -> int:
        """Man kan zoome to trinn forbi kildens dypeste fliser - da forstørres
        de dypeste flisene (litt uskarpt, men husene blir store)."""
        return self._source.max_zoom + OVERZOOM

    @property
    def source_key(self) -> str:
        return self._source.key

    def set_route(self, points: list[tuple[float, float]], distances_m: list[float] | None = None):
        self._route_world = [lonlat_to_world(lat, lon) for lat, lon in points]
        self._route_dist = list(distances_m) if distances_m else []
        self._travelled_m = 0.0
        self.update()

    def set_waypoints(self, waypoints: list[tuple[float, float, str]]):
        self._waypoints = list(waypoints)
        self.update()

    def set_position(self, lat: float, lon: float, heading_deg: float = 0.0, travelled_m: float = 0.0):
        self._position = lonlat_to_world(lat, lon)
        self._heading = heading_deg
        self._travelled_m = travelled_m
        if self._follow:
            self._center = self._position
        else:
            self._btn_follow.setVisible(True)
        self.update()

    def set_others(self, others: list[tuple[float, float, str, str]]):
        """Andre ryttere som fargede prikker med navn: [(lat, lon, navn, farge)]."""
        self._others = [(lonlat_to_world(lat, lon), name, color) for lat, lon, name, color in others]
        self.update()

    def clear_position(self):
        self._position = None
        self.update()

    def set_follow(self, follow: bool):
        self._follow = follow
        self._btn_follow.setVisible(not follow and self._position is not None)
        if follow and self._position:
            self._center = self._position
        self.follow_changed.emit(follow)
        self.update()

    def center_on(self, lat: float, lon: float, zoom: int | None = None):
        self._center = lonlat_to_world(lat, lon)
        if zoom is not None:
            self._zoom = max(3, min(self._max_view_zoom(), zoom))
        self.update()

    def center_latlon(self) -> tuple[float, float]:
        return world_to_lonlat(*self._center)

    def set_zoom(self, zoom: int):
        self._zoom = max(3, min(self._max_view_zoom(), zoom))
        self.update()

    def zoom_by(self, step: int, anchor: QPointF | None = None):
        new_zoom = max(3, min(self._max_view_zoom(), self._zoom + step))
        if new_zoom == self._zoom:
            return
        if anchor is not None and not self._follow:
            # Behold punktet under markøren på samme sted på skjermen
            wx, wy = self._screen_to_world(anchor)
            factor = 2 ** (self._zoom - new_zoom)
            cx, cy = self._center
            self._center = (wx + (cx - wx) * factor, wy + (cy - wy) * factor)
        self._zoom = new_zoom
        self.update()

    def fit_points(self, points: list[tuple[float, float]], margin_px: int = 30):
        if not points:
            return
        world = [lonlat_to_world(lat, lon) for lat, lon in points]
        xs = [p[0] for p in world]
        ys = [p[1] for p in world]
        self._center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        w = max(1, self.width() - 2 * margin_px)
        h = max(1, self.height() - 2 * margin_px)
        span_x = max(max(xs) - min(xs), 1e-9)
        span_y = max(max(ys) - min(ys), 1e-9)
        zoom = int(math.floor(min(math.log2(w / (span_x * TILE)), math.log2(h / (span_y * TILE)))))
        self._zoom = max(3, min(self._max_view_zoom(), zoom, 17))
        self.update()

    def prefetch_route(self, points: list[tuple[float, float]], zoom: int, radius: int = 1):
        """Legger flisene langs løypa i kø, så kartet virker selv om nettet
        er ustabilt under økta. Bare for kilder som tillater det."""
        if not self._source.allow_prefetch or not points:
            return
        n = 2 ** zoom
        keys = []
        seen = set()
        for lat, lon in points:
            x, y = lonlat_to_world(lat, lon)
            tx, ty = int(x * n), int(y * n)
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    k = (self._source.key, zoom, (tx + dx) % n, ty + dy)
                    if k not in seen and 0 <= k[3] < n:
                        seen.add(k)
                        keys.append(k)
        for k in keys[:3000]:
            if k not in self._memory and k not in self._pending and k not in self._queue:
                if not os.path.exists(self._tile_path(k)):
                    self._queue[k] = True
        self._pump()

    # ---------- flishåndtering ----------

    def _tile_path(self, key: tuple) -> str:
        src, z, x, y = key
        return os.path.join(self._cache_root, src, str(z), str(x), f"{y}.png")

    def _tile(self, key: tuple) -> QPixmap | None:
        pm = self._memory.get(key)
        if pm is not None:
            self._memory.move_to_end(key)
            return pm
        path = self._tile_path(key)
        if os.path.exists(path):
            pm = QPixmap(path)
            if not pm.isNull():
                self._remember(key, pm)
                return pm
        if key not in self._pending and key not in self._failed:
            self._queue[key] = False
            self._queue.move_to_end(key, last=False)  # synlige fliser først
        return None

    def _remember(self, key: tuple, pm: QPixmap):
        self._memory[key] = pm
        self._memory.move_to_end(key)
        while len(self._memory) > MEMORY_TILES:
            self._memory.popitem(last=False)

    def _pump(self):
        while self._queue and len(self._pending) < MAX_PARALLEL:
            key, _prefetch = self._queue.popitem(last=False)
            if key in self._pending or key in self._memory:
                continue
            src, z, x, y = key
            if src != self._source.key:
                continue
            url = self._source.url.format(z=z, x=x, y=y)
            reply = network_get(url)
            self._pending[key] = reply
            reply.finished.connect(lambda k=key, r=reply: self._on_tile_reply(k, r))

    def _on_tile_reply(self, key: tuple, reply: QNetworkReply):
        self._pending.pop(key, None)
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                data = bytes(reply.readAll())
                pm = QPixmap()
                if data and pm.loadFromData(data):
                    path = self._tile_path(key)
                    try:
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        tmp = path + ".tmp"
                        with open(tmp, "wb") as f:
                            f.write(data)
                        os.replace(tmp, path)
                    except OSError:
                        pass
                    if key[0] == self._source.key:
                        self._remember(key, pm)
                        self.update()
                else:
                    self._failed.add(key)
            elif reply.error() != QNetworkReply.NetworkError.OperationCanceledError:
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                if status in (400, 404):
                    self._failed.add(key)  # finnes ikke - ikke spør igjen
        finally:
            reply.deleteLater()
            self._pump()

    def _abort_all(self):
        self._queue.clear()
        for reply in list(self._pending.values()):
            reply.abort()
        self._pending.clear()

    # ---------- koordinater ----------

    def _scale(self) -> float:
        return TILE * (2 ** self._zoom)

    def _world_to_screen(self, wx: float, wy: float) -> QPointF:
        s = self._scale()
        cx, cy = self._center
        return QPointF((wx - cx) * s + self.width() / 2, (wy - cy) * s + self.height() / 2)

    def _screen_to_world(self, p: QPointF) -> tuple[float, float]:
        s = self._scale()
        cx, cy = self._center
        return cx + (p.x() - self.width() / 2) / s, cy + (p.y() - self.height() / 2) / s

    # ---------- tegning ----------

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor("#2b2f33"))

        # Synlige fliser bygges opp på nytt for hvert bilde; forhåndslasting beholdes
        for k in [k for k, prefetch in self._queue.items() if not prefetch]:
            del self._queue[k]
        self._draw_tiles(painter)
        self._draw_route(painter)
        self._draw_waypoints(painter)
        self._draw_others(painter)
        self._draw_position(painter)
        self._draw_attribution(painter)
        painter.end()
        self._pump()

    def _draw_tiles(self, painter: QPainter):
        z = self._zoom
        tz = min(z, self._source.max_zoom)  # flisnivå som faktisk finnes
        n = 2 ** tz
        ts = TILE * (2 ** (z - tz))          # flisstørrelse på skjermen
        s = self._scale()
        cx, cy = self._center
        left = cx * s - self.width() / 2
        top = cy * s - self.height() / 2
        tx0, ty0 = int(math.floor(left / ts)), int(math.floor(top / ts))
        tx1 = int(math.floor((left + self.width()) / ts))
        ty1 = int(math.floor((top + self.height()) / ts))
        for ty in range(ty0, ty1 + 1):
            if ty < 0 or ty >= n:
                continue
            for tx in range(tx0, tx1 + 1):
                key = (self._source.key, tz, tx % n, ty)
                target = QRectF(tx * ts - left, ty * ts - top, ts, ts)
                pm = self._tile(key)
                if pm is not None:
                    painter.drawPixmap(target, pm, QRectF(pm.rect()))
                else:
                    self._draw_parent_fallback(painter, key, target)

    def _draw_parent_fallback(self, painter: QPainter, key: tuple, target: QRectF):
        src, z, x, y = key
        for up in range(1, 5):
            pz = z - up
            if pz < 0:
                return
            pkey = (src, pz, x >> up, y >> up)
            pm = self._memory.get(pkey)
            if pm is None:
                path = self._tile_path(pkey)
                if os.path.exists(path):
                    pm = QPixmap(path)
                    if pm.isNull():
                        pm = None
                    else:
                        self._remember(pkey, pm)
            if pm is not None:
                part = TILE / (2 ** up)
                sx = (x - ((x >> up) << up)) * part
                sy = (y - ((y >> up) << up)) * part
                painter.drawPixmap(target, pm, QRectF(sx, sy, part, part))
                return

    def _route_polygon(self, upto_m: float | None = None) -> QPolygonF:
        poly = QPolygonF()
        if upto_m is None or not self._route_dist:
            for wx, wy in self._route_world:
                poly.append(self._world_to_screen(wx, wy))
            return poly
        for (wx, wy), d in zip(self._route_world, self._route_dist):
            if d > upto_m:
                break
            poly.append(self._world_to_screen(wx, wy))
        return poly

    def _draw_route(self, painter: QPainter):
        if len(self._route_world) < 2:
            return
        full = self._route_polygon()
        painter.setPen(QPen(QColor(255, 255, 255, 200), 7, cap=Qt.PenCapStyle.RoundCap,
                            join=Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline(full)
        painter.setPen(QPen(QColor("#1E88E5"), 4, cap=Qt.PenCapStyle.RoundCap,
                            join=Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline(full)
        if self._travelled_m > 0 and self._route_dist:
            done = self._route_polygon(self._travelled_m)
            if self._position is not None:
                done.append(self._world_to_screen(*self._position))
            if done.size() >= 2:
                painter.setPen(QPen(QColor("#FF7043"), 4, cap=Qt.PenCapStyle.RoundCap,
                                    join=Qt.PenJoinStyle.RoundJoin))
                painter.drawPolyline(done)

    def _draw_waypoints(self, painter: QPainter):
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        for i, (lat, lon, _name) in enumerate(self._waypoints):
            p = self._world_to_screen(*lonlat_to_world(lat, lon))
            color = QColor("#43A047") if i == 0 else QColor("#E53935") if i == len(self._waypoints) - 1 else QColor("#FB8C00")
            painter.setPen(QPen(QColor("white"), 2))
            painter.setBrush(QBrush(color))
            painter.drawEllipse(p, 10, 10)
            painter.setPen(QColor("white"))
            painter.drawText(QRectF(p.x() - 10, p.y() - 10, 20, 20),
                             Qt.AlignmentFlag.AlignCenter, str(i + 1))

    def _draw_others(self, painter: QPainter):
        if not self._others:
            return
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        for (wx, wy), name, color in self._others:
            p = self._world_to_screen(wx, wy)
            if not (-40 <= p.x() <= self.width() + 40 and -40 <= p.y() <= self.height() + 40):
                continue
            painter.setPen(QPen(QColor("white"), 2.5))
            painter.setBrush(QBrush(QColor(color)))
            painter.drawEllipse(p, 7, 7)
            # Navnelapp til høyre for prikken
            w = fm.horizontalAdvance(name) + 10
            h = fm.height() + 2
            rect = QRectF(p.x() + 10, p.y() - h / 2, w, h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 215)))
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(QColor(color).darker(140))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name)

    def _draw_position(self, painter: QPainter):
        if self._position is None:
            return
        p = self._world_to_screen(*self._position)
        painter.save()
        painter.translate(p)
        painter.rotate(self._heading)
        arrow = QPainterPath()
        arrow.moveTo(0, -13)
        arrow.lineTo(9, 9)
        arrow.lineTo(0, 4)
        arrow.lineTo(-9, 9)
        arrow.closeSubpath()
        painter.setPen(QPen(QColor("white"), 2.5))
        painter.setBrush(QBrush(QColor("#E53935")))
        painter.drawPath(arrow)
        painter.restore()

    def _draw_attribution(self, painter: QPainter):
        text = self._source.attribution
        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)
        fm = painter.fontMetrics()
        w = fm.horizontalAdvance(text) + 8
        h = fm.height() + 2
        rect = QRectF(self.width() - w, self.height() - h, w, h)
        painter.fillRect(rect, QColor(255, 255, 255, 170))
        painter.setPen(QColor("#333"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    # ---------- knapper og mus ----------

    def _make_button(self, text: str, tip: str, slot) -> QToolButton:
        b = QToolButton(self)
        b.setText(text)
        b.setToolTip(tip)
        b.setFixedSize(28, 28)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setStyleSheet(
            "QToolButton { background: rgba(255,255,255,220); color: #222; border: 1px solid #999;"
            " border-radius: 4px; font-size: 16px; font-weight: bold; padding: 0; }"
            "QToolButton:hover { background: white; }"
        )
        b.clicked.connect(slot)
        return b

    def resizeEvent(self, event):
        super().resizeEvent(event)
        x = self.width() - 34
        self._btn_in.move(x, 6)
        self._btn_out.move(x, 38)
        self._btn_follow.move(x, 70)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.zoom_by(1 if delta > 0 else -1, event.position())
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position()
            self._drag_center = self._center
            self._dragged = False

    def mouseMoveEvent(self, event):
        if self._drag_start is None:
            return
        d = event.position() - self._drag_start
        if not self._dragged and (abs(d.x()) + abs(d.y())) < 4:
            return
        if not self._dragged:
            self._dragged = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._follow:
                self._follow = False
                self._btn_follow.setVisible(self._position is not None)
                self.follow_changed.emit(False)
        s = self._scale()
        cx, cy = self._drag_center
        self._center = (cx - d.x() / s, cy - d.y() / s)
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._drag_start is None:
            return
        was_drag = self._dragged
        self._drag_start = None
        self._dragged = False
        self.unsetCursor()
        if not was_drag and self._interactive_clicks:
            lat, lon = world_to_lonlat(*self._screen_to_world(event.position()))
            self.clicked.emit(lat, lon)

    def closeEvent(self, event):
        self._abort_all()
        super().closeEvent(event)
