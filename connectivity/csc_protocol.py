"""
Standard BLE Cycling Speed and Cadence Service (CSC), brukt som kilde til
kadence når FTMS Indoor Bike Data ikke er tilgjengelig (Cycling Power
Service alene gir kun effekt, ikke kadence).

Kadence må regnes ut fra differansen mellom to påfølgende meldinger
(kumulative pedalomdreininger og event-tid), så parseren er stateful.
"""
import struct
from dataclasses import dataclass

from .ftms_protocol import IndoorBikeData

CSC_SERVICE_UUID = "00001816-0000-1000-8000-00805f9b34fb"
CSC_MEASUREMENT_UUID = "00002a5b-0000-1000-8000-00805f9b34fb"

_WHEEL_REV_PRESENT = 0x01
_CRANK_REV_PRESENT = 0x02


@dataclass
class CSCParser:
    _last_crank_revs: int | None = None
    _last_crank_event_time: int | None = None

    def parse(self, payload: bytes) -> IndoorBikeData:
        if len(payload) < 1:
            return IndoorBikeData()

        flags = payload[0]
        offset = 1

        if flags & _WHEEL_REV_PRESENT:
            offset += 6  # hopper over hjul-data (kumulative rev + event-tid) - brukes ikke her

        if not (flags & _CRANK_REV_PRESENT) or len(payload) < offset + 4:
            return IndoorBikeData()

        crank_revs = struct.unpack_from("<H", payload, offset)[0]
        offset += 2
        event_time = struct.unpack_from("<H", payload, offset)[0]  # enhet: 1/1024 sekund

        cadence = None
        if self._last_crank_revs is not None:
            rev_delta = (crank_revs - self._last_crank_revs) & 0xFFFF
            time_delta_ticks = (event_time - self._last_crank_event_time) & 0xFFFF
            if time_delta_ticks > 0:
                time_delta_s = time_delta_ticks / 1024.0
                cadence = (rev_delta / time_delta_s) * 60.0

        self._last_crank_revs = crank_revs
        self._last_crank_event_time = event_time

        if cadence is not None:
            return IndoorBikeData(instant_cadence_rpm=cadence)
        return IndoorBikeData()
