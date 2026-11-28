"""
Ser etter ny versjon av ErgTrener på GitHub (siste Release i GITHUB_REPO).

Versjoner er på formen ÅÅÅÅ.MM.DD med valgfri bokstav (2026.11.27e).
En release merkes med taggen v<versjon>, f.eks. v2026.11.28.

Rene funksjoner her; selve nettkallet og dialogen ligger i ui/update_notifier.py.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass

_VERSION_RE = re.compile(r"^v?(\d{4})\.(\d{1,2})\.(\d{1,2})([a-z]*)$")


def latest_release_url(repo: str) -> str:
    return f"https://api.github.com/repos/{repo}/releases/latest"


def version_key(v: str) -> tuple | None:
    m = _VERSION_RE.match(v.strip())
    if not m:
        return None
    y, mo, d, letters = m.groups()
    return int(y), int(mo), int(d), letters


def is_newer(remote: str, local: str) -> bool:
    r, l = version_key(remote), version_key(local)
    if r is None or l is None:
        return False
    return r > l


@dataclass
class ReleaseInfo:
    version: str
    page_url: str          # release-siden på GitHub
    download_url: str      # riktig fil for denne maskinen, ellers release-siden
    notes: str


def platform_asset_suffix() -> str:
    return "windows.zip" if sys.platform.startswith("win") else "mac.zip"


def parse_release(body: str) -> ReleaseInfo | None:
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "")
    if version_key(tag) is None:
        return None
    page = str(data.get("html_url") or "")
    download = page
    suffix = platform_asset_suffix()
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.endswith(suffix):
            download = str(asset.get("browser_download_url") or page)
            break
    notes = str(data.get("body") or "").strip()
    return ReleaseInfo(tag.lstrip("v"), page, download, notes)
