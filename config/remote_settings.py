"""
Innstillinger for mobilstyring (webserver på lokalnettet). Lagres LOKALT
per maskin (remote_settings.json i lokal mappe) - port/PIN/godkjente
telefoner gjelder bare den Mac-en serveren kjører på.
"""
import json
import os
import secrets
from dataclasses import dataclass, field, asdict

from config.app_paths import get_local_dir

CONFIG_PATH = os.path.join(get_local_dir(), "remote_settings.json")
DEFAULT_PORT = 8765
MAX_TOKENS = 10


@dataclass
class RemoteSettings:
    enabled: bool = True
    port: int = DEFAULT_PORT
    pin: str = ""
    tokens: list = field(default_factory=list)  # godkjente telefoner (cookie-tokens)


def _new_pin() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def load_settings() -> RemoteSettings:
    settings = RemoteSettings()
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        settings = RemoteSettings(
            enabled=bool(data.get("enabled", True)),
            port=int(data.get("port", DEFAULT_PORT)),
            pin=str(data.get("pin", "")),
            tokens=list(data.get("tokens", [])),
        )
    except Exception:
        pass
    if not settings.pin:
        settings.pin = _new_pin()
        save_settings(settings)
    return settings


def save_settings(settings: RemoteSettings) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(asdict(settings), f, indent=2)


def regenerate_pin() -> RemoteSettings:
    """Ny PIN - logger samtidig ut alle tidligere godkjente telefoner."""
    settings = load_settings()
    settings.pin = _new_pin()
    settings.tokens = []
    save_settings(settings)
    return settings


def add_token() -> str:
    settings = load_settings()
    token = secrets.token_urlsafe(32)
    settings.tokens = (settings.tokens + [token])[-MAX_TOKENS:]
    save_settings(settings)
    return token
