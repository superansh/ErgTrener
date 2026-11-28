"""
Holder Mac-en våken og appen i full fart mens en økt pågår.

Uten dette kan skjermen/maskinen sovne midt i økta, og macOS' App Nap
kan strupe appens tidtakere når vinduet ligger i bakgrunnen (f.eks. når
økta styres fra mobilen) - da blir opptaket hullete.

Bruker NSProcessInfo (pyobjc følger med bleak på macOS). Finnes ikke
den, brukes kommandoen `caffeinate` som reserve (hindrer søvn, men ikke
App Nap). På Windows brukes SetThreadExecutionState, som hindrer at
PC-en og skjermen sovner. På Linux gjør modulen ingenting.
"""
import logging
import os
import subprocess
import sys

logger = logging.getLogger(__name__)

_activity = None
_process: subprocess.Popen | None = None
_windows_active = False

# SetThreadExecutionState-flagg (winbase.h)
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002

# NSActivityOptions (Foundation/NSProcessInfo.h)
_USER_INITIATED = 0x00FFFFFF | (1 << 20)   # inkl. hindre systemsøvn og App Nap
_IDLE_DISPLAY_SLEEP_DISABLED = 1 << 40
_LATENCY_CRITICAL = 0xFF00000000


def start(reason: str = "Treningsøkt pågår") -> None:
    global _activity, _process, _windows_active
    if sys.platform == "win32":
        if _windows_active:
            return
        try:
            import ctypes
            flags = _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED
            if ctypes.windll.kernel32.SetThreadExecutionState(flags):
                _windows_active = True
                logger.info("Holder PC-en våken under økta (SetThreadExecutionState)")
        except Exception as e:
            logger.warning(f"Kunne ikke hindre søvn under økta: {e}")
        return
    if sys.platform != "darwin" or _activity is not None or _process is not None:
        return
    try:
        from Foundation import NSProcessInfo
        options = _USER_INITIATED | _IDLE_DISPLAY_SLEEP_DISABLED | _LATENCY_CRITICAL
        _activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(options, reason)
        logger.info("Holder Mac-en våken under økta (NSProcessInfo)")
        return
    except Exception as e:
        logger.info(f"NSProcessInfo ikke tilgjengelig ({e}) - prøver caffeinate")
    try:
        # -w: caffeinate avslutter selv hvis appen forsvinner
        _process = subprocess.Popen(["caffeinate", "-d", "-i", "-w", str(os.getpid())])
        logger.info("Holder Mac-en våken under økta (caffeinate)")
    except Exception as e:
        logger.warning(f"Kunne ikke hindre søvn under økta: {e}")


def stop() -> None:
    global _activity, _process, _windows_active
    if _windows_active:
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
        except Exception:
            pass
        _windows_active = False
    if _activity is not None:
        try:
            from Foundation import NSProcessInfo
            NSProcessInfo.processInfo().endActivity_(_activity)
        except Exception:
            pass
        _activity = None
    if _process is not None:
        try:
            _process.terminate()
        except Exception:
            pass
        _process = None
