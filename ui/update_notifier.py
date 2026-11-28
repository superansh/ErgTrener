"""
Sjekker GitHub for ny versjon ved oppstart og sier fra i en liten dialog.
Laster ikke ned noe selv - knappen åpner nedlastingen i nettleseren.
"""
import logging
import sys

from PyQt6.QtCore import QObject, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkReply
from PyQt6.QtWidgets import QMessageBox

from config import app_settings
from config import update_check as uc
from ui.tile_map import _network, network_request
from version import VERSION

logger = logging.getLogger(__name__)

try:
    from version import GITHUB_REPO
except ImportError:
    GITHUB_REPO = ""

RETRY_BUSY_MS = 10 * 60 * 1000  # prøv igjen senere hvis en økt pågår


def _install_hint() -> str:
    if sys.platform.startswith("win"):
        return ("Last ned zip-filen, lukk ErgTrener og pakk ut over den gamle mappen "
                "(svar ja til å erstatte filer). Øktene og innstillingene dine blir liggende.")
    return ("Last ned, lukk ErgTrener og erstatt den gamle appen. "
            "Øktene og innstillingene dine ligger et annet sted og blir med.")


class UpdateNotifier(QObject):
    def __init__(self, window, is_busy):
        super().__init__(window)
        self._window = window
        self._is_busy = is_busy
        self._reply = None
        self._pending: uc.ReleaseInfo | None = None
        self._manual = False

    def start(self, delay_ms: int = 8000):
        if not GITHUB_REPO or not app_settings.load_settings().check_updates:
            return
        QTimer.singleShot(delay_ms, self._check)

    def check_now(self):
        """Fra menyen: sjekker med en gang og sier fra også om alt er oppdatert."""
        if not GITHUB_REPO:
            QMessageBox.information(self._window, "Oppdatering", "Ingen GitHub-adresse er satt opp.")
            return
        if self._reply is not None:
            return
        self._manual = True
        self._check()

    def _check(self):
        req = network_request(uc.latest_release_url(GITHUB_REPO))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        self._reply = _network().get(req)
        self._reply.finished.connect(self._on_reply)

    def _on_reply(self):
        reply, self._reply = self._reply, None
        manual, self._manual = self._manual, False
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                logger.info(f"Oppdateringssjekk: ingen kontakt med GitHub ({reply.errorString()})")
                if manual:
                    QMessageBox.warning(self._window, "Oppdatering",
                                        f"Fikk ikke kontakt med GitHub:\n{reply.errorString()}")
                return
            info = uc.parse_release(bytes(reply.readAll()).decode("utf-8", "replace"))
        finally:
            reply.deleteLater()
        if not info or not uc.is_newer(info.version, VERSION):
            logger.info(f"Oppdateringssjekk: {VERSION} er nyeste versjon")
            if manual:
                QMessageBox.information(self._window, "Oppdatering",
                                        f"Du har nyeste versjon ({VERSION}).")
            return
        if not manual and app_settings.load_settings().skipped_version == info.version:
            return
        logger.info(f"Oppdateringssjekk: ny versjon {info.version} tilgjengelig")
        self._pending = info
        self._show_when_idle()

    def _show_when_idle(self):
        if self._pending is None:
            return
        if self._is_busy():
            QTimer.singleShot(RETRY_BUSY_MS, self._show_when_idle)
            return
        info, self._pending = self._pending, None
        notes = info.notes
        if len(notes) > 700:
            notes = notes[:700].rsplit("\n", 1)[0] + "\n…"
        box = QMessageBox(self._window)
        box.setWindowTitle("Ny versjon av ErgTrener")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(f"Versjon {info.version} er tilgjengelig (du har {VERSION}).")
        box.setInformativeText(
            (notes + "\n\n" if notes else "")
            + _install_hint()
        )
        download = box.addButton("Last ned", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Senere", QMessageBox.ButtonRole.RejectRole)
        skip = box.addButton("Hopp over denne versjonen", QMessageBox.ButtonRole.DestructiveRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is download:
            QDesktopServices.openUrl(QUrl(info.download_url))
        elif clicked is skip:
            try:
                app_settings.save_option("skipped_version", info.version)
            except OSError:
                pass
