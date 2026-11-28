"""
Lagrer sist tilkoblede trainer og pulsbelte lokalt (BLE-adresse + navn),
slik at appen kan koble til automatisk neste gang uten manuelt søk.

Lagres som JSON ved siden av main.py, uavhengig av arbeidsmappe.
"""
import json
import os
from dataclasses import dataclass, asdict
from typing import Optional

from config.app_paths import get_local_dir

CONFIG_PATH = os.path.join(get_local_dir(), "device_profile.json")


@dataclass
class SavedDevice:
    address: str
    name: str


@dataclass
class DeviceProfile:
    trainer: Optional[SavedDevice] = None
    hr_belt: Optional[SavedDevice] = None


def load_profile() -> DeviceProfile:
    if not os.path.exists(CONFIG_PATH):
        return DeviceProfile()
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        trainer = SavedDevice(**data["trainer"]) if data.get("trainer") else None
        hr_belt = SavedDevice(**data["hr_belt"]) if data.get("hr_belt") else None
        return DeviceProfile(trainer=trainer, hr_belt=hr_belt)
    except Exception:
        # Korrupt eller ukompatibel fil - bedre å starte tomt enn å krasje appen
        return DeviceProfile()


def _write_profile(profile: DeviceProfile) -> None:
    data = {
        "trainer": asdict(profile.trainer) if profile.trainer else None,
        "hr_belt": asdict(profile.hr_belt) if profile.hr_belt else None,
    }
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def save_trainer(address: str, name: str) -> None:
    profile = load_profile()
    profile.trainer = SavedDevice(address=address, name=name or address)
    _write_profile(profile)


def save_hr_belt(address: str, name: str) -> None:
    profile = load_profile()
    profile.hr_belt = SavedDevice(address=address, name=name or address)
    _write_profile(profile)


def forget_trainer() -> None:
    profile = load_profile()
    profile.trainer = None
    _write_profile(profile)


def forget_hr_belt() -> None:
    profile = load_profile()
    profile.hr_belt = None
    _write_profile(profile)
