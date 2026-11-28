"""
Standard BLE Heart Rate Service (GATT), brukt av Garmin-pulsbelter
(HRM-Dual, HRM-Pro osv.) og de fleste andre pulsbelter uavhengig av
trainer-tilkoblingen.
"""
import struct
from dataclasses import dataclass

HEART_RATE_SERVICE_UUID = "0000180d-0000-1000-8000-00805f9b34fb"
HEART_RATE_MEASUREMENT_UUID = "00002a37-0000-1000-8000-00805f9b34fb"


@dataclass
class HeartRateData:
    bpm: int
    contact_detected: bool | None = None


def parse_heart_rate_measurement(payload: bytes) -> HeartRateData:
    """Flag-byte bit 0 avgjør om puls sendes som UINT8 eller UINT16."""
    flags = payload[0]
    hr_format_uint16 = flags & 0x01
    contact_supported = bool(flags & 0x04)
    contact_detected = bool(flags & 0x02) if contact_supported else None

    if hr_format_uint16:
        bpm = struct.unpack_from("<H", payload, 1)[0]
    else:
        bpm = payload[1]

    return HeartRateData(bpm=bpm, contact_detected=contact_detected)
