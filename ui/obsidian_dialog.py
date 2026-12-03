"""Dialog for eksport av treningsdata til en Obsidian-mappe, som en
KI-assistent (f.eks. Claude) kan lese. Selve logikken ligger i
data/obsidian_export.py."""
import logging
import os
import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)

from config import app_settings
from data import obsidian_export

logger = logging.getLogger(__name__)


class _Done(QObject):
    finished = pyqtSignal(bool, object)


def _health_report_available() -> bool:
    try:
        from data import garmin_health
        return garmin_health.load_latest_report() is not None
    except Exception:
        return False


class ObsidianDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Eksport til Obsidian/Claude")
        self.setMinimumWidth(560)
        opts = app_settings.load_settings()
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(
            "ErgTrener kan holde en mappe med oppdaterte treningstall som Claude (eller en annen "
            "KI-assistent) leser – f.eks. Obsidian-hvelvet ditt.<br><br>"
            f"Alt havner i undermappa <b>{obsidian_export.SUBDIR}/</b>: "
            f"<i>{obsidian_export.OVERVIEW_FILE}</i>, <i>{obsidian_export.SESSIONS_SUBDIR}/ÅÅÅÅ-MM.md</i> og "
            f"<i>{obsidian_export.FACTS_FILE}</i>. Filene overskrives ved hver oppdatering – skriv egne "
            "notater i andre filer. Filer du selv har lagt i mappa, røres ikke."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(intro)

        row = QHBoxLayout()
        self.dir_edit = QLineEdit(opts.obsidian_dir)
        self.dir_edit.setReadOnly(True)
        self.dir_edit.setPlaceholderText("Ingen mappe valgt")
        row.addWidget(self.dir_edit, stretch=1)
        pick = QPushButton("Velg mappe …")
        pick.clicked.connect(self._pick)
        row.addWidget(pick)
        layout.addLayout(row)

        self.auto_check = QCheckBox("Oppdater automatisk etter hver økt")
        self.auto_check.setChecked(opts.obsidian_auto)
        self.auto_check.toggled.connect(lambda on: app_settings.save_option("obsidian_auto", bool(on)))
        layout.addWidget(self.auto_check)

        has_health = _health_report_available()
        self.health_check = QCheckBox("Ta med restitusjonsdata fra Garmin (HRV, søvn, hvilepuls)")
        self.health_check.setChecked(opts.obsidian_include_health and has_health)
        self.health_check.setEnabled(has_health or opts.obsidian_include_health)
        self.health_check.toggled.connect(self._on_health_toggled)
        layout.addWidget(self.health_check)
        warning = QLabel(
            "⚠ Dette er helseopplysninger. Når Claude leser mappa, sendes de til KI-tjenesten. "
            f"Lagres som <i>{obsidian_export.RECOVERY_FILE}</i>; slår du av, fjernes fila igjen."
            if has_health else
            "Ingen restitusjonsdata er hentet ennå – hent dem først under «Restitusjon» i menyen."
        )
        warning.setWordWrap(True)
        warning.setTextFormat(Qt.TextFormat.RichText)
        warning.setStyleSheet("color: #B26A00; margin-left: 22px;" if has_health else "color: gray; margin-left: 22px;")
        layout.addWidget(warning)

        hint = QLabel(
            "«Eksporter nå» regner også ut sonefordeling for eldre økter fra .fit-filene "
            "(kan ta litt tid første gang)."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        layout.addWidget(hint)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        self.export_btn = QPushButton("Eksporter nå")
        self.export_btn.setDefault(True)
        self.export_btn.clicked.connect(self._export_now)
        buttons.addWidget(self.export_btn)
        self.open_btn = QPushButton("Vis i Finder")
        self.open_btn.clicked.connect(self._reveal)
        buttons.addWidget(self.open_btn)
        buttons.addStretch()
        close = QPushButton("Lukk")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self._refresh_buttons()

    def _refresh_buttons(self):
        has_dir = bool(self.dir_edit.text())
        self.export_btn.setEnabled(has_dir)
        self.open_btn.setEnabled(has_dir and os.path.isdir(self.dir_edit.text()))

    def _pick(self):
        start = self.dir_edit.text() or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "Velg mappe (f.eks. Obsidian-hvelvet)", start)
        if not path:
            return
        app_settings.save_option("obsidian_dir", path)
        self.dir_edit.setText(path)
        self.status.setText(f"Filene skrives til {os.path.join(path, obsidian_export.SUBDIR)}")
        self._refresh_buttons()

    def _on_health_toggled(self, on: bool):
        app_settings.save_option("obsidian_include_health", bool(on))

    def _reveal(self):
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        base = self.dir_edit.text()
        target = os.path.join(base, obsidian_export.SUBDIR)
        QDesktopServices.openUrl(QUrl.fromLocalFile(target if os.path.isdir(target) else base))

    def _export_now(self):
        self.export_btn.setEnabled(False)
        self.export_btn.setText("Eksporterer …")
        self.status.setText("Eksporterer – regner ut soner for eldre økter …")
        done = _Done(self)
        done.finished.connect(self._on_done)

        def work():
            try:
                done.finished.emit(True, obsidian_export.export_from_app(backfill=True))
            except Exception as e:
                logger.exception("Obsidian-eksport feilet")
                done.finished.emit(False, str(e))

        threading.Thread(target=work, name="obsidian-eksport-manuell", daemon=True).start()

    def _on_done(self, ok: bool, result):
        self.export_btn.setText("Eksporter nå")
        self._refresh_buttons()
        if ok:
            self.status.setText(f"✓ Ferdig: {result.summary()}\n{result.folder}")
            self.status.setStyleSheet("color: #2E7D32;" if not result.errors else "color: #B26A00;")
        else:
            self.status.setText(f"✗ Eksporten feilet: {result}")
            self.status.setStyleSheet("color: #C62828;")
