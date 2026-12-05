"""
Lager GPX-løyper fra punkter på kartet ved hjelp av åpne tjenester:

* BRouter (brouter.de) - sykkelruting på OpenStreetMap-veinettet. Svaret
  har høyde (fra SRTM) i hvert punkt, så helningen kan simuleres direkte.
* Nominatim (OpenStreetMap) - stedssøk ("Gråkallen", "Torvet").

Modulen bygger bare URL-er og tolker svar. Selve nettverkskallene gjøres
av Qt (QNetworkAccessManager) i dialogen, slik at de virker trygt inne i
modale dialoger. Dermed kan alt her testes uten nett.
"""
import json
import os
import re
from dataclasses import dataclass
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from version import VERSION
from workout.gpx_parser import Route, route_from_points

USER_AGENT = f"ErgTrener/{VERSION} (innendors sykkeltrener)"

BROUTER_URL = "https://brouter.de/brouter"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# (visningsnavn, BRouter-profil)
PROFILES = [
    ("Landevei", "fastbike"),
    ("Tursykkel / sykkelvei", "trekking"),
    ("Grus", "gravel"),
]

MAX_WAYPOINTS = 40


@dataclass(frozen=True)
class Waypoint:
    lat: float
    lon: float
    name: str = ""


@dataclass(frozen=True)
class PresetRide:
    name: str
    description: str
    waypoints: tuple[Waypoint, ...]
    profile: str = "fastbike"


_TORVET = Waypoint(63.43037, 10.39532, "Torvet")

PRESETS: tuple[PresetRide, ...] = (
    PresetRide(
        "Torvet – Skistua", "Bakkeklatring opp til Bymarka, ca. 8,5 km og 425 hm",
        (_TORVET, Waypoint(63.41791, 10.26199, "Skistua")),
    ),
    PresetRide(
        "Torvet – Lian via Ila", "Kort og bratt opp Byåsen, ca. 7,5 km og 250 hm",
        (_TORVET, Waypoint(63.43037, 10.37194, "Ila"), Waypoint(63.40298, 10.31271, "Lian")),
    ),
    PresetRide(
        "Lade-runden", "Flatt rundt Lade og Ringve, ca. 8,7 km",
        (_TORVET, Waypoint(63.44714, 10.44068, "Lade gård"),
         Waypoint(63.44743, 10.45405, "Ringve"), _TORVET),
    ),
    PresetRide(
        "Langs fjorden til Stjørdal", "Via Vikhammer og Hommelvik, ca. 35 km og 310 hm",
        (_TORVET, Waypoint(63.43708, 10.62712, "Vikhammer"),
         Waypoint(63.41140, 10.79581, "Hommelvik"), Waypoint(63.47143, 10.91389, "Stjørdal")),
    ),
    PresetRide(
        "Klæbu-runden", "Via Tiller til Klæbu og tilbake, ca. 40 km og 340 hm",
        (_TORVET, Waypoint(63.35420, 10.38071, "Tiller"),
         Waypoint(63.30024, 10.48472, "Klæbu"), _TORVET),
    ),
    PresetRide(
        "Byneset-runden",
        "Trondheim Triatlon-løypa: Ila – Flakk – ytre Byneset – Spongdal og tilbake, ca. 48 km og 480 hm",
        # Punkter tatt fra sykkeldelen av Trondheim Triatlon, slik at BRouter
        # følger Bynesveien og ikke tar snarveien opp Steinberget (14-17 %).
        (Waypoint(63.43718, 10.34953, "Ila"), Waypoint(63.45327, 10.22837, "Flakk"),
         Waypoint(63.42416, 10.14317, "Byneset"), Waypoint(63.40647, 10.07815, "Ytre Byneset"),
         Waypoint(63.37998, 10.07431, "Ytre Byneset sør"), Waypoint(63.35408, 10.14044, "Hammervoll"),
         Waypoint(63.35535, 10.16438, "Spongdal"), Waypoint(63.37883, 10.16829, "Byneset nord"),
         Waypoint(63.40592, 10.16177, "Byneset kirke"), Waypoint(63.42192, 10.14760, "Byneset"),
         Waypoint(63.44517, 10.19592, "Flakk"), Waypoint(63.43718, 10.34953, "Ila")),
    ),
)

