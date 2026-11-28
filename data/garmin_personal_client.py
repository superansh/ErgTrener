"""
Liten, innebygd klient for Garmins offisielle Personal API.

Garmin har en egen Python-pakke (garmin-connect-personal-api-python), men
den krever Python 3.12+ og er en ekstra installasjon. API-et er enkelt -
bytt nøkkelen mot et token, og gjør GET-kall med det - så appen gjør
de samme kallene selv med `requests` (som allerede er installert via
garminconnect). Endepunktene og token-flyten er hentet fra Garmins
klient (Apache-2.0-lisens): https://github.com/garmin/connect-personal-api-python

Kun lesing. Tokenet caches i programmappa og fornyes en time før det
utløper.
"""
import base64
import hashlib
import json
import logging
import os
import time
from datetime import date
from typing import Any, Optional

import requests

from config.app_paths import get_app_dir

logger = logging.getLogger(__name__)

BASE_URL = os.environ.get("GARMIN_PERSONAL_API_BASE_URL", "https://personal.connectapi.garmin.com").rstrip("/")
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
TOKEN_CACHE_PATH = os.path.join(get_app_dir(), "garmin_personal_token.json")
_REFRESH_WINDOW_S = 60 * 60
_TIMEOUT_S = 30


class GarminApiError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


def _iso(value) -> str:
    return value.isoformat() if isinstance(value, date) else str(value)


def _jwt_exp(token: str) -> float:
    try:
        payload = token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(data["exp"])
    except Exception:
        return time.time() + 3600  # ukjent format - bruk det i én time


def _explain(status: int, text: str) -> str:
    if status in (401, 403):
        return (f"Garmin avviste nøkkelen (HTTP {status}). Sjekk at hele nøkkelen er limt inn, "
                "at den ikke har utløpt, og at du godtok vilkårene da du laget den.")
    if status == 429:
        return "Garmin sier at det er gjort for mange kall (HTTP 429). Vent litt og prøv igjen."
    if status == 400:
        return f"Garmin avviste forespørselen (HTTP 400): {text[:200]}"
    return f"Feil fra Garmin (HTTP {status}): {text[:200]}"


def obtain_token(api_key: str, force_refresh: bool = False) -> str:
    key = api_key.strip()
    if not key:
        raise GarminApiError("Ingen nøkkel lagt inn.")
    fingerprint = hashlib.sha256(f"{BASE_URL}\0{key}".encode()).hexdigest()
    if not force_refresh and os.path.exists(TOKEN_CACHE_PATH):
        try:
            with open(TOKEN_CACHE_PATH, encoding="utf-8") as f:
                cache = json.load(f)
            if cache.get("fingerprint") == fingerprint and cache["expires_at"] - time.time() > _REFRESH_WINDOW_S:
                return cache["access_token"]
        except Exception:
            pass
    try:
        response = requests.post(
            BASE_URL + TOKEN_PATH,
            headers={"Accept": "*/*", "Authorization": f"ApiKey {key}"},
            timeout=_TIMEOUT_S,
        )
    except requests.RequestException as e:
        raise GarminApiError(f"Fikk ikke kontakt med Garmin: {e}")
    if not response.ok:
        raise GarminApiError(_explain(response.status_code, response.text), response.status_code)
    token = response.text.strip()
    try:
        fd = os.open(TOKEN_CACHE_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"fingerprint": fingerprint, "access_token": token, "expires_at": _jwt_exp(token)}, f)
    except OSError:
        logger.warning("Kunne ikke lagre Garmin-token i cache")
    return token


class PersonalApiClient:
    """Samme metodenavn som Garmins egen klient, for de endepunktene appen bruker."""

    def __init__(self, api_key: str):
        self._api_key = api_key
        self._session = requests.Session()
        self._token = obtain_token(api_key)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._session.close()

    def get(self, path: str, params: Optional[dict] = None, _retried: bool = False) -> Any:
        try:
            response = self._session.get(
                BASE_URL + path,
                headers={"Accept": "application/json", "Authorization": f"Bearer {self._token}"},
                params=params, timeout=_TIMEOUT_S,
            )
        except requests.RequestException as e:
            raise GarminApiError(f"Fikk ikke kontakt med Garmin: {e}")
        if response.status_code == 401 and not _retried:
            # Tokenet kan være trukket tilbake før tiden - hent et nytt én gang
            self._token = obtain_token(self._api_key, force_refresh=True)
            return self.get(path, params, _retried=True)
        if not response.ok:
            raise GarminApiError(_explain(response.status_code, response.text), response.status_code)
        return response.json() if response.content else None

    def get_user_profile_settings(self):
        return self.get("/userprofile-service/userprofile/settings")

    def get_daily_hrv_summaries(self, start, end):
        return self.get(f"/hrv-service/hrv/daily/{_iso(start)}/{_iso(end)}")

    def get_daily_sleep_summaries(self, start, end):
        return self.get("/sleep-service/sleep/dailySleepSummariesByDate",
                        params={"startDate": _iso(start), "endDate": _iso(end)})

    def get_daily_summaries(self, start, end):
        return self.get("/usersummary-service/v2/dailysummaries",
                        params={"startDate": _iso(start), "endDate": _iso(end)})

    def search_activities(self, *, start: int = 0, limit: int = 20, start_date=None, end_date=None):
        params: dict = {"start": start, "limit": limit}
        if start_date is not None:
            params["startDate"] = _iso(start_date)
        if end_date is not None:
            params["endDate"] = _iso(end_date)
        return self.get("/activitylist-service/activities/search/activities", params=params)

    def get_heart_rate_zones(self):
        return self.get("/biometric-service/heartRateZones/v2")
