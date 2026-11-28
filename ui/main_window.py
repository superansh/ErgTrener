"""
Enkel PyQt6-UI: koble til trainer, last inn .zwo-fil, kjør økt med
sanntidsgraf over effekt (mål vs. faktisk), kadence og puls.
"""
import asyncio
import logging
import os
import shutil
import sys
import tempfile
import time
from collections import deque
from datetime import datetime, timezone

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QFileDialog, QSpinBox, QComboBox, QMessageBox, QCheckBox, QLineEdit, QDialog,
    QMenu, QToolButton
)
from PyQt6.QtCore import Qt, QTimer
import pyqtgraph as pg

from connectivity.ble_client import TrainerBLEClient
from connectivity import ftms_protocol as ftms
from connectivity.hr_ble_client import HeartRateBLEClient
from connectivity import hr_protocol as hrp
from config import device_profile
from config import garmin_credentials
from config import app_settings
from data.library_db import WorkoutRecord
from data import library_db
from data import garmin_upload
from workout.parser import parse_zwo_file, parse_zwo_string, Workout
from workout.engine import WorkoutEngine, EngineTick
from workout.gpx_parser import parse_gpx_file, Route
from workout.route_engine import RouteEngine, RouteTick
from data.recorder import SessionRecorder, find_journals, load_journal
from data.metrics import compute_metrics
from config import keep_awake
from data.fit_export import export_session_to_fit
from ui.workout_profile import WorkoutProfileWidget
from ui.plan_dialog import PlanDialog
from ui.route_map_widget import RouteMapWidget
from ui.workout_builder_dialog import WorkoutBuilderDialog
from ui.garmin_import_dialog import GarminImportDialog
from ui.history_dialog import HistoryDialog
from ui.health_dialog import HealthDialog
from data import garmin_workouts
from workout import ftp_test
from workout.speed_estimator import estimate_speed_ms
from config import app_paths

logger = logging.getLogger(__name__)


# Live-tall regnes som utdaterte når det ikke har kommet nye data så lenge
# (BLE-brudd). Da vises/lagres ingenting i stedet for siste kjente verdi.
TRAINER_DATA_TIMEOUT_S = 5.0
HR_DATA_TIMEOUT_S = 10.0
POWER_AVG_WINDOW_S = 3.0
STEP_BEEP_AT_S = 3.0          # lydsignal så mange sekunder før stegbytte
MIN_RECOVER_POINTS = 30       # kortere etterlatte opptak forkastes stille


def _safe_filename(name: str, fallback: str = "okt") -> str:
    return "".join(c for c in name if c.isalnum() or c in " -_").strip() or fallback


