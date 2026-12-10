"""
Tidskortet under live-flisene i økta - samme oppsett som på mobilsiden:
hva steget er («Drag 2 av 4»), tid i steg med fremdriftslinje, stort
«Steg igjen» og «Gjenstår totalt» med egen linje for hele økta.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QVBoxLayout


def format_time(total_seconds: float) -> str:
    total_seconds = max(0, int(round(total_seconds)))
    hours, rest = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def _bar(object_name: str, height: int) -> QProgressBar:
    bar = QProgressBar()
    bar.setObjectName(object_name)
    bar.setRange(0, 1000)
    bar.setValue(0)
    bar.setTextVisible(False)
    bar.setFixedHeight(height)
    return bar


class StepTimerCard(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("stepCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 14, 10)
        outer.setSpacing(4)

        head = QHBoxLayout()
        self.role_label = QLabel("Ingen økt i gang")
        self.role_label.setObjectName("stepRole")
        self.step_label = QLabel("")
        self.step_label.setObjectName("stepMeta")
        head.addWidget(self.role_label)
        head.addSpacing(10)
        head.addWidget(self.step_label)
        head.addStretch(1)
        self.distance_label = QLabel("")
        self.distance_label.setObjectName("stepMeta")
        head.addWidget(self.distance_label)
        outer.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(0)
        self.step_remaining_title = QLabel("STEG IGJEN")
        self.step_remaining_title.setObjectName("tileTitle")
        self.step_remaining = QLabel("--:--")
        self.step_remaining.setObjectName("stepBig")
        self.step_time = QLabel("0:00 / 0:00")
        self.step_time.setObjectName("stepMeta")
        total_title = QLabel("GJENSTÅR TOTALT")
        total_title.setObjectName("tileTitle")
        self.total_remaining = QLabel("--:--")
        self.total_remaining.setObjectName("stepMedium")
        self.total_time = QLabel("")
        self.total_time.setObjectName("stepMeta")
        grid.addWidget(self.step_remaining_title, 0, 0)
        grid.addWidget(self.step_remaining, 1, 0, alignment=Qt.AlignmentFlag.AlignBottom)
        grid.addWidget(self.step_time, 2, 0)
        grid.addWidget(total_title, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.total_remaining, 1, 1,
                       alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        grid.addWidget(self.total_time, 2, 1, alignment=Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        outer.addLayout(grid)

        self.step_bar = _bar("stepBar", 12)
        self.total_bar = _bar("totalBar", 6)
        outer.addWidget(self.step_bar)
        outer.addWidget(self.total_bar)
        self._mode = None
        self._set_mode("idle")

    def _set_mode(self, mode: str):
        """idle / work / rest / paused - styrer fargene via QSS-egenskapen «mode»."""
        if mode == self._mode:
            return
        self._mode = mode
        for w in (self, self.role_label, self.step_remaining, self.step_bar):
            w.setProperty("mode", mode)
            w.style().unpolish(w)
            w.style().polish(w)

    def update_tick(self, role: str, step_index: int, step_count: int, step_elapsed: float,
                    step_duration: float, elapsed: float, total: float, distance_m: float,
                    paused: bool = False, free_ride: bool = False, work: bool = False):
        role_text = role or f"Steg {step_index + 1}"
        if free_ride:
            role_text += " · fri kjøring"
        if paused:
            role_text = "⏸ Pauset · " + role_text
        self.role_label.setText(role_text)
        self.step_label.setText(f"Steg {step_index + 1} av {step_count}")
        self.distance_label.setText(f"{distance_m / 1000:.2f} km")
        self.step_remaining.setText(format_time(step_duration - step_elapsed))
        self.step_time.setText(f"{format_time(step_elapsed)} / {format_time(step_duration)}")
        self.total_remaining.setText(format_time(total - elapsed))
        self.total_time.setText(f"{format_time(elapsed)} / {format_time(total)}")
        self.step_bar.setValue(int(1000 * step_elapsed / step_duration) if step_duration else 0)
        self.total_bar.setValue(int(1000 * elapsed / total) if total else 0)
        self._set_mode("paused" if paused else ("work" if work else "rest"))

    def reset(self):
        self.role_label.setText("Ingen økt i gang")
        self.step_label.setText("")
        self.distance_label.setText("")
        self.step_remaining.setText("--:--")
        self.step_time.setText("0:00 / 0:00")
        self.total_remaining.setText("--:--")
        self.total_time.setText("")
        self.step_bar.setValue(0)
        self.total_bar.setValue(0)
        self._set_mode("idle")
