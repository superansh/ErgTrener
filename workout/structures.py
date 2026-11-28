"""
Retter høyden på broer og tunneler i en løype.

Høydedata fra terrengmodeller (BRouter, Komoot, Kartverket DTM) beskriver
bakken, ikke veien. På en bro får man derfor høyden til elva eller dalen
under, og løypa "går ned i elva og opp igjen". I en tunnel får man høyden
til fjellet over. Her henter vi broer og tunneler fra OpenStreetMap
(Overpass API), finner hvor løypa går på dem, og erstatter høyden der med
en rett linje mellom de to endene.

Det rene regnearbeidet (parse_overpass, flatten_structures) har ingen
nettverk eller Qt, så det kan testes for seg.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

MATCH_TOLERANCE_M = 8.0     # maks avstand fra løypepunkt til broens midtlinje
MAX_ANGLE_DEG = 35.0        # løypa må gå langs broen, ikke under den
JOIN_GAP_M = 30.0           # punkter på samme bro med mindre hull slås sammen
ANCHOR_PAD_M = 20.0         # høyden tas minst så langt før/etter broen
# Terrengmodellene som brukes nord for 60° har ~30-90 m oppløsning, så
# "dumpen" under en bro smøres utover på hver side. Vi leter derfor etter
# det høyeste punktet (laveste for tunnel) inntil så langt ut fra enden.
SHOULDER_M = 90.0
MIN_LENGTH_M = 5.0
MAX_LENGTH_M = 6000.0       # lengre enn dette er nok feiltolkning


@dataclass
class Structure:
    kind: str                           # "bridge" eller "tunnel"
    coords: list[tuple[float, float]]   # (lat, lon)


def overpass_query(bbox: tuple[float, float, float, float]) -> str:
    """bbox = (sør, vest, nord, øst)."""
    s, w, n, e = bbox
    b = f"({s:.4f},{w:.4f},{n:.4f},{e:.4f})"
    return (
        "[out:json][timeout:60];("
        f'way[highway][bridge][bridge!="no"]{b};'
        f'way[highway][tunnel~"^(yes|building_passage)$"]{b};'
        ");out tags geom;"
    )


def route_bbox(points: list[tuple[float, float]], pad_deg: float = 0.002,
               snap_deg: float = 0.02) -> tuple[float, float, float, float]:
    """Rammen rundt løypa, rundet utover til et rutenett så nesten like
    løyper deler samme svar i hurtigbufferen."""
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    s = math.floor((min(lats) - pad_deg) / snap_deg) * snap_deg
    w = math.floor((min(lons) - pad_deg) / snap_deg) * snap_deg
    n = math.ceil((max(lats) + pad_deg) / snap_deg) * snap_deg
    e = math.ceil((max(lons) + pad_deg) / snap_deg) * snap_deg
    return round(s, 4), round(w, 4), round(n, 4), round(e, 4)


def parse_overpass(body: str) -> list[Structure]:
    data = json.loads(body)
    out: list[Structure] = []
    for el in data.get("elements", []):
        if el.get("type") != "way":
            continue
        geom = el.get("geometry") or []
        coords = [(g["lat"], g["lon"]) for g in geom if "lat" in g and "lon" in g]
        if len(coords) < 2:
            continue
        tags = el.get("tags") or {}
        kind = "bridge" if tags.get("bridge", "no") != "no" else "tunnel"
        out.append(Structure(kind, coords))
    return out


class _Projector:
    """Lokale meterkoordinater rundt løypa (godt nok over noen titalls km)."""

    def __init__(self, lat0: float):
        self.kx = 111320.0 * math.cos(math.radians(lat0))
        self.ky = 110540.0

    def __call__(self, lat: float, lon: float) -> tuple[float, float]:
        return lon * self.kx, lat * self.ky


def _seg_dist(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(px - qx, py - qy)


def _line_angle(dx: float, dy: float) -> float:
    """Retning uten fortegn (0-180), så en bro tegnet "baklengs" også passer."""
    return math.degrees(math.atan2(dy, dx)) % 180.0


def _angle_diff(a: float, b: float) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def flatten_structures(
    points: list[tuple[float, float, float, float]],
    structures: list[Structure],
) -> tuple[list[float], list[tuple[str, float, float, float, float]]]:
    """points = (lat, lon, høyde, distanse_m). Returnerer nye høyder og en
    liste over rettede strekk (type, bro_fra_m, bro_til_m, rettet_fra_m, rettet_til_m)."""
    elev = [p[2] for p in points]
    if len(points) < 3 or not structures:
        return elev, []

    proj = _Projector(points[0][0])
    xy = [proj(p[0], p[1]) for p in points]
    dist = [p[3] for p in points]

    # Rutenett over brosegmentene for raske oppslag
    cell = 50.0
    grid: dict[tuple[int, int], list[tuple[int, float, float, float, float, float]]] = {}
    for si, st in enumerate(structures):
        sxy = [proj(lat, lon) for lat, lon in st.coords]
        for (ax, ay), (bx, by) in zip(sxy, sxy[1:]):
            ang = _line_angle(bx - ax, by - ay)
            x0, x1 = sorted((ax, bx))
            y0, y1 = sorted((ay, by))
            for gx in range(int(math.floor((x0 - MATCH_TOLERANCE_M) / cell)),
                            int(math.floor((x1 + MATCH_TOLERANCE_M) / cell)) + 1):
                for gy in range(int(math.floor((y0 - MATCH_TOLERANCE_M) / cell)),
                                int(math.floor((y1 + MATCH_TOLERANCE_M) / cell)) + 1):
                    grid.setdefault((gx, gy), []).append((si, ax, ay, bx, by, ang))

    # Hvilket byggverk (om noe) står hvert løypepunkt på?
    on: list[int | None] = [None] * len(points)
    for i, (px, py) in enumerate(xy):
        j0, j1 = max(0, i - 1), min(len(xy) - 1, i + 1)
        rdx, rdy = xy[j1][0] - xy[j0][0], xy[j1][1] - xy[j0][1]
        if rdx == 0 and rdy == 0:
            continue
        r_ang = _line_angle(rdx, rdy)
        best = None
        for si, ax, ay, bx, by, ang in grid.get((int(math.floor(px / cell)), int(math.floor(py / cell))), ()):
            d = _seg_dist(px, py, ax, ay, bx, by)
            if d <= MATCH_TOLERANCE_M and _angle_diff(r_ang, ang) <= MAX_ANGLE_DEG:
                if best is None or d < best[0]:
                    best = (d, si)
        if best:
            on[i] = best[1]

    # Sammenhengende strekk på samme type byggverk
    runs: list[tuple[str, int, int]] = []
    i = 0
    n = len(points)
    while i < n:
        if on[i] is None:
            i += 1
            continue
        kind = structures[on[i]].kind
        s = e = i
        k = i + 1
        while k < n and dist[k] - dist[e] <= JOIN_GAP_M:
            if on[k] is not None and structures[on[k]].kind == kind:
                e = k
            k += 1
        runs.append((kind, s, e))
        i = e + 1

    orig = list(elev)

    def ele_at(d: float) -> float:
        d = max(dist[0], min(dist[-1], d))
        lo, hi = 0, n - 1
        while hi - lo > 1:
            m = (lo + hi) // 2
            if dist[m] <= d:
                lo = m
            else:
                hi = m
        span = dist[hi] - dist[lo]
        t = 0.0 if span <= 0 else (d - dist[lo]) / span
        return orig[lo] + (orig[hi] - orig[lo]) * t

    fixed: list[tuple[str, float, float]] = []
    for kind, s, e in runs:
        length = dist[e] - dist[s]
        if length < MIN_LENGTH_M or length > MAX_LENGTH_M:
            continue
        pick = max if kind == "bridge" else min

        def shoulder(lo_d: float, hi_d: float, default_d: float) -> float:
            cands = [default_d] + [dist[k] for k in range(n) if lo_d <= dist[k] <= hi_d]
            return pick(cands, key=lambda d: (ele_at(d), -abs(d - default_d)))

        d0 = shoulder(dist[s] - SHOULDER_M, dist[s] - ANCHOR_PAD_M,
                      max(dist[0], dist[s] - ANCHOR_PAD_M))
        d1 = shoulder(dist[e] + ANCHOR_PAD_M, dist[e] + SHOULDER_M,
                      min(dist[-1], dist[e] + ANCHOR_PAD_M))
        d0, d1 = max(dist[0], d0), min(dist[-1], d1)
        if d1 <= d0:
            continue
        e0, e1 = ele_at(d0), ele_at(d1)
        for k in range(n):
            if d0 < dist[k] < d1:
                elev[k] = e0 + (e1 - e0) * (dist[k] - d0) / (d1 - d0)
        fixed.append((kind, dist[s], dist[e], d0, d1))
    return elev, fixed


def apply_to_route(route, structures: list[Structure]) -> list[tuple[str, float, float]]:
    """Retter høydene i en gpx_parser.Route på stedet. Returnerer rettede strekk."""
    pts = [(p.lat, p.lon, p.elevation_m, p.distance_m) for p in route.points]
    elev, fixed = flatten_structures(pts, structures)
    if fixed:
        for p, e in zip(route.points, elev):
            p.elevation_m = e
    # 3D-siden holder kameraet på denne høyden i stedet for terrenget
    route.flat_spans = [(f[3], f[4]) for f in fixed]
    return fixed


def describe(fixed: list[tuple[str, float, float]]) -> str:
    b = sum(1 for k, *_ in fixed if k == "bridge")
    t = sum(1 for k, *_ in fixed if k == "tunnel")
    parts = []
    if b:
        parts.append(f"{b} bro" + ("er" if b != 1 else ""))
    if t:
        parts.append(f"{t} tunnel" + ("er" if t != 1 else ""))
    return " og ".join(parts)
