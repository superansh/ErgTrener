"""
Enkel PyQt6-UI: koble til trainer, last inn .zwo-fil, kjør økt med
sanntidsgraf over effekt (mål vs. faktisk), kadence og puls.
"""
import asyncio
import logging
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime, timezone

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QFileDialog, QSpinBox, QComboBox, QMessageBox, QCheckBox, QLineEdit, QDialog,
    QFrame, QStackedWidget, QButtonGroup,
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
from data.metrics import compute_metrics, zone_times
from data import session_compare
from config import keep_awake
from data.fit_export import export_session_to_fit
from ui.workout_profile import WorkoutProfileWidget
from ui.plan_dialog import PlanDialog
from ui.route_map_widget import RouteMapWidget
from ui.sidebar import Sidebar
from ui.live_tiles import LiveTilesBar, NO_VALUE
from ui.step_timer_card import StepTimerCard
from workout.step_info import describe_step, is_work
from ui.today_page import TodayPage
from ui.group_page import GroupPage, GroupPanel
from ui.group_session import GroupSession
from workout.map_ride import MapRide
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

WORKOUT_VIEWS = ("vanlig", "kart", "3d")
MAP_VIEWS = ("kart", "3d")    # visninger der strukturert økt sykles langs en kartløype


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
        self.resize(1180, 800)
        self.setMinimumSize(1000, 640)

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
        # Siste lagrede historikkrad (for RPE/notat fra banneret og mobilen)
        self._feedback_session_id: int | None = None
        self._feedback_since = 0.0
        self._obsidian_timer = QTimer(self)
        self._obsidian_timer.setSingleShot(True)
        self._obsidian_timer.setInterval(1500)
        self._obsidian_timer.timeout.connect(self._run_obsidian_export)
        # Treningsplan.html i datamappa (for telefonen) - samles opp i 2 s
        self._plan_html_timer = QTimer(self)
        self._plan_html_timer.setSingleShot(True)
        self._plan_html_timer.setInterval(2000)
        self._plan_html_timer.timeout.connect(self._run_plan_html_export)

        self._build_ui()

    # Sideindekser i sidemenyen / QStackedWidget
    PAGE_TODAY = 0
    PAGE_WORKOUT = 1
    PAGE_ROUTE = 2
    PAGE_GROUP = 3

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._build_settings_dialog()

        # ================= Sidemeny =================
        self.sidebar = Sidebar("ErgTrener")
        self.nav_today_button = self.sidebar.add_page("\u2600\ufe0f  I dag")
        self.nav_workout_button = self.sidebar.add_page("📋  Økter")
        self.nav_route_button = self.sidebar.add_page("🗺  Løyper")
        self.nav_group_button = self.sidebar.add_page("👥  Sykle sammen")
        self.sidebar.page_selected.connect(self._on_page_selected)
        self.sidebar.add_separator()
        self.show_history_button = self.sidebar.add_action("📈  Fremgang", self._on_show_history_clicked)
        self.show_health_button = self.sidebar.add_action(
            "💤  Restitusjon", self._on_show_health_clicked,
            tooltip="HRV, søvn, hvilepuls og dagsform fra Garmin")
        self.show_plan_button = self.sidebar.add_action("🗓  Treningsplan", self._on_show_plan_clicked)

        self.sidebar.start_bottom()
        # Tilkoblingsstatus (trainer/puls/FTP) - samme data som før
        self.settings_summary_label = QLabel("")
        self.settings_summary_label.setObjectName("navStatus")
        self.settings_summary_label.setWordWrap(True)
        self.settings_summary_label.setTextFormat(Qt.TextFormat.RichText)
        self.sidebar.add_widget(self.settings_summary_label)
        self.settings_button = self.sidebar.add_action("\u2699\ufe0f  Innstillinger", self._on_open_settings_clicked)
        # Verktøy er en vanlig knapp som åpner en liten dialog: nedtrekksmenyer
        # (QMenu-popup) åpnet seg ikke på macOS sammen med qasync.
        self.tools_button = self.sidebar.add_action("🧰  Verktøy", self._on_tools_clicked)
        self.help_button = self.sidebar.add_action(
            "❓  Hjelp", self._on_help_clicked, tooltip="Åpner brukerveiledningen")
        root.addWidget(self.sidebar)

        # ================= Innhold =================
        content = QWidget()
        content.setObjectName("content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(20, 16, 20, 16)
        content_layout.setSpacing(10)
        root.addWidget(content, stretch=1)

        # --- Banner etter lagret økt (med Garmin-opplasting) ---
        self.saved_banner = QFrame()
        self.saved_banner.setObjectName("savedBanner")
        banner_box = QVBoxLayout(self.saved_banner)
        banner_box.setContentsMargins(12, 6, 6, 8)
        banner_box.setSpacing(4)
        banner_row = QHBoxLayout()
        self.saved_banner_label = QLabel("")
        self.saved_banner_label.setObjectName("bannerText")
        banner_row.addWidget(self.saved_banner_label, stretch=1)
        self.upload_garmin_button = QPushButton("Last opp til Garmin")
        self.upload_garmin_button.clicked.connect(self._on_upload_to_garmin_clicked)
        self.upload_garmin_button.setEnabled(False)
        banner_row.addWidget(self.upload_garmin_button)
        banner_close = QPushButton("✕")
        banner_close.setObjectName("bannerClose")
        banner_close.setToolTip("Skjul")
        banner_close.clicked.connect(lambda: self.saved_banner.setVisible(False))
        banner_row.addWidget(banner_close)
        banner_box.addLayout(banner_row)
        # Sammenligning med forrige gang samme økt ble kjørt
        self.compare_label = QLabel("")
        self.compare_label.setObjectName("bannerCompare")
        self.compare_label.setVisible(False)
        banner_box.addWidget(self.compare_label)
        # Opplevd anstrengelse (RPE) + notat - kan hoppes over
        self.feedback_row = self._build_feedback_row()
        self.feedback_row.setVisible(False)
        banner_box.addWidget(self.feedback_row)
        self.saved_banner.setVisible(False)
        content_layout.addWidget(self.saved_banner)

        self.page_stack = QStackedWidget()
        content_layout.addWidget(self.page_stack, stretch=1)

        # --- Live-tall som fliser. Én felles rad som flyttes inn på den
        # ridevisningen som vises (se _on_page_selected). ---
        self.live_tiles = LiveTilesBar()
        self.power_label = self.live_tiles.power.value_label
        self.target_label = self.live_tiles.target.value_label
        self.hr_label = self.live_tiles.hr.value_label
        self.cadence_label = self.live_tiles.cadence.value_label
        self.speed_label = self.live_tiles.speed.value_label

        # ---------- Side 0: I dag ----------
        self.today_page = TodayPage(
            on_load_workout=self._load_workout_by_id,
            on_open_plan=self._on_show_plan_clicked,
            on_refreshed=self._schedule_plan_html_export,
        )
        self.page_stack.addWidget(self.today_page)

        # ---------- Side 1: Økter ----------
        workout_page = QWidget()
        workout_page_layout = QVBoxLayout(workout_page)
        workout_page_layout.setContentsMargins(0, 0, 0, 0)
        workout_page_layout.setSpacing(10)

        title_row = QHBoxLayout()
        workout_title = QLabel("Økter")
        workout_title.setObjectName("pageTitle")
        title_row.addWidget(workout_title)
        title_row.addSpacing(12)
        self.workout_label = QLabel("Ingen økt lastet")
        self.workout_label.setObjectName("pageSubtitle")
        title_row.addWidget(self.workout_label, stretch=1, alignment=Qt.AlignmentFlag.AlignBottom)
        workout_page_layout.addLayout(title_row)

        library_row = QHBoxLayout()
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
        library_row.addWidget(self.library_category_combo)
        library_row.addWidget(self.library_workout_combo, stretch=1)
        library_row.addWidget(self.load_from_library_button)
        workout_page_layout.addLayout(library_row)

        self._workout_tiles_slot = QVBoxLayout()
        workout_page_layout.addLayout(self._workout_tiles_slot)

        # --- Strukturert økt-visning ---
        self.workout_session_widget = QWidget()
        workout_session_layout = QVBoxLayout(self.workout_session_widget)
        workout_session_layout.setContentsMargins(0, 0, 0, 0)
        workout_session_layout.setSpacing(8)
        workout_page_layout.addWidget(self.workout_session_widget, stretch=1)

        # Start/stopp + visningsvalg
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
        self.skip_step_button = QPushButton("Hopp over steg ⏭")
        self.skip_step_button.setToolTip("Hopper rett til neste steg i økten")
        self.skip_step_button.clicked.connect(self._on_skip_step_clicked)
        self.skip_step_button.setEnabled(False)
        control_row.addWidget(self.start_button)
        control_row.addWidget(self.pause_button)
        control_row.addWidget(self.stop_button)
        control_row.addWidget(self.skip_step_button)
        control_row.addStretch(1)

        # Segmentert visningsvalg: Vanlig | Kart | 3D
        self.workout_view_group = QButtonGroup(self)
        self.workout_view_group.setExclusive(True)
        self.workout_view_buttons: dict[str, QPushButton] = {}
        for i, (key, text, tip) in enumerate((
            ("vanlig", "Vanlig", "Profilgraf og sanntidsgraf"),
            ("kart", "Kart", "Sykle økta langs en løype på kartet (ERG som vanlig)"),
            ("3d", "3D", "Som Kart, og åpner løypa i 3D i nettleseren"),
        )):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setToolTip(tip)
            btn.setObjectName("segLeft" if i == 0 else ("segRight" if i == 2 else "segMid"))
            self.workout_view_group.addButton(btn)
            btn.clicked.connect(lambda _=False, k=key: self._on_workout_view_clicked(k))
            self.workout_view_buttons[key] = btn
            control_row.addWidget(btn)
        control_row.setSpacing(6)
        workout_session_layout.addLayout(control_row)

        # Justeringer: ERG, ±W, ±%, pulsstyring
        adjust_row = QHBoxLayout()
        self.erg_checkbox = QCheckBox("ERG-modus")
        self.erg_checkbox.setToolTip("Automatisk motstand: traineren holder måleffekten")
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
        adjust_row.addWidget(self.erg_checkbox)
        adjust_row.addSpacing(12)
        adjust_row.addWidget(self.power_down_button)
        adjust_row.addWidget(self.power_up_button)
        adjust_row.addWidget(self.intensity_down_button)
        adjust_row.addWidget(self.intensity_up_button)
        adjust_row.addWidget(self.power_offset_label)
        adjust_row.addSpacing(12)
        adjust_row.addWidget(self.hr_mode_checkbox)
        adjust_row.addWidget(self.hr_target_input)
        adjust_row.addStretch(1)
        workout_session_layout.addLayout(adjust_row)

        # Tidskort: drag/pause, steg igjen og gjenstår totalt (som på mobilsiden)
        self.step_timer_card = StepTimerCard()
        workout_session_layout.addWidget(self.step_timer_card)

        # Neste steg, kadensmål og tekstmeldinger fra økta
        cue_row = QHBoxLayout()
        self.next_step_label = QLabel("Neste: --")
        self.next_step_label.setObjectName("nextText")
        self.cue_label = QLabel("")
        self.cue_label.setObjectName("cueText")
        cue_row.addWidget(self.next_step_label)
        cue_row.addWidget(self.cue_label, stretch=1)
        workout_session_layout.addLayout(cue_row)

        # Øktoversikt (profilgraf med bevegelig markør)
        self.profile_widget = WorkoutProfileWidget()
        self.profile_widget.setFixedHeight(170)
        workout_session_layout.addWidget(self.profile_widget)

        # Sanntidsgraf (faktisk vs. mål) - visning «Vanlig»
        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setLabel("left", "Watt")
        self.plot_widget.setLabel("bottom", "Sekunder")
        self.plot_widget.addLegend()
        self.power_curve = self.plot_widget.plot(pen="y", name="Faktisk effekt")
        self.target_curve = self.plot_widget.plot(pen="c", name="Måleffekt")
        workout_session_layout.addWidget(self.plot_widget, stretch=1)

        # Kart over valgt løype - visning «Kart»/«3D»
        self.workout_map_panel = QWidget()
        map_panel_layout = QVBoxLayout(self.workout_map_panel)
        map_panel_layout.setContentsMargins(0, 0, 0, 0)
        map_panel_layout.setSpacing(6)
        map_pick_row = QHBoxLayout()
        map_pick_row.addWidget(QLabel("Løype:"))
        self.workout_map_route_combo = QComboBox()
        self.workout_map_route_combo.setMinimumWidth(220)
        self.workout_map_route_combo.activated.connect(self._on_workout_map_route_chosen)
        map_pick_row.addWidget(self.workout_map_route_combo, stretch=1)
        self.workout_map_load_button = QPushButton("Last inn GPX …")
        self.workout_map_load_button.clicked.connect(self._on_workout_map_load_gpx_clicked)
        map_pick_row.addWidget(self.workout_map_load_button)
        self.workout_map_3d_button = QPushButton("🏔 Åpne 3D")
        self.workout_map_3d_button.setToolTip("Åpner 3D-visningen i nettleseren (kan også vises på nettbrett/TV)")
        self.workout_map_3d_button.clicked.connect(self._on_open_3d_clicked)
        map_pick_row.addWidget(self.workout_map_3d_button)
        map_panel_layout.addLayout(map_pick_row)
        self.workout_map_info_label = QLabel("")
        self.workout_map_info_label.setObjectName("infoText")
        map_panel_layout.addWidget(self.workout_map_info_label)
        self.workout_map_stack = QStackedWidget()
        self.workout_map_placeholder = QLabel(
            "Velg en løype over for å sykle økta langs den på kartet.\n"
            "ERG-målet styres som vanlig – helningen påvirker bare farten på kartet."
        )
        self.workout_map_placeholder.setObjectName("placeholder")
        self.workout_map_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.workout_map_placeholder.setWordWrap(True)
        self.workout_map_widget = RouteMapWidget()
        self.workout_map_stack.addWidget(self.workout_map_placeholder)
        self.workout_map_stack.addWidget(self.workout_map_widget)
        map_panel_layout.addWidget(self.workout_map_stack, stretch=1)
        workout_session_layout.addWidget(self.workout_map_panel, stretch=1)

        self._power_history: list[float] = []
        self._target_history: list[float] = []
        self._time_history: list[float] = []

        self.page_stack.addWidget(workout_page)

        # ---------- Side 2: Løyper ----------
        route_page = QWidget()
        route_page_layout = QVBoxLayout(route_page)
        route_page_layout.setContentsMargins(0, 0, 0, 0)
        route_page_layout.setSpacing(10)

        route_title_row = QHBoxLayout()
        route_title = QLabel("Løyper")
        route_title.setObjectName("pageTitle")
        route_title_row.addWidget(route_title)
        route_title_row.addSpacing(12)
        self.route_label = QLabel("Ingen løype lastet")
        self.route_label.setObjectName("pageSubtitle")
        route_title_row.addWidget(self.route_label, stretch=1, alignment=Qt.AlignmentFlag.AlignBottom)
        route_page_layout.addLayout(route_title_row)

        route_load_row = QHBoxLayout()
        self.plan_route_button = QPushButton("🗺  Lag løype på kart")
        self.plan_route_button.clicked.connect(self._on_plan_route_clicked)
        self.load_gpx_button = QPushButton("📂  Last inn GPX")
        self.load_gpx_button.clicked.connect(self._on_load_gpx_clicked)
        route_load_row.addWidget(self.plan_route_button)
        route_load_row.addWidget(self.load_gpx_button)
        route_load_row.addStretch(1)
        route_page_layout.addLayout(route_load_row)

        self._route_tiles_slot = QVBoxLayout()
        route_page_layout.addLayout(self._route_tiles_slot)

        # --- GPX-løype-visning ---
        self.route_session_widget = QWidget()
        route_session_layout = QVBoxLayout(self.route_session_widget)
        route_session_layout.setContentsMargins(0, 0, 0, 0)
        route_session_layout.setSpacing(8)
        route_page_layout.addWidget(self.route_session_widget, stretch=1)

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
        route_control_row.addStretch(1)
        self.view_3d_button = QPushButton("🏔 3D-visning")
        self.view_3d_button.setToolTip("Åpner løypa i 3D i nettleseren (kan også vises på nettbrett/TV)")
        self.view_3d_button.clicked.connect(self._on_open_3d_clicked)
        route_control_row.addWidget(self.view_3d_button)
        route_session_layout.addLayout(route_control_row)

        route_stats_row = QHBoxLayout()
        self.route_distance_label = QLabel("Distanse: --- / --- km")
        self.route_grade_label = QLabel("Helning: --- %")
        for lbl in (self.route_distance_label, self.route_grade_label):
            lbl.setObjectName("infoTextStrong")
            route_stats_row.addWidget(lbl)
        route_stats_row.addStretch(1)
        route_session_layout.addLayout(route_stats_row)

        # Kart + (når man er i en gruppe) kompakt gruppepanel til høyre
        map_row = QHBoxLayout()
        map_row.setSpacing(10)
        self.route_map_widget = RouteMapWidget()
        map_row.addWidget(self.route_map_widget, stretch=1)
        saved_group = app_settings.load_settings()
        self.group_panel = GroupPanel(hold=saved_group.group_hold)
        self.group_panel.setVisible(False)
        map_row.addWidget(self.group_panel)
        route_session_layout.addLayout(map_row, stretch=1)

        self.page_stack.addWidget(route_page)

        # ---------- Side 3: Sykle sammen ----------
        self.group_page = GroupPage(name=saved_group.group_name, hold=saved_group.group_hold)
        self.page_stack.addWidget(self.group_page)
        self.group = GroupSession(self)
        self.group_page.create_requested.connect(self.group.create)
        self.group_page.join_requested.connect(self.group.join)
        self.group_page.leave_requested.connect(self._on_leave_group_clicked)
        self.group_page.hold_toggled.connect(self.group.set_hold)
        self.group_panel.hold_toggled.connect(self.group.set_hold)
        self.group_panel.open_requested.connect(lambda: self._show_page(self.PAGE_GROUP))

        self._discovered_devices = []

        # --- Visning for strukturert økt (lagret i innstillingene) ---
        self._workout_view = "vanlig"
        self.workout_map_route: Route | None = None
        self._workout_map_path = ""
        self._map_ride: MapRide | None = None
        saved = app_settings.load_settings()
        self._restore_workout_map_route(saved.workout_map_route)
        self._set_workout_view(saved.workout_view if saved.workout_view in WORKOUT_VIEWS else "vanlig",
                               save=False, open_3d=False)

        self._refresh_library_combo()
        self._update_settings_summary()

        # Startside: «I dag» hvis en treningsplan er aktiv, ellers «Økter»
        self.today_page.refresh()
        self._ride_mode = "workout"
        self._show_page(self.PAGE_TODAY if self.today_page.has_active_plan() else self.PAGE_WORKOUT)

        QTimer.singleShot(300, self._trigger_auto_connect)
        QTimer.singleShot(1200, self._check_unsaved_recordings)
        from ui.update_notifier import UpdateNotifier
        self.update_notifier = UpdateNotifier(
            self, is_busy=lambda: self.stop_button.isEnabled() or self.stop_route_button.isEnabled())
        self.update_notifier.start()

    # ---------- Sider og visninger ----------

    def _on_page_selected(self, index: int):
        self._show_page(index)

    def _show_page(self, index: int):
        """Bytter side i innholdsfeltet og flytter live-flisene dit."""
        self.page_stack.setCurrentIndex(index)
        self.sidebar.set_current(index)
        if not self._session_busy():
            # Ingen økt pågår: ikke vis fart/mål fra forrige økt på en annen side
            self.live_tiles.speed.set_value(NO_VALUE)
            self.live_tiles.target.set_value(NO_VALUE)
            self.live_tiles.target.unit_label.setVisible(True)
        if index == self.PAGE_WORKOUT:
            self._ride_mode = "workout"
            self._workout_tiles_slot.addWidget(self.live_tiles)
            self.live_tiles.set_target_visible(True)
            self.live_tiles.setVisible(True)
            self._refresh_workout_map_combo()
        elif index == self.PAGE_ROUTE:
            self._ride_mode = "route"
            self._route_tiles_slot.addWidget(self.live_tiles)
            self.live_tiles.set_target_visible(False)
            self.live_tiles.setVisible(True)
        elif index == self.PAGE_GROUP:
            self.live_tiles.setVisible(False)
            self.group.refresh()
        else:
            self.live_tiles.setVisible(False)
            if not self._session_busy():
                self.today_page.refresh()

    def current_ride_mode(self) -> str:
        """'route' eller 'workout': hva Start (også fra mobilen) skal starte,
        og hvilken økt som pågår. Uten noe som kjører gjelder siste valgte
        ridevisning (Løyper- eller Økter-siden, eller det som sist ble lastet)."""
        if self.route_engine and self.route_engine.is_running:
            return "route"
        if self.engine and self.engine.is_running:
            return "workout"
        return self._ride_mode

    def _session_busy(self) -> bool:
        return self.stop_button.isEnabled() or self.stop_route_button.isEnabled()

    def _update_busy_state(self):
        """Mens en økt eller løype pågår kan det ikke lastes noe nytt."""
        busy = self._session_busy()
        self.load_from_library_button.setEnabled(not busy and self.library_workout_combo.count() > 0)
        self.today_page.set_load_enabled(not busy)
        self.plan_route_button.setEnabled(not busy)
        self.load_gpx_button.setEnabled(not busy)
        workout_running = self.stop_button.isEnabled()
        self.workout_map_route_combo.setEnabled(not workout_running)
        self.workout_map_load_button.setEnabled(not workout_running)

    # ---------- Visning for strukturert økt: Vanlig | Kart | 3D ----------

    def _on_workout_view_clicked(self, key: str):
        self._set_workout_view(key, save=True, open_3d=(key == "3d"))

    def _set_workout_view(self, key: str, save: bool = True, open_3d: bool = False):
        self._workout_view = key
        self.workout_view_buttons[key].setChecked(True)
        map_mode = key in MAP_VIEWS
        self.plot_widget.setVisible(not map_mode)
        self.workout_map_panel.setVisible(map_mode)
        self.profile_widget.setFixedHeight(110 if map_mode else 170)
        self.workout_map_3d_button.setVisible(key == "3d")
        if map_mode:
            self._refresh_workout_map_combo()
        if save:
            try:
                app_settings.save_option("workout_view", key)
            except Exception:
                logger.exception("Kunne ikke lagre valgt visning")
        if open_3d:
            self._on_open_3d_clicked()

    @staticmethod
    def _routes_dir() -> str:
        from ui.route_planner_dialog import routes_dir
        return routes_dir()

    def _saved_route_files(self) -> list[str]:
        """Lagrede løyper (.gpx) i datamappens loyper/-mappe, sortert på navn."""
        folder = self._routes_dir()
        try:
            names = [f for f in os.listdir(folder) if f.lower().endswith(".gpx") and not f.startswith(".")]
        except OSError:
            return []
        return [os.path.join(folder, f) for f in sorted(names, key=str.lower)]

    def _route_setting_ref(self, path: str) -> str:
        """Løyper i loyper/ lagres med filnavn (datamappen kan ligge på ulike
        stier på ulike Mac-er), andre med full sti."""
        if path and os.path.dirname(os.path.abspath(path)) == os.path.abspath(self._routes_dir()):
            return os.path.basename(path)
        return path or ""

    def _resolve_route_ref(self, ref: str) -> str:
        if not ref:
            return ""
        return ref if os.path.isabs(ref) else os.path.join(self._routes_dir(), ref)

    def _refresh_workout_map_combo(self):
        combo = self.workout_map_route_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Velg løype …", "")
        paths = self._saved_route_files()
        if self._workout_map_path and self._workout_map_path not in paths:
            paths.insert(0, self._workout_map_path)
        for path in paths:
            if path == self._workout_map_path and self.workout_map_route:
                label = self.workout_map_route.name
            else:
                label = os.path.splitext(os.path.basename(path))[0]
            combo.addItem(label, path)
        idx = combo.findData(self._workout_map_path) if self._workout_map_path else 0
        combo.setCurrentIndex(max(0, idx))
        combo.blockSignals(False)

    def _on_workout_map_route_chosen(self, _index: int):
        path = self.workout_map_route_combo.currentData() or ""
        if path == self._workout_map_path:
            return
        if not path:
            self._set_workout_map_route(None, "")
            return
        try:
            route = parse_gpx_file(path)
        except Exception as e:
            QMessageBox.warning(self, "Feil ved lasting av GPX", str(e))
            self._refresh_workout_map_combo()
            return
        self._set_workout_map_route(route, path)

    def _on_workout_map_load_gpx_clicked(self):
        start_dir = self._routes_dir() if os.path.isdir(self._routes_dir()) else ""
        path, _ = QFileDialog.getOpenFileName(self, "Velg GPX-fil", start_dir, "GPX-løype (*.gpx)")
        if not path:
            return
        try:
            route = parse_gpx_file(path)
        except Exception as e:
            QMessageBox.warning(self, "Feil ved lasting av GPX", str(e))
            return
        self._set_workout_map_route(route, path)

    def _set_workout_map_route(self, route: Route | None, path: str, save: bool = True):
        if self.stop_button.isEnabled():
            return  # ikke bytt løype midt i en økt (posisjonen ville startet på nytt)
        self.workout_map_route = route
        self._workout_map_path = path if route else ""
        self._map_ride = MapRide(route) if route else None
        if route:
            self.workout_map_widget.set_route(route)
            self.workout_map_stack.setCurrentIndex(1)
            self._fix_route_structures(route)
            self._update_workout_map_info(self._map_ride.state())
        else:
            self.workout_map_stack.setCurrentIndex(0)
            self.workout_map_info_label.setText("")
        self._refresh_workout_map_combo()
        if save:
            try:
                app_settings.save_option("workout_map_route", self._route_setting_ref(self._workout_map_path))
            except Exception:
                logger.exception("Kunne ikke lagre valgt kartløype")

    def _restore_workout_map_route(self, ref: str):
        path = self._resolve_route_ref(ref)
        if not path or not os.path.isfile(path):
            return
        try:
            self._set_workout_map_route(parse_gpx_file(path), path, save=False)
        except Exception as e:
            logger.warning(f"Kunne ikke laste lagret kartløype {path}: {e}")

    def _update_workout_map_info(self, st):
        route = self.workout_map_route
        if not route or st is None:
            self.workout_map_info_label.setText("")
            return
        km_total = route.total_distance_m / 1000
        text = (f"{route.name}  ·  {st.distance_m / 1000:.2f} / {km_total:.2f} km  ·  "
                f"helning {st.grade_percent:+.1f} %  ·  {st.speed_kmh:.1f} km/t på kartet")
        if st.lap > 1:
            text += f"  ·  runde {st.lap}"
        self.workout_map_info_label.setText(text)

    def _advance_workout_map(self, tick: EngineTick):
        """Flytter rytteren langs kartløypa (kun visning - ERG påvirkes ikke)."""
        if self._map_ride is None:
            return
        weight = app_settings.load_settings().total_weight_kg
        st = self._map_ride.advance(tick.elapsed_s, self.latest_power, weight, paused=tick.paused)
        self.workout_map_widget.update_position(st.distance_m)
        self._update_workout_map_info(st)

    def workout_map_position(self):
        """MapRideState når en strukturert økt kjører i Kart/3D-visning med
        valgt løype (brukes av 3D-siden via remote/controller.py), ellers None."""
        if not (self.engine and self.engine.is_running):
            return None
        if self._map_ride is None or self._workout_view not in MAP_VIEWS:
            return None
        return self._map_ride.state()

    def route_for_3d(self) -> Route | None:
        """Løypa 3D-siden skal vise: GPX-løypa i løypemodus, ellers kartløypa
        når strukturert økt er i Kart/3D-visning."""
        if self.route_engine and self.route_engine.is_running:
            return self.route
        if (self.current_ride_mode() == "workout" and self._workout_view in MAP_VIEWS
                and self.workout_map_route is not None):
            return self.workout_map_route
        return self.route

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
                ("Eksport til Obsidian/Claude…", self._on_obsidian_clicked),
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

    def _on_obsidian_clicked(self):
        from ui.obsidian_dialog import ObsidianDialog
        ObsidianDialog(self).exec()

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
        self.live_tiles.power.set_value(NO_VALUE)
        self.live_tiles.cadence.set_value(NO_VALUE)
        if not self.hr_belt_connected:
            self.latest_hr = None
            self.live_tiles.hr.set_value(NO_VALUE)

    def _expire_stale_data(self):
        now = time.monotonic()
        if self.latest_power is not None or self.latest_cadence is not None:
            if now - self._last_trainer_data_at > TRAINER_DATA_TIMEOUT_S:
                self._clear_trainer_values()
        if self.latest_hr is not None and now - self._last_hr_at > HR_DATA_TIMEOUT_S:
            self.latest_hr = None
            self.live_tiles.hr.set_value(NO_VALUE)

    def _on_trainer_data(self, data: ftms.IndoorBikeData):
        now = time.monotonic()
        self._last_trainer_data_at = now
        if data.instant_power_w is not None:
            self.latest_power = data.instant_power_w
            self._power_samples.append((now, data.instant_power_w))
            while self._power_samples and now - self._power_samples[0][0] > POWER_AVG_WINDOW_S:
                self._power_samples.popleft()
            avg = sum(w for _, w in self._power_samples) / len(self._power_samples)
            self.live_tiles.power.set_value(f"{data.instant_power_w}", f"3 s-snitt: {avg:.0f} W")
        if data.instant_cadence_rpm is not None:
            self.latest_cadence = data.instant_cadence_rpm
            self.cadence_label.setText(f"{data.instant_cadence_rpm:.0f}")
        if data.instant_speed_kmh is not None:
            self.latest_speed_kmh = data.instant_speed_kmh
        # Puls fra trainer brukes kun hvis eget pulsbelte ikke er tilkoblet -
        # et dedikert belte gir vanligvis mer pålitelig avlesning.
        if data.heart_rate_bpm is not None and not self.hr_belt_connected:
            self._last_hr_at = now
            self.latest_hr = data.heart_rate_bpm
            self.hr_label.setText(f"{data.heart_rate_bpm}")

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
        self.hr_label.setText(f"{data.bpm}")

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
        self.fit_garmin_checkbox = QCheckBox("Registrer økter som Garmin-enhet (for treningsbelastning og restitusjon)")
        self.fit_garmin_checkbox.setToolTip(
            "Garmin regner bare ut treningsbelastning, restitusjonstid og treningsstatus "
            "for økter fra Garmin-enheter. Med dette valget sier .fit-filen at den kommer "
            "fra en Garmin Edge 840. Krever puls i økta. Ikke sykle med klokka i "
            "aktivitetsmodus samtidig, ellers telles økta to ganger."
        )
        self.fit_garmin_checkbox.setChecked(options.fit_as_garmin_device)
        self.fit_garmin_checkbox.toggled.connect(
            lambda on: app_settings.save_option("fit_as_garmin_device", bool(on))
        )
        dlg_layout.addWidget(self.fit_garmin_checkbox)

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
        self._schedule_plan_html_export()  # wattene i planfila følger FTP

    def _on_weight_changed(self, value: int):
        app_settings.save_total_weight(float(value))

    def _update_settings_summary(self):
        trainer_text = self.ble_client.connected_name if self.ble_client and self.ble_client.connected_name else "ikke tilkoblet"
        hr_text = self.hr_client.connected_name if self.hr_belt_connected and self.hr_client and self.hr_client.connected_name else "bruker trainer"
        ftp_text = f"{self.ftp_input.value()} W" if hasattr(self, "ftp_input") else "-"
        from html import escape
        trainer_ok = bool(self.ble_client and self.ble_client.connected_name)
        hr_ok = bool(self.hr_belt_connected and self.hr_client and self.hr_client.connected_name)

        def dot(ok: bool) -> str:
            return f'<span style="color:{"#43A047" if ok else "#B0BEC5"};">●</span>'

        self.settings_summary_label.setText(
            f"{dot(trainer_ok)} Trainer: {escape(trainer_text)}<br>"
            f"{dot(hr_ok)} Puls: {escape(hr_text)}<br>"
            f"<span style='color:#78909C;'>FTP: {ftp_text}</span>"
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
        self.load_from_library_button.setEnabled(len(records) > 0 and not self._session_busy())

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
        fra bibliotek-nedtrekket direkte, «I dag»-siden og treningsplan-dialogen."""
        if self.stop_button.isEnabled():
            QMessageBox.warning(
                self, "Økt pågår",
                "Avslutt økta som pågår før du laster en ny.",
            )
            return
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
            self.step_timer_card.reset()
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
        # Fullført-markeringer/startdato kan være endret i kalenderen
        self.today_page.refresh()
        self._update_busy_state()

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
        self.tools_button.setText("Henter …")
        try:
            workouts = await asyncio.to_thread(garmin_workouts.list_garmin_workouts, email, password)
        except Exception as e:
            logger.exception("Feil ved henting av Garmin-økter")
            QMessageBox.warning(self, "Feil", f"Klarte ikke hente økter fra Garmin:\n{e}")
            return
        finally:
            self.tools_button.setEnabled(True)
            self.tools_button.setText("🧰  Verktøy")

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
        if self.stop_button.isEnabled():
            QMessageBox.warning(self, "Økt pågår", "Avslutt økta som pågår før du laster en ny.")
            return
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
            self.step_timer_card.reset()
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

    def _group_blocks_loading(self) -> bool:
        """Deltakere i en gruppe får løypa fra lederen og kan ikke laste egen."""
        if not self.group.blocks_route_loading():
            return False
        QMessageBox.information(
            self, "Løypa bestemmes av lederen",
            "Du er med i en gruppe («Sykle sammen»), og lederen har valgt løypa.\n\n"
            "Forlat gruppa for å laste en egen løype.",
        )
        return True

    def _on_leave_group_clicked(self):
        if self.group.active and self.stop_route_button.isEnabled():
            answer = QMessageBox.question(
                self, "Forlate gruppa?",
                "Løypa fortsetter i eget tempo når du forlater gruppa. Vil du forlate den?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.group.leave()

    def _on_load_gpx_clicked(self):
        if self._group_blocks_loading():
            return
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
        if self._group_blocks_loading():
            return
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

    def _use_route(self, route: Route, fetch_structures: bool = True):
        """Setter løypa for «Løyper». fetch_structures=False for løyper fra
        gruppelederen: høydene er allerede rettet for broer hos lederen."""
        self.route = route
        self._update_route_label()
        self.route_map_widget.set_route(route)
        self._maybe_enable_start_route()
        self._show_route_session()
        if fetch_structures:
            self._fix_route_structures(route)
        self.group.on_route_loaded(route)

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
        # Egen henter for kartløypa til strukturert økt: en henter avbryter
        # sin forrige forespørsel, og de to løypene skal ikke stoppe hverandre.
        attr = "_structure_fetcher" if route is self.route else "_map_structure_fetcher"
        if not hasattr(self, attr):
            setattr(self, attr, StructureFetcher(self))

        def done(found):
            if not found or (route is not self.route and route is not self.workout_map_route):
                return
            fixed = structs.apply_to_route(route, found)
            if not fixed:
                return
            route.revision += 1
            logger.info(f"Løype: høyde rettet på {structs.describe(fixed)} ({route.name})")
            if route is self.route:
                self.route_map_widget.refresh_elevation()
                self._update_route_label(f" · {structs.describe(fixed)} rettet")
                self.group.on_route_loaded(route)  # lederen deler de rettede høydene
            if route is self.workout_map_route:
                self.workout_map_widget.refresh_elevation()

        getattr(self, attr).fetch([(p.lat, p.lon) for p in route.points], done)

    def _show_workout_session(self):
        """Bytter til «Økter»-siden (strukturert økt)."""
        self._show_page(self.PAGE_WORKOUT)

    def _show_route_session(self):
        """Bytter til «Løyper»-siden (GPX-løype)."""
        self._show_page(self.PAGE_ROUTE)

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
        # Sykle sammen: Hold følge (følgemål), Start sammen (startposisjon)
        self.group.prepare_engine(self.route_engine)
        self.route_engine.start()
        self.start_route_button.setEnabled(False)
        self.pause_route_button.setEnabled(True)
        self.stop_route_button.setEnabled(True)
        self.turn_route_button.setEnabled(True)
        self.turn_route_button.setText("↩ Snu")
        self._show_route_session()
        self._update_busy_state()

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

    def route_following(self) -> bool:
        """True når posisjonen styres av gruppelederen (Hold følge)."""
        tick = self._last_route_tick
        return bool(self.route_engine and self.route_engine.is_running and tick and tick.following)

    def _on_turn_route_clicked(self):
        if not self.route_engine or not self.route_engine.is_running:
            return
        if self.route_following():
            return  # lederen bestemmer retningen mens man holder følge
        self.route_engine.turn_around()
        back = self.route_engine.is_reversed
        self.turn_route_button.setText("↪ Snu tilbake" if back else "↩ Snu")
        logger.info("Løype: snudde (%s)", "motsatt vei" if back else "fremover igjen")
        tick = self._last_route_tick
        self.group.on_turn(back, tick.distance_m if tick else 0.0)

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
        self.live_tiles.speed.set_value(f"{tick.speed_kmh:.1f}")
        self.route_map_widget.update_position(tick.distance_m, reversed_=tick.reversed)
        self._last_known_grade_percent = tick.grade_percent
        if self.stop_route_button.isEnabled():
            # Hold følge: lederen bestemmer retningen (og kan ha snudd)
            self.turn_route_button.setEnabled(not tick.following)
            self.turn_route_button.setText("↪ Snu tilbake" if tick.reversed else "↩ Snu")
            self.turn_route_button.setToolTip(
                "Lederen bestemmer retningen mens du holder følge" if tick.following else
                "Snu og sykle motsatt vei langs løypa (f.eks. trille ned mellom "
                "bakkedrag). Trykk igjen for å snu tilbake.")
        self.group.on_route_tick(tick)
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
        self.erg_checkbox.setToolTip("Automatisk motstand: traineren holder måleffekten")
        self._maybe_enable_start()
        self._update_busy_state()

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
            self.group.on_route_stopped()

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
        if self._map_ride is not None:
            self._map_ride.reset()
            self.workout_map_widget.update_position(0.0)
            self._update_workout_map_info(self._map_ride.state())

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
        self._show_workout_session()
        self._update_busy_state()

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
        target_tile = self.live_tiles.target
        if not tick.trainer_ready:
            target_tile.set_value(NO_VALUE, "venter på trainer (koblet fra)")
            target_tile.unit_label.setVisible(True)
        elif tick.hr_target_bpm is not None:
            target_tile.set_value(f"{tick.target_power_w}", f"pulsstyrt · mål {tick.hr_target_bpm} bpm")
            target_tile.unit_label.setVisible(True)
        elif tick.erg_enabled and not tick.free_ride:
            target_tile.set_value(f"{tick.target_power_w}", "ERG")
            target_tile.unit_label.setVisible(True)
        else:
            target_tile.set_value("Fri", f"fri modus · plan {tick.target_power_w} W")
            target_tile.unit_label.setVisible(False)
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

        segs = self.workout.segments if self.workout else []
        in_range = 0 <= tick.segment_index < len(segs)
        self.step_timer_card.update_tick(
            role=describe_step(self.workout, tick.segment_index) if in_range else "",
            step_index=tick.segment_index, step_count=tick.segment_count,
            step_elapsed=tick.segment_elapsed_s, step_duration=tick.segment_duration_s,
            elapsed=tick.elapsed_s, total=tick.total_duration_s, distance_m=tick.distance_m,
            paused=tick.paused, free_ride=tick.free_ride,
            work=in_range and is_work(segs[tick.segment_index]),
        )
        workout_speed = self._workout_speed_kmh()
        if self.erg_checkbox.isChecked() or self.latest_speed_kmh is None:
            speed_source = "beregnet fra watt/vekt"
        else:
            speed_source = ""
        self.live_tiles.speed.set_value(f"{workout_speed:.1f}", speed_source)
        self.profile_widget.update_cursor(tick.elapsed_s)
        self._advance_workout_map(tick)

        if tick.paused:
            return  # pause: ingen opptak/kurvepunkter mens klokka står

        # I Kart/3D-visning lagres posisjon og høyde fra kartløypa, så økta
        # blir en virtuell tur med kart i Garmin/Strava (som fra Zwift).
        # Distanse og fart tas da også fra kartet, så de stemmer med sporet.
        lat = lon = altitude = None
        distance_m, speed_kmh = tick.distance_m, workout_speed
        map_state = self.workout_map_position()
        if map_state is not None and self.workout_map_route is not None:
            lat, lon = self.workout_map_route.position_at_distance(map_state.distance_m)
            altitude = map_state.elevation_m
            distance_m, speed_kmh = map_state.ridden_m, map_state.speed_kmh

        self.recorder.record(
            elapsed_s=tick.elapsed_s,
            power_w=self.latest_power,
            target_power_w=tick.target_power_w,
            cadence_rpm=self.latest_cadence,
            heart_rate_bpm=self.latest_hr,
            distance_m=distance_m,
            speed_kmh=speed_kmh,
            segment_index=tick.segment_index,
            lat=lat,
            lon=lon,
            altitude_m=altitude,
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
        self._update_busy_state()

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
        opts = app_settings.load_settings()
        as_garmin = bool(opts.fit_as_garmin_device)
        serial = opts.fit_serial or None
        if as_garmin and not serial:
            serial = secrets.randbelow(2**31 - 1) + 1
            app_settings.save_option("fit_serial", serial)
        try:
            fit_dir = os.path.join(app_paths.get_data_dir(), "fit_filer")
            os.makedirs(fit_dir, exist_ok=True)
            dest = os.path.join(fit_dir, filename)
            if os.path.exists(dest):
                dest = os.path.join(fit_dir, f"{stamp}{time.strftime('%S')}_{_safe_filename(session_name)}.fit")
            # Skriv til midlertidig navn og bytt, så det aldri ligger en halv fil der
            tmp = dest + ".tmp"
            export_session_to_fit(recorder, tmp, workout_name=session_name, ftp_watts=ftp_watts,
                                    as_garmin=as_garmin, serial_number=serial)
            os.replace(tmp, dest)
            return dest, True
        except OSError as e:
            logger.warning(f"Kunne ikke lagre .fit i datamappen ({e}) - bruker midlertidig mappe")
        dest = os.path.join(tempfile.gettempdir(), f"ergtrener_{filename}")
        export_session_to_fit(recorder, dest, workout_name=session_name, ftp_watts=ftp_watts,
                              as_garmin=as_garmin, serial_number=serial)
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
        self._show_saved_banner(dest)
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
            zones = zone_times(recorder.points, ftp)
            history_id = library_db.add_session_history(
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
                zone_low_s=zones.low_s if zones else None,
                zone_mod_s=zones.mod_s if zones else None,
                zone_high_s=zones.high_s if zones else None,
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
        self._show_saved_banner(dest)
        self._on_history_recorded(history_id)
        self._show_session_saved_box(dest)

    def _show_saved_banner(self, path: str):
        """Diskret banner øverst etter lagret økt, med Garmin-opplasting.
        Sammenligning og «Hvordan var økta?» vises når historikkraden er
        lagret (_on_history_recorded)."""
        self.saved_banner_label.setText(f"✓ Økta er lagret: {os.path.basename(path)}")
        self.saved_banner_label.setToolTip(path)
        self.compare_label.setVisible(False)
        self.feedback_row.setVisible(False)
        self.saved_banner.setVisible(True)

    # ---------- Etter økta: sammenligning, RPE/notat, eksport ----------

    RPE_TOOLTIP = ("Opplevd anstrengelse (RPE):\n"
                   "1–2  svært lett\n3–4  lett\n5–6  moderat\n7–8  hardt\n9–10  maks")

    def _build_feedback_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(4)
        title = QLabel("Hvordan var økta?")
        title.setToolTip(self.RPE_TOOLTIP)
        layout.addWidget(title)
        self.rpe_group = QButtonGroup(row)
        self.rpe_group.setExclusive(True)
        for value in range(1, 11):
            btn = QPushButton(str(value))
            btn.setObjectName("rpeButton")
            btn.setCheckable(True)
            btn.setFixedSize(30, 26)
            btn.setToolTip(self.RPE_TOOLTIP)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.rpe_group.addButton(btn, value)
            layout.addWidget(btn)
        self.rpe_group.idClicked.connect(self._on_rpe_clicked)
        layout.addSpacing(8)
        self.feedback_note = QLineEdit()
        self.feedback_note.setPlaceholderText("Kort notat (valgfritt)")
        self.feedback_note.setMaxLength(300)
        self.feedback_note.returnPressed.connect(self._on_feedback_save)
        layout.addWidget(self.feedback_note, stretch=1)
        self.feedback_save = QPushButton("Lagre")
        self.feedback_save.clicked.connect(self._on_feedback_save)
        layout.addWidget(self.feedback_save)
        self.feedback_status = QLabel("")
        self.feedback_status.setObjectName("bannerHint")
        layout.addWidget(self.feedback_status)
        return row

    def _on_history_recorded(self, history_id: int | None):
        """Kalles når en økt er lagret i historikken: viser forrige-gang-
        linja og RPE/notat i banneret, og oppdaterer Obsidian-eksporten.
        Feil her skal aldri påvirke selve lagringen."""
        if not history_id:
            return
        self._feedback_session_id = history_id
        self._feedback_since = time.monotonic()
        try:
            current = library_db.get_session_history(history_id)
            text = ""
            if current is not None:
                previous = session_compare.find_previous_same(library_db.list_session_history(), current)
                text = session_compare.comparison_text(previous, current)
            self.compare_label.setText(text)
            self.compare_label.setVisible(bool(text))
            self.rpe_group.setExclusive(False)
            for btn in self.rpe_group.buttons():
                btn.setChecked(False)
            self.rpe_group.setExclusive(True)
            self.feedback_note.clear()
            self.feedback_status.setText("")
            self.feedback_row.setVisible(True)
        except Exception:
            logger.exception("Kunne ikke vise sammenligning/RPE i banneret")
        self._schedule_obsidian_export()

    def _on_rpe_clicked(self, value: int):
        """RPE lagres med en gang (ett trykk fra sykkelen holder)."""
        self.set_session_rpe(value)

    def set_session_rpe(self, value: int, from_remote: bool = False) -> bool:
        """Lagrer RPE (1-10) på sist lagrede økt. Brukes av banneret og
        mobilen (kommandoen «rpe»)."""
        if not self._feedback_session_id or not 1 <= int(value) <= 10:
            return False
        try:
            library_db.set_session_feedback(self._feedback_session_id, rpe=int(value))
        except Exception:
            logger.exception("Kunne ikke lagre RPE")
            self.feedback_status.setText("Kunne ikke lagre")
            return False
        btn = self.rpe_group.button(int(value))
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self.feedback_status.setText(f"Anstrengelse {value} lagret" + (" (fra mobilen)" if from_remote else ""))
        self._schedule_obsidian_export()
        return True

    def _on_feedback_save(self):
        if not self._feedback_session_id:
            return
        rpe = self.rpe_group.checkedId()
        values = {"note": self.feedback_note.text()}
        if 1 <= rpe <= 10:
            values["rpe"] = rpe   # uten valgt tall beholdes en RPE satt andre steder
        try:
            library_db.set_session_feedback(self._feedback_session_id, **values)
        except Exception:
            logger.exception("Kunne ikke lagre RPE/notat")
            self.feedback_status.setText("Kunne ikke lagre")
            return
        self.feedback_status.setText("Lagret ✓")
        self._schedule_obsidian_export()

    def remote_feedback(self) -> dict | None:
        """RPE-spørsmålet på mobilen: vises i 30 min etter at økta er lagret."""
        if not self._feedback_session_id or time.monotonic() - self._feedback_since > 1800:
            return None
        try:
            record = library_db.get_session_history(self._feedback_session_id)
        except Exception:
            return None
        if record is None:
            return None
        return {"session_id": record.id, "name": record.session_name, "rpe": record.rpe}

    def _schedule_plan_html_export(self):
        self._plan_html_timer.start()

    def _run_plan_html_export(self):
        """Skriver Treningsplan.html i datamappa i en bakgrunnstråd, slik at
        planen kan leses på telefonen (Filer-appen/iCloud Drive). Feil logges bare."""
        def work():
            try:
                from data import plan_html_export
                plan_html_export.export_from_app()
            except Exception:
                logger.exception("Kunne ikke skrive Treningsplan.html")
        threading.Thread(target=work, name="plan-html", daemon=True).start()

    def _schedule_obsidian_export(self):
        """Auto-oppdatering av Obsidian-eksporten (samles opp i 1,5 s, så
        flere raske endringer gir én skriving)."""
        try:
            opts = app_settings.load_settings()
        except Exception:
            return
        if opts.obsidian_dir and opts.obsidian_auto:
            self._obsidian_timer.start()

    def _run_obsidian_export(self):
        """Kjører eksporten i en bakgrunnstråd. Feil logges bare."""
        def work():
            try:
                from data import obsidian_export
                obsidian_export.export_from_app(backfill=False)
            except Exception:
                logger.exception("Automatisk Obsidian-eksport feilet (økta er lagret som vanlig)")
        threading.Thread(target=work, name="obsidian-eksport", daemon=True).start()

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
        try:
            zones = zone_times(self.recorder.points, ftp_at_time)
        except Exception:
            logger.exception("Kunne ikke regne ut sonetider")
            zones = None
        if metrics.normalized_power:
            tss_text = f", TSS {metrics.tss:.0f}, IF {metrics.intensity_factor:.2f}" if metrics.tss is not None else ""
            logger.info(f"Belastning: NP {metrics.normalized_power} W{tss_text}, {metrics.work_kj:.0f} kJ")

        history_id = library_db.add_session_history(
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
            zone_low_s=zones.low_s if zones else None,
            zone_mod_s=zones.mod_s if zones else None,
            zone_high_s=zones.high_s if zones else None,
        )
        self._on_history_recorded(history_id)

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
        done_text = "Last opp til Garmin"
        try:
            message = await asyncio.to_thread(garmin_upload.upload_fit_file, email, password, fit_path)
            if quiet:
                done_text = "Lastet opp ✓ (last opp på nytt)"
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
        try:
            await self.group.close()
        except Exception:
            logger.exception("Feil ved lukking av gruppe")
        # Lukkes appen midt i en økt blir journalen liggende, og økta
        # tilbys gjenopprettet ved neste oppstart.
        self.recorder.close_journal()
        if self.ble_client:
            await self.ble_client.disconnect()
        if self.hr_client:
            await self.hr_client.disconnect()
