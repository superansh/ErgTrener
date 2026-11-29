"""
Sidemenyen til venstre i hovedvinduet: sidevalg («I dag», «Økter»,
«Løyper») som avkrysningsknapper i en eksklusiv gruppe, knapper som åpner
dialoger (Fremgang, Restitusjon, Treningsplan), og nederst
tilkoblingsstatus + Innstillinger/Verktøy/Hjelp.

Bevisst vanlige QPushButton-er og ikke QMenu: nedtrekksmenyer (QMenu-popup)
åpnet seg ikke på macOS sammen med qasync sin hendelsesløkke.
"""
from typing import Callable

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout

SIDEBAR_WIDTH = 172


class Sidebar(QFrame):
    page_selected = pyqtSignal(int)

    def __init__(self, title: str = "ErgTrener"):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(SIDEBAR_WIDTH)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 14, 10, 12)
        self._layout.setSpacing(3)

        title_label = QLabel(title)
        title_label.setObjectName("sidebarTitle")
        self._layout.addWidget(title_label)
        self._layout.addSpacing(10)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idClicked.connect(self.page_selected.emit)
        self._page_buttons: list[QPushButton] = []
        self._bottom_started = False

    def add_page(self, text: str) -> QPushButton:
        """Legger til et sidevalg. Indeksen er rekkefølgen sidene legges til i."""
        btn = QPushButton(text)
        btn.setObjectName("navButton")
        btn.setCheckable(True)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._group.addButton(btn, len(self._page_buttons))
        self._page_buttons.append(btn)
        self._layout.addWidget(btn)
        return btn

    def add_separator(self):
        line = QFrame()
        line.setObjectName("sidebarLine")
        line.setFixedHeight(1)
        self._layout.addSpacing(8)
        self._layout.addWidget(line)
        self._layout.addSpacing(8)

    def add_action(self, text: str, callback: Callable, tooltip: str = "") -> QPushButton:
        """Knapp som åpner en dialog e.l. (ikke et sidevalg)."""
        btn = QPushButton(text)
        btn.setObjectName("navAction")
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if tooltip:
            btn.setToolTip(tooltip)
        btn.clicked.connect(lambda _=False: callback())
        self._layout.addWidget(btn)
        return btn

    def start_bottom(self):
        """Alt som legges til etter dette havner nederst i menyen."""
        if not self._bottom_started:
            self._layout.addStretch(1)
            self._bottom_started = True

    def add_widget(self, widget):
        self._layout.addWidget(widget)

    def set_current(self, index: int):
        """Marker sidevalget uten å sende page_selected (kalles av vinduet)."""
        if 0 <= index < len(self._page_buttons):
            self._page_buttons[index].setChecked(True)
