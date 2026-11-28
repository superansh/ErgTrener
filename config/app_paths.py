"""
Finner mappene appen lagrer data i. To forskjellige mapper:

* LOKAL mappe (get_local_dir): alltid maskinspesifikk. Her ligger
  app.log, device_profile.json (Bluetooth-adresser er forskjellige på
  hver Mac), garmin_credentials.json, remote_settings.json og pekeren
  datadir.json.
* DATAMAPPE (get_data_dir): kan deles mellom Mac-er (typisk iCloud Drive).
  Her ligger library.db (bibliotek, planer, historikk), app_settings.json
  (FTP/vekt) og fit_filer/. Hvis ingen delt mappe er valgt, er datamappen
  lik den lokale mappen.

Lokal mappe:
1. Vanlig Python-script: mappen prosjektet ligger i.
2. Bygget .exe (Windows): mappen exe-filen ligger i.
3. Bygget .app (macOS): ~/Library/Application Support/ErgTrener/ (data
   skal ikke ligge inni selve .app-pakken).
"""
import json
import os
import shutil
import sys
from typing import Optional

APP_NAME = "ErgTrener"
POINTER_FILE = "datadir.json"

# Filer som flyttes/kopieres til en delt datamappe. Merk: Garmin-pålogging
# og enhetsprofil blir bevisst LOKALE (passord skal ikke ligge i skyen, og
# Bluetooth-adresser gjelder bare den enkelte Mac-en).
SHARED_FILES = ("library.db", "app_settings.json")
SHARED_DIRS = ("fit_filer", "loyper")


def get_local_dir() -> str:
    if getattr(sys, "frozen", False):
        if sys.platform == "darwin":
            support_dir = os.path.join(
                os.path.expanduser("~/Library/Application Support"), APP_NAME
            )
            os.makedirs(support_dir, exist_ok=True)
            return support_dir
        return os.path.dirname(sys.executable)
    # Denne filen ligger i config/, så gå ett nivå opp til prosjektroten
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# Bakoverkompatibelt navn
get_app_dir = get_local_dir


def icloud_drive_dir() -> Optional[str]:
    path = os.path.expanduser("~/Library/Mobile Documents/com~apple~CloudDocs")
    return path if os.path.isdir(path) else None


def icloud_default_data_dir() -> Optional[str]:
    base = icloud_drive_dir()
    return os.path.join(base, APP_NAME) if base else None


def _pointer_path() -> str:
    return os.path.join(get_local_dir(), POINTER_FILE)


def _read_pointer() -> dict:
    try:
        with open(_pointer_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_pointer(data: dict) -> None:
    with open(_pointer_path(), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def has_been_asked_about_shared_dir() -> bool:
    return bool(_read_pointer().get("asked"))


def get_data_dir() -> str:
    """Delt datamappe hvis valgt og tilgjengelig, ellers lokal mappe."""
    path = _read_pointer().get("path")
    if path:
        try:
            os.makedirs(path, exist_ok=True)
            if os.access(path, os.W_OK):
                return path
        except OSError:
            pass
    return get_local_dir()


def is_shared_dir_active() -> bool:
    return os.path.abspath(get_data_dir()) != os.path.abspath(get_local_dir())


def configured_shared_dir() -> Optional[str]:
    """Mappen som er konfigurert (kan være utilgjengelig akkurat nå)."""
    return _read_pointer().get("path") or None


def set_data_dir(path: Optional[str]) -> list[str]:
    """Velger ny datamappe (None = lokal). Kopierer eksisterende data dit
    hvis målet ikke har filene fra før - eksisterende filer i målmappen
    (f.eks. fra en annen Mac) overskrives ALDRI. Trer i kraft etter
    omstart av appen. Returnerer meldinger om hva som ble gjort."""
    messages: list[str] = []
    old_dir = get_data_dir()

    if path:
        path = os.path.abspath(os.path.expanduser(path))
        os.makedirs(path, exist_ok=True)
    target = path or get_local_dir()

    if os.path.abspath(old_dir) != os.path.abspath(target):
        for name in SHARED_FILES:
            src, dst = os.path.join(old_dir, name), os.path.join(target, name)
            if os.path.exists(dst):
                messages.append(f"{name}: fant eksisterende fil i målmappen - brukes som den er.")
            elif os.path.exists(src):
                shutil.copy2(src, dst)
                messages.append(f"{name}: kopiert til ny mappe.")
        for name in SHARED_DIRS:
            src, dst = os.path.join(old_dir, name), os.path.join(target, name)
            if os.path.isdir(src):
                os.makedirs(dst, exist_ok=True)
                for fname in os.listdir(src):
                    out = os.path.join(dst, fname)
                    if not os.path.exists(out):
                        shutil.copy2(os.path.join(src, fname), out)
                messages.append(f"{name}/: kopiert (eksisterende filer beholdt).")

    _write_pointer({"path": path, "asked": True})
    return messages


def mark_asked_about_shared_dir() -> None:
    data = _read_pointer()
    data["asked"] = True
    data.setdefault("path", None)
    _write_pointer(data)


def find_icloud_placeholders(directory: str) -> list[str]:
    """Filer som iCloud har 'avlastet' (ligger kun i skyen) vises som
    skjulte '.<navn>.icloud'-filer. Da må de lastes ned før appen kan
    bruke dem."""
    try:
        return [
            f for f in os.listdir(directory)
            if f.startswith(".") and f.endswith(".icloud")
        ]
    except OSError:
        return []
