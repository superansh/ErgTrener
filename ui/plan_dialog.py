"""
Ukekalender for treningsplaner: viser alle øktene i uka - sykkel, løp,
svøm og styrke - i sju kolonner (mandag-søndag), med fargekode per idrett.

- Klikk på en økt for å se detaljene i panelet under kalenderen.
- Sykkeløkter med .zwo kan lastes rett inn på rulla.
- "Fullført" krysses av per økt og lagres i library.db.
- Har planen en startdato, vises datoer, dagens dato markeres, og
  kalenderen åpner på inneværende uke.
- Økter kan dras til en annen dag i samme uke. Ligger en løpeøkt allerede
  i Garmin-kalenderen, tilbys det å flytte den der også.
- Sykkeløkter kan lastes inn direkte fra kortet ("▶ Last inn") eller med
  dobbeltklikk - nyttig for de rene sykkelplanene (4- og 8-ukers).

Kortene i kolonnene bygges på nytt ved ukebytte. Gamle kort fjernes med
setParent(None) før deleteLater(), slik at de forsvinner fra layouten med
en gang og ikke blir liggende synlig oppå de nye (overlapp-feilen den
gamle versjonen av dialogen hadde).
"""
import json
import logging
import re
import threading
from datetime import date, timedelta
from typing import Callable, Optional

