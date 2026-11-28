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
