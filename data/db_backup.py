"""
Sikkerhetskopi av library.db (bibliotek, planer, historikk). Tas ved
oppstart, høyst én per dag, og de siste KEEP beholdes. Kopiene ligger i
den LOKALE mappen (ikke i iCloud), slik at en synkroniseringsfeil ikke
kan ødelegge både databasen og kopien.

Bruker SQLites egen backup-funksjon, som gir en konsistent kopi også om
databasen skulle være i bruk.
"""
import logging
import os
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger(__name__)

KEEP = 10
BACKUP_DIR_NAME = "backup"


def backup_database(db_path: str, local_dir: str) -> str | None:
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return None
    backup_dir = os.path.join(local_dir, BACKUP_DIR_NAME)
    dest = os.path.join(backup_dir, f"library_{time.strftime('%Y-%m-%d')}.db")
    if os.path.exists(dest):
        return None
    tmp = dest + ".tmp"
    try:
        os.makedirs(backup_dir, exist_ok=True)
        src = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                logger.error("library.db består ikke integritetssjekken - tar IKKE ny kopi. "
                             f"Eldre kopier ligger i {backup_dir}")
                return None
            out = sqlite3.connect(tmp)
            try:
                src.backup(out)
            finally:
                out.close()
        finally:
            src.close()
        os.replace(tmp, dest)
    except Exception as e:
        logger.warning(f"Kunne ikke ta sikkerhetskopi av databasen: {e}")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return None

    old = sorted(n for n in os.listdir(backup_dir) if n.startswith("library_") and n.endswith(".db"))
    for name in old[:-KEEP]:
        try:
            os.remove(os.path.join(backup_dir, name))
        except OSError:
            pass
    logger.info(f"Sikkerhetskopi av databasen: {dest}")
    return dest
