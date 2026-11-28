"""
"Restitusjon"-vinduet: henter HRV, søvn, hvilepuls, Body Battery, stress
og aktiviteter fra Garmins offisielle Personal API, viser dagsform og
trender, og lagrer en rapport som kan brukes i analysen før neste
treningsblokk.
"""
import json
import logging
import shutil
import threading
from datetime import date, timedelta
from typing import Optional

import pyqtgraph as pg
from PyQt6.QtCore import QDate, QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDateEdit, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from config import garmin_personal_key
from data import garmin_health

logger = logging.getLogger(__name__)

_LEVEL_STYLE = {
    "grønn": ("#E8F5E9", "#2E7D32", "🟢"),
    "gul": ("#FFF8E1", "#F57F17", "🟡"),
    "rød": ("#FFEBEE", "#C62828", "🔴"),
    "ukjent": ("#ECEFF1", "#546E7A", "⚪"),
}
_HRV_STATUS = {"BALANCED": "Balansert", "UNBALANCED": "Ubalansert", "LOW": "Lav", "POOR": "Svak"}
_WEEKDAYS = ["man", "tir", "ons", "tor", "fre", "lør", "søn"]


class _Result(QObject):
    finished = pyqtSignal(bool, object)


def _fmt(value, decimals=0, suffix=""):
    if value is None:
        return "–"
    return f"{value:.{decimals}f}{suffix}".replace(".", ",")


class HealthDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Restitusjon – data fra Garmin")
        self.resize(1000, 880)
        self._report: Optional[dict] = None
        self._build_ui()
        self._refresh_key_state()
        latest = garmin_health.load_latest_report()
        if latest:
            self._show_report(latest)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        layout = QVBoxLayout(self)

        # --- Nøkkel ---
        key_frame = QFrame()
        key_frame.setObjectName("keyFrame")
        key_frame.setStyleSheet("QFrame#keyFrame { background: #FFFFFF; border: 1px solid #CFD8DC;"
                                " border-radius: 6px; }")
        key_layout = QVBoxLayout(key_frame)
        info = QLabel(
            f'Garmin Personal API-nøkkel – lag den på <a href="{garmin_health.KEY_PAGE_URL}">'
            "Garmin Connect → Innstillinger → Personal API Key</a>. "
            "Nøkkelen lagres bare på denne maskinen. Ikke del den med noen."
        )
        info.setOpenExternalLinks(True)
        info.setWordWrap(True)
        info.setStyleSheet("background: transparent;")
        key_layout.addWidget(info)

        row = QHBoxLayout()
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("Lim inn nøkkelen her")
        row.addWidget(self.key_input, stretch=1)
        self.expiry_check = QCheckBox("Utløper")
        self.expiry_check.setStyleSheet("background: transparent;")
        row.addWidget(self.expiry_check)
        self.expiry_edit = QDateEdit()
        self.expiry_edit.setCalendarPopup(True)
        self.expiry_edit.setDisplayFormat("dd.MM.yyyy")
        d = date.today() + timedelta(days=365)
        self.expiry_edit.setDate(QDate(d.year, d.month, d.day))
        row.addWidget(self.expiry_edit)
        save_btn = QPushButton("Lagre nøkkel")
        save_btn.clicked.connect(self._on_save_key)
        row.addWidget(save_btn)
        self.test_btn = QPushButton("Test nøkkel")
        self.test_btn.clicked.connect(self._on_test_key)
        row.addWidget(self.test_btn)
        forget_btn = QPushButton("Glem nøkkel")
        forget_btn.clicked.connect(self._on_forget_key)
        row.addWidget(forget_btn)
        key_layout.addLayout(row)
        self.key_status = QLabel("")
        self.key_status.setStyleSheet("background: transparent; color: #546E7A;")
        key_layout.addWidget(self.key_status)
        layout.addWidget(key_frame)

        # --- Hent ---
        fetch_row = QHBoxLayout()
        self.fetch_btn = QPushButton(f"⟳ Hent data fra Garmin (siste {garmin_health.BASELINE_DAYS} dager)")
        self.fetch_btn.setObjectName("startButton")
        self.fetch_btn.clicked.connect(self._on_fetch)
        fetch_row.addWidget(self.fetch_btn)
        self.report_label = QLabel("")
        self.report_label.setStyleSheet("color: #607D8B;")
        fetch_row.addWidget(self.report_label, stretch=1)
        self.save_btn = QPushButton("Lagre rapport for analyse …")
        self.save_btn.setToolTip("Lagrer rapporten som en .json-fil du kan laste opp til Claude "
                                 "når treningsblokka skal gjennomgås.")
        self.save_btn.clicked.connect(self._on_save_report)
        self.save_btn.setEnabled(False)
        fetch_row.addWidget(self.save_btn)
        layout.addLayout(fetch_row)

        # --- Dagsform ---
        self.banner = QLabel("Ingen data hentet ennå.")
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet("padding: 10px; border-radius: 6px; background: #ECEFF1;")
        layout.addWidget(self.banner)

        tiles = QGridLayout()
        self._tiles = {}
        for i, (key, title) in enumerate([
            ("hrv", "HRV i natt"), ("hrv7", "HRV snitt 7 d / normalt"),
            ("rhr", "Hvilepuls i dag / normalt"), ("sleep", "Søvn snitt 7 d"),
        ]):
            box = QFrame()
            box.setObjectName("tile")
            box.setStyleSheet("QFrame#tile { background: #FFFFFF; border: 1px solid #CFD8DC; border-radius: 6px; }")
            v = QVBoxLayout(box)
            t = QLabel(title)
            t.setStyleSheet("background: transparent; color: #607D8B; font-size: 11px;")
            val = QLabel("–")
            val.setStyleSheet("background: transparent; font-size: 20px; font-weight: 600;")
            v.addWidget(t)
            v.addWidget(val)
            tiles.addWidget(box, 0, i)
            self._tiles[key] = val
        layout.addLayout(tiles)

        # --- Grafer ---
        plots = QHBoxLayout()
        self.hrv_plot = pg.PlotWidget(title="HRV i natt (ms)")
        self.rhr_plot = pg.PlotWidget(title="Hvilepuls (slag/min)")
        for p in (self.hrv_plot, self.rhr_plot):
            p.setBackground("#FFFFFF")
            p.showGrid(x=False, y=True, alpha=0.15)
            p.setFixedHeight(180)
            p.setMouseEnabled(x=False, y=False)
            plots.addWidget(p)
        layout.addLayout(plots)

        # --- Tabell siste 14 dager ---
        layout.addWidget(QLabel(f"Siste {garmin_health.TABLE_DAYS} dager:"))
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Dato", "HRV", "HRV-status", "Hvilepuls", "Søvn", "Søvnscore", "Body Battery", "Stress"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, stretch=2)

        layout.addWidget(QLabel("Aktiviteter i Garmin siste 14 dager:"))
        self.activity_list = QListWidget()
        layout.addWidget(self.activity_list, stretch=1)

        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("Veiledende vurdering basert på dine egne normalverdier – ikke medisinsk råd."))
        bottom.addStretch()
        close = QPushButton("Lukk")
        close.clicked.connect(self.accept)
        bottom.addWidget(close)
        layout.addLayout(bottom)

    # ---------------------------------------------------------------- Nøkkel
    def _refresh_key_state(self):
        stored = garmin_personal_key.load_key()
        self.fetch_btn.setEnabled(stored is not None)
        self.test_btn.setEnabled(stored is not None)
        if not stored:
            self.key_status.setText("Ingen nøkkel lagret.")
            return
        text = "✔ Nøkkel lagret."
        if stored.expires:
            try:
                exp = date.fromisoformat(stored.expires)
                left = (exp - date.today()).days
                text += f" Utløper {exp.strftime('%d.%m.%Y')}"
                if left < 0:
                    text += " – UTLØPT, lag en ny hos Garmin."
                elif left <= 14:
                    text += f" – om {left} dager, lag en ny snart."
                else:
                    text += "."
            except ValueError:
                pass
        self.key_status.setText(text)

    def _on_save_key(self):
        key = self.key_input.text().strip()
        if not key:
            QMessageBox.warning(self, "Mangler nøkkel", "Lim inn nøkkelen fra Garmin først.")
            return
        expires = None
        if self.expiry_check.isChecked():
            q = self.expiry_edit.date()
            expires = date(q.year(), q.month(), q.day()).isoformat()
        garmin_personal_key.save_key(key, expires)
        self.key_input.clear()
        self._refresh_key_state()
        self._on_test_key()

    def _on_forget_key(self):
        garmin_personal_key.forget_key()
        self._refresh_key_state()

    def _on_test_key(self):
        stored = garmin_personal_key.load_key()
        if not stored:
            return
        self.key_status.setText("Tester nøkkelen …")
        self._run(lambda: garmin_health.test_key(stored.api_key), self._on_test_done)

    def _on_test_done(self, ok: bool, result):
        self._refresh_key_state()
        if ok:
            self.key_status.setText(self.key_status.text() + "  " + result)
        else:
            QMessageBox.warning(self, "Nøkkelen virker ikke", result)

    # ---------------------------------------------------------------- Henting
    def _run(self, work, on_done):
        result = _Result(self)
        result.finished.connect(on_done)

        def target():
            try:
                result.finished.emit(True, work())
            except Exception as e:
                logger.exception("Garmin Personal API-kall feilet")
                result.finished.emit(False, str(e))

        threading.Thread(target=target, daemon=True).start()

    def _on_fetch(self):
        stored = garmin_personal_key.load_key()
        if not stored:
            return
        self.fetch_btn.setEnabled(False)
        self.fetch_btn.setText("Henter …")
        self._run(lambda: garmin_health.fetch_report(stored.api_key), self._on_fetch_done)

    def _on_fetch_done(self, ok: bool, result):
        self.fetch_btn.setEnabled(True)
        self.fetch_btn.setText(f"⟳ Hent data fra Garmin (siste {garmin_health.BASELINE_DAYS} dager)")
        if not ok:
            QMessageBox.warning(self, "Kunne ikke hente data", result)
            return
        self._show_report(result)
        if result.get("errors"):
            QMessageBox.information(
                self, "Noe data mangler",
                "Disse delene kunne ikke hentes:\n"
                + "\n".join(f"• {k}: {v}" for k, v in result["errors"].items()),
            )

    # ---------------------------------------------------------------- Visning
    def _show_report(self, report: dict):
        self._report = report
        self.save_btn.setEnabled(True)
        self.report_label.setText(f"Sist hentet {report.get('generated_at', '')[:16].replace('T', ' kl. ')}")

        a = report.get("assessment", {})
        bg, fg, icon = _LEVEL_STYLE.get(a.get("level"), _LEVEL_STYLE["ukjent"])
        flags = "".join(f"<br>• {f}" for f in a.get("flags", []))
        self.banner.setText(f"<b>{icon} Dagsform: {a.get('text', '')}</b>{flags}")
        self.banner.setStyleSheet(f"padding: 10px; border-radius: 6px; background: {bg}; color: {fg};")

        status = _HRV_STATUS.get(str(a.get("hrv_status") or "").upper(), a.get("hrv_status") or "")
        self._tiles["hrv"].setText(f"{_fmt(a.get('hrv_last'), 0, ' ms')}  {status}".strip())
        self._tiles["hrv7"].setText(f"{_fmt(a.get('hrv_recent_7d'))} / {_fmt(a.get('hrv_baseline'))} ms")
        self._tiles["rhr"].setText(f"{_fmt(a.get('rhr_last'))} / {_fmt(a.get('rhr_baseline'))}")
        self._tiles["sleep"].setText(
            f"{_fmt(a.get('sleep_recent_7d_h'), 1, ' t')}"
            + (f"  ({_fmt(a.get('sleep_score_recent_7d'))})" if a.get("sleep_score_recent_7d") else "")
        )

        days = report.get("days", [])
        self._plot(self.hrv_plot, days, "hrv_night", "#4FC3F7", band=("hrv_base_low", "hrv_base_high"))
        self._plot(self.rhr_plot, days, "rhr", "#FF8A65")

        recent = days[-garmin_health.TABLE_DAYS:][::-1]
        self.table.setRowCount(len(recent))
        for row, d in enumerate(recent):
            day = date.fromisoformat(d["date"])
            bb = (f"{_fmt(d.get('bb_low'))}–{_fmt(d.get('bb_high'))}"
                  if d.get("bb_low") is not None or d.get("bb_high") is not None else "–")
            values = [
                f"{_WEEKDAYS[day.weekday()]} {day.day}.{day.month}",
                _fmt(d.get("hrv_night"), 0, " ms"),
                _HRV_STATUS.get(str(d.get("hrv_status") or "").upper(), d.get("hrv_status") or "–"),
                _fmt(d.get("rhr")),
                _fmt(d.get("sleep_h"), 1, " t"),
                _fmt(d.get("sleep_score")),
                bb,
                _fmt(d.get("stress_avg")),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)

        self.activity_list.clear()
        cutoff = (date.today() - timedelta(days=garmin_health.TABLE_DAYS - 1)).isoformat()
        acts = [x for x in report.get("activities", []) if (x.get("date") or "") >= cutoff]
        for x in reversed(acts):
            parts = [x.get("date") or "", x.get("name") or x.get("type") or "Aktivitet"]
            if x.get("duration_min"):
                parts.append(f"{x['duration_min']} min")
            if x.get("distance_km"):
                parts.append(f"{_fmt(x['distance_km'], 1)} km")
            if x.get("avg_hr"):
                parts.append(f"snittpuls {_fmt(x['avg_hr'])}")
            if x.get("avg_power"):
                parts.append(f"{_fmt(x['avg_power'])} W")
            if x.get("training_load"):
                parts.append(f"belastning {_fmt(x['training_load'])}")
            self.activity_list.addItem("  ·  ".join(parts))
        if not acts:
            self.activity_list.addItem("Ingen aktiviteter funnet.")

    def _plot(self, plot: pg.PlotWidget, days: list, key: str, color: str, band=None):
        plot.clear()
        xs = [i for i, d in enumerate(days) if d.get(key) is not None]
        ys = [days[i][key] for i in xs]
        if band:
            lows = [(i, days[i].get(band[0]), days[i].get(band[1])) for i in range(len(days))
                    if days[i].get(band[0]) is not None and days[i].get(band[1]) is not None]
            if lows:
                bx = [i for i, _, _ in lows]
                low = plot.plot(bx, [lo for _, lo, _ in lows], pen=pg.mkPen("#A5D6A7", width=1))
                high = plot.plot(bx, [hi for _, _, hi in lows], pen=pg.mkPen("#A5D6A7", width=1))
                plot.addItem(pg.FillBetweenItem(low, high, brush=pg.mkBrush(165, 214, 167, 60)))
        if xs:
            plot.plot(xs, ys, pen=pg.mkPen(color, width=2), symbol="o", symbolSize=5,
                      symbolBrush=color, symbolPen=None)
        ticks = [(i, f"{date.fromisoformat(d['date']).day}.{date.fromisoformat(d['date']).month}")
                 for i, d in enumerate(days) if i % 7 == len(days) % 7 or i == len(days) - 1]
        plot.getAxis("bottom").setTicks([ticks])

    def _on_save_report(self):
        if not self._report:
            return
        default = f"garmin_helse_{date.today().isoformat()}.json"
        path, _ = QFileDialog.getSaveFileName(self, "Lagre rapport for analyse", default, "Rapport (*.json)")
        if not path:
            return
        try:
            src = self._report.get("saved_path")
            if src:
                shutil.copyfile(src, path)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(self._report, f, indent=2, ensure_ascii=False)
            QMessageBox.information(
                self, "Rapport lagret",
                f"Lagret til {path}.\n\nLast den opp til Claude når treningsblokka skal gjennomgås, "
                "sammen med en beskjed om hvordan øktene har kjentes.",
            )
        except Exception as e:
            QMessageBox.warning(self, "Feil ved lagring", str(e))
