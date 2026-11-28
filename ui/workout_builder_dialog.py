"""
Dialog for å designe egne treningsøkter fra bunnen av: legg til segmenter
(oppvarming, jevn effekt, intervaller, nedtrapping), se en live
forhåndsvisning i profilgrafen, og lagre resultatet direkte i biblioteket.
"""
from dataclasses import dataclass

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QSpinBox, QLineEdit, QListWidget, QMessageBox, QWidget
)

from data import library_db
from workout.parser import Workout, WorkoutSegment, parse_zwo_string
from workout.zwo_builder import (
    build_zwo, steady_state_tag, warmup_tag, cooldown_tag, intervals_tag,
)
from ui.workout_profile import WorkoutProfileWidget


@dataclass
class BuilderSegment:
    """Ett segment slik brukeren har definert det - før det bygges om til
    XML. Beholder rådataene (i stedet for kun XML-tekst) slik at listen
    lett kan vises/fjernes/bygges til forhåndsvisning."""
    kind: str  # "steady", "warmup", "cooldown", "intervals"
    duration_s: int
    power_low_pct: int
    power_high_pct: int
    repeat: int = 1
    off_duration_s: int = 0
    off_power_pct: int = 50

    def to_xml(self) -> str:
        if self.kind == "steady":
            return steady_state_tag(self.duration_s, self.power_low_pct / 100)
        elif self.kind == "warmup":
            return warmup_tag(self.duration_s, self.power_low_pct / 100, self.power_high_pct / 100)
        elif self.kind == "cooldown":
            return cooldown_tag(self.duration_s, self.power_low_pct / 100, self.power_high_pct / 100)
        elif self.kind == "intervals":
            return intervals_tag(
                self.repeat, self.duration_s, self.off_duration_s,
                self.power_low_pct / 100, self.off_power_pct / 100,
            )
        raise ValueError(f"Ukjent segmenttype: {self.kind}")

    def summary(self) -> str:
        minutes = self.duration_s // 60
        seconds = self.duration_s % 60
        dur_text = f"{minutes}:{seconds:02d}"
        if self.kind == "steady":
            return f"Jevn effekt: {dur_text} @ {self.power_low_pct}% FTP"
        elif self.kind == "warmup":
            return f"Oppvarming: {dur_text}, {self.power_low_pct}%→{self.power_high_pct}% FTP"
        elif self.kind == "cooldown":
            return f"Nedtrapping: {dur_text}, {self.power_low_pct}%→{self.power_high_pct}% FTP"
        elif self.kind == "intervals":
            off_min, off_sec = divmod(self.off_duration_s, 60)
            return (
                f"Intervaller: {self.repeat}x ({dur_text} @ {self.power_low_pct}% / "
                f"{off_min}:{off_sec:02d} @ {self.off_power_pct}% FTP)"
            )
        return "?"