def _format_mmss(total_seconds: float) -> str:
    total_seconds = max(0, int(total_seconds))
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes}:{seconds:02d}"


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        from version import VERSION
        self.setWindowTitle(f"Enkel ERG-trener  v{VERSION}")
        self.resize(900, 600)

        self.ble_client: TrainerBLEClient | None = None
        self.hr_client: HeartRateBLEClient | None = None
        self.workout: Workout | None = None
        self.engine: WorkoutEngine | None = None
        self.recorder = SessionRecorder()

        self.latest_power = None
        self.latest_cadence = None
        self.latest_hr = None
        self.latest_speed_kmh = None
        self._last_known_grade_percent = 0.0  # brukt av fartsfallback for GPX-løyper
        self.hr_belt_connected = False  # når True: puls kommer fra belte, ikke trainer
        self._last_fit_path: str | None = None
        self._power_samples: deque = deque()   # (tid, watt) for 3 s-snitt
        self._last_trainer_data_at = 0.0
        self._last_hr_at = 0.0
        self._beeped_segment = -1
        self._stop_in_progress = False
        self._route_stop_in_progress = False

        self.route: Route | None = None
        self.route_engine: RouteEngine | None = None

        self._discovered_hr_devices = []

        # Mobilstyring: siste tick fra motorene + varsel som vises på mobilen
        self.remote_server = None
        self._last_engine_tick: EngineTick | None = None
        self._last_route_tick: RouteTick | None = None
        self._remote_notice: tuple[str, float] | None = None

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # --- Statuslinje + innstillinger ---
        status_row = QHBoxLayout()
        self.settings_button = QPushButton("⚙ Innstillinger")
        self.settings_button.clicked.connect(self._on_open_settings_clicked)
        self.settings_summary_label = QLabel("")
        self.settings_summary_label.setStyleSheet("color: #555;")
        status_row.addWidget(self.settings_button)
        status_row.addWidget(self.settings_summary_label, stretch=1)
        layout.addLayout(status_row)

        self._build_settings_dialog()

        # --- Bibliotek-rad ---
        library_row = QHBoxLayout()
        library_label = QLabel("Bibliotek:")
        self.library_category_combo = QComboBox()
        self.library_category_combo.addItem("Alle kategorier", "alle")
        self.library_category_combo.addItem("Terskel/FTP", "terskel")
        self.library_category_combo.addItem("VO2maks", "vo2maks")
        self.library_category_combo.addItem("Utholdenhet", "utholdenhet")
        self.library_category_combo.addItem("Anaerob/sprint", "anaerob")
        self.library_category_combo.addItem("Restitusjon", "restitusjon")
        self.library_category_combo.addItem("FTP-test", "test")
        self.library_category_combo.addItem("Egne økter", "egen")
        self.library_category_combo.currentIndexChanged.connect(self._refresh_library_combo)

        self.library_workout_combo = QComboBox()
        self.library_workout_combo.setMinimumWidth(250)

        self.load_from_library_button = QPushButton("Last valgt økt")
        self.load_from_library_button.clicked.connect(self._on_load_from_library_clicked)

        self.show_plan_button = QPushButton("Treningsplan")
        self.show_plan_button.clicked.connect(self._on_show_plan_clicked)

        self.show_history_button = QPushButton("Fremgang")
        self.show_history_button.clicked.connect(self._on_show_history_clicked)

        # --- Verktøy-meny: samler alt av import/eksport/design ett sted,
        # slik at hovedbildet ikke druknes i knapper for handlinger som
        # brukes sjeldnere enn "velg og last en økt". ---
        # På macOS åpnet ikke nedtrekksmenyen seg (QMenu-popup sammen med
        # qasync sin hendelsesløkke). Verktøy er derfor en vanlig knapp som
        # åpner en liten dialog - dialoger fungerer pålitelig overalt.
        self.show_health_button = QPushButton("Restitusjon")
        self.show_health_button.setToolTip("HRV, søvn, hvilepuls og dagsform fra Garmin")
        self.show_health_button.clicked.connect(self._on_show_health_clicked)

        self.tools_button = QPushButton("Verktøy")
        self.tools_button.clicked.connect(self._on_tools_clicked)

        library_row.addWidget(library_label)
        library_row.addWidget(self.library_category_combo)
        library_row.addWidget(self.library_workout_combo)
        library_row.addWidget(self.load_from_library_button)
        library_row.addWidget(self.show_plan_button)
        library_row.addWidget(self.show_history_button)
        library_row.addWidget(self.show_health_button)
        library_row.addWidget(self.tools_button)
        self.help_button = QPushButton("Hjelp")
        self.help_button.setToolTip("Åpner brukerveiledningen")
        self.help_button.clicked.connect(self._on_help_clicked)
        library_row.addWidget(self.help_button)
        layout.addLayout(library_row)

        # --- Gjeldende valg (alltid synlig, oppdateres av begge lastestier) ---
        current_selection_row = QHBoxLayout()
        self.workout_label = QLabel("Ingen økt lastet")
        self.route_label = QLabel("Ingen løype lastet")
        current_selection_row.addWidget(self.workout_label)
        current_selection_row.addWidget(self.route_label, stretch=1)
        layout.addLayout(current_selection_row)

        # --- Live-tall (alltid synlig - relevant i begge moduser) ---
        stats_row = QHBoxLayout()
        self.power_label = QLabel("Effekt: --- W")
        self.cadence_label = QLabel("Kadence: --- rpm")
        self.hr_label = QLabel("Puls: --- bpm")
        for lbl in (self.power_label, self.cadence_label, self.hr_label):
            lbl.setStyleSheet("font-size: 18px; font-weight: bold;")
            stats_row.addWidget(lbl)
        layout.addLayout(stats_row)

        self.upload_garmin_button = QPushButton("Last opp siste økt til Garmin")
        self.upload_garmin_button.clicked.connect(self._on_upload_to_garmin_clicked)
        self.upload_garmin_button.setEnabled(False)
        layout.addWidget(self.upload_garmin_button)

        # --- Strukturert økt-seksjon (vises når en .zwo-økt er lastet/aktiv) ---
        self.workout_session_widget = QWidget()
        workout_session_layout = QVBoxLayout(self.workout_session_widget)
        workout_session_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.workout_session_widget)

        workout_mode_header = QLabel("📋 Strukturert økt")
        workout_mode_header.setStyleSheet("font-size: 14px; font-weight: bold; color: #4FC3F7;")
        workout_session_layout.addWidget(workout_mode_header)

        # --- Start/stopp-rad ---
        control_row = QHBoxLayout()
        self.start_button = QPushButton("Start økt")
        self.start_button.setObjectName("startButton")
        self.start_button.clicked.connect(self._on_start_clicked)
        self.start_button.setEnabled(False)
        self.pause_button = QPushButton("Pause")
        self.pause_button.clicked.connect(self._on_pause_clicked)
        self.pause_button.setEnabled(False)
        self.stop_button = QPushButton("Avslutt og lagre")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setToolTip(
            "Kan brukes når som helst, også før økten er fullført - "
            "det som er gjennomført så langt lagres og kan lastes opp til Garmin."
        )
        self.stop_button.clicked.connect(self._on_stop_clicked)
        self.stop_button.setEnabled(False)
        self.target_label = QLabel("Mål: --- W")
        self.target_label.setStyleSheet("font-size: 18px; font-weight: bold;")
        self.erg_checkbox = QCheckBox("ERG-modus (automatisk motstand)")
        self.erg_checkbox.setChecked(True)
        self.erg_checkbox.toggled.connect(self._on_erg_toggled)

        self.power_down_button = QPushButton("−1 W")
        self.power_down_button.setToolTip("Reduser måleffekten manuelt med 1 watt")
        self.power_down_button.clicked.connect(lambda: self._on_adjust_power_offset(-1))
        self.power_up_button = QPushButton("+1 W")
        self.power_up_button.setToolTip("Øk måleffekten manuelt med 1 watt")
        self.power_up_button.clicked.connect(lambda: self._on_adjust_power_offset(1))
        self.power_offset_label = QLabel("Justering: +0 W · 100 %")
        self.intensity_down_button = QPushButton("−5 %")
        self.intensity_down_button.setToolTip("Senk hele økta med 5 % av planlagt effekt")
        self.intensity_down_button.clicked.connect(lambda: self._on_adjust_intensity(-5))
        self.intensity_up_button = QPushButton("+5 %")
        self.intensity_up_button.setToolTip("Øk hele økta med 5 % av planlagt effekt")
        self.intensity_up_button.clicked.connect(lambda: self._on_adjust_intensity(5))

        self.hr_mode_checkbox = QCheckBox("Pulsstyrt:")
        self.hr_mode_checkbox.setToolTip(
            "Effekten justeres sakte for å holde målpulsen, i stedet for øktas wattmål.\n"
            "Gjelder i ERG-modus (ikke FreeRide-steg). Krever pulsdata. Effekten holdes "
            "mellom 30 og 100 % av FTP."
        )
        self.hr_mode_checkbox.toggled.connect(self._on_hr_mode_changed)
        self.hr_target_input = QSpinBox()
        self.hr_target_input.setRange(80, 200)
        self.hr_target_input.setValue(135)
        self.hr_target_input.setSuffix(" bpm")
        self.hr_target_input.valueChanged.connect(self._on_hr_mode_changed)

        control_row.addWidget(self.start_button)
        control_row.addWidget(self.pause_button)
        control_row.addWidget(self.stop_button)
        control_row.addWidget(self.target_label)
        control_row.addWidget(self.erg_checkbox)
        control_row.addWidget(self.power_down_button)
        control_row.addWidget(self.power_offset_label)
        control_row.addWidget(self.power_up_button)
        control_row.addWidget(self.intensity_down_button)
        control_row.addWidget(self.intensity_up_button)
        control_row.addWidget(self.hr_mode_checkbox)
        control_row.addWidget(self.hr_target_input)
        workout_session_layout.addLayout(control_row)

        # --- Steg-timer ---
        step_row = QHBoxLayout()
        self.step_label = QLabel("Steg: -- / --")
        self.step_timer_label = QLabel("Tid i steg: 0:00 / 0:00")
        self.total_remaining_label = QLabel("Gjenstår totalt: --:--")
        self.workout_distance_label = QLabel("Distanse: --- km")
        self.workout_speed_label = QLabel("Fart: --- km/t")
        for lbl in (self.step_label, self.step_timer_label, self.total_remaining_label, self.workout_distance_label, self.workout_speed_label):
            lbl.setStyleSheet("font-size: 15px;")
            step_row.addWidget(lbl)
        self.skip_step_button = QPushButton("Hopp over steg ⏭")
        self.skip_step_button.setToolTip("Hopper rett til neste steg i økten")
        self.skip_step_button.clicked.connect(self._on_skip_step_clicked)
        self.skip_step_button.setEnabled(False)
        step_row.addWidget(self.skip_step_button)
        workout_session_layout.addLayout(step_row)

        # --- Neste steg, kadensmål og tekstmeldinger fra økta ---
        cue_row = QHBoxLayout()
        self.next_step_label = QLabel("Neste: --")
        self.next_step_label.setStyleSheet("font-size: 15px; color: #888;")
        self.cue_label = QLabel("")
        self.cue_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #FFB74D;")
        cue_row.addWidget(self.next_step_label)
        cue_row.addWidget(self.cue_label, stretch=1)
        workout_session_layout.addLayout(cue_row)

        # --- Øktoversikt (profilgraf med bevegelig markør) ---
        self.profile_widget = WorkoutProfileWidget()
        self.profile_widget.setFixedHeight(180)
        workout_session_layout.addWidget(self.profile_widget)

        # --- Sanntidsgraf (faktisk vs. mål) ---
        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setLabel("left", "Watt")
        self.plot_widget.setLabel("bottom", "Sekunder")
        self.plot_widget.addLegend()
        self.power_curve = self.plot_widget.plot(pen="y", name="Faktisk effekt")
        self.target_curve = self.plot_widget.plot(pen="c", name="Måleffekt")
        workout_session_layout.addWidget(self.plot_widget)

        self._power_history: list[float] = []
        self._target_history: list[float] = []
        self._time_history: list[float] = []

        # --- GPX-løype-seksjon (vises når en løype er lastet/aktiv) ---
        self.route_session_widget = QWidget()
        route_session_layout = QVBoxLayout(self.route_session_widget)
        route_session_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.route_session_widget)

        route_mode_header = QLabel("🗺 GPX-løype")
        route_mode_header.setStyleSheet("font-size: 14px; font-weight: bold; color: #4FC3F7;")
        route_session_layout.addWidget(route_mode_header)

        route_stats_row = QHBoxLayout()
        self.route_distance_label = QLabel("Distanse: --- / --- km")
        self.route_grade_label = QLabel("Helning: --- %")
        self.route_speed_label = QLabel("Fart: --- km/t")
        for lbl in (self.route_distance_label, self.route_grade_label, self.route_speed_label):
            lbl.setStyleSheet("font-size: 16px; font-weight: bold;")
            route_stats_row.addWidget(lbl)
        route_session_layout.addLayout(route_stats_row)

        route_control_row = QHBoxLayout()
        self.start_route_button = QPushButton("Start løype")
        self.start_route_button.setObjectName("startButton")
        self.start_route_button.clicked.connect(self._on_start_route_clicked)
        self.start_route_button.setEnabled(False)
        self.pause_route_button = QPushButton("Pause")
        self.pause_route_button.clicked.connect(self._on_pause_route_clicked)
        self.pause_route_button.setEnabled(False)
        self.stop_route_button = QPushButton("Avslutt løype")
        self.stop_route_button.setObjectName("stopButton")
        self.stop_route_button.setToolTip(
            "Kan brukes når som helst, også før løypa er fullført - "
            "det som er gjennomført så langt lagres og kan lastes opp til Garmin."
        )
        self.stop_route_button.clicked.connect(self._on_stop_route_clicked)
        self.stop_route_button.setEnabled(False)
        self.turn_route_button = QPushButton("↩ Snu")
        self.turn_route_button.setToolTip(
            "Snu og sykle motsatt vei langs løypa (f.eks. trille ned mellom "
            "bakkedrag). Trykk igjen for å snu tilbake."
        )
        self.turn_route_button.clicked.connect(self._on_turn_route_clicked)
        self.turn_route_button.setEnabled(False)
        route_control_row.addWidget(self.start_route_button)
        route_control_row.addWidget(self.pause_route_button)
        route_control_row.addWidget(self.turn_route_button)
        route_control_row.addWidget(self.stop_route_button)
        self.view_3d_button = QPushButton("🏔 3D-visning")
        self.view_3d_button.setToolTip("Åpner løypa i 3D i nettleseren (kan også vises på nettbrett/TV)")
        self.view_3d_button.clicked.connect(self._on_open_3d_clicked)
        route_control_row.addWidget(self.view_3d_button)
        route_session_layout.addLayout(route_control_row)

        self.route_map_widget = RouteMapWidget()
        self.route_map_widget.setFixedHeight(340)
        route_session_layout.addWidget(self.route_map_widget)

        # Standard ved oppstart: vis strukturert-økt-seksjonen, skjul løype-
        # seksjonen. Byttes automatisk når brukeren laster en løype/økt.
        self.route_session_widget.setVisible(False)

        self._discovered_devices = []

        self._refresh_library_combo()
        self._update_settings_summary()

        QTimer.singleShot(300, self._trigger_auto_connect)
        QTimer.singleShot(1200, self._check_unsaved_recordings)
        from ui.update_notifier import UpdateNotifier
        self.update_notifier = UpdateNotifier(
            self, is_busy=lambda: self.stop_button.isEnabled() or self.stop_route_button.isEnabled())
        self.update_notifier.start()

    def _trigger_auto_connect(self):
        asyncio.create_task(self._auto_connect_saved_devices())

    def _on_trainer_connection_status(self, status: str):
        """Kalles av TrainerBLEClient ved tilkoblet/frakoblet/reconnect-
        hendelser, også lenge etter selve connect()-kallet er ferdig."""
        self.status_label.setText(status)
        if status.startswith("Koblet fra"):
            self._clear_trainer_values()
        if "permanent" in status:
            # Gi opp - traineren må kobles til manuelt igjen. Nullstiller
            # ble_client slik at start-knappene deaktiveres riktig.
            self.ble_client = None
            self._maybe_enable_start()
        self._update_settings_summary()

    def _on_hr_connection_status(self, status: str):
        self.hr_status_label.setText(status)
        if "permanent" in status:
            self.hr_client = None
            self.hr_belt_connected = False
        self._update_settings_summary()

    async def _auto_connect_saved_devices(self):
        profile = device_profile.load_profile()

        if profile.trainer:
            self.status_label.setText(f"Kobler automatisk til lagret trainer ({profile.trainer.name})...")
            self.ble_client = TrainerBLEClient(on_data=self._on_trainer_data)
            self.ble_client.set_status_callback(self._on_trainer_connection_status)
            try:
                await self.ble_client.connect(profile.trainer.address)
                self.status_label.setText(f"Tilkoblet (lagret): {profile.trainer.name}")
                self._maybe_enable_start()
            except Exception as e:
                logger.warning(f"Automatisk tilkobling til lagret trainer feilet: {e}")
                self.status_label.setText("Fant ikke lagret trainer - søk manuelt")
                self.ble_client = None
            self._update_settings_summary()

        if profile.hr_belt:
            self.hr_status_label.setText(f"Kobler automatisk til lagret pulsbelte ({profile.hr_belt.name})...")
            self.hr_client = HeartRateBLEClient(on_data=self._on_hr_data)
            self.hr_client.set_status_callback(self._on_hr_connection_status)
            try:
                await self.hr_client.connect(profile.hr_belt.address)
                self.hr_belt_connected = True
                self.hr_status_label.setText(f"Pulsbelte tilkoblet (lagret): {profile.hr_belt.name}")
            except Exception as e:
                logger.warning(f"Automatisk tilkobling til lagret pulsbelte feilet: {e}")
                self.hr_status_label.setText("Fant ikke lagret pulsbelte - søk manuelt")
                self.hr_client = None
            self._update_settings_summary()

    def _on_forget_devices_clicked(self):
        device_profile.forget_trainer()
        device_profile.forget_hr_belt()
        QMessageBox.information(
            self, "Glemt", "Lagrede enheter er fjernet. Koble til på nytt manuelt for å lagre nye."
        )

    # ---------- Tilkobling ----------

    def _on_scan_clicked(self):
        asyncio.create_task(self._scan_devices())

    async def _scan_devices(self):
        self.status_label.setText("Søker...")
        self._discovered_devices = await TrainerBLEClient.scan_for_trainers()
        self.device_combo.clear()
        for d in self._discovered_devices:
            self.device_combo.addItem(d.name or d.address)
        self.status_label.setText(f"Fant {len(self._discovered_devices)} enhet(er)")
        self.connect_button.setEnabled(len(self._discovered_devices) > 0)

    def _on_connect_clicked(self):
        idx = self.device_combo.currentIndex()
        if idx < 0 or idx >= len(self._discovered_devices):
            return
        device = self._discovered_devices[idx]
        asyncio.create_task(self._connect_to_device(device))

    async def _connect_to_device(self, device):
        self.status_label.setText("Kobler til...")
        self.ble_client = TrainerBLEClient(on_data=self._on_trainer_data)
        self.ble_client.set_status_callback(self._on_trainer_connection_status)
        try:
            await self.ble_client.connect(device)
            self.status_label.setText(f"Tilkoblet: {device.name}")
            if self.remember_trainer_checkbox.isChecked():
                device_profile.save_trainer(self.ble_client.connected_address, self.ble_client.connected_name)
            self._maybe_enable_start()
            self._update_settings_summary()
        except Exception as e:
            QMessageBox.warning(self, "Tilkoblingsfeil", str(e))
            self.status_label.setText("Tilkobling feilet")

    # ---------- Mobilstyring ----------

    def attach_remote_server(self, server):
        self.remote_server = server

    def _remote_active(self) -> bool:
        """True når en telefon følger med akkurat nå. Da unngår vi modale
        dialoger på Mac-en (du sitter på sykkelen og kan ikke trykke OK)."""
        return bool(self.remote_server and self.remote_server.recently_active())

    def set_remote_notice(self, text: str):
        logger.info(f"Varsel til mobil: {text}")
        self._remote_notice = (text, time.monotonic())

    def remote_notice(self) -> str:
        if self._remote_notice and time.monotonic() - self._remote_notice[1] < 300:
            return self._remote_notice[0]
        return ""

    def _on_help_clicked(self):
        """Åpner brukerveiledningen: lokal kopi hvis den følger med, ellers GitHub."""
        import os
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        try:
            from version import GITHUB_REPO
        except ImportError:
            GITHUB_REPO = ""
        if GITHUB_REPO:
            QDesktopServices.openUrl(QUrl(f"https://github.com/{GITHUB_REPO}/blob/main/BRUKERVEILEDNING.md"))
            return
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(base, "BRUKERVEILEDNING.md")))

    def _on_tools_clicked(self):
        from ui.tools_dialog import ToolsDialog
        sections = [
            ("Økter", [
                ("Design egen økt", self._on_build_workout_clicked),
                ("Importer fra Garmin", self._on_garmin_import_clicked),
            ]),
            ("Import og eksport", [
                ("Importer mappe med .zwo-filer", self._on_import_folder_clicked),
                ("Last inn enkelt .zwo-fil", self._on_load_workout),
                ("Eksporter valgt økt", self._on_export_workout_clicked),
            ]),
            ("Løype", [
                ("Lag løype på kart (f.eks. Trondheim)", self._on_plan_route_clicked),
                ("Last inn GPX-løype", self._on_load_gpx_clicked),
                ("Vis løypa i 3D (nettleser)", self._on_open_3d_clicked),
            ]),
            ("Mac" if sys.platform == "darwin" else "Mobil og data", [
                ("Mobilstyring…", self._on_remote_settings_clicked),
                ("Datamappe og synkronisering…", self._on_datadir_clicked),
                ("Se etter ny versjon", lambda: self.update_notifier.check_now()),
                ("Brukerveiledning", self._on_help_clicked),
            ]),
        ]
        ToolsDialog(self, sections).exec()

    def _on_remote_settings_clicked(self):
        try:
            from ui.remote_dialog import RemoteDialog
        except ImportError as e:
            QMessageBox.warning(
                self, "Mobilstyring er ikke tilgjengelig",
                f"En pakke mangler ({e}).\nKjør: pip install -r requirements.txt og start på nytt.",
            )
            return
        RemoteDialog(self, self.remote_server).exec()

    def _on_datadir_clicked(self):
        from ui.datadir_dialog import DataDirDialog
        DataDirDialog(self).exec()

    def _workout_speed_kmh(self) -> float:
        """Fart for strukturerte økter. I ERG-modus er rullas egen fart
        et internt simulert tall (uavhengig av gir/kadens), så da
        beregnes farten fra effekt + totalvekt (flat vei). Uten ERG
        brukes vanlig logikk (rullas fart hvis tilgjengelig)."""
        if self.erg_checkbox.isChecked():
            if not self.latest_power:
                return 0.0
            weight = app_settings.load_settings().total_weight_kg
            return estimate_speed_ms(self.latest_power, weight, 0.0) * 3.6
        return self._effective_speed_kmh(0.0)

    def _effective_speed_kmh(self, grade_percent: float = 0.0) -> float:
        """Returnerer fart rapportert av traineren selv hvis tilgjengelig
        (FTMS Indoor Bike Data eller Tacx FE-C), ellers et fysikkbasert
        estimat fra effekt+helning - fallback for trainere som verken
        rapporterer fart via FTMS eller FE-C (typisk rene CPS/CSC-
        trainere), slik at GPX-løyper og distanse-logging fungerer for
        alle trainer-typer, ikke bare de mest fullverdige."""
        if self.latest_speed_kmh is not None:
            return self.latest_speed_kmh
        if not self.latest_power:
            return 0.0
        weight = app_settings.load_settings().total_weight_kg
        speed_ms = estimate_speed_ms(self.latest_power, weight, grade_percent)
        return speed_ms * 3.6

    def _clear_trainer_values(self):
        """Nullstiller live-tallene fra traineren (brudd/ingen data), slik at
        opptaket ikke fortsetter å lagre siste kjente verdi."""
        self.latest_power = None
        self.latest_cadence = None
        self.latest_speed_kmh = None
        self._power_samples.clear()
        self.power_label.setText("Effekt: --- W")
        self.cadence_label.setText("Kadence: --- rpm")
        if not self.hr_belt_connected:
            self.latest_hr = None
            self.hr_label.setText("Puls: --- bpm")

    def _expire_stale_data(self):
        now = time.monotonic()
        if self.latest_power is not None or self.latest_cadence is not None:
            if now - self._last_trainer_data_at > TRAINER_DATA_TIMEOUT_S:
                self._clear_trainer_values()
        if self.latest_hr is not None and now - self._last_hr_at > HR_DATA_TIMEOUT_S:
            self.latest_hr = None
            self.hr_label.setText("Puls: --- bpm")

    def _on_trainer_data(self, data: ftms.IndoorBikeData):
        now = time.monotonic()
        self._last_trainer_data_at = now
        if data.instant_power_w is not None:
            self.latest_power = data.instant_power_w
            self._power_samples.append((now, data.instant_power_w))
            while self._power_samples and now - self._power_samples[0][0] > POWER_AVG_WINDOW_S:
                self._power_samples.popleft()
            avg = sum(w for _, w in self._power_samples) / len(self._power_samples)
            self.power_label.setText(f"Effekt: {data.instant_power_w} W  (3 s: {avg:.0f})")
        if data.instant_cadence_rpm is not None:
            self.latest_cadence = data.instant_cadence_rpm
            self.cadence_label.setText(f"Kadence: {data.instant_cadence_rpm:.0f} rpm")
        if data.instant_speed_kmh is not None:
            self.latest_speed_kmh = data.instant_speed_kmh
        # Puls fra trainer brukes kun hvis eget pulsbelte ikke er tilkoblet -
        # et dedikert belte gir vanligvis mer pålitelig avlesning.
        if data.heart_rate_bpm is not None and not self.hr_belt_connected:
            self._last_hr_at = now
            self.latest_hr = data.heart_rate_bpm
            self.hr_label.setText(f"Puls: {data.heart_rate_bpm} bpm")

    # ---------- Pulsbelte ----------

    def _on_hr_scan_clicked(self):
        asyncio.create_task(self._scan_hr_devices())

    async def _scan_hr_devices(self):
        self.hr_status_label.setText("Søker etter pulsbelte...")
        self._discovered_hr_devices = await HeartRateBLEClient.scan_for_hr_belts()
        self.hr_device_combo.clear()
        for d in self._discovered_hr_devices:
            self.hr_device_combo.addItem(d.name or d.address)
        self.hr_status_label.setText(f"Fant {len(self._discovered_hr_devices)} pulsbelte(r)")
        self.hr_connect_button.setEnabled(len(self._discovered_hr_devices) > 0)

    def _on_hr_connect_clicked(self):
        idx = self.hr_device_combo.currentIndex()
        if idx < 0 or idx >= len(self._discovered_hr_devices):
            return
        device = self._discovered_hr_devices[idx]
        asyncio.create_task(self._connect_hr_device(device))

    async def _connect_hr_device(self, device):
        self.hr_status_label.setText("Kobler til pulsbelte...")
        self.hr_client = HeartRateBLEClient(on_data=self._on_hr_data)
        self.hr_client.set_status_callback(self._on_hr_connection_status)
        try:
            await self.hr_client.connect(device)
            self.hr_belt_connected = True
            self.hr_status_label.setText(f"Pulsbelte tilkoblet: {device.name}")
            if self.remember_hr_checkbox.isChecked():
                device_profile.save_hr_belt(self.hr_client.connected_address, self.hr_client.connected_name)
            self._update_settings_summary()
        except Exception as e:
            QMessageBox.warning(self, "Tilkoblingsfeil (pulsbelte)", str(e))
            self.hr_status_label.setText("Tilkobling til pulsbelte feilet")

    def _on_hr_data(self, data: hrp.HeartRateData):
        self._last_hr_at = time.monotonic()
        self.latest_hr = data.bpm
        self.hr_label.setText(f"Puls: {data.bpm} bpm")

    def _build_settings_dialog(self):
        """Bygger innstillinger-dialogen (trainer, pulsbelte, FTP, Garmin
        Connect). Egen dialog i stedet for hovedvinduet, siden dette er
        oppsett som sjelden endres og bare gjorde hovedbildet rotete."""
        self.settings_dialog = QDialog(self)
        self.settings_dialog.setWindowTitle("Innstillinger")
        self.settings_dialog.resize(600, 400)
        dlg_layout = QVBoxLayout(self.settings_dialog)

        # --- Tilkoblingsrad (trainer) ---
        conn_row = QHBoxLayout()
        self.scan_button = QPushButton("Søk etter trainer")
        self.scan_button.clicked.connect(self._on_scan_clicked)
        self.device_combo = QComboBox()
        self.connect_button = QPushButton("Koble til")
        self.connect_button.clicked.connect(self._on_connect_clicked)
        self.connect_button.setEnabled(False)
        self.remember_trainer_checkbox = QCheckBox("Husk denne traineren")
        self.remember_trainer_checkbox.setChecked(True)
        self.status_label = QLabel("Ikke tilkoblet")

        conn_row.addWidget(self.scan_button)
        conn_row.addWidget(self.device_combo)
        conn_row.addWidget(self.connect_button)
        conn_row.addWidget(self.remember_trainer_checkbox)
        dlg_layout.addLayout(conn_row)
        dlg_layout.addWidget(self.status_label)

        # --- Pulsbelte-rad (uavhengig BLE-tilkobling) ---
        hr_row = QHBoxLayout()
        self.hr_scan_button = QPushButton("Søk etter pulsbelte")
        self.hr_scan_button.clicked.connect(self._on_hr_scan_clicked)
        self.hr_device_combo = QComboBox()
        self.hr_connect_button = QPushButton("Koble til pulsbelte")
        self.hr_connect_button.clicked.connect(self._on_hr_connect_clicked)
        self.hr_connect_button.setEnabled(False)
        self.remember_hr_checkbox = QCheckBox("Husk dette pulsbeltet")
        self.remember_hr_checkbox.setChecked(True)

        hr_row.addWidget(self.hr_scan_button)
        hr_row.addWidget(self.hr_device_combo)
        hr_row.addWidget(self.hr_connect_button)
        hr_row.addWidget(self.remember_hr_checkbox)
        dlg_layout.addLayout(hr_row)
        self.hr_status_label = QLabel("Puls: bruker trainer (hvis tilgjengelig)")
        dlg_layout.addWidget(self.hr_status_label)

        self.forget_devices_button = QPushButton("Glem lagrede enheter")
        self.forget_devices_button.clicked.connect(self._on_forget_devices_clicked)
        dlg_layout.addWidget(self.forget_devices_button)

        # --- FTP ---
        ftp_row = QHBoxLayout()
        ftp_label = QLabel("FTP (watt):")
        self.ftp_input = QSpinBox()
        self.ftp_input.setRange(50, 600)
        self.ftp_input.setValue(app_settings.load_settings().ftp_watts)
        self.ftp_input.valueChanged.connect(self._on_ftp_changed)
        ftp_row.addWidget(ftp_label)
        ftp_row.addWidget(self.ftp_input)
        ftp_row.addStretch()
        dlg_layout.addLayout(ftp_row)

        # --- Totalvekt (for helningssimulering på GPX-løyper) ---
        weight_row = QHBoxLayout()
        weight_label = QLabel("Totalvekt rytter+sykkel (kg):")
        self.weight_input = QSpinBox()
        self.weight_input.setRange(30, 200)
        self.weight_input.setValue(round(app_settings.load_settings().total_weight_kg))
        self.weight_input.valueChanged.connect(self._on_weight_changed)
        weight_row.addWidget(weight_label)
        weight_row.addWidget(self.weight_input)
        weight_row.addStretch()
        dlg_layout.addLayout(weight_row)

        # --- Lyd og automatisk opplasting ---
        options = app_settings.load_settings()
        self.sound_checkbox = QCheckBox("Lydsignal 3 sekunder før stegbytte")
        self.sound_checkbox.setChecked(options.sound_enabled)
        self.sound_checkbox.toggled.connect(
            lambda on: app_settings.save_option("sound_enabled", bool(on))
        )
        dlg_layout.addWidget(self.sound_checkbox)
        self.auto_upload_checkbox = QCheckBox("Last opp til Garmin Connect automatisk når økta er lagret")
        self.auto_upload_checkbox.setChecked(options.auto_upload_garmin)
        self.auto_upload_checkbox.toggled.connect(
            lambda on: app_settings.save_option("auto_upload_garmin", bool(on))
        )
        dlg_layout.addWidget(self.auto_upload_checkbox)

        # --- Garmin Connect ---
        garmin_row = QHBoxLayout()
        garmin_label = QLabel("Garmin Connect:")
        self.garmin_email_input = QLineEdit()
        self.garmin_email_input.setPlaceholderText("E-post")
        self.garmin_password_input = QLineEdit()
        self.garmin_password_input.setPlaceholderText("Passord")
        self.garmin_password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.save_garmin_button = QPushButton("Lagre pålogging")
        self.save_garmin_button.clicked.connect(self._on_save_garmin_credentials)
        self.test_garmin_button = QPushButton("Test pålogging")
        self.test_garmin_button.clicked.connect(self._on_test_garmin_login_clicked)

        garmin_row.addWidget(garmin_label)
        garmin_row.addWidget(self.garmin_email_input)
        garmin_row.addWidget(self.garmin_password_input)
        garmin_row.addWidget(self.save_garmin_button)
        garmin_row.addWidget(self.test_garmin_button)
        dlg_layout.addLayout(garmin_row)

        self.garmin_test_status_label = QLabel("")
        dlg_layout.addWidget(self.garmin_test_status_label)

        saved_garmin = garmin_credentials.load_credentials()
        if saved_garmin:
            self.garmin_email_input.setText(saved_garmin.email)
            self.garmin_password_input.setText(saved_garmin.password)

        dlg_layout.addStretch()

        close_button = QPushButton("Lukk")
        close_button.clicked.connect(self.settings_dialog.accept)
        dlg_layout.addWidget(close_button)

        # Opplastingsknappen for Garmin ligger på hovedbildet (handler
        # knytter til en konkret nylig lagret økt, ikke oppsett), men
        # opprettes her siden _on_upload_to_garmin_clicked refererer til
        # den - bygges faktisk i _build_ui, se der.

    def _on_open_settings_clicked(self):
        self._update_settings_summary()
        self.settings_dialog.exec()
        self._update_settings_summary()

    def _on_ftp_changed(self, value: int):
        app_settings.save_ftp(value)
        self._update_settings_summary()

    def _on_weight_changed(self, value: int):
        app_settings.save_total_weight(float(value))

    def _update_settings_summary(self):
        trainer_text = self.ble_client.connected_name if self.ble_client and self.ble_client.connected_name else "ikke tilkoblet"
        hr_text = self.hr_client.connected_name if self.hr_belt_connected and self.hr_client and self.hr_client.connected_name else "bruker trainer"
        ftp_text = f"{self.ftp_input.value()} W" if hasattr(self, "ftp_input") else "-"
        self.settings_summary_label.setText(
            f"Trainer: {trainer_text}  |  Pulsbelte: {hr_text}  |  FTP: {ftp_text}"
        )

    # ---------- Bibliotek ----------

    def _refresh_library_combo(self):
        category = self.library_category_combo.currentData()
        records = library_db.list_workouts(category=category)
        self.library_workout_combo.clear()
        for record in records:
            minutes = record.duration_s // 60
            label = f"{record.name} ({minutes} min) [{record.category}]"
            self.library_workout_combo.addItem(label, record.id)
        self.load_from_library_button.setEnabled(len(records) > 0)

    def _on_load_from_library_clicked(self):
        workout_id = self.library_workout_combo.currentData()
        if workout_id is None:
            return
        self._load_workout_by_id(workout_id)

    def _on_export_workout_clicked(self):
        workout_id = self.library_workout_combo.currentData()
        if workout_id is None:
            QMessageBox.warning(self, "Ingen økt valgt", "Velg en økt fra biblioteket først.")
            return
        record = library_db.get_workout(workout_id)
        if not record:
            QMessageBox.warning(self, "Feil", "Fant ikke den valgte økten lenger.")
            return

        safe_name = "".join(c for c in record.name if c.isalnum() or c in " -_").strip()
        path, _ = QFileDialog.getSaveFileName(
            self, "Eksporter økt", f"{safe_name}.zwo", "Zwift workout (*.zwo)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(record.zwo_content)
            QMessageBox.information(self, "Eksportert", f"'{record.name}' ble lagret til {path}")
        except Exception as e:
            QMessageBox.warning(self, "Feil ved eksport", str(e))

    def _load_workout_by_id(self, workout_id: int):
        """Laster en økt fra biblioteket inn som gjeldende økt. Brukes både
        fra bibliotek-nedtrekket direkte og fra treningsplan-dialogen."""
        if self.stop_route_button.isEnabled():
            QMessageBox.warning(
                self, "Løype pågår",
                "Avslutt GPX-løypen før du laster en strukturert økt.",
            )
            return
        record = library_db.get_workout(workout_id)
        if not record:
            QMessageBox.warning(self, "Feil", "Fant ikke den valgte økten i biblioteket lenger.")
            self._refresh_library_combo()
            return
        try:
            self.workout = parse_zwo_string(record.zwo_content)
            self.workout_label.setText(
                f"{self.workout.name} ({self.workout.total_duration_s // 60} min) [bibliotek]"
            )
            self.profile_widget.set_workout(self.workout, self.ftp_input.value())
            self._maybe_enable_start()
            self._show_workout_session()
        except Exception as e:
            QMessageBox.warning(self, "Feil ved lasting", str(e))

    def _on_show_health_clicked(self):
        dialog = HealthDialog(self)
        dialog.exec()

    def _on_show_plan_clicked(self):
        dialog = PlanDialog(self, on_load_workout=self._load_workout_by_id)
        dialog.exec()

    def _on_show_history_clicked(self):
        dialog = HistoryDialog(self)
        dialog.exec()

    def _on_build_workout_clicked(self):
        dialog = WorkoutBuilderDialog(self, ftp_watts=self.ftp_input.value())
        if dialog.exec():
            self._refresh_library_combo()

    def _on_garmin_import_clicked(self):
        creds = garmin_credentials.load_credentials()
        if not creds:
            QMessageBox.warning(
                self, "Mangler pålogging",
                "Lagre Garmin-pålogging i Innstillinger først.",
            )
            return
        asyncio.create_task(self._load_and_show_garmin_workouts(creds.email, creds.password))

    async def _load_and_show_garmin_workouts(self, email: str, password: str):
        # Hentingen tar noen sekunder - vis det på Verktøy-knappen imens
        self.tools_button.setEnabled(False)
        self.tools_button.setText("Henter fra Garmin...")
        try:
            workouts = await asyncio.to_thread(garmin_workouts.list_garmin_workouts, email, password)
        except Exception as e:
            logger.exception("Feil ved henting av Garmin-økter")
            QMessageBox.warning(self, "Feil", f"Klarte ikke hente økter fra Garmin:\n{e}")
            return
        finally:
            self.tools_button.setEnabled(True)
            self.tools_button.setText("Verktøy")

        dialog = GarminImportDialog(
            self, workouts=workouts,
            on_import=lambda wid: asyncio.create_task(self._import_garmin_workout(email, password, wid)),
        )
        dialog.exec()

    async def _import_garmin_workout(self, email: str, password: str, workout_id: str):
        try:
            name, zwo_content, warnings = await asyncio.to_thread(
                garmin_workouts.fetch_and_convert_workout,
                email, password, workout_id, self.ftp_input.value(),
            )
            workout = parse_zwo_string(zwo_content)
            library_db.add_workout(
                name=name,
                category="egen",
                duration_s=workout.total_duration_s,
                description="Importert fra Garmin Connect.",
                source="importert",
                zwo_content=zwo_content,
            )
            self._refresh_library_combo()

            message = f"'{name}' er importert til biblioteket (kategori: Egne økter)."
            if warnings:
                message += "\n\nMerknader:\n" + "\n".join(f"- {w}" for w in warnings)
            QMessageBox.information(self, "Importert", message)
        except Exception as e:
            logger.exception("Feil ved import av Garmin-økt")
            QMessageBox.warning(self, "Feil ved import", str(e))

    def _on_import_folder_clicked(self):
        folder = QFileDialog.getExistingDirectory(self, "Velg mappe med .zwo-filer")
        if not folder:
            return
        imported, messages = library_db.import_folder(folder, category="egen")
        self._refresh_library_combo()

        summary = f"Importerte {imported} økt(er) fra mappen."
        if messages:
            summary += "\n\nMerknader:\n" + "\n".join(messages)
        QMessageBox.information(self, "Import fullført", summary)

    # ---------- Workout ----------

    def _on_load_workout(self):
        if self.stop_route_button.isEnabled():
            QMessageBox.warning(
                self, "Løype pågår",
                "Avslutt GPX-løypen før du laster en strukturert økt.",
            )
            return
        path, _ = QFileDialog.getOpenFileName(self, "Velg .zwo-fil", "", "Zwift workout (*.zwo)")
        if not path:
            return
        try:
            self.workout = parse_zwo_file(path)
            self.workout_label.setText(
                f"{self.workout.name} ({self.workout.total_duration_s // 60} min)"
            )
            self.profile_widget.set_workout(self.workout, self.ftp_input.value())
            self._maybe_enable_start()
            self._show_workout_session()
        except Exception as e:
            QMessageBox.warning(self, "Feil ved lasting", str(e))

    def _maybe_enable_start(self):
        self.start_button.setEnabled(self.ble_client is not None and self.workout is not None)
        self._maybe_enable_start_route()

    def _maybe_enable_start_route(self):
        self.start_route_button.setEnabled(self.ble_client is not None and self.route is not None)

    # ---------- GPX-løype ----------

    def _on_load_gpx_clicked(self):
        if self.stop_button.isEnabled():
            QMessageBox.warning(
                self, "Økt pågår",
                "Avslutt den strukturerte økten før du laster en GPX-løype.",
            )
            return
        from ui.route_planner_dialog import routes_dir
        start_dir = routes_dir() if os.path.isdir(routes_dir()) else ""
        path, _ = QFileDialog.getOpenFileName(self, "Velg GPX-fil", start_dir, "GPX-løype (*.gpx)")
        if not path:
            return
        try:
            self._use_route(parse_gpx_file(path))
        except Exception as e:
            QMessageBox.warning(self, "Feil ved lasting av GPX", str(e))

    def _on_plan_route_clicked(self):
        if self.stop_button.isEnabled() or self.stop_route_button.isEnabled():
            QMessageBox.warning(
                self, "Økt pågår",
                "Avslutt økten eller løypa som kjører før du lager en ny løype.",
            )
            return
        from ui.route_planner_dialog import RoutePlannerDialog
        dialog = RoutePlannerDialog(self)
        if dialog.exec() and dialog.route:
            self._use_route(dialog.route)

    def _on_open_3d_clicked(self):
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        url = self.remote_server.view_3d_url() if self.remote_server else None
        if not url:
            error = getattr(self.remote_server, "error", None) if self.remote_server else None
            QMessageBox.warning(
                self, "3D-visning er ikke tilgjengelig",
                "Den innebygde webserveren kjører ikke"
                + (f":\n{error}" if error else " (mangler aiohttp?).")
                + "\n\nSjekk Verktøy → Mobilstyring.",
            )
            return
        QDesktopServices.openUrl(QUrl(url))

    def _use_route(self, route: Route):
        self.route = route
        self._update_route_label()
        self.route_map_widget.set_route(route)
        self._maybe_enable_start_route()
        self._show_route_session()
        self._fix_route_structures(route)

    def _update_route_label(self, note: str = ""):
        route = self.route
        if not route:
            return
        km = route.total_distance_m / 1000
        gain = route.total_elevation_gain_m
        self.route_label.setText(f"{route.name} ({km:.1f} km, {gain:.0f} hm){note}")

    def _fix_route_structures(self, route: Route):
        """Retter høyden på broer og tunneler i bakgrunnen. Terrengdata gir
        ellers en dump ned mot elva på hver bro, som føles som utforbakke."""
        from ui.structure_fetcher import StructureFetcher
        from workout import structures as structs
        if not hasattr(self, "_structure_fetcher"):
            self._structure_fetcher = StructureFetcher(self)

        def done(found):
            if self.route is not route or not found:
                return
            fixed = structs.apply_to_route(route, found)
            if not fixed:
                return
            route.revision += 1
            logger.info(f"Løype: høyde rettet på {structs.describe(fixed)}")
            self.route_map_widget.refresh_elevation()
            self._update_route_label(f" · {structs.describe(fixed)} rettet")

        self._structure_fetcher.fetch([(p.lat, p.lon) for p in route.points], done)

    def _show_workout_session(self):
        """Bytter til strukturert-økt-visningen, skjuler GPX-løype-visningen."""
        self.workout_session_widget.setVisible(True)
        self.route_session_widget.setVisible(False)
        self._resize_to_fit_content()

    def _show_route_session(self):
        """Bytter til GPX-løype-visningen, skjuler strukturert-økt-visningen."""
        self.route_session_widget.setVisible(True)
        self.workout_session_widget.setVisible(False)
        self._resize_to_fit_content()

    def _resize_to_fit_content(self):
        """La vinduet krympe/vokse til å passe innholdet som faktisk er
        synlig nå, i stedet for å beholde en fast størrelse fra forrige
        seksjon (som ga tomrom rundt den kortere GPX-seksjonen). Kjøres
        via singleShot(0, ...) slik at Qt rekker å oppdatere layoutet
        etter synlighetsendringen først."""
        def _do_resize():
            self.layout().activate()
            self.adjustSize()
        QTimer.singleShot(0, _do_resize)

    def _on_start_route_clicked(self):
        if not self.ble_client or not self.route:
            return
        asyncio.create_task(self._start_route())

    async def _start_route(self):
        weight = app_settings.load_settings().total_weight_kg
        try:
            await self.ble_client.configure_rider(total_weight_kg=weight)
        except NotImplementedError as e:
            QMessageBox.warning(self, "Ikke støttet", str(e))
            return
        except Exception as e:
            QMessageBox.warning(self, "Feil ved oppsett av simulering", str(e))
            return

        self._route_stop_in_progress = False
        self._start_recording(self.route.name if self.route else "Løype", "gpx")

        self.route_engine = RouteEngine(
            ble_client=self.ble_client,
            route=self.route,
            get_speed_kmh=lambda: self._effective_speed_kmh(self._last_known_grade_percent),
            on_tick=self._on_route_tick,
        )
        self.route_engine.start()
        self.start_route_button.setEnabled(False)
        self.pause_route_button.setEnabled(True)
        self.stop_route_button.setEnabled(True)
        self.turn_route_button.setEnabled(True)
        self.turn_route_button.setText("↩ Snu")

        # ERG-bryteren styrer kun strukturerte økter og gjelder ikke
        # GPX-løyper (som alltid bruker simuleringsmodus) - deaktiver den
        # mens en løype kjører for å unngå å gi inntrykk av at den gjør noe.
        self.erg_checkbox.setEnabled(False)
        self.erg_checkbox.setToolTip("Gjelder kun strukturerte økter, ikke GPX-løyper (som alltid bruker simuleringsmodus)")

        # Hindre at en strukturert økt startes samtidig med en løype -
        # begge ville da sende motstridende kommandoer til traineren.
        self.start_button.setEnabled(False)

    def _on_pause_route_clicked(self):
        if not self.route_engine:
            return
        if self.pause_route_button.text() == "Pause":
            self.route_engine.pause()
            self.pause_route_button.setText("Fortsett")
        else:
            self.route_engine.resume()
            self.pause_route_button.setText("Pause")

    def _on_turn_route_clicked(self):
        if not self.route_engine or not self.route_engine.is_running:
            return
        self.route_engine.turn_around()
        back = self.route_engine.is_reversed
        self.turn_route_button.setText("↪ Snu tilbake" if back else "↩ Snu")
        logger.info("Løype: snudde (%s)", "motsatt vei" if back else "fremover igjen")

    def _on_route_tick(self, tick: RouteTick):
        self._last_route_tick = tick
        km_pos = tick.distance_m / 1000
        km_total = tick.total_distance_m / 1000
        if tick.ridden_m - tick.distance_m > 1.0 or tick.reversed:
            arrow = "◀" if tick.reversed else "▶"
            self.route_distance_label.setText(
                f"Syklet: {tick.ridden_m / 1000:.2f} km  ·  {arrow} {km_pos:.2f} / {km_total:.2f} km"
            )
        else:
            self.route_distance_label.setText(f"Distanse: {km_pos:.2f} / {km_total:.2f} km")
        self.route_grade_label.setText(f"Helning: {tick.grade_percent:+.1f} %")
        self.route_speed_label.setText(f"Fart: {tick.speed_kmh:.1f} km/t")
        self.route_map_widget.update_position(tick.distance_m, reversed_=tick.reversed)
        self._last_known_grade_percent = tick.grade_percent
        self._expire_stale_data()

        if tick.paused:
            return

        lat = lon = None
        if self.route and self.route.points:
            lat, lon = self.route.position_at_distance(tick.distance_m)
        self.recorder.record(
            elapsed_s=tick.elapsed_s,
            power_w=self.latest_power,
            target_power_w=None,  # ingen fast mål i simuleringsmodus
            cadence_rpm=self.latest_cadence,
            heart_rate_bpm=self.latest_hr,
            distance_m=tick.ridden_m,  # syklet totalt, også etter snu
            speed_kmh=tick.speed_kmh,
            lat=lat,
            lon=lon,
            altitude_m=tick.elevation_m,
        )

        if tick.finished:
            self._on_stop_route_clicked()
            if self._remote_active():
                self.set_remote_notice("Løype fullført – du er i mål!")
            else:
                QMessageBox.information(self, "Løype fullført", "Du er i mål med løypa!")

    def _on_stop_route_clicked(self):
        if self._route_stop_in_progress:
            return  # bare én stopp-og-lagre om gangen
        self._route_stop_in_progress = True
        self._last_route_tick = None
        self.start_route_button.setEnabled(True)
        self.pause_route_button.setEnabled(False)
        self.pause_route_button.setText("Pause")
        self.stop_route_button.setEnabled(False)
        self.turn_route_button.setEnabled(False)
        self.turn_route_button.setText("↩ Snu")

        self.erg_checkbox.setEnabled(True)
        self.erg_checkbox.setToolTip("")
        self._maybe_enable_start()

        asyncio.create_task(self._stop_route_and_save())

    async def _stop_route_and_save(self):
        # Venter på at motoren faktisk er stoppet FØR lagre-dialogen åpnes -
        # åpner vi dialogen (som kjører sin egen nøstede hendelsesløkke) mens
        # stop() fortsatt henger som en løs bakgrunnsoppgave, kan det gi en
        # sjelden race i asyncio/Qt-integrasjonen ("Cannot enter into task...").
        try:
            if self.route_engine:
                try:
                    await self.route_engine.stop()
                except Exception:
                    logger.exception("Feil ved stopp av løype - lagrer likevel opptaket")
            keep_awake.stop()

            session_name = self.route.name if self.route else "Løype"
            logger.info(f"Løype avsluttet: {session_name} ({len(self.recorder.points)} opptakspunkter)")
            try:
                self._save_recorded_session_to_fit(session_name)
            except Exception:
                logger.exception("Feil ved lagring av .fit")
                QMessageBox.warning(self, "Feil ved lagring", "Klarte ikke lagre løypa. Se app.log.")
            try:
                self._record_session_history(session_name, session_type="gpx")
            except Exception:
                logger.exception("Feil ved lagring av historikk")
        finally:
            self._route_stop_in_progress = False

    def _start_recording(self, session_name: str, session_type: str):
        """Starter opptaket med krasjsikker journal, og holder Mac-en våken."""
        self.recorder.start(
            journal_dir=self._journal_dir(),
            meta={
                "name": session_name,
                "type": session_type,
                "ftp": self.ftp_input.value(),
            },
        )
        keep_awake.start()

    @staticmethod
    def _journal_dir() -> str:
        # Lokalt (ikke iCloud): skrives hvert sekund og gjelder bare denne Mac-en
        return os.path.join(app_paths.get_local_dir(), "opptak")

    # ---------- Kjøring ----------

    def _on_start_clicked(self):
        if not self.ble_client or not self.workout:
            return
        asyncio.create_task(self._start_workout())

    async def _start_workout(self):
        # Sender totalvekt til traineren også for vanlige ERG-økter (ikke
        # bare GPX-løyper) - i ERG-modus har dette ingen effekt på selve
        # motstandsstyringen (den treffer wattmålet uansett), men mange
        # trainere bruker den lagrede vekten til å simulere "fart" internt,
        # og uten dette kan traineren stå igjen med en gammel/urealistisk
        # vekt fra sist den ble konfigurert (f.eks. via produsentens egen
        # app), som gir kunstig lav rapportert fart. Best-effort: ikke
        # kritisk for selve treningen, så en feilende konfigurasjon her
        # skal aldri hindre økten fra å starte.
        try:
            weight = app_settings.load_settings().total_weight_kg
            await self.ble_client.configure_rider(total_weight_kg=weight)
        except Exception as e:
            logger.debug(f"Kunne ikke sende vektkonfigurasjon til trainer (ikke kritisk): {e}")

        self._start_recording(self.workout.name, "strukturert")
        self._beeped_segment = -1
        self._power_history.clear()
        self._target_history.clear()
        self._time_history.clear()

        self.engine = WorkoutEngine(
            ble_client=self.ble_client,
            workout=self.workout,
            ftp_watts=self.ftp_input.value(),
            on_tick=self._on_engine_tick,
            get_speed_kmh=self._workout_speed_kmh,
            erg_enabled=self.erg_checkbox.isChecked(),
            get_heart_rate=lambda: self.latest_hr,
        )
        if self.hr_mode_checkbox.isChecked():
            self.engine.set_hr_target(self.hr_target_input.value())
        self.engine.start()
        self.start_button.setEnabled(False)
        self.pause_button.setEnabled(True)
        self.stop_button.setEnabled(True)
        self.skip_step_button.setEnabled(True)
        self.power_offset_label.setText("Justering: +0 W · 100 %")

        # Hindre at en GPX-løype startes samtidig med en strukturert økt.
        self.start_route_button.setEnabled(False)

    def _on_erg_toggled(self, checked: bool):
        if self.engine:
            self.engine.set_erg_enabled(checked)

    def _on_adjust_power_offset(self, delta_watts: int):
        if self.engine:
            self.engine.adjust_power_offset(delta_watts)

    def _on_adjust_intensity(self, delta_percent: int):
        if self.engine:
            self.engine.adjust_intensity(delta_percent)

    def _on_hr_mode_changed(self, *_):
        if self.engine:
            self.engine.set_hr_target(
                self.hr_target_input.value() if self.hr_mode_checkbox.isChecked() else None
            )

    def _on_skip_step_clicked(self):
        if self.engine:
            self.engine.skip_to_next_segment()

    def _on_pause_clicked(self):
        if not self.engine:
            return
        if self.pause_button.text() == "Pause":
            self.engine.pause()
            self.pause_button.setText("Fortsett")
        else:
            self.engine.resume()
            self.pause_button.setText("Pause")

    def _on_engine_tick(self, tick: EngineTick):
        self._last_engine_tick = tick
        self._expire_stale_data()
        if not tick.trainer_ready:
            self.target_label.setText("Mål: venter på trainer (koblet fra)")
        elif tick.hr_target_bpm is not None:
            self.target_label.setText(f"Mål: {tick.target_power_w} W (puls {tick.hr_target_bpm})")
        elif tick.erg_enabled and not tick.free_ride:
            self.target_label.setText(f"Mål: {tick.target_power_w} W")
        else:
            self.target_label.setText(f"Mål: Fri modus (plan: {tick.target_power_w} W)")
        sign = "+" if tick.power_offset_w >= 0 else ""
        self.power_offset_label.setText(
            f"Justering: {sign}{tick.power_offset_w} W · {tick.intensity_percent} %"
        )

        if tick.next_duration_s <= 0:
            self.next_step_label.setText("Neste: ferdig")
        elif tick.next_free_ride or tick.next_power_w is None:
            self.next_step_label.setText(f"Neste: fri kjøring i {_format_mmss(tick.next_duration_s)}")
        else:
            self.next_step_label.setText(
                f"Neste: {tick.next_power_w} W i {_format_mmss(tick.next_duration_s)}"
            )
        cues = []
        if tick.cadence_target:
            cues.append(f"Kadensmål: {tick.cadence_target} rpm")
        if tick.message:
            cues.append(tick.message)
        self.cue_label.setText("   ·   ".join(cues))

        # Lydsignal rett før stegbytte (én gang per steg)
        if (
            not tick.paused
            and tick.segment_index != self._beeped_segment
            and tick.segment_duration_s >= 10
            and tick.segment_remaining_s <= STEP_BEEP_AT_S
        ):
            self._beeped_segment = tick.segment_index
            if app_settings.load_settings().sound_enabled:
                QApplication.beep()

        self.step_label.setText(f"Steg: {tick.segment_index + 1} / {tick.segment_count}")
        self.step_timer_label.setText(
            f"Tid i steg: {_format_mmss(tick.segment_elapsed_s)} / {_format_mmss(tick.segment_duration_s)}"
            f"  (–{_format_mmss(tick.segment_remaining_s)})"
        )
        total_remaining = tick.total_duration_s - tick.elapsed_s
        self.total_remaining_label.setText(f"Gjenstår totalt: {_format_mmss(total_remaining)}")
        self.workout_distance_label.setText(f"Distanse: {tick.distance_m / 1000:.2f} km")
        workout_speed = self._workout_speed_kmh()
        if self.erg_checkbox.isChecked() or self.latest_speed_kmh is None:
            speed_source = " (beregnet fra watt/vekt)"
        else:
            speed_source = ""
        self.workout_speed_label.setText(f"Fart: {workout_speed:.1f} km/t{speed_source}")
        self.profile_widget.update_cursor(tick.elapsed_s)

        if tick.paused:
            return  # pause: ingen opptak/kurvepunkter mens klokka står

        self.recorder.record(
            elapsed_s=tick.elapsed_s,
            power_w=self.latest_power,
            target_power_w=tick.target_power_w,
            cadence_rpm=self.latest_cadence,
            heart_rate_bpm=self.latest_hr,
            distance_m=tick.distance_m,
            speed_kmh=workout_speed,
            segment_index=tick.segment_index,
        )

        self._time_history.append(tick.elapsed_s)
        self._power_history.append(self.latest_power or 0)
        self._target_history.append(tick.target_power_w)
        self.power_curve.setData(self._time_history, self._power_history)
        self.target_curve.setData(self._time_history, self._target_history)

        if tick.finished:
            self._on_stop_clicked()

    def _on_stop_clicked(self):
        if self._stop_in_progress:
            return  # flere "ferdig"-ticks kan utløse stopp flere ganger; lagre bare én gang
        self._stop_in_progress = True
        self._last_engine_tick = None
        self.start_button.setEnabled(True)
        self.pause_button.setEnabled(False)
        self.pause_button.setText("Pause")
        self.stop_button.setEnabled(False)
        self.skip_step_button.setEnabled(False)

        self._maybe_enable_start_route()

        asyncio.create_task(self._stop_workout_and_save())

    async def _stop_workout_and_save(self):
        # Samme resonnement som for GPX-løyper: vent på at motoren faktisk
        # er stoppet før lagre-dialogen åpnes, for å unngå en sjelden race
        # mellom asyncio-oppgaven og fildialogens nøstede hendelsesløkke.
        if self.engine:
            try:
                await self.engine.stop()
            except Exception:
                # En feil ved stopp (f.eks. trainer koblet fra) skal aldri hindre
                # at økta lagres - ellers forsvinner hele økta stille.
                logger.exception("Feil ved stopp av økt - lagrer likevel opptaket")
        keep_awake.stop()

        session_name = self.workout.name if self.workout else "Økt"
        logger.info(f"Økt avsluttet: {session_name} ({len(self.recorder.points)} opptakspunkter)")
        try:
            self._save_recorded_session_to_fit(session_name)
        except Exception:
            logger.exception("Feil ved lagring av .fit")
            QMessageBox.warning(self, "Feil ved lagring", "Klarte ikke lagre økta. Se app.log.")
        try:
            self._record_session_history(session_name, session_type="strukturert")
        except Exception:
            logger.exception("Feil ved lagring av historikk")
        self._stop_in_progress = False

    def _write_fit(self, recorder, session_name: str, ftp_watts: int, when: float | None = None) -> tuple[str, bool]:
        """Skriver opptaket som .fit i datamappen (fit_filer/). Returnerer
        (sti, trygt_lagret). Går det ikke å skrive i datamappen, legges
        filen i systemets midlertidige mappe og trygt_lagret er False."""
        stamp = time.strftime("%Y-%m-%d_%H%M", time.localtime(when))
        filename = f"{stamp}_{_safe_filename(session_name)}.fit"
        try:
            fit_dir = os.path.join(app_paths.get_data_dir(), "fit_filer")
            os.makedirs(fit_dir, exist_ok=True)
            dest = os.path.join(fit_dir, filename)
            if os.path.exists(dest):
                dest = os.path.join(fit_dir, f"{stamp}{time.strftime('%S')}_{_safe_filename(session_name)}.fit")
            # Skriv til midlertidig navn og bytt, så det aldri ligger en halv fil der
            tmp = dest + ".tmp"
            export_session_to_fit(recorder, tmp, workout_name=session_name, ftp_watts=ftp_watts)
            os.replace(tmp, dest)
            return dest, True
        except OSError as e:
            logger.warning(f"Kunne ikke lagre .fit i datamappen ({e}) - bruker midlertidig mappe")
        dest = os.path.join(tempfile.gettempdir(), f"ergtrener_{filename}")
        export_session_to_fit(recorder, dest, workout_name=session_name, ftp_watts=ftp_watts)
        return dest, False

    def _save_recorded_session_to_fit(self, session_name: str):
        """Lagrer opptaket ALLTID automatisk som .fit i datamappen
        (fit_filer/), uten dialog - en lagre-dialog som ikke dukker opp
        skal aldri kunne koste deg økta. Brukes av både strukturerte
        økter og GPX-løyper, som deler samme SessionRecorder-instans.

        Opptaksjournalen slettes først når filen ligger trygt i
        datamappen; ellers blir den liggende og tilbys ved neste oppstart."""
        if not self.recorder.points:
            logger.warning("Økt avsluttet uten opptakspunkter - ingen .fit laget")
            self.recorder.discard_journal()
            return

        try:
            dest, safely_stored = self._write_fit(self.recorder, session_name, self.ftp_input.value())
        except Exception as e:
            logger.exception("Feil ved .fit-eksport (opptaksjournalen beholdes)")
            self.recorder.close_journal()
            QMessageBox.warning(
                self, "Feil ved eksport",
                f"{e}\n\nOpptaket er ikke tapt - det tilbys gjenopprettet neste gang appen starter.",
            )
            return

        self._last_fit_path = dest
        self.upload_garmin_button.setEnabled(True)
        logger.info(f"Økt lagret automatisk: {dest} ({len(self.recorder.points)} punkter)")
        if safely_stored:
            self.recorder.discard_journal()
        else:
            self.recorder.close_journal()

        auto_upload = False
        if app_settings.load_settings().auto_upload_garmin:
            creds = garmin_credentials.load_credentials()
            if creds:
                auto_upload = True
                asyncio.create_task(
                    self._upload_to_garmin(creds.email, creds.password, dest, quiet=True)
                )

        if self._remote_active():
            self.set_remote_notice(f"Økt lagret: {os.path.basename(dest)}")
            return
        self._show_session_saved_box(dest, auto_upload=auto_upload)

    # ---------- Gjenoppretting av opptak som ikke ble lagret ----------

    def _check_unsaved_recordings(self):
        """Ved oppstart: ligger det igjen en opptaksjournal (appen krasjet,
        ble lukket eller Mac-en mistet strømmen midt i en økt), tilbys
        økta gjenopprettet til .fit og historikk."""
        if self.stop_button.isEnabled() or self.stop_route_button.isEnabled():
            return
        for path in find_journals(self._journal_dir(), exclude=self.recorder.journal_path):
            try:
                meta, recorder = load_journal(path)
            except Exception:
                logger.exception(f"Kunne ikke lese opptaksjournal {path}")
                continue
            if len(recorder.points) < MIN_RECOVER_POINTS:
                logger.info(f"Forkaster kort etterlatt opptak ({len(recorder.points)} punkter): {path}")
                self._remove_file(path)
                continue

            name = str(meta.get("name") or "Gjenopprettet økt")
            started = recorder.points[0].timestamp
            minutes = int(recorder.points[-1].elapsed_s // 60)
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("Fant en økt som ikke ble lagret")
            box.setText(
                f"«{name}» fra {time.strftime('%d.%m.%Y kl. %H:%M', time.localtime(started))} "
                f"({minutes} min) ble aldri lagret.\n\nVil du gjenopprette den?"
            )
            recover = box.addButton("Gjenopprett", QMessageBox.ButtonRole.AcceptRole)
            discard = box.addButton("Forkast", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("Spør senere", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is recover:
                self._recover_recording(path, meta, recorder, name)
            elif box.clickedButton() is discard:
                self._remove_file(path)

    @staticmethod
    def _remove_file(path: str):
        try:
            os.remove(path)
        except OSError:
            pass

    def _recover_recording(self, path: str, meta: dict, recorder, name: str):
        try:
            ftp = int(meta.get("ftp") or self.ftp_input.value())
        except (TypeError, ValueError):
            ftp = self.ftp_input.value()
        started = recorder.points[0].timestamp
        try:
            dest, safely_stored = self._write_fit(recorder, name, ftp, when=started)
            metrics = compute_metrics(recorder.points, ftp)
            library_db.add_session_history(
                session_name=name,
                session_type=str(meta.get("type") or "strukturert"),
                duration_s=int(recorder.points[-1].elapsed_s),
                avg_power_w=recorder.average_power,
                max_power_w=recorder.max_power,
                avg_heart_rate=recorder.average_heart_rate,
                avg_cadence=recorder.average_cadence,
                ftp_at_time=ftp,
                is_ftp_test=False,
                computed_ftp=None,
                fit_file_path=dest,
                normalized_power_w=metrics.normalized_power,
                intensity_factor=metrics.intensity_factor,
                tss=metrics.tss,
                work_kj=metrics.work_kj,
                timestamp=datetime.fromtimestamp(started, tz=timezone.utc).isoformat(),
            )
        except Exception as e:
            logger.exception("Gjenoppretting av opptak feilet")
            QMessageBox.warning(self, "Gjenoppretting feilet", f"{e}\n\nOpptaket ligger fortsatt i:\n{path}")
            return
        logger.info(f"Gjenopprettet økt fra journal: {dest}")
        if safely_stored:
            self._remove_file(path)
        self._last_fit_path = dest
        self.upload_garmin_button.setEnabled(True)
        self._show_session_saved_box(dest)

    def _show_session_saved_box(self, path: str, auto_upload: bool = False):
        """Ikke-blokkerende melding etter økta: valg om opplasting til Garmin
        eller lagring av en ekstra kopi. Blokkerer ikke hovedvinduet, og kan
        ikke 'forsvinne' bak vinduer slik en modal fildialog kan."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Økta er lagret")
        text = f"Økta er lagret:\n{path}"
        if auto_upload:
            text += "\n\nLastes opp til Garmin Connect automatisk …"
        box.setText(text)
        upload = None
        if not auto_upload:
            upload = box.addButton("Last opp til Garmin", QMessageBox.ButtonRole.AcceptRole)
        save_as = box.addButton("Lagre kopi …", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Lukk", QMessageBox.ButtonRole.RejectRole)
        box.setWindowModality(Qt.WindowModality.NonModal)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        def _clicked(button):
            if upload is not None and button is upload:
                self._on_upload_to_garmin_clicked()
            elif button is save_as:
                dest, _ = QFileDialog.getSaveFileName(
                    self, "Lagre kopi av økta", os.path.basename(path), "FIT-fil (*.fit)",
                    options=QFileDialog.Option.DontUseNativeDialog,
                )
                if dest:
                    try:
                        shutil.copy(path, dest)
                    except Exception as e:
                        QMessageBox.warning(self, "Feil ved lagring", str(e))

        box.buttonClicked.connect(_clicked)
        self._session_saved_box = box  # hold referansen
        box.show()
        box.raise_()
        box.activateWindow()

    # ---------- Historikk / fremgang ----------

    def _record_session_history(self, session_name: str, session_type: str):
        """Lagrer en oppsummeringsrad for den nettopp avsluttede økten i
        historikken, og gjenkjenner automatisk om det var en FTP-test -
        i så fall beregnes ny FTP fra selve testdraget (ikke hele økten),
        og du blir spurt om du vil oppdatere FTP-en din."""
        if not self.recorder.points:
            return

        ftp_at_time = self.ftp_input.value()
        duration_s = int(self.recorder.points[-1].elapsed_s)

        is_ftp_test = False
        computed_ftp = None
        if session_type == "strukturert" and self.workout:
            test_segment = ftp_test.find_test_segment(self.workout)
            if test_segment:
                computed_ftp = ftp_test.compute_ftp_from_test(self.recorder, test_segment)
                is_ftp_test = computed_ftp is not None

        metrics = compute_metrics(self.recorder.points, ftp_at_time)
        if metrics.normalized_power:
            tss_text = f", TSS {metrics.tss:.0f}, IF {metrics.intensity_factor:.2f}" if metrics.tss is not None else ""
            logger.info(f"Belastning: NP {metrics.normalized_power} W{tss_text}, {metrics.work_kj:.0f} kJ")

        library_db.add_session_history(
            session_name=session_name,
            session_type=session_type,
            duration_s=duration_s,
            avg_power_w=self.recorder.average_power,
            max_power_w=self.recorder.max_power,
            avg_heart_rate=self.recorder.average_heart_rate,
            avg_cadence=self.recorder.average_cadence,
            ftp_at_time=ftp_at_time,
            is_ftp_test=is_ftp_test,
            computed_ftp=computed_ftp,
            fit_file_path=self._last_fit_path or "",
            normalized_power_w=metrics.normalized_power,
            intensity_factor=metrics.intensity_factor,
            tss=metrics.tss,
            work_kj=metrics.work_kj,
        )

        if is_ftp_test and computed_ftp and self._remote_active():
            self.set_remote_notice(
                f"FTP-test: beregnet FTP {computed_ftp} W (nå {ftp_at_time} W). "
                "Oppdater i Innstillinger på datamaskinen."
            )
        elif is_ftp_test and computed_ftp:
            diff = computed_ftp - ftp_at_time
            diff_text = f"+{diff}" if diff >= 0 else str(diff)
            reply = QMessageBox.question(
                self, "Ny FTP beregnet",
                f"Basert på testdraget: ny FTP beregnet til {computed_ftp} W "
                f"(forrige: {ftp_at_time} W, {diff_text} W).\n\n"
                f"Oppdatere FTP til {computed_ftp} W?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.ftp_input.setValue(computed_ftp)

    # ---------- Garmin Connect ----------

    def _on_save_garmin_credentials(self):
        email = self.garmin_email_input.text().strip()
        password = self.garmin_password_input.text()
        if not email or not password:
            QMessageBox.warning(self, "Mangler info", "Fyll inn både e-post og passord.")
            return
        garmin_credentials.save_credentials(email, password)
        QMessageBox.information(self, "Lagret", "Garmin-pålogging lagret lokalt.")

    def _on_test_garmin_login_clicked(self):
        email = self.garmin_email_input.text().strip()
        password = self.garmin_password_input.text()
        if not email or not password:
            QMessageBox.warning(self, "Mangler info", "Fyll inn både e-post og passord først.")
            return
        asyncio.create_task(self._test_garmin_login(email, password))

    async def _test_garmin_login(self, email: str, password: str):
        self.test_garmin_button.setEnabled(False)
        self.test_garmin_button.setText("Tester...")
        self.garmin_test_status_label.setText("Tester pålogging...")
        self.garmin_test_status_label.setStyleSheet("")
        try:
            message = await asyncio.to_thread(garmin_upload.test_login, email, password)
            self.garmin_test_status_label.setText(f"✓ {message}")
            self.garmin_test_status_label.setStyleSheet("color: #2E7D32;")
        except Exception as e:
            logger.exception("Feil ved test av Garmin-pålogging")
            self.garmin_test_status_label.setText(f"✗ Pålogging feilet: {e}")
            self.garmin_test_status_label.setStyleSheet("color: #C62828;")
        finally:
            self.test_garmin_button.setEnabled(True)
            self.test_garmin_button.setText("Test pålogging")

    def _on_upload_to_garmin_clicked(self):
        if not self._last_fit_path:
            QMessageBox.warning(self, "Ingen økt", "Ingen nylig lagret økt å laste opp ennå.")
            return
        creds = garmin_credentials.load_credentials()
        if not creds:
            QMessageBox.warning(
                self, "Mangler pålogging", "Lagre Garmin-pålogging (e-post/passord) først."
            )
            return
        asyncio.create_task(self._upload_to_garmin(creds.email, creds.password, self._last_fit_path))

    async def _upload_to_garmin(self, email: str, password: str, fit_path: str, quiet: bool = False):
        """quiet=True (automatisk opplasting): ingen modal boks ved suksess,
        og ingen modale bokser i det hele tatt mens mobilen styrer."""
        self.upload_garmin_button.setEnabled(False)
        self.upload_garmin_button.setText("Laster opp...")
        done_text = "Last opp siste økt til Garmin"
        try:
            message = await asyncio.to_thread(garmin_upload.upload_fit_file, email, password, fit_path)
            if quiet:
                done_text = "Lastet opp til Garmin ✓ (last opp på nytt)"
                self.set_remote_notice("Økta er lastet opp til Garmin Connect")
            else:
                QMessageBox.information(self, "Opplastet", message)
        except Exception as e:
            logger.exception("Feil ved opplasting til Garmin Connect")
            if quiet and self._remote_active():
                self.set_remote_notice(f"Opplasting til Garmin feilet: {e}")
            else:
                QMessageBox.warning(
                    self, "Opplasting feilet",
                    f"Klarte ikke laste opp til Garmin Connect:\n{e}\n\n"
                    "Økta er lagret lokalt og kan lastes opp på nytt.",
                )
        finally:
            self.upload_garmin_button.setText(done_text)
            self.upload_garmin_button.setEnabled(self._last_fit_path is not None)

    async def cleanup(self):
        keep_awake.stop()
        # Lukkes appen midt i en økt blir journalen liggende, og økta
        # tilbys gjenopprettet ved neste oppstart.
        self.recorder.close_journal()
        if self.ble_client:
            await self.ble_client.disconnect()
        if self.hr_client:
            await self.hr_client.disconnect()
