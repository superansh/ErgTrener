"""
Sammenligning med forrige gang samme økt ble kjørt. Rene funksjoner (ingen
database eller Qt), slik at de kan testes direkte.

«Samme økt» = samme navn (session_name) og samme type (session_type,
strukturert/gpx). Forrige gang = nyeste slike økt FØR den gjeldende.
"""
from datetime import datetime
from typing import Optional


def _when(record) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(record.timestamp).astimezone()
    except (TypeError, ValueError):
        return None


def find_previous_same(sessions, current):
    """Forrige økt med samme navn og type som current, eller None.
    sessions er SessionHistoryRecord-lignende objekter (rekkefølgen er
    likegyldig)."""
    if current is None:
        return None
    now = _when(current)
    best, best_when = None, None
    for s in sessions:
        if s.id == current.id:
            continue
        if s.session_name != current.session_name or s.session_type != current.session_type:
            continue
        when = _when(s)
        if when is None or (now is not None and when >= now):
            continue
        if best_when is None or when > best_when:
            best, best_when = s, when
    return best


def _fields(record, label_power: bool) -> dict:
    out = {}
    if record.avg_power_w:
        out["power"] = f"{record.avg_power_w:.0f} W" + (" snitt" if label_power else "")
    if record.avg_heart_rate:
        out["hr"] = f"{record.avg_heart_rate:.0f} bpm"
    return out


def comparison_text(previous, current) -> str:
    """«Forrige gang (12.11): 238 W snitt · 148 bpm → i dag 245 W · 145 bpm».
    Bare felt som finnes for begge øktene tas med. Tom streng uten
    sammenlignbare tall."""
    if previous is None or current is None:
        return ""
    prev, cur = _fields(previous, True), _fields(current, False)
    keys = [k for k in ("power", "hr") if k in prev and k in cur]
    if not keys:
        return ""
    when = _when(previous)
    date_text = f" ({when.day:02d}.{when.month:02d})" if when else ""
    left = " · ".join(prev[k] for k in keys)
    right = " · ".join(cur[k] for k in keys)
    return f"Forrige gang{date_text}: {left} → i dag {right}"
