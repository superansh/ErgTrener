"""
«I dag»-siden: viser dagens økt(er) fra den aktive treningsplanen stort,
og resten av uka som en kompakt liste. Hvilken plan og uke som gjelder,
avgjøres av workout/plan_today.py (samme regler som ukekalenderen).

Siden leser fra databasen hver gang refresh() kalles (ved oppstart, når
siden vises og etter at treningsplanen er lukket). Eneste skriving er
avkrysningen «Fullført», som brukeren selv gjør - samme som i kalenderen.
"""
from datetime import date
from typing import Callable, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from data import library_db
from workout import plan_today as pt

_SPORT_ICON = {"sykkel": "🚴", "løp": "🏃", "svøm": "🏊", "styrke": "💪"}
_SPORT_LABEL = {"sykkel": "Sykkel", "løp": "Løp", "svøm": "Svøm", "styrke": "Styrke"}


def _fmt_minutes(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    return f"{h} t" if m == 0 else f"{h} t {m} min"


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


def _title(session) -> str:
    # Planøkter fra Claude heter f.eks. «U1 Tir – VO2 5x3 min»; dagen er gitt her
    import re
    return re.sub(r"^U\d+\s+\w+\s+[–-]\s+", "", session.display_title)


class TodayPage(QWidget):
    def __init__(self, on_load_workout: Callable[[int], None], on_open_plan: Callable[[], None],
                 on_refreshed: Optional[Callable[[], None]] = None):
        super().__init__()
        self._on_refreshed = on_refreshed
        self._on_load_workout = on_load_workout
        self._on_open_plan = on_open_plan
        self._load_enabled = True
        self._load_buttons: list[QPushButton] = []
        self.info: Optional[pt.TodayInfo] = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        self._layout = QVBoxLayout(body)
        self._layout.setContentsMargins(0, 0, 8, 0)
        self._layout.setSpacing(12)

        header = QHBoxLayout()
        self.title_label = QLabel("I dag")
        self.title_label.setObjectName("pageTitle")
        self.date_label = QLabel("")
        self.date_label.setObjectName("pageSubtitle")
        header.addWidget(self.title_label)
        header.addSpacing(10)
        header.addWidget(self.date_label, alignment=Qt.AlignmentFlag.AlignBottom)
        header.addStretch(1)
        self.open_plan_button = QPushButton("Åpne treningsplanen")
        self.open_plan_button.clicked.connect(lambda: self._on_open_plan())
        header.addWidget(self.open_plan_button)
        self._layout.addLayout(header)

        self.plan_label = QLabel("")
        self.plan_label.setObjectName("pageSubtitle")
        self._layout.addWidget(self.plan_label)

        self._today_box = QVBoxLayout()
        self._today_box.setSpacing(10)
        self._layout.addLayout(self._today_box)

        self.week_header = QLabel("Denne uka")
        self.week_header.setObjectName("sectionTitle")
        self._layout.addWidget(self.week_header)
        self._week_card = QFrame()
        self._week_card.setObjectName("card")
        self._week_grid = QGridLayout(self._week_card)
        self._week_grid.setContentsMargins(14, 10, 14, 10)
        self._week_grid.setHorizontalSpacing(14)
        self._week_grid.setVerticalSpacing(6)
        self._layout.addWidget(self._week_card)
        self._layout.addStretch(1)

    # ------------------------------------------------------------ offentlig
    def has_active_plan(self) -> bool:
        return self.info is not None

    def set_load_enabled(self, enabled: bool):
        """Deaktiveres mens en økt/løype pågår."""
        self._load_enabled = enabled
        for btn in self._load_buttons:
            btn.setEnabled(enabled)

    def refresh(self, today: Optional[date] = None):
        self._refresh(today)
        if self._on_refreshed:
            self._on_refreshed()  # f.eks. oppdatere Treningsplan.html for mobilen

    def _refresh(self, today: Optional[date] = None):
        today = today or date.today()
        try:
            self.info = pt.today_info(today)
        except Exception:
            self.info = None
        self.date_label.setText(f"{pt.DAY_LONG[today.weekday()]} {pt.format_date(today)}")
        _clear_layout(self._today_box)
        _clear_layout(self._week_grid)
        self._load_buttons = []

        info = self.info
        self.open_plan_button.setVisible(info is not None)  # kortet har egen knapp uten plan
        if info is None:
            self.plan_label.setText("")
            self._today_box.addWidget(self._no_plan_card())
            self.week_header.setVisible(False)
            self._week_card.setVisible(False)
            return

        self.plan_label.setText(f"{info.plan.name}  ·  uke {info.week} av {info.plan.total_weeks}")
        if info.today_sessions:
            for s in info.today_sessions:
                self._today_box.addWidget(self._session_card(s))
        else:
            self._today_box.addWidget(self._rest_card(info))

        self.week_header.setVisible(True)
        self._week_card.setVisible(True)
        self._fill_week(info)

    # ------------------------------------------------------------- kort
    def _no_plan_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        t = QLabel("Ingen aktiv treningsplan")
        t.setObjectName("cardTitle")
        lay.addWidget(t)
        txt = QLabel(
            "Ingen plan har en periode som inkluderer i dag. Åpne treningsplanen og "
            "sett en startdato for planen du vil følge – da dukker dagens økt opp her."
        )
        txt.setWordWrap(True)
        txt.setObjectName("cardText")
        lay.addWidget(txt)
        row = QHBoxLayout()
        btn = QPushButton("Åpne treningsplanen")
        btn.clicked.connect(lambda: self._on_open_plan())
        row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)
        return card

    def _rest_card(self, info: pt.TodayInfo) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        t = QLabel("😌  Hviledag")
        t.setObjectName("heroTitle")
        lay.addWidget(t)
        txt = "Ingen økt planlagt i dag. Hvile er også trening – kroppen bygger seg opp nå."
        nxt = info.next_session
        if nxt is not None:
            d = pt.session_date(info.plan, nxt)
            when = f"{pt.DAY_SHORT[nxt.day_of_week]} {pt.format_date(d)}" if d else pt.DAY_SHORT[nxt.day_of_week]
            txt += f"\n\nNeste økt: {when} – {_title(nxt)}"
            if nxt.minutes and "min)" not in _title(nxt):
                txt += f" ({_fmt_minutes(nxt.minutes)})"
        label = QLabel(txt)
        label.setWordWrap(True)
        label.setObjectName("cardText")
        lay.addWidget(label)
        return card

    def _session_card(self, s) -> QFrame:
        card = QFrame()
        card.setObjectName("heroCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(6)

        icon = _SPORT_ICON.get(s.sport, "•")
        title = QLabel(f"{icon}  {_title(s)}")
        title.setObjectName("heroTitle")
        title.setWordWrap(True)
        lay.addWidget(title)

        meta = [_SPORT_LABEL.get(s.sport, s.sport.capitalize())]
        if s.minutes:
            meta.append(_fmt_minutes(s.minutes))
        meta_label = QLabel("  ·  ".join(meta))
        meta_label.setObjectName("heroMeta")
        lay.addWidget(meta_label)

        body = s.details
        if not body and s.workout_id:
            try:
                workout = library_db.get_workout(s.workout_id)
                body = workout.description if workout else ""
            except Exception:
                body = ""
        if s.note:
            body = (body + "\n\n" if body else "") + f"Notat: {s.note}"
        if body:
            body_label = QLabel(body)
            body_label.setWordWrap(True)
            body_label.setObjectName("cardText")
            lay.addWidget(body_label)

        row = QHBoxLayout()
        done = QCheckBox("Fullført")
        done.setChecked(s.completed)
        done.toggled.connect(lambda on, sid=s.id: self._on_completed(sid, on))
        row.addWidget(done)
        row.addStretch(1)
        if s.workout_id:
            btn = QPushButton("▶  Last dagens økt")
            btn.setObjectName("startButton")
            btn.setEnabled(self._load_enabled)
            btn.clicked.connect(lambda _=False, wid=s.workout_id: self._on_load_workout(wid))
            self._load_buttons.append(btn)
            row.addWidget(btn)
        elif s.sport == "sykkel":
            hint = QLabel("Ingen .zwo-økt knyttet til denne")
            hint.setObjectName("cardHint")
            row.addWidget(hint)
        lay.addLayout(row)
        return card

    def _on_completed(self, session_id: int, on: bool):
        library_db.set_session_completed(session_id, on)
        self.refresh()

    def _fill_week(self, info: pt.TodayInfo):
        by_day: dict[int, list] = {i: [] for i in range(7)}
        for s in info.week_sessions:
            if 0 <= s.day_of_week <= 6:
                by_day[s.day_of_week].append(s)
        row = 0
        for day in range(7):
            sessions = by_day[day] or [None]
            for i, s in enumerate(sessions):
                is_today = day == info.day_index
                day_text = ""
                if i == 0:
                    d = pt.day_date(info.plan, info.week, day)
                    day_text = f"{pt.DAY_SHORT[day]} {d.day}.{d.month}" if d else pt.DAY_SHORT[day]
                    if is_today:
                        day_text += "  (i dag)"
                day_label = QLabel(day_text)
                if s is None:
                    name = QLabel("Hvile")
                    minutes = QLabel("")
                    tick = QLabel("")
                    name.setObjectName("weekRest")
                else:
                    name = QLabel(f"{_SPORT_ICON.get(s.sport, '•')}  {_title(s)}")
                    minutes = QLabel(_fmt_minutes(s.minutes) if s.minutes else "")
                    tick = QLabel("✓" if s.completed else "")
                    tick.setObjectName("weekDone")
                for lbl in (day_label, name, minutes):
                    lbl.setObjectName(lbl.objectName() or ("weekToday" if is_today else "weekCell"))
                self._week_grid.addWidget(day_label, row, 0)
                self._week_grid.addWidget(name, row, 1)
                self._week_grid.addWidget(minutes, row, 2, alignment=Qt.AlignmentFlag.AlignRight)
                self._week_grid.addWidget(tick, row, 3)
                row += 1
        self._week_grid.setColumnStretch(1, 1)
