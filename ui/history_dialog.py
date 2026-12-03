"""
Viser fremgang over tid: en trappetrinn-graf over FTP-verdien slik den
faktisk var da hver økt ble kjørt (endres bare når du oppdaterer FTP,
typisk etter en bekreftet FTP-test), pluss en liste over alle
gjennomførte økter.
"""
import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget, QListWidgetItem,
    QComboBox, QLineEdit, QDialogButtonBox, QFormLayout, QMessageBox,
)
import pyqtgraph as pg

from data import library_db

logger = logging.getLogger(__name__)

RPE_CHOICES = [
    (None, "Ikke satt"),
    (1, "1 – svært lett"), (2, "2 – svært lett"), (3, "3 – lett"), (4, "4 – lett"),
    (5, "5 – moderat"), (6, "6 – moderat"), (7, "7 – hardt"), (8, "8 – hardt"),
    (9, "9 – maks"), (10, "10 – maks"),
]


class FeedbackDialog(QDialog):
    """Enkel dialog for å sette/endre opplevd anstrengelse (RPE) og notat."""

    def __init__(self, parent, record: library_db.SessionHistoryRecord):
        super().__init__(parent)
        self.setWindowTitle("Anstrengelse og notat")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<b>{record.session_name}</b>  ({record.timestamp[:16].replace('T', ' ')})"))
        form = QFormLayout()
        self.rpe = QComboBox()
        for value, label in RPE_CHOICES:
            self.rpe.addItem(label, value)
        index = next((i for i, (v, _) in enumerate(RPE_CHOICES) if v == record.rpe), 0)
        self.rpe.setCurrentIndex(index)
        self.rpe.setToolTip("Opplevd anstrengelse 1–10: 1–2 svært lett … 9–10 maks")
        form.addRow("Anstrengelse (RPE):", self.rpe)
        self.note = QLineEdit(record.note or "")
        self.note.setMaxLength(300)
        self.note.setPlaceholderText("Kort notat (valgfritt)")
        form.addRow("Notat:", self.note)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Lagre")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Avbryt")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return self.rpe.currentData(), self.note.text()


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

        layout.addWidget(QLabel("Fullførte økter (nyeste øverst) – dobbeltklikk for å sette anstrengelse/notat:"))
        self.history_list = QListWidget()
        self.history_list.itemDoubleClicked.connect(lambda _item: self._edit_feedback())
        layout.addWidget(self.history_list)

        row = QHBoxLayout()
        self.feedback_button = QPushButton("Anstrengelse og notat …")
        self.feedback_button.setToolTip("Sett eller endre opplevd anstrengelse (RPE 1–10) og notat på valgt økt")
        self.feedback_button.clicked.connect(self._edit_feedback)
        row.addWidget(self.feedback_button)
        row.addStretch()
        layout.addLayout(row)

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
            feel = f"  · RPE {s.rpe}" if s.rpe else ""
            if s.note:
                feel += f"  · «{' '.join(s.note.split())}»"
            item = QListWidgetItem(
                f"{date_str} - {s.session_name} ({s.duration_s // 60} min, "
                f"snitt {s.avg_power_w:.0f}W, maks {s.max_power_w}W{load_text}{hr_text}){marker}{feel}"
            )
            item.setData(Qt.ItemDataRole.UserRole, s.id)
            self.history_list.addItem(item)

        if not sessions:
            self.history_list.addItem("Ingen fullførte økter registrert ennå.")
        self.feedback_button.setEnabled(bool(sessions))

    def _edit_feedback(self):
        item = self.history_list.currentItem()
        session_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not session_id:
            return
        record = library_db.get_session_history(session_id)
        if record is None:
            return
        dialog = FeedbackDialog(self, record)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        rpe, note = dialog.values()
        try:
            library_db.set_session_feedback(session_id, rpe=rpe, note=note)
        except Exception as e:
            logger.exception("Kunne ikke lagre RPE/notat")
            QMessageBox.warning(self, "Kunne ikke lagre", str(e))
            return
        row = self.history_list.currentRow()
        self._load_data()
        self.history_list.setCurrentRow(row)
        schedule = getattr(self.parent(), "_schedule_obsidian_export", None)
        if schedule:
            schedule()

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
