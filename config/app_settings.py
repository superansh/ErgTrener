"""
Lagrer generelle appinnstillinger lokalt (app_settings.json, ved siden
av main.py). Foreløpig bare FTP, men bygget for å kunne utvides.
"""
import json
import os
from dataclasses import dataclass, asdict

from config.app_paths import get_data_dir

CONFIG_PATH = os.path.join(get_data_dir(), "app_settings.json")

DEFAULT_FTP_WATTS = 250
DEFAULT_TOTAL_WEIGHT_KG = 80.0


@dataclass
class AppSettings:
    ftp_watts: int = DEFAULT_FTP_WATTS
    total_weight_kg: float = DEFAULT_TOTAL_WEIGHT_KG
    sound_enabled: bool = True          # lydsignal før stegbytte
    auto_upload_garmin: bool = False    # last opp til Garmin rett etter lagring
    fit_as_garmin_device: bool = False  # .fit-filen utgir seg for å komme fra en Garmin Edge 840
    fit_serial: int = 0                 # tilfeldig serienummer til .fit-filene (0 = ikke laget ennå)
    map_source: str = "topo"           # kartbakgrunn i løypemodus (ui/tile_map.py)
    check_updates: bool = True          # se etter ny versjon på GitHub ved oppstart
    skipped_version: str = ""           # "Hopp over denne versjonen"
    workout_view: str = "vanlig"        # visning under strukturert økt: vanlig | kart | 3d
    workout_map_route: str = ""         # løype (.gpx) for kartvisning; filnavn i loyper/ eller full sti
    group_name: str = ""                # visningsnavn i «Sykle sammen» (det eneste som deles)
    group_hold: bool = True             # «Hold følge» med lederen i gruppa
    obsidian_dir: str = ""              # mappe (f.eks. Obsidian-hvelv) som får undermappa ErgTrener/
    obsidian_auto: bool = True          # oppdater eksporten automatisk etter hver økt
    obsidian_include_health: bool = False  # ta med restitusjonsdata (helseopplysninger)


_cache: AppSettings | None = None
_cache_mtime: float | None = None


def load_settings() -> AppSettings:
    """Leser innstillingene. Kalles hvert sekund under en økt, så filen
    leses bare på nytt når den faktisk er endret (f.eks. via iCloud)."""
    global _cache, _cache_mtime
    try:
        mtime = os.path.getmtime(CONFIG_PATH)
    except OSError:
        return AppSettings()
    if _cache is not None and mtime == _cache_mtime:
        return AppSettings(**asdict(_cache))
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        known = AppSettings.__dataclass_fields__
        settings = AppSettings(**{k: v for k, v in data.items() if k in known})
    except Exception:
        return AppSettings()
    _cache, _cache_mtime = settings, mtime
    return AppSettings(**asdict(settings))


def save_settings(settings: AppSettings) -> None:
    """Skriver via midlertidig fil + bytte, slik at filen aldri blir
    liggende halvskrevet (viktig når datamappen ligger i iCloud)."""
    global _cache, _cache_mtime
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(asdict(settings), f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_PATH)
    _cache = None
    _cache_mtime = None


def save_ftp(ftp_watts: int) -> None:
    settings = load_settings()
    settings.ftp_watts = ftp_watts
    save_settings(settings)


def save_total_weight(total_weight_kg: float) -> None:
    settings = load_settings()
    settings.total_weight_kg = total_weight_kg
    save_settings(settings)


def save_option(name: str, value) -> None:
    settings = load_settings()
    setattr(settings, name, value)
    save_settings(settings)
