"""
Lagrer nøkkelen til Garmins offisielle Personal API lokalt
(garmin_personal_api_key.json i programmappa). Nøkkelen gir lesetilgang
til helse- og treningsdataene dine - behandle den som et passord, og
del aldri fila. Den lagres i klartekst, men med lese-/skrivetilgang kun
for din bruker der operativsystemet støtter det.

Nøkkelen lages på https://connect.garmin.com/app/settings/personalApiToken
og utløper etter 30 dager til 1 år (du velger selv). Utløpsdatoen lagres
her bare for å kunne minne deg på å lage en ny.
"""
import json
import os
from dataclasses import asdict, dataclass
from typing import Optional

from config.app_paths import get_app_dir

CONFIG_PATH = os.path.join(get_app_dir(), "garmin_personal_api_key.json")


@dataclass
class PersonalApiKey:
    api_key: str
    expires: Optional[str] = None  # ISO-dato, valgfri


def load_key() -> Optional[PersonalApiKey]:
    if not os.path.exists(CONFIG_PATH):
        return None
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return PersonalApiKey(api_key=data["api_key"], expires=data.get("expires"))
    except Exception:
        return None


def save_key(api_key: str, expires: Optional[str] = None) -> None:
    fd = os.open(CONFIG_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(asdict(PersonalApiKey(api_key=api_key.strip(), expires=expires)), f, indent=2)


def forget_key() -> None:
    for path in (CONFIG_PATH, os.path.join(get_app_dir(), "garmin_personal_token.json")):
        if os.path.exists(path):
            os.remove(path)
