"""
Lagrer Garmin Connect-pålogging lokalt (garmin_credentials.json, ved
siden av main.py). Lagres i klartekst etter eksplisitt brukervalg - del
aldri denne filen, og vær obs på at hvem som helst med tilgang til
PC-en din kan lese den.

Brukes sammen med det uoffisielle python-garminconnect-biblioteket
(se data/garmin_upload.py) - IKKE Garmins offisielle Developer Program,
som krever partner-godkjenning og ikke er tilgjengelig for
enkeltpersoner.
"""
import json
import os
from dataclasses import dataclass, asdict
from typing import Optional

from config.app_paths import get_local_dir

CONFIG_PATH = os.path.join(get_local_dir(), "garmin_credentials.json")


@dataclass
class GarminCredentials:
    email: str
    password: str


def load_credentials() -> Optional[GarminCredentials]:
    if not os.path.exists(CONFIG_PATH):
        return None
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return GarminCredentials(**data)
    except Exception:
        return None


def save_credentials(email: str, password: str) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(
            asdict(GarminCredentials(email=email, password=password)),
            f, indent=2, ensure_ascii=False,
        )


def forget_credentials() -> None:
    if os.path.exists(CONFIG_PATH):
        os.remove(CONFIG_PATH)
