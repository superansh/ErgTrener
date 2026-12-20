"""
Egen BLE-tilkobling for pulsbelte (Garmin HRM eller andre standard
BLE-pulsbelter). Kjøres parallelt med trainer-tilkoblingen - de deler
ikke enhet, så dette må være en separat BleakClient.

Håndterer også automatisk reconnect ved uventet BLE-brudd, samme
mønster som TrainerBLEClient.
"""
import asyncio
import logging
import sys
from typing import Callable, Optional

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice

from . import hr_protocol as hrp

logger = logging.getLogger(__name__)

RECONNECT_MAX_ATTEMPTS = 10
RECONNECT_DELAY_S = 3.0
IS_WINDOWS = sys.platform.startswith("win")
# Paring kan ta litt tid på Windows (Just Works), så gi tilkoblingen mer tid
PAIR_CONNECT_TIMEOUT_S = 30.0


class HeartRateBLEClient:
    def __init__(self, on_data: Callable[[hrp.HeartRateData], None]):
        self._client: Optional[BleakClient] = None
        self._on_data = on_data
        self.connected_address: Optional[str] = None
        self.connected_name: Optional[str] = None

        self._on_status_change: Optional[Callable[[str], None]] = None
        self._should_reconnect = True
        self._reconnecting = False
        # Satt mens vi selv kobler til/parer. Windows kutter ofte forbindelsen
        # rett etter paring; da skal ikke den automatiske reconnecten starte
        # parallelt med oppsettet (to flyter som kappes om samme klient).
        self._setting_up = False
        # Settes når beltet har krevd paring. På Windows kobler vi da alltid
        # til med pair=True (paring FØR GATT-økta åpnes), også ved reconnect.
        self._pair_on_connect = False

    def _new_client(self, target, pair: bool = False) -> BleakClient:
        if pair:
            return BleakClient(target, disconnected_callback=self._handle_disconnected,
                               pair=True, timeout=PAIR_CONNECT_TIMEOUT_S)
        return BleakClient(target, disconnected_callback=self._handle_disconnected)

    def set_status_callback(self, callback: Callable[[str], None]) -> None:
        self._on_status_change = callback

    def _notify_status(self, status: str) -> None:
        if self._on_status_change:
            self._on_status_change(status)

    # Navn-nøkkelord for kjente pulsbelte-merker, brukt som fallback når
    # enheten ikke reklamerer Heart Rate Service-UUID-en i selve
    # annonseringspakken (samme kvirk som vi så på Tacx-trainere).
    _KNOWN_HR_NAME_HINTS = ("garmin", "hrm", "polar", "wahoo", "tickr", "whoop", "coospo")

    @staticmethod
    async def scan_for_hr_belts(timeout: float = 8.0) -> list[BLEDevice]:
        """Søker etter BLE-pulsbelter.

        Filtrerer IKKE strengt på annonsert Heart Rate Service-UUID, siden
        enkelte enheter ikke alltid inkluderer den i selve annonserings-
        pakken selv om de støtter standarden etter tilkobling (samme
        problem vi fant på Tacx Neo-trainere). Gjør i stedet et bredt søk,
        og rangerer resultatet: enheter som faktisk annonserer Heart Rate
        Service først, deretter enheter med kjente pulsbelte-navn."""
        logger.info("Søker etter pulsbelter...")
        discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)

        hr_matches: list[BLEDevice] = []
        name_matches: list[BLEDevice] = []

        for device, adv_data in discovered.values():
            advertised_uuids = [u.lower() for u in (adv_data.service_uuids or [])]
            name = (device.name or "").lower()

            if hrp.HEART_RATE_SERVICE_UUID in advertised_uuids:
                hr_matches.append(device)
            elif any(hint in name for hint in HeartRateBLEClient._KNOWN_HR_NAME_HINTS):
                name_matches.append(device)

        if not hr_matches and not name_matches:
            logger.info(
                "Fant ingen åpenbare pulsbelter. Enheter i området: %s",
                [d.name for d, _ in discovered.values() if d.name],
            )

        return hr_matches + name_matches

    async def connect(self, device_or_address) -> None:
        """Kobler til enten et BLEDevice fra scan_for_hr_belts(), eller en
        lagret adresse-streng (for automatisk tilkobling ved oppstart)."""
        self._should_reconnect = True
        self.connected_address = getattr(device_or_address, "address", str(device_or_address))
        self.connected_name = getattr(device_or_address, "name", None) or self.connected_address
        self._setting_up = True
        try:
            self._client = BleakClient(device_or_address, disconnected_callback=self._handle_disconnected)
            await self._client.connect()
            logger.info(f"Koblet til pulsbelte {self.connected_name} ({self.connected_address})")
            await self._setup_after_connect()
        except BaseException as e:
            logger.error(f"Tilkobling til pulsbelte feilet: {type(e).__name__}: {e}")
            # Oppsettet feilet: ingen automatisk reconnect etterpå (den kolliderte
            # tidligere med feilhåndteringen i hovedvinduet), og slipp beltet.
            self._should_reconnect = False
            try:
                if self._client is not None:
                    await self._client.disconnect()
            except Exception:
                pass
            raise
        finally:
            self._setting_up = False
        self._notify_status("tilkoblet")

    def _handle_disconnected(self, _client) -> None:
        if not self._should_reconnect or self._reconnecting:
            return
        if self._setting_up:
            logger.info("Pulsbelte koblet fra under oppsett/paring - håndteres av oppsettet")
            return
        logger.warning(f"Mistet BLE-forbindelse til pulsbelte {self.connected_name} - prøver på nytt...")
        self._notify_status("Pulsbelte koblet fra - prøver å koble til på nytt...")
        # Start reconnect fra en ren løkke-iterasjon, ikke inne i en annen task
        loop = asyncio.get_event_loop()
        loop.call_soon(lambda: loop.create_task(self._attempt_reconnect()))

    async def _attempt_reconnect(self) -> None:
        self._reconnecting = True
        try:
            for attempt in range(1, RECONNECT_MAX_ATTEMPTS + 1):
                if not self._should_reconnect:
                    return
                self._notify_status(f"Pulsbelte koblet fra - prøver på nytt ({attempt}/{RECONNECT_MAX_ATTEMPTS})...")
                try:
                    self._client = self._new_client(
                        self.connected_address, pair=IS_WINDOWS and self._pair_on_connect
                    )
                    await self._client.connect()
                    self._setting_up = True
                    try:
                        await self._setup_after_connect()
                    finally:
                        self._setting_up = False
                    logger.info(f"Pulsbelte koblet til på nytt etter {attempt} forsøk")
                    self._notify_status("Pulsbelte tilkoblet på nytt")
                    return
                except Exception as e:
                    logger.warning(f"Reconnect-forsøk {attempt} (pulsbelte) feilet: {e}")
                    await asyncio.sleep(RECONNECT_DELAY_S)

            logger.error("Ga opp å koble til pulsbelte på nytt etter maks antall forsøk")
            self._notify_status("Pulsbelte koblet fra permanent - koble til manuelt i Innstillinger.")
        finally:
            self._reconnecting = False

    @staticmethod
    def _is_auth_error(exc: Exception) -> bool:
        text = str(exc).lower()
        return "authentic" in text or "authoriz" in text or "encrypt" in text or text.startswith("(5") or "0x05" in text

    async def _try_pair(self, label: str) -> bool:
        try:
            result = await self._client.pair()
            logger.info(f"Paring med pulsbelte ({label}): resultat={result}")
            return True
        except Exception as e:
            # Logges som WARNING slik at feilen synes i app.log
            # (tidligere ble dette skjult på debug-nivå).
            logger.warning(f"Paring med pulsbelte ({label}) feilet: {type(e).__name__}: {e}")
            return False

    def _require_encryption(self) -> None:
        """Windows: be om kryptert forbindelse for pulsmålingen. Standard i
        WinRT er «Plain», og da bruker ikke Windows paringen når appen slår på
        varsler - beltet svarer Insufficient Authentication selv om det er
        paret. Med EncryptionRequired krypterer Windows linken først."""
        if not IS_WINDOWS or self._client is None:
            return
        try:
            from winrt.windows.devices.bluetooth.genericattributeprofile import GattProtectionLevel
            char = self._client.services.get_characteristic(hrp.HEART_RATE_MEASUREMENT_UUID)
            if char is None:
                logger.warning("Fant ikke pulsmåling-karakteristikken for kryptering")
                return
            char.obj.protection_level = GattProtectionLevel.ENCRYPTION_REQUIRED
            logger.info("Pulsmåling satt til kryptert forbindelse (EncryptionRequired)")
        except Exception as e:
            logger.warning(f"Kunne ikke sette kryptering på pulsmåling: {type(e).__name__}: {e}")

    async def _reconnect_with_pairing(self, why: str) -> None:
        """Windows: koble fra og koble til på nytt med pair=True, slik at
        paringen skjer før GATT-økta åpnes og forbindelsen er kryptert fra
        start. Å pare midt i en åpen økt (client.pair()) får Windows ofte
        til å kutte forbindelsen, og abonnementet feiler da med
        Insufficient Authentication."""
        self._pair_on_connect = True
        try:
            await self._client.disconnect()
        except Exception:
            pass
        await asyncio.sleep(1.0)
        target = await BleakScanner.find_device_by_address(self.connected_address, timeout=10.0)
        if target is None:
            raise RuntimeError("fant ikke beltet i scanning (er det på og våkent?)")
        self._client = self._new_client(target, pair=True)
        await self._client.connect()
        logger.info(f"Koblet til pulsbelte med paring før tilkobling {why}")

    async def _ensure_connected(self, why: str) -> None:
        """Windows dropper ofte forbindelsen rett etter paring (beltet
        kobles til på nytt med kryptering). Er vi frakoblet, finn beltet
        på nytt i scanning og koble til igjen med den nye paringen."""
        await asyncio.sleep(1.0)
        if self._client is not None and self._client.is_connected:
            return
        logger.info(f"Forbindelsen falt {why} - kobler til på nytt (paringen beholdes)")
        last_error: Optional[Exception] = None
        for attempt in range(1, 4):
            try:
                try:
                    await self._client.disconnect()
                except Exception:
                    pass
                target = await BleakScanner.find_device_by_address(self.connected_address, timeout=8.0)
                if target is None:
                    raise RuntimeError("fant ikke beltet i scanning (er det på og våkent?)")
                self._client = self._new_client(target, pair=IS_WINDOWS and self._pair_on_connect)
                await self._client.connect()
                logger.info(f"Koblet til pulsbelte på nytt {why} (forsøk {attempt})")
                return
            except Exception as e:
                last_error = e
                logger.warning(f"Retilkobling {why}, forsøk {attempt} feilet: {type(e).__name__}: {e}")
                await asyncio.sleep(2.0)
        raise RuntimeError(f"Kunne ikke koble til pulsbelte på nytt {why}: {last_error}")

    async def _setup_after_connect(self) -> None:
        """Abonnerer på pulsmålinger. Garmin HRM 600/Pro/Dual kan kreve
        kryptert (paret) forbindelse; da svarer beltet 'Insufficient
        Authentication' (ATT 0x05) på start_notify. Trinnvis løsning:
        1) forsøk å abonnere rett på, 2) pare og prøv igjen, 3) fjern
        gammel/ødelagt paring (unpair) og pare på nytt, og prøv igjen."""
        async def subscribe():
            if self._pair_on_connect:
                self._require_encryption()
            await self._client.start_notify(
                hrp.HEART_RATE_MEASUREMENT_UUID, self._handle_notification
            )

        try:
            await subscribe()
            logger.info("Abonnerer på pulsmålinger uten ekstra paring")
            return
        except Exception as e:
            if not self._is_auth_error(e):
                raise
            logger.warning(f"Pulsbelte krever paring ({e}) - forsøker å pare")

        if IS_WINDOWS:
            await self._setup_windows_paired()
            return

        # Trinn 2: vanlig paring i åpen økt (macOS/Linux)
        await self._try_pair("forsøk 1")
        await self._ensure_connected("etter paring")
        await asyncio.sleep(1.0)
        try:
            await subscribe()
            logger.info("Pulsmåling startet etter paring")
            return
        except Exception as e:
            if not self._is_auth_error(e):
                raise
            logger.warning(f"Fortsatt autentiseringsfeil etter paring: {e}")

        # Trinn 3: fjern gammel paring (Windows/Linux) og pare på nytt
        try:
            await self._client.unpair()
            logger.info("Fjernet gammel paring med pulsbelte")
        except Exception as e:
            logger.warning(f"Kunne ikke fjerne gammel paring: {type(e).__name__}: {e}")
        await self._ensure_connected("etter unpair")
        await self._try_pair("forsøk 2 etter unpair")
        await self._ensure_connected("etter ny paring")
        await asyncio.sleep(1.0)
        try:
            await subscribe()
            logger.info("Pulsmåling startet etter ny paring")
        except Exception as e:
            if self._is_auth_error(e):
                raise RuntimeError(
                    "Pulsbelte avviser tilkobling (Insufficient Authentication). "
                    "Fjern beltet fra Windows-innstillinger -> Bluetooth og enheter, "
                    "ta det på (fuktige elektroder) og koble fra klokke/telefon/"
                    "Garmin Connect, og prøv igjen. Se app.log for detaljer."
                ) from e
            raise

    async def _subscribe_after_pairing_windows(self, why: str, attempts: int = 6) -> None:
        """Windows kutter som regel forbindelsen rett etter paring og kobler
        til igjen med kryptering. Prøv å slå på pulsmålingen flere ganger,
        og koble til på nytt når forbindelsen er borte («Unreachable»)."""
        last_error: Optional[Exception] = None
        for attempt in range(1, attempts + 1):
            try:
                if self._client is None or not self._client.is_connected:
                    logger.info(f"Pulsbelte ikke tilkoblet {why} (forsøk {attempt}) - kobler til igjen")
                    target = await BleakScanner.find_device_by_address(self.connected_address, timeout=8.0)
                    if target is None:
                        raise RuntimeError("fant ikke beltet i scanning (er det på og våkent?)")
                    self._client = self._new_client(target, pair=True)
                    await self._client.connect()
                self._require_encryption()
                await self._client.start_notify(
                    hrp.HEART_RATE_MEASUREMENT_UUID, self._handle_notification
                )
                logger.info(f"Pulsmåling startet {why} (forsøk {attempt})")
                return
            except Exception as e:
                last_error = e
                connected = self._client is not None and self._client.is_connected
                logger.warning(f"Pulsmåling {why}, forsøk {attempt} feilet: "
                               f"{type(e).__name__}: {e} (tilkoblet={connected})")
                await asyncio.sleep(2.0)
        raise last_error if last_error else RuntimeError("ukjent feil")

    async def _setup_windows_paired(self) -> None:
        """Windows: par før tilkobling, krev kryptering og prøv flere ganger.
        Hjelper ikke det: fjern paringen og gjør det samme én gang til.
        Bleaks egne WinRT-meldinger logges på debug-nivå mens dette pågår."""
        winrt_log = logging.getLogger("bleak.backends.winrt")
        old_level = winrt_log.level
        winrt_log.setLevel(logging.DEBUG)
        try:
            try:
                await self._reconnect_with_pairing("(Windows)")
                await asyncio.sleep(2.0)
                await self._subscribe_after_pairing_windows("etter paring")
                return
            except Exception as e:
                logger.warning(f"Paring og pulsmåling feilet: {type(e).__name__}: {e} - fjerner paringen og prøver igjen")
            try:
                await self._client.unpair()
                logger.info("Fjernet gammel paring med pulsbelte")
            except Exception as e:
                logger.warning(f"Kunne ikke fjerne gammel paring: {type(e).__name__}: {e}")
            await asyncio.sleep(2.0)
            try:
                await self._reconnect_with_pairing("etter unpair")
                await asyncio.sleep(2.0)
                await self._subscribe_after_pairing_windows("etter ny paring")
            except Exception as e:
                raise RuntimeError(
                    f"Fikk ikke pulsmåling fra beltet ({type(e).__name__}: {e}). "
                    "Fjern beltet fra Windows-innstillinger -> Bluetooth og enheter, "
                    "ta det på (fuktige elektroder), slå av Bluetooth på telefonen og "
                    "prøv igjen. Send gjerne app.log."
                ) from e
        finally:
            winrt_log.setLevel(old_level)

    def _handle_notification(self, _characteristic, payload: bytearray):
        data = hrp.parse_heart_rate_measurement(bytes(payload))
        self._on_data(data)

    async def disconnect(self) -> None:
        self._should_reconnect = False
        if self._client and self._client.is_connected:
            await self._client.disconnect()
            logger.info("Koblet fra pulsbelte")
