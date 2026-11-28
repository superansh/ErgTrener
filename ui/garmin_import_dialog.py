"""
Dialog for å liste opp og importere strukturerte økter fra Garmin
Connect inn i biblioteket.
"""
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QMessageBox
)


class GarminImportDialog(QDialog):
    def __init__(self, parent, workouts: list[tuple[str, str]], on_import):
        """
        workouts: liste med (workout_id, navn), hentet på forhånd.
        on_import: callback(workout_id) -> kalles når brukeren trykker importer.
        """
        super().__init__(parent)
        self.setWindowTitle("Importer økt fra Garmin Connect")
        self.resize(450, 150)
        self._on_import = on_import

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Velg en økt fra din Garmin Connect-konto:"))

        self.workout_combo = QComboBox()
        for workout_id, name in workouts:
            self.workout_combo.addItem(name, workout_id)
        layout.addWidget(self.workout_combo)

        if not workouts:
            layout.addWidget(QLabel("Fant ingen lagrede økter på kontoen din."))

        button_row = QHBoxLayout()
        import_button = QPushButton("Importer valgt økt")
        import_button.setEnabled(len(workouts) > 0)
        import_button.clicked.connect(self._on_import_clicked)
        close_button = QPushButton("Lukk")
        close_button.clicked.connect(self.reject)
        button_row.addWidget(import_button)
        button_row.addWidget(close_button)
        layout.addLayout(button_row)

    def _on_import_clicked(self):
        workout_id = self.workout_combo.currentData()
        if workout_id is None:
            return
        self._on_import(workout_id)
        self.accept()
