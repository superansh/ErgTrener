"""
Henter broer og tunneler langs en løype fra OpenStreetMap (Overpass API)
i bakgrunnen, med hurtigbuffer på disk så samme område bare spørres én gang.
Selve rettingen av høyden skjer i workout/structures.py.
"""
import logging
import os
import time
from urllib.parse import urlencode
from typing import Callable, Optional

from PyQt6.QtCore import QByteArray, QObject
from PyQt6.QtNetwork import QNetworkReply, QNetworkRequest

from config import app_paths
from ui.tile_map import _network, network_request
from workout import structures as S

logger = logging.getLogger(__name__)

CACHE_DAYS = 90
MAX_SPAN_DEG = 1.2  # større områder enn dette spørres ikke (for tungt for Overpass)


def _cache_dir() -> str:
    return os.path.join(app_paths.get_local_dir(), "broer")


class StructureFetcher(QObject):
    """fetch(points, callback): callback(list[Structure] | None) kalles én
    gang - None betyr at vi ikke fikk svar (løypa brukes da som den er)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._reply: Optional[QNetworkReply] = None

    def abort(self):
        if self._reply is not None:
            reply, self._reply = self._reply, None
            reply.abort()

    def fetch(self, points: list[tuple[float, float]],
              callback: Callable[[Optional[list[S.Structure]]], None]):
        self.abort()
        if len(points) < 2:
            callback(None)
            return
        bbox = S.route_bbox(points)
        if bbox[2] - bbox[0] > MAX_SPAN_DEG or bbox[3] - bbox[1] > MAX_SPAN_DEG * 2:
            logger.info("Broer/tunneler: løypa dekker for stort område, hopper over")
            callback(None)
            return

        path = os.path.join(_cache_dir(), "{:.4f}_{:.4f}_{:.4f}_{:.4f}.json".format(*bbox))
        try:
            if os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_DAYS * 86400:
                with open(path, encoding="utf-8") as f:
                    callback(S.parse_overpass(f.read()))
                return
        except (OSError, ValueError):
            logger.warning("Ugyldig hurtigbuffer for broer - henter på nytt")

        req: QNetworkRequest = network_request(S.OVERPASS_URL)
        req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader,
                      "application/x-www-form-urlencoded")
        req.setTransferTimeout(90000)
        body = urlencode({"data": S.overpass_query(bbox)}).encode("ascii")
        reply = _network().post(req, QByteArray(body))
        self._reply = reply
        reply.finished.connect(lambda r=reply: self._on_reply(r, path, callback))

    def _on_reply(self, reply: QNetworkReply, path: str, callback):
        try:
            if reply is not self._reply:
                return  # avbrutt eller erstattet
            self._reply = None
            if reply.error() != QNetworkReply.NetworkError.NoError:
                logger.warning(f"Broer/tunneler: Overpass svarte ikke ({reply.errorString()})")
                callback(None)
                return
            text = bytes(reply.readAll()).decode("utf-8", "replace")
            try:
                structures = S.parse_overpass(text)
            except ValueError:
                logger.warning("Broer/tunneler: uleselig svar fra Overpass")
                callback(None)
                return
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, path)
            except OSError:
                pass
            callback(structures)
        finally:
            reply.deleteLater()
