"""
Konstanter og hjelpefunksjoner for Bluetooth FTMS (Fitness Machine Service).
Spesifikasjon: Bluetooth SIG "Fitness Machine Service" (FTMS) v1.0.

Dette er en åpen, standardisert BLE-profil som de fleste moderne smarte
trainere (inkl. Tacx Neo/Flux/Flow) implementerer.
"""
import struct
from dataclasses import dataclass
from typing import Optional

# --- GATT UUIDs ---
FTMS_SERVICE_UUID = "00001826-0000-1000-8000-00805f9b34fb"
INDOOR_BIKE_DATA_UUID = "00002ad2-0000-1000-8000-00805f9b34fb"
FITNESS_MACHINE_CONTROL_POINT_UUID = "00002ad9-0000-1000-8000-00805f9b34fb"
FITNESS_MACHINE_STATUS_UUID = "00002ada-0000-1000-8000-00805f9b34fb"
FITNESS_MACHINE_FEATURE_UUID = "00002acc-0000-1000-8000-00805f9b34fb"

# --- Control Point op codes ---
OPCODE_REQUEST_CONTROL = 0x00
OPCODE_RESET = 0x01
OPCODE_SET_TARGET_POWER = 0x05
OPCODE_START_RESUME = 0x07
OPCODE_STOP_PAUSE = 0x08
OPCODE_SET_INDOOR_BIKE_SIMULATION_PARAMETERS = 0x11
OPCODE_RESPONSE_CODE = 0x80

RESULT_SUCCESS = 0x01


@dataclass
class IndoorBikeData:
    """Utpakkede felter fra en Indoor Bike Data-notifikasjon.
    Ikke alle felter er nødvendigvis til stede - avhenger av flagg
    trainer-produsenten setter."""
    instant_speed_kmh: Optional[float] = None
    instant_cadence_rpm: Optional[float] = None
    instant_power_w: Optional[int] = None
    heart_rate_bpm: Optional[int] = None
    elapsed_time_s: Optional[int] = None


def parse_indoor_bike_data(payload: bytes) -> IndoorBikeData:
    """Parser en rå BLE-notifikasjon fra Indoor Bike Data-karakteristikken.

    Byte-layout (little-endian):
      [0:2]  Flags (bitfield, avgjør hvilke felter som følger)
      Deretter felt-for-felt i rekkefølgen definert av FTMS-spec,
      kun for de bittene som er satt i flags.
    """
    if len(payload) < 2:
        return IndoorBikeData()

    flags = struct.unpack_from("<H", payload, 0)[0]
    offset = 2
    result = IndoorBikeData()

    # Bit 0: More Data (0 = instantaneous speed present)
    more_data = flags & 0x0001
    if not more_data:
        speed_raw = struct.unpack_from("<H", payload, offset)[0]
        result.instant_speed_kmh = speed_raw * 0.01
        offset += 2

    # Bit 1: Average Speed present
    if flags & 0x0002:
        offset += 2

    # Bit 2: Instantaneous Cadence present
    if flags & 0x0004:
        cadence_raw = struct.unpack_from("<H", payload, offset)[0]
        result.instant_cadence_rpm = cadence_raw * 0.5
        offset += 2

    # Bit 3: Average Cadence present
    if flags & 0x0008:
        offset += 2

    # Bit 4: Total Distance present (uint24)
    if flags & 0x0010:
        offset += 3

    # Bit 5: Resistance Level present
    if flags & 0x0020:
        offset += 2

    # Bit 6: Instantaneous Power present
    if flags & 0x0040:
        power_raw = struct.unpack_from("<h", payload, offset)[0]
        result.instant_power_w = power_raw
        offset += 2

    # Bit 7: Average Power present
    if flags & 0x0080:
        offset += 2

    # Bit 8: Expended Energy present (3 fields)
    if flags & 0x0100:
        offset += 5

    # Bit 9: Heart Rate present
    if flags & 0x0200:
        hr_raw = struct.unpack_from("<B", payload, offset)[0]
        result.heart_rate_bpm = hr_raw
        offset += 1

    # Bit 10: Metabolic Equivalent present
    if flags & 0x0400:
        offset += 1

    # Bit 11: Elapsed Time present
    if flags & 0x0800:
        elapsed_raw = struct.unpack_from("<H", payload, offset)[0]
        result.elapsed_time_s = elapsed_raw
        offset += 2

    # Bit 12: Remaining Time present
    if flags & 0x1000:
        offset += 2

    return result


def build_request_control_command() -> bytes:
    return bytes([OPCODE_REQUEST_CONTROL])


def build_start_command() -> bytes:
    return bytes([OPCODE_START_RESUME])


def build_stop_command() -> bytes:
    # 0x01 = stop (0x02 skulle vært pause, men mange trainere skiller ikke)
    return bytes([OPCODE_STOP_PAUSE, 0x01])


def build_set_target_power_command(watts: int) -> bytes:
    """Bygger kommando for å sette ERG-modus effektmål.
    Watt sendes som signed int16, little-endian."""
    return bytes([OPCODE_SET_TARGET_POWER]) + struct.pack("<h", watts)


def build_set_simulation_parameters_command(
    grade_percent: float,
    rolling_resistance: float = 0.004,
    wind_speed_ms: float = 0.0,
    wind_resistance_coefficient: float = 0.51,
) -> bytes:
    """FTMS 'Set Indoor Bike Simulation Parameters' (opcode 0x11) - FTMS-
    ekvivalenten til Tacx' FE-C track resistance. Brukes for
    helningssimulering på GPX-løyper mot FTMS-trainere (f.eks. Wahoo).

    Skalering per Bluetooth SIG FTMS-spesifikasjonen:
      - Wind Speed: signed int16, oppløsning 0.001 m/s
      - Grade: signed int16, oppløsning 0.01 %
      - Rolling Resistance Coefficient: uint8, oppløsning 0.0001
      - Wind Resistance Coefficient: uint8, oppløsning 0.01 kg/m

    IKKE testet mot ekte FTMS-maskinvare ennå (bygget mot spec + verifisert
    mot pycyclings tilsvarende wrapper) - forvent justeringsbehov ved
    første reelle test, akkurat som med Tacx FE-C-implementasjonen."""
    wind_speed_raw = round(wind_speed_ms * 1000)
    grade_raw = round(grade_percent * 100)
    crr_raw = round(rolling_resistance * 10000)
    cw_raw = round(wind_resistance_coefficient * 100)

    return bytes([OPCODE_SET_INDOOR_BIKE_SIMULATION_PARAMETERS]) + struct.pack(
        "<hhBB", wind_speed_raw, grade_raw, crr_raw, cw_raw
    )