class WorkoutBuilderDialog(QDialog):
    def __init__(self, parent, ftp_watts: int):
        super().__init__(parent)
        self.setWindowTitle("Design egen økt")
        self.resize(700, 650)
        self._ftp_watts = ftp_watts
        self._segments: list[BuilderSegment] = []

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # --- Navn/beskrivelse/kategori ---
        meta_row = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Navn på økten")
        self.category_combo = QComboBox()
        for label, key in [
            ("Terskel/FTP", "terskel"), ("VO2maks", "vo2maks"),
            ("Utholdenhet", "utholdenhet"), ("Anaerob/sprint", "anaerob"),
            ("Restitusjon", "restitusjon"), ("Egen", "egen"),
        ]:
            self.category_combo.addItem(label, key)
        meta_row.addWidget(QLabel("Navn:"))
        meta_row.addWidget(self.name_input, stretch=1)
        meta_row.addWidget(QLabel("Kategori:"))
        meta_row.addWidget(self.category_combo)
        layout.addLayout(meta_row)

        # --- Legg til segment ---
        add_row = QHBoxLayout()
        self.segment_type_combo = QComboBox()
        self.segment_type_combo.addItem("Jevn effekt", "steady")
        self.segment_type_combo.addItem("Oppvarming (ramp opp)", "warmup")
        self.segment_type_combo.addItem("Nedtrapping (ramp ned)", "cooldown")
        self.segment_type_combo.addItem("Intervaller", "intervals")
        self.segment_type_combo.currentIndexChanged.connect(self._update_field_visibility)

        self.duration_min_input = QSpinBox()
        self.duration_min_input.setRange(0, 180)
        self.duration_min_input.setValue(5)
        self.duration_sec_input = QSpinBox()
        self.duration_sec_input.setRange(0, 59)
        self.duration_sec_input.setSingleStep(5)

        self.power_low_input = QSpinBox()
        self.power_low_input.setRange(0, 250)
        self.power_low_input.setValue(70)
        self.power_low_input.setSuffix("%")

        self.power_high_input = QSpinBox()
        self.power_high_input.setRange(0, 250)
        self.power_high_input.setValue(90)
        self.power_high_input.setSuffix("%")

        self.repeat_input = QSpinBox()
        self.repeat_input.setRange(1, 30)
        self.repeat_input.setValue(4)

        self.off_duration_min_input = QSpinBox()
        self.off_duration_min_input.setRange(0, 30)
        self.off_duration_sec_input = QSpinBox()
        self.off_duration_sec_input.setRange(0, 59)
        self.off_duration_sec_input.setSingleStep(5)
        self.off_duration_sec_input.setValue(30)

        self.off_power_input = QSpinBox()
        self.off_power_input.setRange(0, 250)
        self.off_power_input.setValue(50)
        self.off_power_input.setSuffix("%")

        add_row.addWidget(self.segment_type_combo)
        layout.addLayout(add_row)

        fields_row = QHBoxLayout()
        fields_row.addWidget(QLabel("Varighet:"))
        fields_row.addWidget(self.duration_min_input)
        fields_row.addWidget(QLabel("min"))
        fields_row.addWidget(self.duration_sec_input)
        fields_row.addWidget(QLabel("sek"))
        fields_row.addWidget(QLabel("Effekt:"))
        fields_row.addWidget(self.power_low_input)
        self.power_high_label = QLabel("→")
        fields_row.addWidget(self.power_high_label)
        fields_row.addWidget(self.power_high_input)
        layout.addLayout(fields_row)

        self.intervals_row_widget = QWidget()
        intervals_row = QHBoxLayout(self.intervals_row_widget)
        intervals_row.setContentsMargins(0, 0, 0, 0)
        intervals_row.addWidget(QLabel("Repetisjoner:"))
        intervals_row.addWidget(self.repeat_input)
        intervals_row.addWidget(QLabel("Pause:"))
        intervals_row.addWidget(self.off_duration_min_input)
        intervals_row.addWidget(QLabel("min"))
        intervals_row.addWidget(self.off_duration_sec_input)
        intervals_row.addWidget(QLabel("sek"))
        intervals_row.addWidget(QLabel("Pause-effekt:"))
        intervals_row.addWidget(self.off_power_input)
        layout.addWidget(self.intervals_row_widget)

        add_button = QPushButton("Legg til segment i økten")
        add_button.clicked.connect(self._on_add_segment)
        layout.addWidget(add_button)

        # --- Liste over lagt-til segmenter ---
        layout.addWidget(QLabel("Segmenter i økten (i rekkefølge):"))
        self.segment_list = QListWidget()
        self.segment_list.setMaximumHeight(120)
        layout.addWidget(self.segment_list)

        list_buttons_row = QHBoxLayout()
        remove_button = QPushButton("Fjern valgt")
        remove_button.clicked.connect(self._on_remove_segment)
        move_up_button = QPushButton("Flytt opp")
        move_up_button.clicked.connect(lambda: self._on_move_segment(-1))
        move_down_button = QPushButton("Flytt ned")
        move_down_button.clicked.connect(lambda: self._on_move_segment(1))
        list_buttons_row.addWidget(remove_button)
        list_buttons_row.addWidget(move_up_button)
        list_buttons_row.addWidget(move_down_button)
        layout.addLayout(list_buttons_row)

        # --- Live forhåndsvisning ---
        layout.addWidget(QLabel("Forhåndsvisning:"))
        self.preview_widget = WorkoutProfileWidget()
        self.preview_widget.setFixedHeight(160)
        layout.addWidget(self.preview_widget)

        self.total_duration_label = QLabel("Total varighet: 0 min")
        layout.addWidget(self.total_duration_label)

        # --- Lagre/lukk ---
        bottom_row = QHBoxLayout()
        save_button = QPushButton("Lagre i biblioteket")
        save_button.clicked.connect(self._on_save_clicked)
        close_button = QPushButton("Lukk")
        close_button.clicked.connect(self.reject)
        bottom_row.addWidget(save_button)
        bottom_row.addWidget(close_button)
        layout.addLayout(bottom_row)

        self._update_field_visibility()

    def _update_field_visibility(self):
        kind = self.segment_type_combo.currentData()
        self.intervals_row_widget.setVisible(kind == "intervals")
        self.power_high_label.setVisible(kind in ("warmup", "cooldown"))
        self.power_high_input.setVisible(kind in ("warmup", "cooldown"))

    def _on_add_segment(self):
        kind = self.segment_type_combo.currentData()
        duration_s = self.duration_min_input.value() * 60 + self.duration_sec_input.value()
        if duration_s <= 0:
            QMessageBox.warning(self, "Ugyldig varighet", "Varighet må være over 0 sekunder.")
            return

        segment = BuilderSegment(
            kind=kind,
            duration_s=duration_s,
            power_low_pct=self.power_low_input.value(),
            power_high_pct=self.power_high_input.value(),
            repeat=self.repeat_input.value(),
            off_duration_s=self.off_duration_min_input.value() * 60 + self.off_duration_sec_input.value(),
            off_power_pct=self.off_power_input.value(),
        )
        self._segments.append(segment)
        self._refresh_segment_list()

    def _on_remove_segment(self):
        row = self.segment_list.currentRow()
        if row < 0:
            return
        del self._segments[row]
        self._refresh_segment_list()

    def _on_move_segment(self, direction: int):
        row = self.segment_list.currentRow()
        new_row = row + direction
        if row < 0 or not (0 <= new_row < len(self._segments)):
            return
        self._segments[row], self._segments[new_row] = self._segments[new_row], self._segments[row]
        self._refresh_segment_list()
        self.segment_list.setCurrentRow(new_row)

    def _refresh_segment_list(self):
        self.segment_list.clear()
        for segment in self._segments:
            self.segment_list.addItem(segment.summary())
        self._update_preview()

    def _build_current_workout(self) -> Workout:
        """Bygger en Workout-modell direkte fra segmentlisten, uten å gå
        via XML - brukes kun for live forhåndsvisning."""
        segments: list[WorkoutSegment] = []
        t = 0
        for seg in self._segments:
            if seg.kind == "steady":
                segments.append(WorkoutSegment(t, seg.duration_s, seg.power_low_pct / 100, seg.power_low_pct / 100))
                t += seg.duration_s
            elif seg.kind in ("warmup", "cooldown"):
                segments.append(WorkoutSegment(t, seg.duration_s, seg.power_low_pct / 100, seg.power_high_pct / 100))
                t += seg.duration_s
            elif seg.kind == "intervals":
                for _ in range(seg.repeat):
                    segments.append(WorkoutSegment(t, seg.duration_s, seg.power_low_pct / 100, seg.power_low_pct / 100))
                    t += seg.duration_s
                    segments.append(WorkoutSegment(t, seg.off_duration_s, seg.off_power_pct / 100, seg.off_power_pct / 100))
                    t += seg.off_duration_s
        return Workout(name=self.name_input.text() or "Egen økt", description="", segments=segments)

    def _update_preview(self):
        workout = self._build_current_workout()
        self.preview_widget.set_workout(workout, self._ftp_watts)
        self.total_duration_label.setText(f"Total varighet: {workout.total_duration_s // 60} min")

    def _on_save_clicked(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Mangler navn", "Gi økten et navn før du lagrer.")
            return
        if not self._segments:
            QMessageBox.warning(self, "Ingen segmenter", "Legg til minst ett segment før du lagrer.")
            return

        body_xml = "\n".join(seg.to_xml() for seg in self._segments)
        zwo_content = build_zwo(name, description="Egendefinert økt bygget i ErgTrener.", body_xml=body_xml)

        try:
            workout = parse_zwo_string(zwo_content)
        except Exception as e:
            QMessageBox.warning(self, "Feil i økten", f"Klarte ikke bygge gyldig økt: {e}")
            return

        category = self.category_combo.currentData()
        library_db.add_workout(
            name=name,
            category=category,
            duration_s=workout.total_duration_s,
            description="Egendefinert økt bygget i ErgTrener.",
            source="egen",
            zwo_content=zwo_content,
        )
        QMessageBox.information(self, "Lagret", f"'{name}' er lagt til i biblioteket.")
        self.accept()