TRONDHEIM_CENTER = (63.4305, 10.3951)


def with_return_trip(waypoints: list[Waypoint]) -> list[Waypoint]:
    """Legger til samme vei tilbake (A-B-C blir A-B-C-B-A)."""
    if len(waypoints) < 2:
        return list(waypoints)
    return list(waypoints) + list(reversed(waypoints[:-1]))


def brouter_url(waypoints: list[Waypoint], profile: str) -> str:
    if len(waypoints) < 2:
        raise ValueError("Trenger minst to punkter for å lage en løype")
    if len(waypoints) > MAX_WAYPOINTS:
        raise ValueError(f"For mange punkter (maks {MAX_WAYPOINTS})")
    lonlats = "|".join(f"{w.lon:.6f},{w.lat:.6f}" for w in waypoints)
    # lonlats må stå med rå | og , - BRouter godtar ikke prosentkodet skilletegn
    return (f"{BROUTER_URL}?lonlats={lonlats}&profile={profile}"
            f"&alternativeidx=0&format=geojson")


def parse_brouter_geojson(text: str, name: str) -> Route:
    """Gjør BRouter-svaret om til en Route. BRouter svarer med ren tekst
    (ikke JSON) når ruting feiler, f.eks. når et punkt ligger langt fra
    nærmeste vei - den teksten gis videre som feilmelding."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        message = text.strip().splitlines()[0] if text.strip() else "tomt svar"
        if "not mapped" in message or "position not" in message.lower():
            message = "Et av punktene ligger for langt fra nærmeste vei eller sti."
        raise ValueError(f"Fant ingen rute: {message[:200]}")

    try:
        coords = data["features"][0]["geometry"]["coordinates"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("Uventet svar fra rutetjenesten")

    raw: list[tuple[float, float, float]] = []
    last_ele = 0.0
    for c in coords:
        if len(c) < 2:
            continue
        lon, lat = float(c[0]), float(c[1])
        if len(c) >= 3 and c[2] is not None:
            last_ele = float(c[2])
        if raw and abs(raw[-1][0] - lat) < 1e-7 and abs(raw[-1][1] - lon) < 1e-7:
            continue  # BRouter gjentar punktet der to etapper møtes
        raw.append((lat, lon, last_ele))
    return route_from_points(name, raw)


def nominatim_url(query: str, near: tuple[float, float] | None = None) -> str:
    params = {"q": query, "format": "json", "limit": "8", "accept-language": "no"}
    if near:
        lat, lon = near
        # Foretrekk treff i nærheten av kartutsnittet, men tillat andre
        params["viewbox"] = f"{lon - 0.6:.4f},{lat + 0.3:.4f},{lon + 0.6:.4f},{lat - 0.3:.4f}"
    return f"{NOMINATIM_URL}?{urlencode(params)}"


def parse_nominatim(text: str) -> list[Waypoint]:
    data = json.loads(text)
    results = []
    for item in data if isinstance(data, list) else []:
        try:
            label = item.get("display_name", "")
            parts = [p.strip() for p in label.split(",")]
            short = ", ".join(parts[:3])
            results.append(Waypoint(float(item["lat"]), float(item["lon"]), short))
        except (KeyError, ValueError, TypeError):
            continue
    return results


def route_to_gpx(route: Route) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1" creator="ErgTrener" xmlns="http://www.topografix.com/GPX/1/1">',
        f"  <trk><name>{escape(route.name)}</name><trkseg>",
    ]
    for p in route.points:
        lines.append(
            f'    <trkpt lat="{p.lat:.6f}" lon="{p.lon:.6f}"><ele>{p.elevation_m:.1f}</ele></trkpt>'
        )
    lines.append("  </trkseg></trk>")
    lines.append("</gpx>")
    return "\n".join(lines) + "\n"


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\n\r\t]+', " ", name).strip().strip(".")
    return (cleaned or "Løype")[:80]


def save_route_gpx(route: Route, folder: str) -> str:
    """Lagrer løypa som .gpx (atomisk), og velger et ledig filnavn."""
    os.makedirs(folder, exist_ok=True)
    base = safe_filename(route.name)
    path = os.path.join(folder, f"{base}.gpx")
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({n}).gpx")
        n += 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(route_to_gpx(route))
    os.replace(tmp, path)
    return path
