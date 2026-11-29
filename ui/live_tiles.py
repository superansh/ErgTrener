"""
Live-tall som små kort («fliser») øverst på ridevisningene: Effekt, Mål,
Puls, Kadens og Fart. Hver flis har en liten tittel, et stort tall og en
valgfri undertekst (f.eks. 3 s-snitt eller «pulsstyrt»).

Hovedvinduet beholder label-objektene sine (power_label, hr_label osv.) -
de peker rett på flisens store tall-label, så setText() fungerer som før,
men teksten skal nå bare være selve tallet.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

NO_VALUE = "--"


class LiveTile(QFrame):
    def __init__(self, title: str, unit: str = ""):
        super().__init__()
        self.setObjectName("liveTile")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(0)

        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("tileTitle")
        layout.addWidget(self.title_label)

        value_row = QHBoxLayout()
        value_row.setSpacing(4)
        self.value_label = QLabel(NO_VALUE)
        self.value_label.setObjectName("tileValue")
        self.unit_label = QLabel(unit)
        self.unit_label.setObjectName("tileUnit")
        value_row.addWidget(self.value_label, alignment=Qt.AlignmentFlag.AlignBaseline)
        value_row.addWidget(self.unit_label, alignment=Qt.AlignmentFlag.AlignBaseline)
        value_row.addStretch(1)
        layout.addLayout(value_row)

        self.sub_label = QLabel("")
        self.sub_label.setObjectName("tileSub")
        layout.addWidget(self.sub_label)

    def set_value(self, value: str, sub: str = ""):
        self.value_label.setText(value)
        self.sub_label.setText(sub)

    def set_sub(self, sub: str):
        self.sub_label.setText(sub)

    def clear(self):
        self.set_value(NO_VALUE)


class LiveTilesBar(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("liveTilesBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.power = LiveTile("Effekt", "W")
        self.target = LiveTile("Mål", "W")
        self.hr = LiveTile("Puls", "bpm")
        self.cadence = LiveTile("Kadens", "rpm")
        self.speed = LiveTile("Fart", "km/t")
        for tile in (self.power, self.target, self.hr, self.cadence, self.speed):
            layout.addWidget(tile)

    def set_target_visible(self, visible: bool):
        self.target.setVisible(visible)
