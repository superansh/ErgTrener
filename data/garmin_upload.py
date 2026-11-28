"""
Opplasting av fullførte økter (.fit-filer) til Garmin Connect.

Bruker det uoffisielle python-garminconnect-biblioteket, som logger inn
med din egen Garmin-konto og snakker med de samme interne endepunktene
som selve Garmin Connect-nettsiden/appen bruker. Dette er IKKE Garmins
offisielle Developer Program (Connect API) - den krever partner-
godkjenning (forretningssøknad, juridisk enhet) og har ikke vært
selvbetjent for enkeltpersoner. python-garminconnect er reverse-
engineert og mye brukt i praksis, men kan i prinsippet slutte å fungere
uten varsel hvis Garmin endrer sine interne endepunkter.

Kjøres i egen tråd fra UI-et (asyncio.to_thread), siden biblioteket
gjør blokkerende HTTP-kall.
"""
import logging

from garminconnect import Garmin

logger = logging.getLogger(__name__)


def test_login(email: str, password: str) -> str:
    """Logger inn på Garmin Connect uten å laste opp noe, kun for å
    bekrefte at brukernavn/passord faktisk fungerer. Kjøres i egen tråd
    fra UI-et. Returnerer en kort bekreftelsestekst ved suksess (inkl.
    fullt navn hvis tilgjengelig), lar exceptions forplante seg til
    kalleren ved feil (håndteres i UI)."""
    client = Garmin(email, password)
    client.login()
    try:
        profile = client.get_full_name()
    except Exception:
        profile = None
    logger.info(f"Garmin-pålogging bekreftet OK for {email}")
    if profile:
        return f"Pålogging OK - innlogget som {profile}."
    return "Pålogging OK."


def upload_fit_file(email: str, password: str, fit_path: str) -> str:
    """Logger inn på Garmin Connect og laster opp en .fit-fil som en
    aktivitet - fungerer likt uansett om økten ble fullført eller
    avsluttet tidlig, siden Garmin Connect ikke skiller mellom fullførte
    og delvise/avbrutte aktiviteter (samme som å avslutte en opptak
    tidlig på selve Garmin-klokken). Returnerer en bekreftelsestekst ved
    suksess, lar exceptions forplante seg til kalleren ved feil
    (håndteres i UI)."""
    client = Garmin(email, password)
    client.login()

    result = client.upload_activity(fit_path)
    logger.info(f"Lastet opp til Garmin Connect: {result}")

    return "Økten er lastet opp til Garmin Connect."
