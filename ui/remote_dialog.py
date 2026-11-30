"""Dialog for mobilstyring: adresse, PIN, QR-kode, av/på."""
import asyncio

import qrcode
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLayout, QPushButton, QWidget, QSpinBox, QMessageBox,
)
from PyQt6.QtGui import QPainter, QColor
from PyQt6.QtCore import Qt, QSize

from config import remote_settings


class QrWidget(QWidget):
    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setFixedSize(210, 210)
        self.set_text(text)

    def set_text(self, text: str):
        self._matrix = []
        if text:
            qr = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
            qr.add_data(text)
            qr.make(fit=True)
            self._matrix = qr.get_matrix()
        self.update()

    def sizeHint(self):
        return QSize(200, 200)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        n = len(self._matrix)
        if not n:
            return
        margin = 10
        cell = max(1, (min(self.width(), self.height()) - 2 * margin) // n)
        offset_x = (self.width() - cell * n) // 2
        offset_y = (self.height() - cell * n) // 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("black"))
        for y, row in enumerate(self._matrix):
            for x, filled in enumerate(row):
                if filled:
                    p.drawRect(offset_x + x * cell, offset_y + y * cell, cell, cell)


class RemoteDialog(QDialog):
    def __init__(self, parent, server):
        super().__init__(parent)
        self.server = server
        self.setWindowTitle("Mobilstyring")
        self.resize(480, 560)
        layout = QVBoxLayout(self)
        # Vinduet skal aldri bli lavere enn innholdet - ellers presser Qt
        # QR-koden og adressen oppå hverandre.
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        intro = QLabel(
            "Styr økten fra mobilen på samme wifi: start, pause, stopp, hopp over steg, "
            "±watt – og se tid igjen, watt, puls m.m.\n"
            "Skann QR-koden (eller skriv adressen) i mobilens nettleser, og tast PIN første gang. "
            "Del siden til Hjem-skjermen for å åpne den som en app."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.qr = QrWidget()
        qr_row = QHBoxLayout()
        qr_row.addStretch()
        qr_row.addWidget(self.qr)
        qr_row.addStretch()
        layout.addLayout(qr_row)

        self.url_label = QLabel()
        self.url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.url_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.url_label)

        self.pin_label = QLabel()
        self.pin_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pin_label.setStyleSheet("font-size: 28px; font-weight: bold; letter-spacing: 4px;")
        self.pin_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.pin_label)

        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("Port:"))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        port_row.addWidget(self.port_spin)
        port_row.addStretch()
        layout.addLayout(port_row)

        self.toggle_btn = QPushButton()
        self.toggle_btn.clicked.connect(self._toggle)
        layout.addWidget(self.toggle_btn)

        self.apply_port_btn = QPushButton("Bruk ny port")
        self.apply_port_btn.clicked.connect(self._apply_port)
        layout.addWidget(self.apply_port_btn)

        pin_btn = QPushButton("Ny PIN (logger ut alle telefoner)")
        pin_btn.clicked.connect(self._new_pin)
        layout.addWidget(pin_btn)

        warn = QLabel(
            "Obs: trafikken er vanlig HTTP på hjemmenettverket. Bruk ikke mobilstyring på "
            "åpne/delte wifi-nett. macOS spør første gang om appen får ta imot "
            "nettverkstilkoblinger – svar «Tillat»."
        )
        warn.setWordWrap(True)
        warn.setStyleSheet("color: gray;")
        layout.addWidget(warn)

        layout.addStretch()
        close_btn = QPushButton("Lukk")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

        self._refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_height()

    def _fit_height(self):
        # Tekst med linjebryting regnes ikke med i minstehøyden, så vi
        # spør layouten hvor høyt alt blir med dagens bredde.
        need = self.layout().totalHeightForWidth(self.width())
        if need > self.height():
            self.setMinimumHeight(need)
            self.resize(self.width(), need)

    def _refresh(self):
        s = remote_settings.load_settings()
        self.port_spin.setValue(s.port)
        self.pin_label.setText(s.pin)
        self.toggle_btn.setText("Slå av mobilstyring" if s.enabled else "Slå på mobilstyring")

        if self.server is None:
            self.status_label.setText("Server ikke tilgjengelig.")
            return
        if self.server.running:
            urls = self.server.urls()
            self.status_label.setText("✅ Kjører")
            self.url_label.setText("\n".join(urls))
            self.qr.set_text(urls[0])
        else:
            self.status_label.setText("⛔ " + (self.server.error or "Av"))
            self.url_label.setText("")
            self.qr.set_text("")

    def _restart_then_refresh(self):
        async def run():
            await self.server.restart()
            self._refresh()
        asyncio.ensure_future(run())

    def _toggle(self):
        s = remote_settings.load_settings()
        s.enabled = not s.enabled
        remote_settings.save_settings(s)
        self._restart_then_refresh()
        self._refresh()

    def _apply_port(self):
        s = remote_settings.load_settings()
        s.port = self.port_spin.value()
        remote_settings.save_settings(s)
        self._restart_then_refresh()

    def _new_pin(self):
        remote_settings.regenerate_pin()
        if self.server:
            self.server.reload_tokens()
        self._refresh()
        QMessageBox.information(self, "Ny PIN", "Alle telefoner er logget ut. Bruk den nye PIN-koden.")
