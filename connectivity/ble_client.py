"""
BLE-klient for smart trainere. Foretrekker FTMS (standard Bluetooth SIG-
protokoll), men faller tilbake til:
- Cycling Power Service (CPS) for effektdata hvis FTMS Indoor Bike Data mangler
- Cycling Speed and Cadence Service (CSC) for kadence
- Tacx' FE-C-over-BLE-tunnel for ERG-styring hvis FTMS Control Point mangler

Håndterer også automatisk reconnect hvis BLE-forbindelsen brytes
uventet midt i en økt (switch, forstyrrelse, trainer som "sovner" osv.).

Fungerer på Windows, macOS og Linux via bleak.
"""
import asyncio
import logging
from typing import Callable, Optional

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from pycycling.tacx_trainer_control import TacxTrainerControl

from . import ftms_protocol as ftms
from . import cps_protocol as cps
from . import csc_protocol as csc

logger = logging.getLogger(__name__)

RECONNECT_MAX_ATTEMPTS = 10
RECONNECT_DELAY_S = 3.0


def fec_user_configuration_page(total_weight_kg: float, wheel_diameter_mm: int = 700) -> bytearray:
    """ANT+ FE-C side 55 (User Configuration) som ANT-melding for Tacx over BLE.

    Bygges her i stedet for med pycycling.set_user_configuration(), fordi
    den krever hjuldiameter i meter og avviser girforhold 0. FE-C-spesifikasjonen
    bruker 0 som «ikke oppgitt», og det er det vi vil sende, siden vi ikke
    kjenner rytterens gir. Totalvekten (rytter + sykkel) sendes som
    brukervekt og sykkelvekten som 0, så traineren bruker riktig totalvekt.
    """
    user = int(round(max(0.0, min(655.34, total_weight_kg)) / 0.01))
    diameter_cm = max(0, min(254, int(wheel_diameter_mm // 10)))
    offset_mm = max(0, min(9, int(round(wheel_diameter_mm - diameter_cm * 10))))
    bike_weight = 0  # 0,05 kg-enheter, 12 bit
    page = bytearray([0xA4, 0x09, 0x4F, 0x05, 0x37])
    page += bytes([
        user & 0xFF, (user >> 8) & 0xFF,          # brukervekt, 0,01 kg
        0xFF,                                     # reservert
        (offset_mm & 0x0F) | ((bike_weight & 0x0F) << 4),
        (bike_weight >> 4) & 0xFF,
        diameter_cm,                              # hjuldiameter, 0,01 m
        0x00,                                     # girforhold: ikke oppgitt
    ])
    return page


class TrainerBLEClient:
    def __init__(self, on_data: Callable[[ftms.IndoorBikeData], None]):
        """
        on_data: kalles for hver nye datamelding fra trainer (power/cadence/hr).
        """
        self._client: Optional[BleakClient] = None
        self._on_data = on_data
        self._control_response_event = asyncio.Event()
        self._control_result: Optional[int] = None
        self._csc_parser = csc.CSCParser()
        self._tacx_control: Optional[TacxTrainerControl] = None
        self.connected_address: Optional[str] = None
        self.connected_name: Optional[str] = None

        # "ftms", "fec_ble" eller "none" - avgjør hvilken vei set_target_power tar
        self.control_mode: str = "none"

        # Reconnect-håndtering
        self._on_status_change: Optional[Callable[[str], None]] = None
        self._should_reconnect = True
        self._reconnecting = False
        # True først når oppsettet etter (re)tilkobling er helt ferdig
        self._ready = False

    @property
    def is_ready(self) -> bool:
        """True når traineren er tilkoblet OG ferdig satt opp, slik at
        kommandoer kan sendes. False under brudd og mens reconnect pågår."""
        return bool(self._ready and self._client and self._client.is_connected)

    def set_status_callback(self, callback: Callable[[str], None]) -> None:
        """Kalles med statustekster som 'tilkoblet', 'koblet fra - prøver på
        nytt (2/10)', 'koblet fra permanent' osv. - UI abonnerer på dette
        for å vise reconnect-status uten å måtte polle."""
        self._on_status_change = callback

    def _notify_status(self, status: str) -> None:
        if self._on_status_change:
            self._on_status_change(status)

    # Navn-nøkkelord for kjente trainer-merker, brukt som fallback når
    # enheten ikke reklamerer FTMS-UUID-en i selve annonseringspakken
    # (observert bl.a. på Tacx Neo-serien over Windows' BLE-stack, selv
    # om trainer støtter FTMS fullt ut etter tilkobling).
    _KNOWN_TRAINER_NAME_HINTS = (
        "tacx", "neo", "kickr", "wahoo", "elite", "saris", "hammer",
        "flux", "vortex", "direto", "suito", "flow",
    )

    @staticmethod
    async def scan_for_trainers(timeout: float = 8.0) -> list[BLEDevice]:
        """Søker etter BLE-enheter som kan være smarte trainere.

        Filtrerer IKKE strengt på annonsert FTMS-service-UUID, fordi enkelte
        trainere (bl.a. Tacx Neo/Neo 2T) ikke alltid inkluderer den i selve
        annonseringspakken selv om de støtter FTMS etter tilkobling. I stedet
        gjøres et bredt søk, og resultatet rangeres: enheter som faktisk
        annonserer FTMS først, deretter enheter med kjente trainer-navn.
        """
        logger.info("Søker etter trainere...")
        discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)

        ftms_matches: list[BLEDevice] = []
        name_matches: list[BLEDevice] = []

        for device, adv_data in discovered.values():
            advertised_uuids = [u.lower() for u in (adv_data.service_uuids or [])]
            name = (device.name or "").lower()

            if ftms.FTMS_SERVICE_UUID in advertised_uuids:
                ftms_matches.append(device)
            elif any(hint in name for hint in TrainerBLEClient._KNOWN_TRAINER_NAME_HINTS):
                name_matches.append(device)

        if not ftms_matches and not name_matches:
            logger.info(
                "Fant ingen åpenbare trainere. Enheter i området: %s",
                [d.name for d, _ in discovered.values() if d.name],
            )

        # FTMS-annonserte enheter først (mest pålitelig), så navnetreff
        return ftms_matches + name_matches

    def _log_available_services(self) -> set[str]:
        """Logger alle GATT-tjenester/karakteristikker traineren faktisk
        tilbyr, og returnerer settet av karakteristikk-UUIDer (lowercase)
        for enkel oppslag. Uvurderlig for å diagnostisere trainere som
        oppfører seg annerledes enn spec skulle tilsi."""
        available = set()
        lines = ["Tilgjengelige GATT-tjenester/karakteristikker på trainer:"]
        for service in self._client.services:
            lines.append(f"  Service {service.uuid}")
            for char in service.characteristics:
                lines.append(f"    Char {char.uuid}  props={char.properties}")
                available.add(char.uuid.lower())
        logger.info("\n".join(lines))
        return available

    async def connect(self, device_or_address) -> None:
        """Kobler til enten et BLEDevice fra scan_for_trainers(), eller en
        lagret adresse-streng (for automatisk tilkobling ved oppstart)."""
        self._should_reconnect = True
        self._client = BleakClient(device_or_address, disconnected_callback=self._handle_disconnected)
        await self._client.connect()

        self.connected_address = getattr(device_or_address, "address", str(device_or_address))
        self.connected_name = getattr(device_or_address, "name", None) or self.connected_address
        logger.info(f"Koblet til {self.connected_name} ({self.connected_address})")

        await self._setup_after_connect()
        self._notify_status("tilkoblet")

    def _handle_disconnected(self, _client) -> None:
        """Kalles av bleak når BLE-forbindelsen brytes uventet (ikke ved
        vår egen disconnect()). Starter automatisk reconnect-forsøk i
        bakgrunnen, med mindre frakoblingen var tilsiktet."""
        self._ready = False
        if not self._should_reconnect or self._reconnecting:
            return
        logger.warning(f"Mistet BLE-forbindelse til {self.connected_name} - prøver å koble til på nytt...")
        self._notify_status("Koblet fra - prøver å koble til på nytt...")
        asyncio.create_task(self._attempt_reconnect())

    async def _attempt_reconnect(self) -> None:
        self._reconnecting = True
        try:
            for attempt in range(1, RECONNECT_MAX_ATTEMPTS + 1):
                if not self._should_reconnect:
                    return
                self._notify_status(f"Koblet fra - prøver på nytt ({attempt}/{RECONNECT_MAX_ATTEMPTS})...")
                try:
                    self._client = BleakClient(
                        self.connected_address, disconnected_callback=self._handle_disconnected
                    )
                    await self._client.connect()
                    await self._setup_after_connect()
                    logger.info(f"Koblet til på nytt etter {attempt} forsøk")
                    self._notify_status("Tilkoblet på nytt")
                    return
                except Exception as e:
                    logger.warning(f"Reconnect-forsøk {attempt} feilet: {e}")
                    await asyncio.sleep(RECONNECT_DELAY_S)

            logger.error("Ga opp å koble til på nytt etter maks antall forsøk")
            self._notify_status(
                "Koblet fra permanent - fikk ikke kontakt igjen. Koble til manuelt i Innstillinger."
            )
        finally:
            self._reconnecting = False

    async def _setup_after_connect(self) -> None:
        """Alt som skjer rett etter en (re)tilkobling: abonnering på
        data/kontroll-karakteristikker. Delt mellom første tilkobling og
        automatisk reconnect, slik at begge veier garantert setter opp
        nøyaktig samme tilstand."""
        self._ready = False
        available = self._log_available_services()

        # --- Sanntids effekt/kadence: FTMS foretrukket, CPS+CSC som fallback ---
        if ftms.INDOOR_BIKE_DATA_UUID in available:
            await self._client.start_notify(
                ftms.INDOOR_BIKE_DATA_UUID, self._handle_bike_data_notification
            )
        elif cps.CYCLING_POWER_MEASUREMENT_UUID in available:
            logger.warning(
                "Fant ikke FTMS Indoor Bike Data (0x2AD2) - bruker Cycling Power "
                "Service for effekt i stedet."
            )
            await self._client.start_notify(
                cps.CYCLING_POWER_MEASUREMENT_UUID, self._handle_cps_notification
            )
        else:
            await self._client.disconnect()
            raise RuntimeError(
                "Denne traineren tilbyr verken FTMS Indoor Bike Data eller "
                "Cycling Power Service over Bluetooth i sin nåværende konfigurasjon, "
                "så appen får ingen treningsdata. Sjekk fastvareversjon/Bluetooth-modus "
                "i produsentens egen app."
            )

        # Kadence via CSC hvis tilgjengelig (uavhengig av hvilken vei effekt kom via)
        if csc.CSC_MEASUREMENT_UUID in available:
            await self._client.start_notify(
                csc.CSC_MEASUREMENT_UUID, self._handle_csc_notification
            )
        else:
            logger.info("Fant ingen Cycling Speed and Cadence Service - ingen kadence tilgjengelig.")

        # --- ERG-kontroll: FTMS foretrukket, Tacx FE-C-over-BLE som fallback ---
        if ftms.FITNESS_MACHINE_CONTROL_POINT_UUID in available:
            await self._client.start_notify(
                ftms.FITNESS_MACHINE_CONTROL_POINT_UUID, self._handle_control_response
            )
            self.control_mode = "ftms"
            await self._send_control_command(ftms.build_request_control_command())
            await self._send_control_command(ftms.build_start_command())
            logger.info("ERG-styring: FTMS Control Point")

        elif ("6e40fec3-b5a3-f393-e0a9-e50e24dcca9e" in available
              and "6e40fec2-b5a3-f393-e0a9-e50e24dcca9e" in available):
            self._tacx_control = TacxTrainerControl(self._client)
            self._tacx_control.set_general_fe_data_page_handler(self._handle_fec_general_page)
            self._tacx_control.set_specific_trainer_data_page_handler(self._handle_fec_trainer_page)
            await self._tacx_control.enable_fec_notifications()
            self.control_mode = "fec_ble"
            logger.info(
                "ERG-styring: Tacx FE-C-over-BLE via pycycling-biblioteket "
                "(verifisert mot Neo/Neo 2T-maskinvare)."
            )

        else:
            await self._client.disconnect()
            raise RuntimeError(
                "Fant verken FTMS Control Point eller Tacx FE-C-tunnel på denne "
                "traineren, så ERG-styring er ikke mulig. Sjekk for fastvareoppdatering "
                "i produsentens app."
            )

        self._ready = True

    def _handle_fec_general_page(self, page_data):
        # page_data er pycyclings GeneralFEData-dataklasse (speed i m/s,
        # None hvis traineren ikke rapporterer gyldig fart akkurat nå).
        # Logget på INFO-nivå (ikke debug) slik at man i ettertid kan se i
        # app.log om fart faktisk kom fra traineren selv, eller om appens
        # fysikk-fallback måtte tre inn - avgjørende for å tolke
        # distanse/fart-avvik riktig.
        if page_data.speed is not None:
            speed_kmh = page_data.speed * 3.6
            logger.info(f"FE-C fart fra trainer: {speed_kmh:.1f} km/t")
            self._on_data(ftms.IndoorBikeData(instant_speed_kmh=speed_kmh))
        else:
            logger.debug(f"FE-C General FE Data uten gyldig fart: {page_data}")

    def _handle_fec_trainer_page(self, page_data):
        logger.debug(f"FE-C Specific Trainer Data: {page_data}")

    def _handle_cps_notification(self, _characteristic, payload: bytearray):
        data = cps.parse_cycling_power_measurement(bytes(payload))
        self._on_data(data)

    def _handle_csc_notification(self, _characteristic, payload: bytearray):
        data = self._csc_parser.parse(bytes(payload))
        self._on_data(data)

    def _handle_bike_data_notification(self, _characteristic, payload: bytearray):
        raw = bytes(payload)
        data = ftms.parse_indoor_bike_data(raw)
        logger.info(
            f"Indoor Bike Data rått: {raw.hex()}  ->  "
            f"power={data.instant_power_w}W cadence={data.instant_cadence_rpm} "
            f"speed={data.instant_speed_kmh} hr={data.heart_rate_bpm}"
        )
        self._on_data(data)

    def _handle_fec_notification(self, _characteristic, payload: bytearray):
        # Foreløpig kun logget rått - kan bygges ut til å parse status-/datasider
        # fra trainer (f.eks. bekreftelse på mottatt target power) ved behov.
        logger.debug(f"FE-C notifikasjon mottatt: {bytes(payload).hex()}")

    def _handle_control_response(self, _characteristic, payload: bytearray):
        if len(payload) >= 3 and payload[0] == ftms.OPCODE_RESPONSE_CODE:
            self._control_result = payload[2]
            requested_opcode = payload[1]
            logger.info(
                f"FTMS control point-svar: opcode={hex(requested_opcode)} "
                f"resultat={self._control_result} "
                f"({'OK' if self._control_result == ftms.RESULT_SUCCESS else 'AVVIST'})"
            )
            self._control_response_event.set()

    async def _send_control_command(self, command: bytes, wait_for_response=True):
        if not self._client:
            raise RuntimeError("Ikke koblet til trainer")
        self._control_response_event.clear()
        await self._client.write_gatt_char(
            ftms.FITNESS_MACHINE_CONTROL_POINT_UUID, command, response=True
        )
        if wait_for_response:
            try:
                await asyncio.wait_for(self._control_response_event.wait(), timeout=3.0)
                if self._control_result != ftms.RESULT_SUCCESS:
                    logger.warning(
                        f"Trainer avviste kommando, resultatkode={self._control_result}"
                    )
            except asyncio.TimeoutError:
                logger.warning("Fikk ikke svar fra trainer på kommando (timeout)")

    async def configure_rider(self, total_weight_kg: float, wheel_diameter_mm: int = 700) -> None:
        """Konfigurerer traineren for helningssimulering (sim mode) - må
        kalles én gang før set_grade(). Traineren bruker totalvekten til å
        simulere realistisk treghet (svinghjul-oppførsel) ved akselerasjon/
        retardasjon, akkurat slik Zwift og lignende gjør det.

        Støttet for både Tacx FE-C-over-BLE og standard FTMS-trainere
        (f.eks. Wahoo). FTMS-spesifikasjonen har ingen egen "sett
        rytterens vekt"-kommando - der hopper vi derfor over selve
        vekt-konfigurasjonen (traineren bruker sin egen forhåndsinnstilte
        eller antatte vekt for treghetssimulering)."""
        if self.control_mode == "fec_ble":
            await self._tacx_control._send_fec_cmd(
                fec_user_configuration_page(total_weight_kg, wheel_diameter_mm)
            )
            # Nøytrale vindforhold - ingen medvind/motvind, ingen simulert
            # forspenning ("drafting_factor=1.0" betyr ingen draft-fordel).
            await self._tacx_control.set_wind_resistance(
                wind_resistance_coefficient=0.51, wind_speed=0, drafting_factor=1.0
            )
        elif self.control_mode == "ftms":
            logger.info(
                "FTMS-trainer: hopper over vekt-konfigurasjon (FTMS-spec har "
                "ingen slik kommando - sett vekt i produsentens egen app om "
                "traineren støtter det)."
            )
        else:
            raise NotImplementedError(
                "Helningssimulering krever enten FTMS Control Point eller "
                "Tacx FE-C-over-BLE, og denne traineren har ingen av delene."
            )

    async def set_grade(self, grade_percent: float, rolling_resistance: float = 0.004) -> None:
        """Oppdaterer helningen traineren simulerer. Kalles fortløpende fra
        rute-motoren etter hvert som rytteren beveger seg langs løypa."""
        if self.control_mode == "fec_ble":
            logger.debug(f"FE-C simulering: helning {grade_percent}%, Crr {rolling_resistance}")
            await self._tacx_control.set_track_resistance(grade_percent, rolling_resistance)
        elif self.control_mode == "ftms":
            command = ftms.build_set_simulation_parameters_command(grade_percent, rolling_resistance)
            await self._send_control_command(command, wait_for_response=False)
        else:
            logger.warning("set_grade kalt uten aktiv kontrollkanal - ignorerer.")

    async def set_target_power(self, watts: int) -> None:
        """Setter ønsket effekt i ERG-modus. Kalles jevnlig fra workout-engine."""
        if self.control_mode == "ftms":
            command = ftms.build_set_target_power_command(watts)
            logger.info(f"FTMS target power sendt: {watts}W -> {command.hex()}")
            await self._send_control_command(command, wait_for_response=False)

        elif self.control_mode == "fec_ble":
            logger.info(f"FE-C target power sendt: {max(0, watts)}W")
            await self._tacx_control.set_target_power(max(0, watts))

        else:
            logger.warning("set_target_power kalt uten aktiv kontrollkanal - ignorerer.")

    async def stop(self) -> None:
        if not (self._client and self._client.is_connected):
            return
        if self.control_mode == "ftms":
            await self._send_control_command(
                ftms.build_stop_command(), wait_for_response=False
            )
        elif self.control_mode == "fec_ble":
            # FE-C har ingen egen "stopp"-side i denne minimale implementasjonen -
            # sender 0W som en praktisk erstatning.
            await self.set_target_power(0)

    async def disconnect(self) -> None:
        self._should_reconnect = False
        self._ready = False
        if self._client and self._client.is_connected:
            await self._client.disconnect()
            logger.info("Koblet fra trainer")
