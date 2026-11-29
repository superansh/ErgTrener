"""
«Sykle sammen»: siden i sidemenyen (lag/bli med i gruppe, kode, medlemmer,
Hold følge) og et kompakt gruppepanel som vises på «Løyper»-siden mens man
er i en gruppe.

Bare visning og signaler - logikken (tilkobling, løypedeling, Hold følge,
Start sammen) ligger i ui/group_session.py.
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from connectivity.group_client import CODE_LEN

HOLD_TEXT = "Hold følge"
HOLD_TIP = ("Du holder lederens fart og posisjon uansett watt (motstanden følger "
            "bakkene der du er). Slå av for å kjøre i eget tempo – du ser fortsatt "
            "de andre på kartet.")


class MemberList(QWidget):
    """Medlemmer i gruppa: farge, navn, leder-merke, watt, avstand og om de
    holder følge. Radene gjenbrukes mellom oppdateringene (ingen flimring)."""

    def __init__(self, compact: bool = False):
        super().__init__()
        self._compact = compact
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(10 if not compact else 6)
        self._grid.setVerticalSpacing(6 if not compact else 3)
        self._rows: list[list[QLabel]] = []
        self._empty = QLabel("Ingen andre i gruppa ennå")
        self._empty.setObjectName("cardHint")
        self._grid.addWidget(self._empty, 0, 0, 1, 7)
        # Kolonner: prikk, navn, leder-merke, (luft), watt, avstand, følger
        # Kompakt: prikk, navn (★ for leder), (luft), watt, avstand
        self._grid.setColumnStretch(1 if compact else 3, 1)

    def _make_row(self, r: int) -> list[QLabel]:
        cells = []
        for c in (0, 1, 2, 4, 5, 6):
            lbl = QLabel("")
            lbl.setObjectName("memberCell")
            if c in (4, 5):
                lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._grid.addWidget(lbl, r, c)
            cells.append(lbl)
        cells[2].setObjectName("groupBadge")
        cells[5].setObjectName("memberHint")
        if self._compact:
            cells[1].setMinimumWidth(60)
        return cells

    def set_rows(self, rows: list[dict]):
        self._empty.setVisible(not rows)
        while len(self._rows) < len(rows):
            self._rows.append(self._make_row(len(self._rows) + 1))
        for i, cells in enumerate(self._rows):
            visible = i < len(rows)
            for c, lbl in enumerate(cells):
                hide_col = self._compact and c in (2, 5)
                lbl.setVisible(visible and not hide_col)
            if not visible:
                continue
            row = rows[i]
            dot, name, badge, watt, rel, hold = cells
            dot.setText("●")
            dot.setStyleSheet(f"color: {row['color']}; font-size: {16 if not self._compact else 14}px;")
            if self._compact:
                text = row["name"] + (" ★" if row.get("leader") else "")
                name.setToolTip(("Du" if row.get("you") else row["name"])
                                + (" – leder" if row.get("leader") else ""))
            else:
                text = row["name"] + ("  (deg)" if row.get("you") else "")
                badge.setText("leder" if row.get("leader") else "")
                badge.setVisible(bool(row.get("leader")))
            name.setText(text)
            name.setStyleSheet("font-weight: 600;" if row.get("you") else "")
            watt.setText(row.get("watt") or "")
            rel.setText(row.get("rel") or "")
            hold.setText(row.get("hold") or "")


class GroupPage(QWidget):
    create_requested = pyqtSignal(str)          # navn
    join_requested = pyqtSignal(str, str)       # navn, kode
    leave_requested = pyqtSignal()
    hold_toggled = pyqtSignal(bool)

    def __init__(self, name: str = "", hold: bool = True):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)

        title_row = QHBoxLayout()
        title = QLabel("Sykle sammen")
        title.setObjectName("pageTitle")
        title_row.addWidget(title)
        title_row.addSpacing(12)
        sub = QLabel("Sykle samme løype som andre over internett – sammen eller hver for dere")
        sub.setObjectName("pageSubtitle")
        title_row.addWidget(sub, stretch=1, alignment=Qt.AlignmentFlag.AlignBottom)
        outer.addLayout(title_row)

        self._stack = QStackedWidget()
        outer.addWidget(self._stack, stretch=1)

        # ---------- Ikke i gruppe ----------
        join_page = QWidget()
        jl = QVBoxLayout(join_page)
        jl.setContentsMargins(0, 0, 0, 0)
        jl.setSpacing(12)

        name_card = self._card()
        nl = name_card.layout()
        nl.addWidget(self._label("Ditt navn", "cardTitle"))
        self.name_edit = QLineEdit(name)
        self.name_edit.setMaxLength(24)
        self.name_edit.setPlaceholderText("Visningsnavn, f.eks. Kari")
        self.name_edit.setMaximumWidth(320)
        nl.addWidget(self.name_edit)
        nl.addWidget(self._label("Bare navnet vises for de andre i gruppa. Ingen konto, "
                                 "e-post eller annen informasjon deles.", "cardHint", wrap=True))
        jl.addWidget(name_card)

        row = QHBoxLayout()
        row.setSpacing(12)
        create_card = self._card()
        cl = create_card.layout()
        cl.addWidget(self._label("Lag ny gruppe", "cardTitle"))
        cl.addWidget(self._label("Du blir leder: du velger løypa og starter. Del koden med "
                                 "de andre.", "cardText", wrap=True))
        self.create_button = QPushButton("Lag gruppe")
        self.create_button.setObjectName("startButton")
        self.create_button.clicked.connect(self._on_create)
        cl.addWidget(self.create_button, alignment=Qt.AlignmentFlag.AlignLeft)
        cl.addStretch(1)
        row.addWidget(create_card, stretch=1)

        join_card = self._card()
        jcl = join_card.layout()
        jcl.addWidget(self._label("Bli med i gruppe", "cardTitle"))
        jcl.addWidget(self._label("Skriv inn koden du har fått (6 tegn).", "cardText", wrap=True))
        code_row = QHBoxLayout()
        self.code_edit = QLineEdit()
        self.code_edit.setPlaceholderText("KODE")
        self.code_edit.setMaxLength(CODE_LEN + 2)
        self.code_edit.setMaximumWidth(150)
        self.code_edit.setObjectName("codeEdit")
        self.code_edit.textEdited.connect(self._on_code_edited)
        self.code_edit.returnPressed.connect(self._on_join)
        self.join_button = QPushButton("Bli med")
        self.join_button.clicked.connect(self._on_join)
        code_row.addWidget(self.code_edit)
        code_row.addWidget(self.join_button)
        code_row.addStretch(1)
        jcl.addLayout(code_row)
        jcl.addStretch(1)
        row.addWidget(join_card, stretch=1)
        jl.addLayout(row)

        self.join_error = self._label("", "cueText", wrap=True)
        jl.addWidget(self.join_error)
        jl.addWidget(self._label(
            "Slik virker det: alle åpner samme gruppe, lederen laster en løype (den deles "
            "automatisk) og trykker «Start løype». Med «Hold følge» på starter de andre "
            "automatisk etter en nedtelling og holder lederens fart, uansett watt. Slå av "
            "Hold følge for å kjøre f.eks. terskeldrag hver for dere – dere ser fortsatt "
            "hverandre på kartet.", "cardHint", wrap=True))
        jl.addStretch(1)
        self._stack.addWidget(join_page)

        # ---------- I gruppe ----------
        in_page = QWidget()
        il = QVBoxLayout(in_page)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(12)
        code_card = self._card()
        ccl = code_card.layout()
        ccl.addWidget(self._label("Gruppekode", "cardHint"))
        code_line = QHBoxLayout()
        self.code_label = QLabel("")
        self.code_label.setObjectName("groupCode")
        self.code_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        code_line.addWidget(self.code_label)
        self.copy_button = QPushButton("Kopier")
        self.copy_button.clicked.connect(self._on_copy)
        code_line.addWidget(self.copy_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        code_line.addStretch(1)
        ccl.addLayout(code_line)
        self.status_label = self._label("", "cardText", wrap=True)
        ccl.addWidget(self.status_label)
        top.addWidget(code_card, stretch=1)

        hold_card = self._card()
        hcl = hold_card.layout()
        self.hold_checkbox = QCheckBox(HOLD_TEXT)
        self.hold_checkbox.setObjectName("holdCheck")
        self.hold_checkbox.setChecked(hold)
        self.hold_checkbox.setToolTip(HOLD_TIP)
        self.hold_checkbox.toggled.connect(self.hold_toggled.emit)
        hcl.addWidget(self.hold_checkbox)
        hcl.addWidget(self._label(HOLD_TIP, "cardText", wrap=True))
        self.role_label = self._label("", "cardHint", wrap=True)
        hcl.addWidget(self.role_label)
        hcl.addStretch(1)
        top.addWidget(hold_card, stretch=1)
        il.addLayout(top)

        members_card = self._card()
        mcl = members_card.layout()
        self.members_title = self._label("Deltakere", "cardTitle")
        mcl.addWidget(self.members_title)
        self.member_list = MemberList()
        mcl.addWidget(self.member_list)
        il.addWidget(members_card)

        self.notice_label = self._label("", "cueText", wrap=True)
        il.addWidget(self.notice_label)

        leave_row = QHBoxLayout()
        self.leave_button = QPushButton("Forlat gruppe")
        self.leave_button.setObjectName("stopButton")
        self.leave_button.clicked.connect(self.leave_requested.emit)
        leave_row.addWidget(self.leave_button)
        leave_row.addStretch(1)
        il.addLayout(leave_row)
        il.addStretch(1)
        self._stack.addWidget(in_page)

    # ---------- hjelpere ----------

    @staticmethod
    def _card() -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(6)
        return card

    @staticmethod
    def _label(text: str, obj: str, wrap: bool = False) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName(obj)
        lbl.setWordWrap(wrap)
        return lbl

    def _on_code_edited(self, text: str):
        up = text.upper()
        if up != text:
            pos = self.code_edit.cursorPosition()
            self.code_edit.setText(up)
            self.code_edit.setCursorPosition(pos)

    def _on_create(self):
        self.create_requested.emit(self.name_edit.text().strip())

    def _on_join(self):
        self.join_requested.emit(self.name_edit.text().strip(), self.code_edit.text().strip())

    def _on_copy(self):
        QGuiApplication.clipboard().setText(self.code_label.text().replace(" ", ""))
        self.copy_button.setText("Kopiert ✓")

    # ---------- offentlig ----------

    def show_join_error(self, text: str):
        self.join_error.setText(text)

    def set_in_group(self, in_group: bool, code: str = ""):
        self._stack.setCurrentIndex(1 if in_group else 0)
        if in_group:
            self.code_label.setText(f"{code[:3]} {code[3:]}")
            self.copy_button.setText("Kopier")
            self.join_error.setText("")

    def set_hold(self, on: bool):
        if self.hold_checkbox.isChecked() != on:
            self.hold_checkbox.blockSignals(True)
            self.hold_checkbox.setChecked(on)
            self.hold_checkbox.blockSignals(False)

    def update_view(self, status: str, role: str, rows: list[dict], notice: str = "",
                    is_leader: bool = False):
        self.hold_checkbox.setEnabled(not is_leader)
        self.status_label.setText(status)
        self.role_label.setText(role)
        self.members_title.setText(f"Deltakere ({len(rows)} av 12)")
        self.member_list.set_rows(rows)
        self.notice_label.setText(notice)
        self.notice_label.setVisible(bool(notice))


class GroupPanel(QFrame):
    """Kompakt gruppepanel ved siden av kartet på «Løyper»-siden."""
    hold_toggled = pyqtSignal(bool)
    open_requested = pyqtSignal()

    def __init__(self, hold: bool = True):
        super().__init__()
        self.setObjectName("groupPanel")
        self.setFixedWidth(270)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        head = QHBoxLayout()
        self.title_label = QLabel("Gruppe")
        self.title_label.setObjectName("cardTitle")
        head.addWidget(self.title_label, stretch=1)
        more = QPushButton("Åpne")
        more.setToolTip("Åpne «Sykle sammen» (kode, deltakere, forlat gruppe)")
        more.clicked.connect(self.open_requested.emit)
        head.addWidget(more)
        lay.addLayout(head)
        self.status_label = QLabel("")
        self.status_label.setObjectName("cardHint")
        self.status_label.setWordWrap(True)
        lay.addWidget(self.status_label)
        self.hold_checkbox = QCheckBox(HOLD_TEXT)
        self.hold_checkbox.setObjectName("holdCheck")
        self.hold_checkbox.setChecked(hold)
        self.hold_checkbox.setToolTip(HOLD_TIP)
        self.hold_checkbox.toggled.connect(self.hold_toggled.emit)
        lay.addWidget(self.hold_checkbox)
        self.member_list = MemberList(compact=True)
        lay.addWidget(self.member_list)
        self.notice_label = QLabel("")
        self.notice_label.setObjectName("cueText")
        self.notice_label.setWordWrap(True)
        lay.addWidget(self.notice_label)
        lay.addStretch(1)

    def set_hold(self, on: bool):
        if self.hold_checkbox.isChecked() != on:
            self.hold_checkbox.blockSignals(True)
            self.hold_checkbox.setChecked(on)
            self.hold_checkbox.blockSignals(False)

    def update_view(self, code: str, status: str, rows: list[dict], notice: str = "",
                    hold_enabled: bool = True):
        self.title_label.setText(f"Gruppe {code[:3]} {code[3:]}")
        self.status_label.setText(status)
        self.member_list.set_rows(rows)
        self.notice_label.setText(notice)
        self.notice_label.setVisible(bool(notice))
        # Lederen følger ingen: avkrysningen gjelder bare deltakerne
        self.hold_checkbox.setVisible(hold_enabled)
