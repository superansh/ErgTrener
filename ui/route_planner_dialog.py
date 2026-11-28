"""
Løypeplanlegger: lag en virtuell sykkeltur på kartet, f.eks. i Trondheim.

* Klikk på kartet for å legge til punkter. Ruten følger veinettet og
  beregnes av BRouter, med høyde i hvert punkt (se workout/route_builder.py).
* Du kan søke etter steder (Nominatim) eller velge en ferdig tur.
* «Lagre og bruk» lagrer løypa som .gpx i datamappen (loyper/) og laster
  den inn i løypemodus, der traineren simulerer bakkene.
"""
import os

import pyqtgraph as pg
from PyQt6.QtCore import QTimer
from PyQt6.QtNetwork import QNetworkReply
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from config import app_paths, app_settings
from ui.structure_fetcher import StructureFetcher
from ui.tile_map import SOURCES, TileMapWidget, network_get
from workout import structures as structs
from workout import route_builder as rb
from workout.gpx_parser import Route

ROUTE_DEBOUNCE_MS = 700


def routes_dir() -> str:
    return os.path.join(app_paths.get_data_dir(), "loyper")


class RoutePlannerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lag løype på kartet")
        self.resize(1150, 720)

        self.route: Route | None = None
        self.saved_path: str | None = None
        self._waypoints: list[rb.Waypoint] = []
        self._route_reply: QNetworkReply | None = None
        self._search_reply: QNetworkReply | None = None
        self._route_generation = 0
        self._structures = StructureFetcher(self)

        root = QHBoxLayout(self)

        # ---------- venstre: søk + kart ----------
        left = QVBoxLayout()
        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Søk etter sted, f.eks. «Gråkallen» eller «Bakklandet»")
        self.search_edit.returnPressed.connect(self._on_search)
        search_btn = QPushButton("Søk")
        search_btn.clicked.connect(self._on_search)
        search_row.addWidget(self.search_edit, stretch=1)
        search_row.addWidget(search_btn)
        left.addLayout(search_row)

        source = getattr(app_settings.load_settings(), "map_source", "topo")
        self.map = TileMapWidget(source=source, interactive_clicks=True)
        self.map.set_follow(False)
        self.map.center_on(*rb.TRONDHEIM_CENTER, zoom=13)
        self.map.clicked.connect(self._on_map_clicked)
        left.addWidget(self.map, stretch=1)

        hint = QLabel("Klikk på kartet for å legge til punkter. Dra for å flytte, "
                      "bruk rullehjulet for å zoome.")
        hint.setStyleSheet("color: #9E9E9E;")
        left.addWidget(hint)
        root.addLayout(left, stretch=3)

        # ---------- høyre: valg og resultat ----------
        panel = QWidget()
        panel.setFixedWidth(330)
        right = QVBoxLayout(panel)
        right.setContentsMargins(6, 0, 0, 0)

        right.addWidget(self._bold("Ferdige turer"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Velg en tur …", None)
        for preset in rb.PRESETS:
            self.preset_combo.addItem(preset.name, preset)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_chosen)
        right.addWidget(self.preset_combo)
        self.preset_desc = QLabel("")
        self.preset_desc.setWordWrap(True)
        self.preset_desc.setStyleSheet("color: #9E9E9E;")
        right.addWidget(self.preset_desc)

        right.addWidget(self._bold("Valg"))
        self.profile_combo = QComboBox()
        for label, key in rb.PROFILES:
            self.profile_combo.addItem(label, key)
        self.profile_combo.currentIndexChanged.connect(self._schedule_route)
        right.addWidget(self.profile_combo)
        self.return_check = QCheckBox("Tur-retur (samme vei tilbake)")
        self.return_check.toggled.connect(self._schedule_route)
        right.addWidget(self.return_check)
        self.source_combo = QComboBox()
        for key, src in SOURCES.items():
            self.source_combo.addItem(f"Kart: {src.label}", key)
        self.source_combo.setCurrentIndex(max(0, self.source_combo.findData(self.map.source_key)))
        self.source_combo.currentIndexChanged.connect(
            lambda _i: self.map.set_source(self.source_combo.currentData()))
        right.addWidget(self.source_combo)

        right.addWidget(self._bold("Punkter"))
        self.point_list = QListWidget()
        self.point_list.setMaximumHeight(130)
        right.addWidget(self.point_list)
        point_buttons = QHBoxLayout()
        undo_btn = QPushButton("Angre siste")
        undo_btn.clicked.connect(self._undo_point)
        clear_btn = QPushButton("Tøm")
        clear_btn.clicked.connect(self._clear_points)
        point_buttons.addWidget(undo_btn)
        point_buttons.addWidget(clear_btn)
        right.addLayout(point_buttons)

        right.addWidget(self._bold("Løype"))
        self.status_label = QLabel("Legg til minst to punkter.")
        self.status_label.setWordWrap(True)
        right.addWidget(self.status_label)

        self.profile_plot = pg.PlotWidget()
        self.profile_plot.setFixedHeight(130)
        self.profile_plot.setMouseEnabled(x=False, y=False)
        self.profile_plot.setLabel("bottom", "km")
        self.profile_plot.setLabel("left", "moh")
        self.profile_plot.showGrid(x=True, y=True, alpha=0.15)
        self.profile_curve = self.profile_plot.plot(
            pen=pg.mkPen("#8D6E63", width=1), fillLevel=0, brush=(141, 110, 99, 80))
        right.addWidget(self.profile_plot)

        right.addWidget(QLabel("Navn på løypa:"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("F.eks. «Torvet – Skistua»")
        right.addWidget(self.name_edit)

        right.addStretch(1)
        credit = QLabel("Ruting: BRouter · Søk og veidata: © OpenStreetMap")
        credit.setStyleSheet("color: #757575; font-size: 10px;")
        credit.setWordWrap(True)
        right.addWidget(credit)

        bottom = QHBoxLayout()
        cancel_btn = QPushButton("Avbryt")
        cancel_btn.clicked.connect(self.reject)
        self.use_btn = QPushButton("Lagre og bruk")
        self.use_btn.setObjectName("startButton")
        self.use_btn.setEnabled(False)
        self.use_btn.clicked.connect(self._on_use)
        bottom.addWidget(cancel_btn)
        bottom.addWidget(self.use_btn)
        right.addLayout(bottom)

        root.addWidget(panel)

        self._route_timer = QTimer(self)
        self._route_timer.setSingleShot(True)
        self._route_timer.setInterval(ROUTE_DEBOUNCE_MS)
        self._route_timer.timeout.connect(self._request_route)

    @staticmethod
    def _bold(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet("font-weight: bold; margin-top: 6px;")
        return lbl

    # ---------- punkter ----------

    def _on_map_clicked(self, lat: float, lon: float):
        self._add_point(rb.Waypoint(lat, lon, ""))

    def _add_point(self, wp: rb.Waypoint):
        if len(self._waypoints) >= rb.MAX_WAYPOINTS:
            self.status_label.setText(f"Maks {rb.MAX_WAYPOINTS} punkter.")
            return
        self._waypoints.append(wp)
        self._points_changed()

    def _undo_point(self):
        if self._waypoints:
            self._waypoints.pop()
            self._points_changed()

    def _clear_points(self):
        self._waypoints.clear()
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(0)
        self.preset_combo.blockSignals(False)
        self.preset_desc.setText("")
        self._points_changed()

    def _points_changed(self):
        self.point_list.clear()
        for i, wp in enumerate(self._waypoints, 1):
            label = wp.name or f"{wp.lat:.5f}, {wp.lon:.5f}"
            self.point_list.addItem(f"{i}. {label}")
        self.map.set_waypoints([(w.lat, w.lon, w.name) for w in self._waypoints])
        self._schedule_route()

    def _on_preset_chosen(self, _index: int):
        preset = self.preset_combo.currentData()
        if not preset:
            return
        self.preset_desc.setText(preset.description)
        self._waypoints = list(preset.waypoints)
        self.profile_combo.blockSignals(True)
        self.profile_combo.setCurrentIndex(max(0, self.profile_combo.findData(preset.profile)))
        self.profile_combo.blockSignals(False)
        self.return_check.blockSignals(True)
        self.return_check.setChecked(False)
        self.return_check.blockSignals(False)
        self.name_edit.setText(preset.name)
        self.map.fit_points([(w.lat, w.lon) for w in self._waypoints])
        self._points_changed()

    # ---------- ruting ----------

    def _schedule_route(self, *_args):
        self.use_btn.setEnabled(False)
        if len(self._waypoints) < 2:
            self.route = None
            self.map.set_route([])
            self.profile_curve.setData([], [])
            self.status_label.setText("Legg til minst to punkter.")
            self._abort_route_request()
            return
        self.status_label.setText("Beregner rute …")
        self._route_timer.start()

    def _abort_route_request(self):
        if self._route_reply is not None:
            reply = self._route_reply
            self._route_reply = None
            reply.abort()

    def _request_route(self):
        waypoints = list(self._waypoints)
        if self.return_check.isChecked():
            waypoints = rb.with_return_trip(waypoints)
        try:
            url = rb.brouter_url(waypoints, self.profile_combo.currentData())
        except ValueError as e:
            self.status_label.setText(str(e))
            return
        self._abort_route_request()
        self._route_generation += 1
        generation = self._route_generation
        reply = network_get(url)
        self._route_reply = reply
        reply.finished.connect(lambda r=reply, g=generation: self._on_route_reply(r, g))

    def _on_route_reply(self, reply: QNetworkReply, generation: int):
        try:
            if generation != self._route_generation:
                return  # et nyere svar er på vei
            self._route_reply = None
            err = reply.error()
            if err == QNetworkReply.NetworkError.OperationCanceledError:
                return
            body = bytes(reply.readAll()).decode("utf-8", "replace")
            if err != QNetworkReply.NetworkError.NoError and not body.strip():
                self.status_label.setText(
                    f"Fikk ikke kontakt med rutetjenesten ({reply.errorString()}). "
                    "Sjekk nettet og prøv igjen.")
                return
            name = self.name_edit.text().strip() or "Min løype"
            try:
                route = rb.parse_brouter_geojson(body, name)
            except ValueError as e:
                self.route = None
                self.map.set_route([])
                self.profile_curve.setData([], [])
                self.status_label.setText(str(e))
                return
            self._show_route(route)
            self._fix_structures(route, generation)
        finally:
            reply.deleteLater()

    def _fix_structures(self, route: Route, generation: int):
        """Henter broer/tunneler og retter høyden der (terrengdata gir
        ellers en dump ned til elva under hver bro)."""
        def done(structures):
            if generation != self._route_generation or self.route is not route:
                return
            if not structures:
                return
            fixed = structs.apply_to_route(route, structures)
            if fixed:
                self._show_route(route)
                self.status_label.setText(
                    self.status_label.text() + f"<br>Høyde rettet på {structs.describe(fixed)}.")
        self._structures.fetch([(p.lat, p.lon) for p in route.points], done)

    def _show_route(self, route: Route):
        self.route = route
        pts = [(p.lat, p.lon) for p in route.points]
        self.map.set_route(pts, [p.distance_m for p in route.points])
        dist = [p.distance_m / 1000 for p in route.points]
        elev = [p.elevation_m for p in route.points]
        self.profile_curve.setData(dist, elev)
        if elev:
            low = min(elev)
            self.profile_curve.setFillLevel(low - 5)
        km = route.total_distance_m / 1000
        gain = route.total_elevation_gain_m
        grades = [route.grade_at_distance(d * 1000, 100) for d in _steps(km, 0.1)]
        steepest = max(grades) if grades else 0.0
        self.status_label.setText(
            f"<b>{km:.1f} km</b> · {gain:.0f} høydemeter · bratteste {steepest:.0f} %")
        self.use_btn.setEnabled(True)

    # ---------- søk ----------

    def _on_search(self):
        query = self.search_edit.text().strip()
        if not query:
            return
        if self._search_reply is not None:
            self._search_reply.abort()
        reply = network_get(rb.nominatim_url(query, self.map.center_latlon()))
        self._search_reply = reply
        reply.finished.connect(lambda r=reply: self._on_search_reply(r))

    def _on_search_reply(self, reply: QNetworkReply):
        try:
            if reply is not self._search_reply:
                return
            self._search_reply = None
            if reply.error() != QNetworkReply.NetworkError.NoError:
                if reply.error() != QNetworkReply.NetworkError.OperationCanceledError:
                    QMessageBox.warning(self, "Søk", f"Søket feilet: {reply.errorString()}")
                return
            try:
                results = rb.parse_nominatim(bytes(reply.readAll()).decode("utf-8", "replace"))
            except ValueError:
                results = []
            if not results:
                QMessageBox.information(self, "Søk", "Fant ingen steder med det navnet.")
                return
            menu = QMenu(self)
            for wp in results:
                sub = menu.addMenu(wp.name)
                sub.addAction("Vis på kartet").triggered.connect(
                    lambda _c=False, w=wp: self.map.center_on(w.lat, w.lon, zoom=15))
                sub.addAction("Legg til som punkt").triggered.connect(
                    lambda _c=False, w=wp: (self.map.center_on(w.lat, w.lon), self._add_point(w)))
            menu.exec(self.search_edit.mapToGlobal(self.search_edit.rect().bottomLeft()))
        finally:
            reply.deleteLater()

    # ---------- lagring ----------

    def _on_use(self):
        if not self.route:
            return
        name = self.name_edit.text().strip()
        if not name:
            first = self._waypoints[0].name if self._waypoints else ""
            last = self._waypoints[-1].name if self._waypoints else ""
            name = f"{first} – {last}" if first and last else "Min løype"
        self.route.name = name
        try:
            self.saved_path = rb.save_route_gpx(self.route, routes_dir())
        except OSError as e:
            QMessageBox.warning(self, "Kunne ikke lagre", f"Løypa ble ikke lagret: {e}")
            return
        self.accept()

    def done(self, result):
        self._route_timer.stop()
        self._abort_route_request()
        self._structures.abort()
        if self._search_reply is not None:
            self._search_reply.abort()
        super().done(result)


def _steps(total: float, step: float):
    x = 0.0
    while x <= total:
        yield x
        x += step
