"""
Viser fremgang over tid: en trappetrinn-graf over FTP-verdien slik den
faktisk var da hver økt ble kjørt (endres bare når du oppdaterer FTP,
typisk etter en bekreftet FTP-test), pluss en liste over alle
gjennomførte økter.
"""
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QListWidget
import pyqtgraph as pg

from data import library_db


class HistoryDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Fremgang")
        self.resize(700, 550)

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("FTP over tid (røde punkter = bekreftet FTP-test):"))
        self.ftp_plot = pg.PlotWidget()
        self.ftp_plot.setLabel("left", "FTP (W)")
        self.ftp_plot.setLabel("bottom", "Økt-nummer (kronologisk)")
        self.ftp_plot.showGrid(x=True, y=True, alpha=0.15)
        self.ftp_plot.setFixedHeight(220)
        self.ftp_curve = self.ftp_plot.plot(pen=pg.mkPen("#4FC3F7", width=2))
        self.ftp_test_markers = pg.ScatterPlotItem(
            size=12, brush=pg.mkBrush("#FF5252"), pen=pg.mkPen("w", width=1)
        )
        self.ftp_plot.addItem(self.ftp_test_markers)
        layout.addWidget(self.ftp_plot)

        self.weekly_label = QLabel("")
        self.weekly_label.setWordWrap(True)
        layout.addWidget(self.weekly_label)

        layout.addWidget(QLabel("Fullførte økter (nyeste øverst):"))
        self.history_list = QListWidget()
        layout.addWidget(self.history_list)

        close_button = QPushButton("Lukk")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)

        self._load_data()

    def _load_data(self):
        sessions = library_db.list_session_history()

        xs, ys = [], []
        test_xs, test_ys = [], []
        for i, s in enumerate(sessions):
            xs.append(i)
            ys.append(s.ftp_at_time)
            if s.is_ftp_test and s.computed_ftp:
                test_xs.append(i)
                test_ys.append(s.computed_ftp)

        self.ftp_curve.setData(xs, ys)
        if test_xs:
            self.ftp_test_markers.setData(test_xs, test_ys)

        self.weekly_label.setText(self._weekly_summary(sessions))

        self.history_list.clear()
        for s in reversed(sessions):
            date_str = s.timestamp[:16].replace("T", " ")
            marker = "  🎯 FTP-test" if s.is_ftp_test else ""
            hr_text = f", puls {s.avg_heart_rate:.0f}" if s.avg_heart_rate else ""
            load_text = ""
            if s.normalized_power_w:
                load_text = f", NP {s.normalized_power_w}W"
                if s.tss is not None and s.intensity_factor is not None:
                    load_text += f", IF {s.intensity_factor:.2f}, TSS {s.tss:.0f}"
            self.history_list.addItem(
                f"{date_str} - {s.session_name} ({s.duration_s // 60} min, "
                f"snitt {s.avg_power_w:.0f}W, maks {s.max_power_w}W{load_text}{hr_text}){marker}"
            )

        if not sessions:
            self.history_list.addItem("Ingen fullførte økter registrert ennå.")

    @staticmethod
    def _weekly_summary(sessions, weeks: int = 6) -> str:
        """Treningsbelastning (TSS) og tid per uke, siste ukene. Økter fra
        før belastning ble beregnet teller bare med i tiden."""
        from datetime import datetime
        per_week: dict[tuple[int, int], list[float]] = {}
        for s in sessions:
            try:
                when = datetime.fromisoformat(s.timestamp).astimezone()
            except ValueError:
                continue
            iso = when.isocalendar()
            entry = per_week.setdefault((iso[0], iso[1]), [0.0, 0.0])
            entry[0] += s.tss or 0.0
            entry[1] += s.duration_s / 3600.0
        if not per_week:
            return ""
        parts = [
            f"uke {week}: TSS {tss:.0f} ({hours:.1f} t)"
            for (_, week), (tss, hours) in sorted(per_week.items())[-weeks:]
        ]
        return "Belastning per uke – " + "  |  ".join(parts)
