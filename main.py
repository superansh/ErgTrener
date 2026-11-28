"""
Entry point (Mac-versjon). Bruker qasync for å kjøre asyncio (bleak/BLE og
mobil-webserveren) sammen med PyQt6 sin event loop i samme prosess.

Rekkefølgen her er viktig: datamappen (evt. iCloud) må være avklart FØR
databasemodulene importeres, siden de leser stien ved import. Derfor
importeres resten av appen inne i main(), etter det første oppstartsspørsmålet.
"""
import asyncio
import logging
import os
import sys

from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore import QTimer
import qasync

from config import app_paths


def _patch_qasync_for_python_315() -> None:
    """Python 3.15 sender `context=` til loop._add_reader/_add_writer, men
    qasync 0.28 kjenner ikke det argumentet. Resultat: nettverkstilkoblinger
    (mobilstyringens webserver) får aldri lest data og siden laster aldri.
    Denne tilpasningen godtar og ignorerer argumentet. Gjør ingenting hvis
    qasync allerede støtter det (nyere versjon)."""
    import inspect
    cls = getattr(qasync, "_QEventLoop", None)
    if cls is None:
        return
    for name in ("_add_reader", "_add_writer"):
        original = getattr(cls, name, None)
        if original is None or "context" in inspect.signature(original).parameters:
            continue

        def make(orig):
            def wrapper(self, fd, callback, *args, context=None, **kwargs):
                return orig(self, fd, callback, *args, **kwargs)
            return wrapper

        setattr(cls, name, make(original))


_patch_qasync_for_python_315()

LOG_PATH = os.path.join(app_paths.get_local_dir(), "app.log")
# Behold loggen fra forrige oppstart (ellers forsvinner den hvis appen startes på nytt etter en feil)
try:
    if os.path.exists(LOG_PATH):
        os.replace(LOG_PATH, os.path.join(app_paths.get_local_dir(), "app.previous.log"))
except OSError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_PATH, mode="w", encoding="utf-8"),
    ],
    force=True,
)
logger = logging.getLogger(__name__)
print(f"Logger til: {LOG_PATH}", flush=True)
from version import VERSION
logger.info(f"App startet (versjon {VERSION}). Logger skrives til: {LOG_PATH}")


def _offer_icloud_on_first_run() -> None:
    """Første gang på en Mac: tilby å lagre bibliotek/planer/historikk i
    iCloud Drive slik at flere Mac-er deler dem."""
    if app_paths.has_been_asked_about_shared_dir():
        return
    icloud_dir = app_paths.icloud_default_data_dir()
    if not icloud_dir:
        return  # iCloud Drive ikke tilgjengelig - kan velges manuelt senere

    reply = QMessageBox.question(
        None,
        "Dele data mellom Mac-er?",
        "Vil du lagre bibliotek, treningsplaner, historikk og FTP i iCloud Drive "
        "(mappen ErgTrener), slik at alle Mac-ene dine bruker de samme dataene?\n\n"
        "Bluetooth-oppsett og Garmin-pålogging blir værende lokalt på hver Mac.\n"
        "Du kan endre dette senere under Verktøy → Datamappe.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes,
    )
    if reply == QMessageBox.StandardButton.Yes:
        for msg in app_paths.set_data_dir(icloud_dir):
            logger.info(f"Datamappe: {msg}")
    else:
        app_paths.mark_asked_about_shared_dir()


_error_shown = False


def _excepthook(exc_type, exc, tb):
    """Logger alle uventede feil, og viser den FØRSTE i en dialog slik at
    oppstartsfeil ikke forsvinner stille i terminalen."""
    global _error_shown
    import traceback
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    logger.critical(f"Uventet feil:\n{text}")
    if not _error_shown:
        _error_shown = True
        box = QMessageBox(QMessageBox.Icon.Critical, "ErgTrener: uventet feil",
                          f"{exc_type.__name__}: {exc}\n\nDetaljer er lagret i:\n{LOG_PATH}")
        box.setDetailedText(text)
        box.exec()


def main():
    app = QApplication(sys.argv)
    sys.excepthook = _excepthook
    _offer_icloud_on_first_run()

    # --- Importer resten av appen først nå (datamappen er avklart) ---
    from ui.main_window import MainWindow
    from ui.theme import apply_theme
    from data.seed_library import seed_builtin_workouts_if_needed
    from data.seed_plans import (
        seed_ftp_building_plan_if_needed,
        seed_endurance_plan_if_needed,
        seed_maintenance_plan_if_needed,
    )
    from config import instance_lock
    try:
        from remote.server import RemoteServer
        from remote.controller import RemoteController
    except ImportError as e:
        # Mobilstyring trenger aiohttp. Mangler den, kjører appen likevel -
        # bare uten mobilstyring - og du får beskjed i stedet for en krasj.
        RemoteServer = RemoteController = None
        logger.warning(f"Mobilstyring deaktivert, mangler pakke: {e}")
        QMessageBox.warning(
            None, "Mobilstyring er ikke tilgjengelig",
            f"En pakke mangler ({e}).\n\nKjør dette i terminalen og start appen på nytt:\n"
            "pip install -r requirements.txt\n\nAppen starter nå uten mobilstyring.",
        )

    apply_theme(app)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    data_dir = app_paths.get_data_dir()
    shared = app_paths.is_shared_dir_active()
    logger.info(f"Datamappe: {data_dir} (delt={shared})")

    if shared:
        placeholders = app_paths.find_icloud_placeholders(data_dir)
        if placeholders:
            QMessageBox.warning(
                None, "iCloud laster ned filer",
                "Noen filer i datamappen ligger bare i iCloud ennå "
                f"({', '.join(placeholders)}).\n\nVent til de er lastet ned "
                "(se Finder → iCloud Drive → ErgTrener) og start appen på nytt.",
            )
        other = instance_lock.check_other_instance(data_dir)
        if other:
            reply = QMessageBox.warning(
                None, "Appen ser ut til å være åpen på en annen Mac",
                f"ErgTrener ser ut til å være åpen på «{other}».\n\n"
                "Hvis begge Mac-ene bruker den delte databasen samtidig, kan data gå tapt. "
                "Lukk appen der først.\n\nFortsette likevel?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        instance_lock.acquire(data_dir)
        heartbeat = QTimer()
        heartbeat.timeout.connect(lambda: instance_lock.heartbeat(data_dir))
        heartbeat.start(instance_lock.HEARTBEAT_S * 1000)

    # Sikkerhetskopi av databasen (lokalt, høyst én per dag) før noe skrives
    from data import library_db, db_backup
    db_backup.backup_database(library_db.DB_PATH, app_paths.get_local_dir())

    seed_builtin_workouts_if_needed()
    seed_ftp_building_plan_if_needed()
    seed_endurance_plan_if_needed()
    seed_maintenance_plan_if_needed()

    window = MainWindow()
    server = RemoteServer(RemoteController(window)) if RemoteServer else None
    window.attach_remote_server(server)
    window.show()

    async def start_server():
        if server:
            await server.start()

    async def on_close():
        if server:
            await server.stop()
        await window.cleanup()

    def on_about_to_quit():
        # Låsen slippes synkront - async-opprydding rekker ikke alltid å
        # kjøre ferdig når Qt avslutter.
        if shared:
            instance_lock.release(data_dir)
        asyncio.ensure_future(on_close())

    app.aboutToQuit.connect(on_about_to_quit)

    with loop:
        loop.create_task(start_server())
        loop.run_forever()


if __name__ == "__main__":
    main()
