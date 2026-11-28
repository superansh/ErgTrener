"""Liten verktøy-dialog: erstatter nedtrekksmenyen som ikke åpnet seg på macOS.
Valgt handling kjøres ETTER at dialogen er lukket, slik at handlingens egen
dialog (f.eks. mappevalg) ikke åpnes oppå denne."""
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


class ToolsDialog(QDialog):
    def __init__(self, parent, sections):
        super().__init__(parent)
        self.setWindowTitle("Verktøy")
        self.setMinimumWidth(320)
        layout = QVBoxLayout(self)
        for title, entries in sections:
            header = QLabel(title)
            header.setStyleSheet("font-weight: bold; color: gray; margin-top: 6px;")
            layout.addWidget(header)
            for label, callback in entries:
                btn = QPushButton(label)
                btn.clicked.connect(lambda _=False, cb=callback: self._run(cb))
                layout.addWidget(btn)
        layout.addStretch()
        close_btn = QPushButton("Lukk")
        close_btn.clicked.connect(self.reject)
        layout.addWidget(close_btn)

    def _run(self, callback):
        self.accept()
        QTimer.singleShot(0, callback)
