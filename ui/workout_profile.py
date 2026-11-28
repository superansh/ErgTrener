"""
Grafisk oversikt over hele økten (som TrainerRoads workout-graf):
en profilkurve som viser planlagt effekt gjennom hele økten, med en
loddrett markør som beveger seg etter hvor langt du har kommet.
"""
from PyQt6.QtWidgets import QWidget, QVBoxLayout
import pyqtgraph as pg

from workout.parser import Workout


class WorkoutProfileWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.plot = pg.PlotWidget()
        self.plot.setLabel("left", "Watt")
        self.plot.setLabel("bottom", "Minutter")
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.plot.setMouseEnabled(x=False, y=False)
        layout.addWidget(self.plot)

        # Hele øktens profil, fylt under kurven (samme visuelle stil som TrainerRoad)
        self.profile_curve = self.plot.plot(
            pen=pg.mkPen("#4FC3F7", width=1),
            fillLevel=0,
            brush=(79, 195, 247, 70),
        )

        # Ferdig-kjørt del av økten, markert tydeligere
        self.completed_curve = self.plot.plot(
            pen=pg.mkPen("#4FC3F7", width=1),
            fillLevel=0,
            brush=(79, 195, 247, 180),
        )

        self.cursor_line = pg.InfiniteLine(pos=0, angle=90, pen=pg.mkPen("#FF5252", width=2))
        self.plot.addItem(self.cursor_line)

        self._profile_xs: list[float] = []
        self._profile_ys: list[float] = []

    def set_workout(self, workout: Workout, ftp_watts: int):
        xs, ys = [], []
        for seg in workout.segments:
            if seg.duration_s <= 0:
                continue
            start_min = seg.start_s / 60
            end_min = (seg.start_s + seg.duration_s) / 60
            xs += [start_min, end_min]
            ys += [seg.power_low * ftp_watts, seg.power_high * ftp_watts]

        self._profile_xs = xs
        self._profile_ys = ys
        self.profile_curve.setData(xs, ys)
        self.completed_curve.setData([], [])

        total_min = workout.total_duration_s / 60
        if total_min > 0:
            self.plot.setXRange(0, total_min)
        max_power = max(ys) if ys else 100
        self.plot.setYRange(0, max_power * 1.15)
        self.cursor_line.setPos(0)

    def update_cursor(self, elapsed_s: float):
        elapsed_min = elapsed_s / 60
        self.cursor_line.setPos(elapsed_min)

        # Bygg "ferdig-kjørt"-delen av kurven ved å klippe profilen ved elapsed_min
        xs, ys = [], []
        for x, y in zip(self._profile_xs, self._profile_ys):
            if x <= elapsed_min:
                xs.append(x)
                ys.append(y)
            else:
                if xs:
                    # Interpoler siste punkt akkurat ved markøren for jevn kant
                    prev_x, prev_y = xs[-1], ys[-1]
                    if x != prev_x:
                        ratio = (elapsed_min - prev_x) / (x - prev_x)
                        interp_y = prev_y + (y - prev_y) * ratio
                        xs.append(elapsed_min)
                        ys.append(interp_y)
                break
        self.completed_curve.setData(xs, ys)
