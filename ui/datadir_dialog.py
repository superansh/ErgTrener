"""Dialog for å velge hvor bibliotek, planer, historikk og FTP lagres
(f.eks. iCloud Drive for å dele mellom flere Mac-er)."""
import os
import sys

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton, QFileDialog, QMessageBox,
)
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices

from config import app_paths


class DataDirDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Datamappe og synkronisering")
        self.resize(560, 320)
        layout = QVBoxLayout(self)

        intro = QLabel(
            "Bibliotek, treningsplaner, historikk, FTP/vekt og lagrede .fit-filer "
            "ligger i datamappen. Velg en iCloud-mappe for å dele dem mellom Mac-er.\n"
            "Bluetooth-oppsett, Garmin-pålogging og mobilstyring er alltid lokalt."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(self.status.textInteractionFlags().TextSelectableByMouse)
        layout.addWidget(self.status)
        self._refresh()

        self.icloud_btn = QPushButton("Bruk iCloud Drive (mappen ErgTrener)")
        self.icloud_btn.clicked.connect(self._use_icloud)
        self.icloud_btn.setEnabled(app_paths.icloud_default_data_dir() is not None)
        layout.addWidget(self.icloud_btn)

        pick_btn = QPushButton("Velg annen mappe…")
        pick_btn.clicked.connect(self._pick)
        layout.addWidget(pick_btn)

        local_btn = QPushButton("Bruk lokal mappe (ingen deling)")
        local_btn.clicked.connect(lambda: self._apply(None))
        layout.addWidget(local_btn)

        open_btn = QPushButton("Åpne datamappen i Finder" if sys.platform == "darwin" else "Åpne datamappen")
        open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(app_paths.get_data_dir()))
        )
        layout.addWidget(open_btn)

        layout.addStretch()
        close_btn = QPushButton("Lukk")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

    def _refresh(self):
        current = app_paths.get_data_dir()
        configured = app_paths.configured_shared_dir()
        shared = app_paths.is_shared_dir_active()
        text = f"Aktiv datamappe: {current}\n" + ("(delt mappe)" if shared else "(lokal mappe)")
        if configured and not shared:
            text += f"\n⚠ Valgt mappe er ikke tilgjengelig akkurat nå: {configured}"
        self.status.setText(text)

    def _use_icloud(self):
        path = app_paths.icloud_default_data_dir()
        if path:
            self._apply(path)

    def _pick(self):
        start = app_paths.icloud_drive_dir() or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "Velg datamappe", start)
        if path:
            self._apply(path)

    def _apply(self, path):
        try:
            messages = app_paths.set_data_dir(path)
        except Exception as e:
            QMessageBox.warning(self, "Kunne ikke endre datamappe", str(e))
            return
        detail = "\n".join(messages) if messages else "Ingen filer å kopiere."
        QMessageBox.information(
            self, "Datamappe endret",
            f"{detail}\n\nStart ErgTrener på nytt for å ta den nye mappen i bruk.\n"
            "Bruk bare én Mac om gangen mot en delt mappe.",
        )
        self._refresh()
