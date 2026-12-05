"""
Fysikkbasert fartsestimering fra effekt (+ helning), brukt som fallback
for trainere som verken har FTMS-fart (Indoor Bike Data) eller Tacx
FE-C-fart (General FE Data) - typisk enklere trainere med kun Cycling
Power Service + Cycling Speed and Cadence Service.

Løser P = F(v) * v for v via bisection (numerisk, ingen behov for
avledet funksjon - robust og enkelt å resonnere om riktigheten av).

F(v) = tyngdekraft-komponent + rullemotstand + luftmotstand:
  F_gravity = m*g*sin(theta)          - null på flatt (theta=0), som i ERG-modus
  F_rolling = Crr*m*g*cos(theta)
  F_aero    = 0.5*rho*CdA*v²

Standardverdiene for CdA/Crr er typiske gjennomsnittstall for en rytter
i normal sittestilling på asfalt - gir en fornuftig, om enn ikke
perfekt kalibrert, fartsestimering. Formålet er å gi NOE fornuftig for
distanse-logging/GPX-kjøring på trainere som ellers ikke ville gitt
noen fart i det hele tatt, ikke konkurransedyktig pacing-presisjon.
"""
import math

GRAVITY = 9.81
AIR_DENSITY = 1.225  # kg/m³ ved havnivå, 15°C
DEFAULT_CDA = 0.32   # typisk racer/hoods-posisjon
DEFAULT_CRR = 0.004  # typisk racerdekk på asfalt
DRIVETRAIN_EFFICIENCY = 0.975
ROTATING_MASS_KG = 1.5     # hjulenes rotasjonstreghet, lagt til som ekstra masse
MIN_DRIVE_SPEED_MS = 0.5   # unngår uendelig drivkraft fra stillestående, men lar rytteren komme opp 18 % bakker

_MAX_SPEED_MS = 30.0  # 108 km/t - godt over det noen realistisk når på en trainer


def estimate_speed_ms(
    power_w: float,
    total_weight_kg: float,
    grade_percent: float = 0.0,
    cda: float = DEFAULT_CDA,
    crr: float = DEFAULT_CRR,
) -> float:
    """Estimerer fart (m/s) fra effekt, totalvekt og helning."""
    if power_w <= 0:
        return 0.0

    theta = math.atan(grade_percent / 100.0)
    gravity_force = total_weight_kg * GRAVITY * math.sin(theta)
    rolling_force = crr * total_weight_kg * GRAVITY * math.cos(theta)

    def power_at_speed(v: float) -> float:
        aero_force = 0.5 * AIR_DENSITY * cda * v ** 2
        total_force = gravity_force + rolling_force + aero_force
        return total_force * v / DRIVETRAIN_EFFICIENCY

    lo, hi = 0.0, _MAX_SPEED_MS
    for _ in range(30):
        mid = (lo + hi) / 2
        if power_at_speed(mid) < power_w:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def acceleration_ms2(
    speed_ms: float,
    power_w: float,
    total_weight_kg: float,
    grade_percent: float = 0.0,
    cda: float = DEFAULT_CDA,
    crr: float = DEFAULT_CRR,
) -> float:
    """Akselerasjon (m/s²) ved gitt fart, effekt, totalvekt og helning.

    a = (F_drive - F_grav - F_roll - F_aero) / (m + rotasjonsmasse)
    F_drive = P * virkningsgrad / v, med v nedre begrenset til
    MIN_DRIVE_SPEED_MS slik at kraften ikke blir uendelig fra stillestående.
    """
    theta = math.atan(grade_percent / 100.0)
    drive_force = (max(0.0, power_w) * DRIVETRAIN_EFFICIENCY
                   / max(speed_ms, MIN_DRIVE_SPEED_MS))
    gravity_force = total_weight_kg * GRAVITY * math.sin(theta)
    rolling_force = crr * total_weight_kg * GRAVITY * math.cos(theta)
    aero_force = 0.5 * AIR_DENSITY * cda * speed_ms ** 2
    net = drive_force - gravity_force - rolling_force - aero_force
    return net / (total_weight_kg + ROTATING_MASS_KG)
