"""
Egendefinert QSS-stilark (Qt sitt eget CSS-lignende stylesheet-system) -
ingen ny avhengighet, full kontroll. Fargevalget bygger videre på den
blå aksentfargen (#4FC3F7) som allerede brukes i profilgrafene og
modus-overskriftene, for et konsistent uttrykk gjennom hele appen.

Start/Stopp-knapper får egne farger (grønn/rød) via objectName, satt i
main_window.py - gir et umiddelbart, gjenkjennelig signal om hvilken
handling som er "positiv" (start) vs. "avsluttende" (stopp), uavhengig
av selve knappteksten.
"""

STYLESHEET = """
QWidget {
    background-color: #F5F7FA;
    color: #263238;
    font-family: "Segoe UI", "SF Pro Text", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog {
    background-color: #F5F7FA;
}

/* --- Knapper --- */
QPushButton, QToolButton {
    background-color: #FFFFFF;
    border: 1px solid #CFD8DC;
    border-radius: 6px;
    padding: 6px 14px;
    color: #263238;
}
QPushButton:hover, QToolButton:hover {
    background-color: #E3F2FD;
    border-color: #4FC3F7;
}
QPushButton:pressed, QToolButton:pressed {
    background-color: #B3E5FC;
}
QPushButton:disabled, QToolButton:disabled {
    background-color: #ECEFF1;
    color: #B0BEC5;
    border-color: #ECEFF1;
}

QPushButton#startButton {
    background-color: #43A047;
    border: none;
    color: white;
    font-weight: 600;
}
QPushButton#startButton:hover { background-color: #388E3C; }
QPushButton#startButton:pressed { background-color: #2E7D32; }
QPushButton#startButton:disabled { background-color: #C8E6C9; color: #E8F5E9; }

QPushButton#stopButton {
    background-color: #E53935;
    border: none;
    color: white;
    font-weight: 600;
}
QPushButton#stopButton:hover { background-color: #C62828; }
QPushButton#stopButton:pressed { background-color: #B71C1C; }
QPushButton#stopButton:disabled { background-color: #FFCDD2; color: #FFEBEE; }

/* --- Inndatafelt --- */
QComboBox, QSpinBox, QLineEdit {
    background-color: #FFFFFF;
    border: 1px solid #CFD8DC;
    border-radius: 6px;
    padding: 4px 8px;
    selection-background-color: #4FC3F7;
}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover,
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {
    border-color: #4FC3F7;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #CFD8DC;
    selection-background-color: #E3F2FD;
    selection-color: #263238;
}

QCheckBox {
    spacing: 6px;
}

/* --- Lister/tabeller --- */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #CFD8DC;
    border-radius: 6px;
}
QListWidget::item:selected {
    background-color: #E3F2FD;
    color: #263238;
}

/* --- Meny (Verktøy-nedtrekk) --- */
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #CFD8DC;
    border-radius: 6px;
    padding: 4px;
}
QMenu::item {
    padding: 6px 20px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #E3F2FD;
}
QMenu::separator {
    height: 1px;
    background: #ECEFF1;
    margin: 4px 8px;
}

/* --- Rullefelt --- */
QScrollBar:vertical {
    background: #F5F7FA;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #CFD8DC;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #90A4AE;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}

/* --- Sidemeny (ui/sidebar.py) --- */
QFrame#sidebar {
    background-color: #FFFFFF;
    border: none;
    border-right: 1px solid #E0E6EA;
}
QFrame#sidebar QLabel { background: transparent; }
QLabel#sidebarTitle {
    font-size: 16px;
    font-weight: 700;
    color: #0277BD;
    padding: 0 6px;
}
QFrame#sidebarLine { background-color: #ECEFF1; border: none; }
QPushButton#navButton, QPushButton#navAction {
    text-align: left;
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 8px 10px;
}
QPushButton#navButton { font-size: 14px; font-weight: 500; }
QPushButton#navAction { color: #455A64; }
QPushButton#navButton:hover, QPushButton#navAction:hover { background-color: #E3F2FD; }
QPushButton#navButton:pressed, QPushButton#navAction:pressed { background-color: #B3E5FC; }
QPushButton#navButton:checked {
    background-color: #E1F5FE;
    color: #0277BD;
    font-weight: 700;
}
QPushButton#navAction:disabled { background-color: transparent; color: #B0BEC5; }
QLabel#navStatus {
    color: #546E7A;
    font-size: 11px;
    padding: 6px 8px 8px 8px;
}

/* --- Sideoverskrifter og infotekst --- */
QLabel#pageTitle { font-size: 22px; font-weight: 700; color: #263238; }
QLabel#pageSubtitle { font-size: 13px; color: #607D8B; }
QLabel#sectionTitle { font-size: 14px; font-weight: 600; color: #455A64; margin-top: 4px; }
QLabel#infoText { font-size: 14px; color: #37474F; }
QLabel#infoTextStrong { font-size: 15px; font-weight: 600; color: #37474F; }
QLabel#nextText { font-size: 14px; color: #78909C; }
QLabel#cueText { font-size: 14px; font-weight: 600; color: #EF6C00; }
QLabel#placeholder {
    color: #78909C;
    font-size: 14px;
    border: 2px dashed #CFD8DC;
    border-radius: 10px;
    padding: 24px;
}

/* --- Live-fliser (ui/live_tiles.py) --- */
QFrame#liveTile {
    background-color: #FFFFFF;
    border: 1px solid #E0E6EA;
    border-radius: 10px;
}
QFrame#liveTile QLabel { background: transparent; }
QLabel#tileTitle { color: #78909C; font-size: 10px; font-weight: 600; }
QLabel#tileValue { color: #263238; font-size: 30px; font-weight: 700; }
QLabel#tileUnit { color: #90A4AE; font-size: 13px; }
QLabel#tileSub { color: #90A4AE; font-size: 11px; }

/* --- Tidskort i økta (ui/step_timer_card.py) --- */
QFrame#stepCard { background-color: #FFFFFF; border: 1px solid #E0E6EA; border-radius: 10px; }
QFrame#stepCard[mode="work"] { border: 2px solid #FB8C00; }
QFrame#stepCard[mode="paused"] { border: 2px solid #FBC02D; }
QFrame#stepCard QLabel { background: transparent; }
QLabel#stepRole { font-size: 17px; font-weight: 700; color: #37474F; }
QLabel#stepRole[mode="work"] { color: #E65100; }
QLabel#stepRole[mode="rest"] { color: #2E7D32; }
QLabel#stepRole[mode="paused"] { color: #F57F17; }
QLabel#stepMeta { font-size: 13px; color: #78909C; }
QLabel#stepBig { font-size: 44px; font-weight: 700; color: #263238; }
QLabel#stepBig[mode="work"] { color: #E65100; }
QLabel#stepMedium { font-size: 30px; font-weight: 700; color: #37474F; }
QProgressBar#stepBar, QProgressBar#totalBar { background: #ECEFF1; border: none; border-radius: 5px; }
QProgressBar#stepBar::chunk { background: #4FC3F7; border-radius: 5px; }
QProgressBar#stepBar[mode="work"]::chunk { background: #FB8C00; }
QProgressBar#stepBar[mode="rest"]::chunk { background: #66BB6A; }
QProgressBar#totalBar { border-radius: 3px; }
QProgressBar#totalBar::chunk { background: #43A047; border-radius: 3px; }

/* --- Segmentert visningsvalg (Vanlig | Kart | 3D) --- */
QPushButton#segLeft, QPushButton#segMid, QPushButton#segRight {
    border-radius: 0;
    padding: 6px 14px;
    margin: 0;
}
QPushButton#segLeft { border-top-left-radius: 6px; border-bottom-left-radius: 6px; }
QPushButton#segRight { border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
QPushButton#segLeft:checked, QPushButton#segMid:checked, QPushButton#segRight:checked {
    background-color: #4FC3F7;
    border-color: #4FC3F7;
    color: #FFFFFF;
    font-weight: 600;
}

/* --- Kort («I dag»-siden) --- */
QFrame#card, QFrame#heroCard {
    background-color: #FFFFFF;
    border: 1px solid #E0E6EA;
    border-radius: 12px;
}
QFrame#heroCard { border-left: 5px solid #4FC3F7; }
QFrame#card QLabel, QFrame#heroCard QLabel,
QFrame#card QCheckBox, QFrame#heroCard QCheckBox { background: transparent; }
QFrame#card QCheckBox::indicator, QFrame#heroCard QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #90A4AE; border-radius: 3px; background: #FFFFFF;
}
QFrame#card QCheckBox::indicator:checked, QFrame#heroCard QCheckBox::indicator:checked {
    background: #43A047; border-color: #43A047;
}
QLabel#heroTitle { font-size: 22px; font-weight: 700; color: #263238; }
QLabel#heroMeta { font-size: 14px; color: #0277BD; font-weight: 600; }
QLabel#cardTitle { font-size: 17px; font-weight: 700; }
QLabel#cardText { font-size: 13px; color: #455A64; }
QLabel#cardHint { color: #90A4AE; }
QLabel#weekCell { color: #37474F; }
QLabel#weekToday { color: #0277BD; font-weight: 700; }
QLabel#weekRest { color: #B0BEC5; }
QLabel#weekDone { color: #43A047; font-weight: 700; }
QScrollArea { background: transparent; border: none; }

/* --- Sykle sammen (ui/group_page.py) --- */
QFrame#groupPanel {
    background-color: #FFFFFF;
    border: 1px solid #E0E6EA;
    border-radius: 12px;
}
QFrame#groupPanel QLabel, QFrame#groupPanel QCheckBox { background: transparent; }
QFrame#groupPanel QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #90A4AE; border-radius: 3px; background: #FFFFFF;
}
QFrame#groupPanel QCheckBox::indicator:checked { background: #43A047; border-color: #43A047; }
QFrame#groupPanel QCheckBox::indicator:disabled { background: #ECEFF1; border-color: #CFD8DC; }
QLabel#groupCode { font-size: 34px; font-weight: 700; color: #0277BD; letter-spacing: 3px; }
QLabel#groupBadge {
    background-color: #E3F2FD; color: #0277BD; border-radius: 6px;
    padding: 1px 6px; font-size: 11px; font-weight: 700;
}
QLabel#memberCell { color: #37474F; }
QLabel#memberHint { color: #78909C; font-size: 12px; }
QCheckBox#holdCheck { font-size: 15px; font-weight: 600; }
QLineEdit#codeEdit { font-size: 18px; font-weight: 600; letter-spacing: 2px; }

/* --- Banner etter lagret økt --- */
QFrame#savedBanner {
    background-color: #E8F5E9;
    border: 1px solid #A5D6A7;
    border-radius: 8px;
}
QFrame#savedBanner QLabel { background: transparent; color: #2E7D32; }
QPushButton#bannerClose { border: none; background: transparent; padding: 4px 8px; color: #66BB6A; }
QLabel#bannerCompare { color: #37474F; font-size: 13px; }
QLabel#bannerHint { color: #558B2F; font-size: 12px; }
QPushButton#rpeButton {
    padding: 0px; min-width: 28px; min-height: 24px; border-radius: 5px;
    background-color: #FFFFFF; color: #37474F; border: 1px solid #A5D6A7; font-weight: 600;
}
QPushButton#rpeButton:hover { background-color: #F1F8E9; }
QPushButton#rpeButton:checked { background-color: #43A047; color: #FFFFFF; border-color: #43A047; }
QFrame#savedBanner QLineEdit { background-color: #FFFFFF; border: 1px solid #A5D6A7; border-radius: 5px; padding: 3px 6px; }

QToolTip {
    background-color: #263238;
    color: #FFFFFF;
    border: none;
    padding: 4px 8px;
    border-radius: 4px;
}
"""


def apply_theme(app):
    """Kalles én gang ved oppstart, rett etter QApplication er opprettet."""
    app.setStyleSheet(STYLESHEET)
