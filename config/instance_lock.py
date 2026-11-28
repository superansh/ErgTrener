"""
Enkel låsefil i den delte datamappen som advarer hvis appen allerede er
åpen på en annen Mac (to maskiner skal ikke skrive til samme database
samtidig - iCloud er ikke laget for det). Låsen oppdateres jevnlig
("hjerteslag"); er den eldre enn STALE_S regnes den som foreldet (f.eks.
etter krasj), og gir ingen advarsel.

Dette er en advarsel, ikke en hard sperre - brukeren kan velge å fortsette.
"""
import json
import os
import socket
import sys
import time
from typing import Optional

LOCK_NAME = "ergtrener.lock"
STALE_S = 180
HEARTBEAT_S = 30


def _lock_path(data_dir: str) -> str:
    return os.path.join(data_dir, LOCK_NAME)


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        # os.kill(pid, 0) betyr "send Ctrl+C" på Windows - spør heller
        # Windows om prosessen finnes og fortsatt kjører.
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def check_other_instance(data_dir: str) -> Optional[str]:
    """Returnerer maskinnavn hvis en annen instans ser ut til å være aktiv."""
    path = _lock_path(data_dir)
    try:
        age = time.time() - os.path.getmtime(path)
        with open(path, "r", encoding="utf-8") as f:
            info = json.load(f)
    except Exception:
        return None

    host = info.get("host", "ukjent maskin")
    pid = info.get("pid")
    if host == socket.gethostname():
        if pid == os.getpid():
            return None
        return host if isinstance(pid, int) and _pid_alive(pid) else None
    return host if age < STALE_S else None


def acquire(data_dir: str) -> None:
    try:
        with open(_lock_path(data_dir), "w", encoding="utf-8") as f:
            json.dump({"host": socket.gethostname(), "pid": os.getpid(), "ts": time.time()}, f)
    except OSError:
        pass


def heartbeat(data_dir: str) -> None:
    acquire(data_dir)


def release(data_dir: str) -> None:
    path = _lock_path(data_dir)
    try:
        with open(path, "r", encoding="utf-8") as f:
            info = json.load(f)
        if info.get("host") == socket.gethostname() and info.get("pid") == os.getpid():
            os.remove(path)
    except Exception:
        pass