from PyQt6.QtCore import Qt, QDate, QMimeData, QObject, pyqtSignal
from PyQt6.QtGui import QDrag
from PyQt6.QtWidgets import (
    QApplication, QCalendarWidget, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from config.garmin_credentials import load_credentials
from data import library_db
from workout import plan_io

logger = logging.getLogger(__name__)


class _BackgroundResult(QObject):
    """Bærer resultatet fra en bakgrunnstråd tilbake til GUI-tråden.
    Signaler mellom tråder køes av Qt, så slottet kjører trygt i GUI-tråden."""
    finished = pyqtSignal(object)

_DAY_SHORT = ["Man", "Tir", "Ons", "Tor", "Fre", "Lør", "Søn"]
_MONTHS = ["jan", "feb", "mar", "apr", "mai", "jun", "jul", "aug", "sep", "okt", "nov", "des"]

# Farge og ikon per idrett. Sykkel bruker appens aksentfarge.
SPORT_STYLE = {
    "sykkel": {"color": "#4FC3F7", "bg": "#E1F5FE", "icon": "🚴", "label": "Sykkel"},
    "løp":    {"color": "#FF8A65", "bg": "#FBE9E7", "icon": "🏃", "label": "Løp"},
    "svøm":   {"color": "#26A69A", "bg": "#E0F2F1", "icon": "🏊", "label": "Svøm"},
    "styrke": {"color": "#9575CD", "bg": "#EDE7F6", "icon": "💪", "label": "Styrke"},
    "annet":  {"color": "#90A4AE", "bg": "#ECEFF1", "icon": "•",  "label": "Annet"},
}


def _style(sport: str) -> dict:
    return SPORT_STYLE.get(sport, SPORT_STYLE["annet"])


def _fmt_minutes(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    return f"{h} t" if m == 0 else f"{h} t {m} min"


def _fmt_date(d: date) -> str:
    return f"{d.day}. {_MONTHS[d.month - 1]}"


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


# Planfiler fra Claude bruker øktnavn som "U1 Tir – VO2 5x3 min" i biblioteket.
# I kalenderen er uke og dag allerede gitt av plasseringen, så prefikset vises ikke.
_PLAN_PREFIX = re.compile(r"^U\d+\s+\w+\s+[–-]\s+")


def _card_title(session) -> str:
    return _PLAN_PREFIX.sub("", session.display_title)


_CHECKBOX_QSS = (
    "QCheckBox { background: transparent; font-size: 11px; }"
    "QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid #90A4AE;"
    " border-radius: 3px; background: #FFFFFF; }"
    "QCheckBox::indicator:checked { background: #43A047; border-color: #43A047; }"
)


_SESSION_MIME = "application/x-ergtrener-plan-session"


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()


class SessionCard(QFrame):
    """Ett kort i kalenderen. Klikk velger økta, avkrysningen markerer
    den som fullført."""

    def __init__(self, session: library_db.PlanSessionRecord,
                 on_select: Callable, on_completed: Callable, on_load: Callable):
        super().__init__()
        self.session = session
        self._on_select = on_select
        self._on_load = on_load
        self._drag_start = None
        self._style = _style(session.sport)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        tip = "Dra for å flytte til en annen dag"
        if session.workout_id:
            tip += " · dobbeltklikk for å laste inn på rulla"
        self.setToolTip(tip)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 6, 6)
        layout.setSpacing(2)

        header_text = self._style["icon"]
        if session.minutes:
            header_text += f"  {_fmt_minutes(session.minutes)}"
        if session.garmin_workout_id:
            header_text += "   ⌚"
        header = QLabel(header_text)
        header.setStyleSheet("background: transparent; font-size: 11px; color: #546E7A;")
        layout.addWidget(header)

        title = QLabel(_card_title(session))
        title.setWordWrap(True)
        title.setStyleSheet("background: transparent; font-weight: 600;")
        layout.addWidget(title)

        if session.note:
            note = QLabel(session.note)
            note.setWordWrap(True)
            note.setStyleSheet("background: transparent; font-size: 11px; color: #607D8B;")
            layout.addWidget(note)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        self.done_checkbox = QCheckBox("Fullført")
        self.done_checkbox.setStyleSheet(_CHECKBOX_QSS)
        self.done_checkbox.setChecked(session.completed)
        self.done_checkbox.toggled.connect(lambda checked: on_completed(self, checked))
        bottom.addWidget(self.done_checkbox)
        bottom.addStretch()
        if session.workout_id:
            load = QPushButton("▶ Last inn")
            load.setToolTip("Last økta inn på rulla")
            load.setCursor(Qt.CursorShape.PointingHandCursor)
            load.setStyleSheet(
                "QPushButton { background: #43A047; color: white; border: none; border-radius: 4px;"
                " padding: 2px 8px; font-size: 11px; font-weight: 600; }"
                "QPushButton:hover { background: #388E3C; }"
            )
            load.clicked.connect(lambda: on_load(self.session))
            bottom.addWidget(load)
        layout.addLayout(bottom)

        self.set_selected(False)

    def set_selected(self, selected: bool):
        s = self._style
        border = "2px solid #263238" if selected else "1px solid #CFD8DC"
        opacity_bg = "#F5F5F5" if self.done_checkbox.isChecked() and not selected else s["bg"]
        self.setStyleSheet(
            f"SessionCard {{ background-color: {opacity_bg}; border: {border};"
            f" border-left: 5px solid {s['color']}; border-radius: 6px; }}"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position().toPoint()
            self._on_select(self)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_start is None
                or not (event.buttons() & Qt.MouseButton.LeftButton)
                or (event.position().toPoint() - self._drag_start).manhattanLength()
                < QApplication.startDragDistance()):
            return super().mouseMoveEvent(event)
        self._drag_start = None
        mime = QMimeData()
        mime.setData(_SESSION_MIME, str(self.session.id).encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(event.position().toPoint())
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event):
        self._drag_start = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.session.workout_id:
            self._on_load(self.session)
        super().mouseDoubleClickEvent(event)


class DayColumn(QFrame):
    """Én dag i kalenderen. Tar imot kort som slippes på den."""

    def __init__(self, day_index: int, on_drop: Callable):
        super().__init__()
        self.setObjectName("dayColumn")
        self.setAcceptDrops(True)
        self._day_index = day_index
        self._on_drop = on_drop
        self._base_css = ""

    def set_base_style(self, css: str):
        self._base_css = css
        self.setStyleSheet(css)

    def _highlight(self, on: bool):
        if on:
            self.setStyleSheet(
                "QFrame#dayColumn { background: #FFF8E1; border: 2px dashed #FFB300; border-radius: 8px; }"
            )
        else:
            self.setStyleSheet(self._base_css)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(_SESSION_MIME):
            event.acceptProposedAction()
            self._highlight(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(_SESSION_MIME):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._highlight(False)

    def dropEvent(self, event):
        self._highlight(False)
        if not event.mimeData().hasFormat(_SESSION_MIME):
            return
        session_id = int(bytes(event.mimeData().data(_SESSION_MIME)).decode())
        event.acceptProposedAction()
        # Utsett selve flyttingen til drag-operasjonen er ferdig, siden
        # kortet som dras blir revet ned og bygget på nytt.
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self._on_drop(self._day_index, session_id))


class StartDateDialog(QDialog):
    def __init__(self, parent, current: Optional[date]):
        super().__init__(parent)
        self.setWindowTitle("Startdato for planen")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Velg en dag i uke 1. Planen starter mandagen den uka."))
        self.calendar = QCalendarWidget()
        self.calendar.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        d = current or date.today()
        self.calendar.setSelectedDate(QDate(d.year, d.month, d.day))
        layout.addWidget(self.calendar)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_monday(self) -> date:
        q = self.calendar.selectedDate()
        d = date(q.year(), q.month(), q.day())
        return d - timedelta(days=d.weekday())


class PlanDialog(QDialog):
    def __init__(self, parent, on_load_workout):
        """
        on_load_workout: callback(workout_id) -> kalles når brukeren vil
        laste en sykkeløkt fra planen inn i hovedvinduet.
        """
        super().__init__(parent)
        self.setWindowTitle("Treningsplan - ukekalender")
        self.resize(1150, 720)
        self._on_load_workout = on_load_workout
        self._plans_cache: list[library_db.PlanRecord] = []
        self._current_plan_id: Optional[int] = None
        self._current_week = 1
        self._week_sessions: list[library_db.PlanSessionRecord] = []
        self._cards: list[SessionCard] = []
        self._selected_card: Optional[SessionCard] = None

        self._build_ui()
        self._load_plans()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        layout = QVBoxLayout(self)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("Plan:"))
        self.plan_combo = QComboBox()
        self.plan_combo.currentIndexChanged.connect(self._on_plan_changed)
        top_row.addWidget(self.plan_combo, stretch=1)

        self.start_date_button = QPushButton("Sett startdato")
        self.start_date_button.clicked.connect(self._on_set_start_date_clicked)
        top_row.addWidget(self.start_date_button)

        import_plan_button = QPushButton("Importer plan-fil")
        import_plan_button.clicked.connect(self._on_import_plan_clicked)
        top_row.addWidget(import_plan_button)

        prompt_button = QPushButton("🤖 Kopier AI-prompt")
        prompt_button.setToolTip(
            "Kopierer en ferdig prompt til utklippstavlen. Lim den inn hos f.eks. Claude, "
            "fyll inn opplysningene om deg, og importer planfila du får tilbake."
        )
        prompt_button.clicked.connect(self._on_copy_prompt_clicked)
        top_row.addWidget(prompt_button)

        export_plan_button = QPushButton("Eksporter")
        export_plan_button.clicked.connect(self._on_export_plan_clicked)
        top_row.addWidget(export_plan_button)

        self.delete_plan_button = QPushButton("Slett plan")
        self.delete_plan_button.clicked.connect(self._on_delete_plan_clicked)
        top_row.addWidget(self.delete_plan_button)
        layout.addLayout(top_row)

        self.description_label = QLabel("")
        self.description_label.setWordWrap(True)
        self.description_label.setStyleSheet("color: #546E7A;")
        layout.addWidget(self.description_label)

        week_row = QHBoxLayout()
        self.prev_week_button = QPushButton("← Forrige uke")
        self.prev_week_button.clicked.connect(self._on_prev_week)
        self.week_label = QLabel("Uke 1")
        self.week_label.setStyleSheet("font-weight: bold; font-size: 16px;")
        self.week_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.today_button = QPushButton("Denne uka")
        self.today_button.clicked.connect(self._on_today_clicked)
        self.next_week_button = QPushButton("Neste uke →")
        self.next_week_button.clicked.connect(self._on_next_week)
        week_row.addWidget(self.prev_week_button)
        week_row.addWidget(self.week_label, stretch=1)
        week_row.addWidget(self.today_button)
        week_row.addWidget(self.next_week_button)
        layout.addLayout(week_row)

        info_row = QHBoxLayout()
        hint = QLabel("Dra en økt til en annen dag for å flytte den.")
        hint.setStyleSheet("color: #90A4AE; font-size: 11px;")
        info_row.addWidget(hint)
        info_row.addStretch()
        self.week_garmin_button = QPushButton("⌚ Send ukas løpeøkter til Garmin")
        self.week_garmin_button.setToolTip(
            "Sender alle løpeøkter fra i dag og ut uka til Garmin-kalenderen. "
            "Økter som allerede er sendt, erstattes."
        )
        self.week_garmin_button.clicked.connect(self._on_send_week_to_garmin_clicked)
        info_row.addWidget(self.week_garmin_button)
        layout.addLayout(info_row)

        self.summary_label = QLabel("")
        self.summary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.summary_label.setStyleSheet("color: #37474F; padding: 2px;")
        layout.addWidget(self.summary_label)

        # --- Kalendergrid: sju faste kolonner, kortene byttes ut per uke ---
        grid_widget = QWidget()
        grid = QHBoxLayout(grid_widget)
        grid.setSpacing(6)
        grid.setContentsMargins(0, 0, 0, 0)
        self._day_headers: list[QLabel] = []
        self._day_layouts: list[QVBoxLayout] = []
        self._day_frames: list[DayColumn] = []
        for day_index in range(7):
            frame = DayColumn(day_index, self._on_session_dropped)
            col = QVBoxLayout(frame)
            col.setContentsMargins(6, 6, 6, 6)
            col.setSpacing(6)
            header = QLabel(_DAY_SHORT[day_index])
            header.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(header)
            cards_layout = QVBoxLayout()
            cards_layout.setSpacing(6)
            col.addLayout(cards_layout)
            col.addStretch()
            grid.addWidget(frame, stretch=1)
            self._day_headers.append(header)
            self._day_layouts.append(cards_layout)
            self._day_frames.append(frame)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(grid_widget)
        layout.addWidget(scroll, stretch=3)

        # --- Detaljpanel for valgt økt ---
        detail_frame = QFrame()
        detail_frame.setObjectName("detailPanel")
        detail_frame.setStyleSheet(
            "QFrame#detailPanel { background: #FFFFFF; border: 1px solid #CFD8DC; border-radius: 6px; }"
        )
        detail = QVBoxLayout(detail_frame)
        head_row = QHBoxLayout()
        self.detail_title = QLabel("Klikk på en økt for å se detaljene")
        self.detail_title.setStyleSheet("background: transparent; font-weight: bold; font-size: 15px;")
        self.detail_title.setWordWrap(True)
        head_row.addWidget(self.detail_title, stretch=1)
        self.load_button = QPushButton("Last inn på rulla")
        self.load_button.setObjectName("startButton")
        self.load_button.clicked.connect(self._on_load_selected_clicked)
        self.load_button.setVisible(False)
        head_row.addWidget(self.load_button)
        self.garmin_button = QPushButton("⌚ Send til Garmin-klokka")
        self.garmin_button.clicked.connect(self._on_send_to_garmin_clicked)
        self.garmin_button.setVisible(False)
        head_row.addWidget(self.garmin_button)
        detail.addLayout(head_row)
        self.detail_meta = QLabel("")
        self.detail_meta.setStyleSheet("background: transparent; color: #546E7A;")
        detail.addWidget(self.detail_meta)
        self.detail_body = QLabel("")
        self.detail_body.setWordWrap(True)
        self.detail_body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail_body.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.detail_body.setStyleSheet("background: transparent;")
        detail_scroll = QScrollArea()
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        detail_scroll.setWidget(self.detail_body)
        detail_scroll.setMinimumHeight(90)
        detail.addWidget(detail_scroll)
        layout.addWidget(detail_frame, stretch=1)

        close_button = QPushButton("Lukk")
        close_button.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(close_button)
        layout.addLayout(bottom)

    # --------------------------------------------------------------- Planer
    def _load_plans(self, select_plan_id: Optional[int] = None):
        self._plans_cache = library_db.list_plans()
        self.plan_combo.blockSignals(True)
        self.plan_combo.clear()
        for plan in self._plans_cache:
            self.plan_combo.addItem(f"{plan.name} ({plan.total_weeks} uker)", plan.id)
        self.plan_combo.blockSignals(False)

        if not self._plans_cache:
            self._current_plan_id = None
            self.description_label.setText("Ingen treningsplaner funnet i biblioteket ennå.")
            self._render_week()
            return

        plan_id = select_plan_id or self._default_plan_id()
        index = next((i for i, p in enumerate(self._plans_cache) if p.id == plan_id), 0)
        self.plan_combo.setCurrentIndex(index)
        self._select_plan(self._plans_cache[index].id)

    def _default_plan_id(self) -> int:
        """Velger planen som pågår nå (startdato innenfor planperioden),
        ellers den med nyest startdato, ellers den første i lista."""
        today = date.today()
        dated = [(p, _parse_date(p.start_date)) for p in self._plans_cache if _parse_date(p.start_date)]
        for plan, start in dated:
            if start <= today < start + timedelta(weeks=plan.total_weeks):
                return plan.id
        if dated:
            return max(dated, key=lambda x: x[1])[0].id
        return self._plans_cache[0].id

    def _current_plan(self) -> Optional[library_db.PlanRecord]:
        return next((p for p in self._plans_cache if p.id == self._current_plan_id), None)

    def _plan_start(self) -> Optional[date]:
        plan = self._current_plan()
        return _parse_date(plan.start_date) if plan else None

    def _select_plan(self, plan_id: int):
        self._current_plan_id = plan_id
        self._current_week = self._week_for_today() or 1
        self._render_week()

    def _week_for_today(self) -> Optional[int]:
        start = self._plan_start()
        plan = self._current_plan()
        if not start or not plan:
            return None
        week = (date.today() - start).days // 7 + 1
        return max(1, min(plan.total_weeks, week))

    def _on_plan_changed(self, _index):
        plan_id = self.plan_combo.currentData()
        if plan_id is not None:
            self._select_plan(plan_id)

    # ------------------------------------------------------------ Navigasjon
    def _on_prev_week(self):
        if self._current_week > 1:
            self._current_week -= 1
            self._render_week()

    def _on_next_week(self):
        plan = self._current_plan()
        if plan and self._current_week < plan.total_weeks:
            self._current_week += 1
            self._render_week()

    def _on_today_clicked(self):
        week = self._week_for_today()
        if week:
            self._current_week = week
            self._render_week()

    # -------------------------------------------------------------- Visning
    def _render_week(self):
        for layout in self._day_layouts:
            _clear_layout(layout)
        self._cards = []
        self._selected_card = None
        self._show_details(None)

        plan = self._current_plan()
        has_plan = plan is not None
        for w in (self.prev_week_button, self.next_week_button, self.start_date_button,
                  self.delete_plan_button):
            w.setEnabled(has_plan)
        if not has_plan:
            self.week_label.setText("")
            self.summary_label.setText("")
            self.today_button.setEnabled(False)
            self.week_garmin_button.setVisible(False)
            return

        self.description_label.setText(plan.description or "")
        start = self._plan_start()
        week_monday = start + timedelta(weeks=self._current_week - 1) if start else None

        title = f"Uke {self._current_week} av {plan.total_weeks}"
        if week_monday:
            sunday = week_monday + timedelta(days=6)
            title += f"  ·  {_fmt_date(week_monday)} – {_fmt_date(sunday)}"
        self.week_label.setText(title)
        self.start_date_button.setText(f"Start: {start.strftime('%d.%m.%Y')}" if start else "Sett startdato")
        self.prev_week_button.setEnabled(self._current_week > 1)
        self.next_week_button.setEnabled(self._current_week < plan.total_weeks)
        self.today_button.setEnabled(self._week_for_today() is not None)

        today = date.today()
        for day_index in range(7):
            header = self._day_headers[day_index]
            frame = self._day_frames[day_index]
            is_today = False
            if week_monday:
                d = week_monday + timedelta(days=day_index)
                header.setText(f"{_DAY_SHORT[day_index]} {d.day}.{d.month}")
                is_today = d == today
            else:
                header.setText(_DAY_SHORT[day_index])
            header.setStyleSheet(
                "background: transparent; font-weight: bold;"
                + (" color: #0277BD;" if is_today else "")
            )
            frame.set_base_style(
                "QFrame#dayColumn { background: %s; border: %s; border-radius: 8px; }"
                % ("#E3F2FD" if is_today else "#ECEFF1",
                   "2px solid #4FC3F7" if is_today else "1px solid transparent")
            )

        self._week_sessions = library_db.get_plan_sessions(self._current_plan_id, week_number=self._current_week)
        by_day: dict[int, list] = {i: [] for i in range(7)}
        for s in self._week_sessions:
            if 0 <= s.day_of_week <= 6:
                by_day[s.day_of_week].append(s)

        for day_index, sessions in by_day.items():
            if not sessions:
                rest = QLabel("Hvile")
                rest.setAlignment(Qt.AlignmentFlag.AlignCenter)
                rest.setStyleSheet("background: transparent; color: #90A4AE; padding: 12px;")
                self._day_layouts[day_index].addWidget(rest)
                continue
            for s in sessions:
                card = SessionCard(s, self._on_card_selected, self._on_card_completed,
                                   self._on_card_load)
                self._day_layouts[day_index].addWidget(card)
                self._cards.append(card)

        self._update_summary()
        upcoming_runs = self._upcoming_runs_this_week()
        has_runs = any(c.session.sport == "løp" for c in self._cards)
        self.week_garmin_button.setVisible(has_runs and start is not None)
        self.week_garmin_button.setEnabled(bool(upcoming_runs))

    def _select_session_id(self, session_id: int):
        card = next((c for c in self._cards if c.session.id == session_id), None)
        if card:
            self._on_card_selected(card)

    def _update_summary(self):
        totals: dict[str, int] = {}
        done = 0
        for card in self._cards:
            s = card.session
            totals[s.sport] = totals.get(s.sport, 0) + s.minutes
            done += 1 if card.done_checkbox.isChecked() else 0
        if not self._cards:
            self.summary_label.setText("Ingen økter denne uka")
            return
        order = list(SPORT_STYLE.keys())
        parts = [f"{_style(sp)['icon']} {_fmt_minutes(m)}"
                 for sp, m in sorted(totals.items(), key=lambda x: order.index(x[0]) if x[0] in order else 99)
                 if m]
        total = sum(totals.values())
        self.summary_label.setText(
            "   ".join(parts) + f"     Totalt {_fmt_minutes(total)}     ✔ {done}/{len(self._cards)} fullført"
        )

    def _on_card_selected(self, card: SessionCard):
        if self._selected_card is not None and self._selected_card is not card:
            self._selected_card.set_selected(False)
        self._selected_card = card
        card.set_selected(True)
        self._show_details(card.session)

    def _on_card_completed(self, card: SessionCard, checked: bool):
        library_db.set_session_completed(card.session.id, checked)
        card.session.completed = checked
        card.set_selected(card is self._selected_card)
        self._update_summary()

    def _show_details(self, session: Optional[library_db.PlanSessionRecord]):
        if session is None:
            self.detail_title.setText("Klikk på en økt for å se detaljene")
            self.detail_meta.setText("")
            self.detail_body.setText("")
            self.load_button.setVisible(False)
            self.garmin_button.setVisible(False)
            return
        st = _style(session.sport)
        self.detail_title.setText(f"{st['icon']}  {_card_title(session)}")
        meta = [st["label"]]
        if session.minutes:
            meta.append(_fmt_minutes(session.minutes))
        start = self._plan_start()
        if start:
            d = start + timedelta(weeks=session.week_number - 1, days=session.day_of_week)
            meta.append(f"{_DAY_SHORT[session.day_of_week]} {_fmt_date(d)}")
        if session.garmin_workout_id:
            garmin_date = _parse_date(session.garmin_date)
            meta.append(f"⌚ I Garmin-kalenderen {_fmt_date(garmin_date)}" if garmin_date
                        else "⌚ Sendt til Garmin")
        self.detail_meta.setText("  ·  ".join(meta))

        body = session.details
        if not body and session.workout_id:
            workout = library_db.get_workout(session.workout_id)
            body = workout.description if workout else ""
        if session.note:
            body = (body + "\n\n" if body else "") + f"Notat: {session.note}"
        self.detail_body.setText(body or "Ingen detaljer lagt inn.")
        self.load_button.setVisible(bool(session.workout_id))
        self.garmin_button.setVisible(session.sport == "løp")
        self.garmin_button.setEnabled(True)
        self.garmin_button.setText("⌚ Send på nytt til Garmin" if session.garmin_workout_id
                                   else "⌚ Send til Garmin-klokka")

    def _on_load_selected_clicked(self):
        card = self._selected_card
        if card:
            self._on_card_load(card.session)

    def _on_card_load(self, session):
        if session.workout_id:
            self._on_load_workout(session.workout_id)
            self.accept()

    # ----------------------------------------------------------- Flytting
    def _on_session_dropped(self, day_index: int, session_id: int):
        session = next((s for s in self._week_sessions if s.id == session_id), None)
        if session is None or session.day_of_week == day_index:
            return
        library_db.move_plan_session(session_id, day_index)

        start = self._plan_start()
        new_date = (start + timedelta(weeks=session.week_number - 1, days=day_index)) if start else None
        self._render_week()
        self._select_session_id(session_id)

        if not (session.garmin_workout_id and new_date):
            return
        old_date = _parse_date(session.garmin_date)
        if new_date < date.today():
            QMessageBox.information(
                self, "Flyttet",
                "Økta er flyttet i planen. Den nye dagen er passert, så den er ikke flyttet "
                "i Garmin-kalenderen" + (f" (ligger fortsatt {_fmt_date(old_date)})." if old_date else "."),
            )
            return
        answer = QMessageBox.question(
            self, "Flytte i Garmin også?",
            f"«{_card_title(session)}» ligger i Garmin-kalenderen"
            + (f" {_fmt_date(old_date)}" if old_date else "")
            + f".\nVil du flytte den til {_fmt_date(new_date)} i Garmin også?",
        )
        if answer == QMessageBox.StandardButton.Yes:
            moved = next((s for s in self._week_sessions if s.id == session_id), session)
            job = self._build_garmin_job(moved)
            if job:
                self._run_garmin_jobs([job])

    # ------------------------------------------------------- Garmin-klokka
    def _session_date(self, session) -> Optional[date]:
        start = self._plan_start()
        if not start:
            return None
        return start + timedelta(weeks=session.week_number - 1, days=session.day_of_week)

    def _upcoming_runs_this_week(self) -> list:
        today = date.today()
        out = []
        for card in self._cards:
            d = self._session_date(card.session)
            if card.session.sport == "løp" and d and d >= today:
                out.append(card.session)
        return out

    def _build_garmin_job(self, session) -> Optional[dict]:
        """Lager én sendejobb for en løpeøkt. Viser feilmelding og
        returnerer None hvis økta ikke kan bygges."""
        from data import garmin_run_upload  # importeres først når den trengs
        try:
            steps = json.loads(session.steps_json) if session.steps_json else None
            name = _card_title(session)
            session_date = self._session_date(session)
            if session_date:
                name = f"{name} ({_fmt_date(session_date)})"
            workout = garmin_run_upload.build_running_workout(
                name, session.details, steps, fallback_minutes=session.minutes
            )
        except Exception as e:
            QMessageBox.warning(self, "Kunne ikke lage økta", f"{_card_title(session)}: {e}")
            return None
        schedule = session_date.isoformat() if session_date and session_date >= date.today() else None
        return {"session_id": session.id, "workout": workout, "date": schedule,
                "replace_id": session.garmin_workout_id}

    def _on_send_to_garmin_clicked(self):
        card = self._selected_card
        if not card:
            return
        job = self._build_garmin_job(card.session)
        if job:
            self._run_garmin_jobs([job])

    def _on_send_week_to_garmin_clicked(self):
        sessions = self._upcoming_runs_this_week()
        if not sessions:
            return
        lines = "\n".join(
            f"• {_DAY_SHORT[s.day_of_week]} {_fmt_date(self._session_date(s))}: {_card_title(s)}"
            + ("  (erstattes)" if s.garmin_workout_id else "")
            for s in sessions
        )
        answer = QMessageBox.question(
            self, "Send ukas løpeøkter til Garmin",
            f"Sende disse {len(sessions)} løpeøktene til Garmin-kalenderen?\n\n{lines}",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        jobs = [j for j in (self._build_garmin_job(s) for s in sessions) if j]
        if jobs:
            self._run_garmin_jobs(jobs)

    def _run_garmin_jobs(self, jobs: list[dict]):
        creds = load_credentials()
        if not creds:
            QMessageBox.warning(
                self, "Mangler Garmin-pålogging",
                "Legg inn og lagre Garmin-pålogging under Innstillinger først.",
            )
            return
        from data import garmin_run_upload

        for button in (self.garmin_button, self.week_garmin_button):
            button.setEnabled(False)
        self.garmin_button.setText("Sender …")
        self.week_garmin_button.setText("Sender …")
        self._garmin_result = _BackgroundResult()
        self._garmin_result.finished.connect(self._on_garmin_jobs_finished)
        result = self._garmin_result

        def work():
            try:
                result.finished.emit(garmin_run_upload.send_jobs(creds.email, creds.password, jobs))
            except Exception as e:  # pålogging, nettverk
                logger.exception("Sending til Garmin feilet")
                result.finished.emit([{"session_id": None, "ok": False, "message": str(e)}])

        threading.Thread(target=work, daemon=True).start()

    def _on_garmin_jobs_finished(self, results: list[dict]):
        selected_id = self._selected_card.session.id if self._selected_card else None
        for r in results:
            if r.get("ok") and r.get("session_id"):
                library_db.set_session_garmin(r["session_id"], r["workout_id"], r.get("date"))
        self.week_garmin_button.setText("⌚ Send ukas løpeøkter til Garmin")
        self._render_week()
        if selected_id:
            self._select_session_id(selected_id)

        ok = [r for r in results if r.get("ok")]
        failed = [r for r in results if not r.get("ok")]
        parts = []
        if ok:
            scheduled = [r for r in ok if r.get("date")]
            parts.append(
                f"{len(ok)} økt(er) sendt til Garmin"
                + (f", {len(scheduled)} lagt i kalenderen." if scheduled else " (Treningsøkter, uten dato).")
                + "\nSynkroniser klokka, så ligger de under Trening → Kalender."
            )
        if failed:
            parts.append("Feilet:\n" + "\n".join(f"• {r['message']}" for r in failed))
        text = "\n\n".join(parts)
        if failed:
            QMessageBox.warning(self, "Garmin", text)
        else:
            QMessageBox.information(self, "Sendt til Garmin", text)

    # ---------------------------------------------------- Import/eksport osv.
    def _on_set_start_date_clicked(self):
        plan = self._current_plan()
        if not plan:
            return
        dialog = StartDateDialog(self, _parse_date(plan.start_date))
        if dialog.exec():
            library_db.set_plan_start_date(plan.id, dialog.selected_monday().isoformat())
            self._load_plans(select_plan_id=plan.id)

    def _on_delete_plan_clicked(self):
        plan = self._current_plan()
        if not plan:
            return
        answer = QMessageBox.question(
            self, "Slett plan",
            f"Slette planen «{plan.name}» og fremdriften i den?\n"
            "Sykkeløktene i biblioteket beholdes.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            library_db.delete_plan(plan.id)
            self._load_plans()

    def _on_export_plan_clicked(self):
        plan = self._current_plan()
        if not plan:
            QMessageBox.warning(self, "Ingen plan", "Ingen plan valgt å eksportere.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Lagre plan som fil", plan.name + ".json", "Treningsplan (*.json)"
        )
        if not path:
            return
        try:
            data = plan_io.export_plan(plan.id)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            QMessageBox.information(self, "Eksportert", f"Planen ble lagret til {path}")
        except Exception as e:
            QMessageBox.warning(self, "Feil ved eksport", str(e))

    def _on_copy_prompt_clicked(self):
        from workout.ai_prompt import PROMPT
        QApplication.clipboard().setText(PROMPT)
        QMessageBox.information(
            self, "AI-prompt kopiert",
            "Prompten for å lage treningsplaner ligger nå på utklippstavlen.\n\n"
            "1. Lim den inn i en ny samtale hos f.eks. Claude.\n"
            "2. Fyll inn delen «Om meg» (FTP, terskelpace, mål, timer per uke …).\n"
            "3. Last ned planfila (.json) du får tilbake.\n"
            "4. Trykk «Importer plan-fil» her og velg den.\n\n"
            "Prompten finnes også i AI_PROMPT_treningsplan.md i programmappa.",
        )

    def _on_import_plan_clicked(self):
        path, _ = QFileDialog.getOpenFileName(self, "Velg planfil", "", "Treningsplan (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            plan_id = plan_io.import_plan(data)
            self._load_plans(select_plan_id=plan_id)
            QMessageBox.information(self, "Importert", "Planen er lagt til i biblioteket.")
        except Exception as e:
            QMessageBox.warning(self, "Feil ved import", str(e))
