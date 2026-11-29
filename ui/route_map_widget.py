"""
Løypevisningen under en GPX-økt, med to paneler side ved side:
- Høydeprofil (distanse mot høyde) med markør for gjeldende posisjon og
  farget tilbakelagt del.
- Ekte kart (Kartverket/OpenStreetMap, se ui/tile_map.py) som følger
  rytteren, med en pil i kjøreretningen.

Uten nett vises løypa og pila på grå bakgrunn, med de flisene som
allerede ligger på disk.
"""
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QVBoxLayout, QWidget
import pyqtgraph as pg

from config import app_settings
from ui.tile_map import SOURCES, TileMapWidget
from workout.gpx_parser import Route

FOLLOW_ZOOM = 16


class RouteMapWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # --- Høydeprofil ---
        self.elevation_plot = pg.PlotWidget()
        self.elevation_plot.setLabel("left", "Høyde (m)")
        self.elevation_plot.setLabel("bottom", "Distanse (km)")
        self.elevation_plot.showGrid(x=True, y=True, alpha=0.15)
        self.elevation_plot.setMouseEnabled(x=False, y=False)
        self.elevation_curve = self.elevation_plot.plot(
            pen=pg.mkPen("#8D6E63", width=1), fillLevel=0, brush=(141, 110, 99, 80)
        )
        self.elevation_done_curve = self.elevation_plot.plot(
            pen=pg.mkPen("#FF7043", width=2), fillLevel=0, brush=(255, 112, 67, 90)
        )
        self.elevation_marker = pg.ScatterPlotItem(
            size=12, brush=pg.mkBrush("#FF5252"), pen=pg.mkPen("w", width=1)
        )
        self.elevation_plot.addItem(self.elevation_marker)
        # Andre ryttere i gruppa (Sykle sammen): fargede prikker med navn
        self.others_marker = pg.ScatterPlotItem(size=10, pen=pg.mkPen("w", width=1))
        self.elevation_plot.addItem(self.others_marker)
        self._others_labels: list[pg.TextItem] = []
        layout.addWidget(self.elevation_plot, stretch=2)

        # --- Kart ---
        map_column = QVBoxLayout()
        map_column.setContentsMargins(0, 0, 0, 0)
        map_column.setSpacing(2)
        source = getattr(app_settings.load_settings(), "map_source", "topo")
        self.tile_map = TileMapWidget(source=source)
        map_column.addWidget(self.tile_map, stretch=1)

        self.source_combo = QComboBox()
        for key, src in SOURCES.items():
            self.source_combo.addItem(src.label, key)
        idx = self.source_combo.findData(self.tile_map.source_key)
        self.source_combo.setCurrentIndex(max(0, idx))
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        map_column.addWidget(self.source_combo)
        layout.addLayout(map_column, stretch=3)

        self._route: Route | None = None
        self._dist_km: list[float] = []
        self._elev: list[float] = []

    def _on_source_changed(self, _index: int):
        key = self.source_combo.currentData()
        self.tile_map.set_source(key)
        try:
            app_settings.save_option("map_source", key)
        except Exception:
            pass
        if self._route:
            self._prefetch()

    def _prefetch(self):
        pts = [(p.lat, p.lon) for p in self._route.points]
        self.tile_map.prefetch_route(pts, FOLLOW_ZOOM)

    def set_route(self, route: Route):
        self._route = route

        self._dist_km = [p.distance_m / 1000 for p in route.points]
        self._elev = [p.elevation_m for p in route.points]
        self.elevation_curve.setData(self._dist_km, self._elev)
        self.elevation_done_curve.setData([], [])
        if self._elev:
            low, high = min(self._elev), max(self._elev)
            margin = max(5.0, (high - low) * 0.15)
            self.elevation_plot.setYRange(low - margin, high + margin)
            # Fyll ned til bunnen av utsnittet, ikke til 0 moh.
            self.elevation_curve.setFillLevel(low - margin)
            self.elevation_done_curve.setFillLevel(low - margin)

        pts = [(p.lat, p.lon) for p in route.points]
        self.tile_map.set_route(pts, [p.distance_m for p in route.points])
        self.tile_map.set_follow(True)
        self.tile_map.set_zoom(FOLLOW_ZOOM)
        self._prefetch()
        self.update_position(0.0)

    def set_others(self, others: list[dict]):
        """Andre ryttere: [{name, color, distance_m}] (anslått posisjon)."""
        route = self._route
        if route is None or not others:
            self.others_marker.setData([], [])
            for item in self._others_labels:
                item.setVisible(False)
            self.tile_map.set_others([])
            return
        xs, ys, brushes, on_map = [], [], [], []
        for o in others:
            d = o["distance_m"]
            xs.append(d / 1000)
            ys.append(route.elevation_at_distance(d))
            brushes.append(pg.mkBrush(o["color"]))
            lat, lon = route.position_at_distance(d)
            on_map.append((lat, lon, o["name"], o["color"]))
        self.others_marker.setData(xs, ys, brush=brushes)
        while len(self._others_labels) < len(others):
            item = pg.TextItem(anchor=(0.5, 1.4))
            self.elevation_plot.addItem(item)
            self._others_labels.append(item)
        for i, item in enumerate(self._others_labels):
            if i < len(others):
                item.setText(others[i]["name"], color=others[i]["color"])
                item.setPos(xs[i], ys[i])
                item.setVisible(True)
            else:
                item.setVisible(False)
        self.tile_map.set_others(on_map)

    def refresh_elevation(self):
        """Tegner høydeprofilen på nytt etter at høydene er endret
        (broer/tunneler rettet), uten å flytte kartet."""
        if not self._route:
            return
        self._elev = [p.elevation_m for p in self._route.points]
        self.elevation_curve.setData(self._dist_km, self._elev)
        if self._elev:
            low, high = min(self._elev), max(self._elev)
            margin = max(5.0, (high - low) * 0.15)
            self.elevation_plot.setYRange(low - margin, high + margin)
            self.elevation_curve.setFillLevel(low - margin)
            self.elevation_done_curve.setFillLevel(low - margin)

    def update_position(self, distance_m: float, reversed_: bool = False):
        if not self._route:
            return
        elevation = self._route.elevation_at_distance(distance_m)
        lat, lon = self._route.position_at_distance(distance_m)
        heading = self._route.heading_at_distance(distance_m)
        if reversed_:
            heading = (heading + 180.0) % 360.0

        km = distance_m / 1000
        self.elevation_marker.setData([km], [elevation])
        # Tilbakelagt del av profilen
        done_x = [d for d in self._dist_km if d <= km] + [km]
        done_y = self._elev[: len(done_x) - 1] + [elevation]
        self.elevation_done_curve.setData(done_x, done_y)

        self.tile_map.set_position(lat, lon, heading, distance_m)
