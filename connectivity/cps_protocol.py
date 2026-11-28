"""
Standard BLE Cycling Power Service (CPS) - mer universelt støttet enn
FTMS på tvers av trainer-merker/fastvareversjoner. Brukes som fallback
for effektdata når FTMS Indoor Bike Data ikke er tilgjengelig.

Gir kun effekt (ikke kadence) - kadence krever i så fall separat
Cycling Speed and Cadence Service (0x1816), som kan legges til senere
hvis det viser seg nødvendig.
"""
import struct

from .ftms_protocol import IndoorBikeData

CYCLING_POWER_SERVICE_UUID = "00001818-0000-1000-8000-00805f9b34fb"
CYCLING_POWER_MEASUREMENT_UUID = "00002a63-0000-1000-8000-00805f9b34fb"


def parse_cycling_power_measurement(payload: bytes) -> IndoorBikeData:
    """Byte 0-1: flags. Byte 2-3: instantaneous power (sint16). Resten av
    feltene varierer basert på flags, men effekt er alltid først og fast."""
    if len(payload) < 4:
        return IndoorBikeData()
    power = struct.unpack_from("<h", payload, 2)[0]
    return IndoorBikeData(instant_power_w=power)
