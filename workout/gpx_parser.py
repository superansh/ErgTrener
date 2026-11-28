"""
Parser .gpx-filer (GPS-spor) til en Route som gir helning og høyde ved
en gitt distanse langs løypa - det rute-motoren trenger for å style
traineren i sanntid.

GPX-formatet er XML med <trk><trkseg><trkpt lat=".." lon="..">
<ele>høyde</ele></trkpt>...</trkseg></trk>. Bruker wildcard-namespace-
oppslag ({*}tag) siden ulike GPX-eksportører (Strava, Garmin, Komoot)
bruker litt ulike navnerom-URI-er for ellers identisk struktur.
"""
import math
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET


@dataclass
class RoutePoint:
    distance_m: float
    elevation_m: float
    lat: float
    lon: float


@dataclass
class Route:
    name: str
    points: list[RoutePoint]
    # Økes når høydene endres (f.eks. broer rettet), så 3D-siden laster på nytt
    revision: int = 0
    # Strekk (fra_m, til_m) der høyden er rettet for bro/tunnel
    flat_spans: list = field(default_factory=list)

    @property
    def total_distance_m(self) -> float:
        return self.points[-1].distance_m if self.points else 0.0

    @property
    def total_elevation_gain_m(self) -> float:
        """Høydemeter med 5 m terskel (hysterese): små opp-og-ned fra støy
        i høydedata telles ikke, slik Garmin/Strava/BRouter også gjør."""
        if not self.points:
            return 0.0
        threshold = 5.0
        gain = 0.0
        anchor = self.points[0].elevation_m
        for p in self.points[1:]:
            e = p.elevation_m
            if e > anchor + threshold:
                gain += e - anchor
                anchor = e
            elif e < anchor - threshold:
                anchor = e
        return gain

    def _bracket(self, distance_m: float) -> tuple[RoutePoint, RoutePoint]:
        """Finner de to punktene som omslutter gitt distanse langs løypa
        (binærsøk - planlagte løyper kan ha flere tusen punkter)."""
        distance_m = max(0.0, min(distance_m, self.total_distance_m))
        if len(self.points) < 2:
            return self.points[0], self.points[0]
        lo, hi = 0, len(self.points) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.points[mid].distance_m <= distance_m:
                lo = mid
            else:
                hi = mid
        return self.points[lo], self.points[hi]

    def heading_at_distance(self, distance_m: float, look_m: float = 15.0) -> float:
        """Kompasskurs (grader, 0 = nord) i kjøreretningen."""
        if len(self.points) < 2:
            return 0.0
        d0 = max(0.0, min(distance_m, self.total_distance_m - look_m))
        lat1, lon1 = self.position_at_distance(d0)
        lat2, lon2 = self.position_at_distance(d0 + look_m)
        dlon = math.radians(lon2 - lon1)
        y = math.sin(dlon) * math.cos(math.radians(lat2))
        x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2))
             - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(dlon))
        return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0

    def elevation_at_distance(self, distance_m: float) -> float:
        if not self.points:
            return 0.0
        distance_m = max(0.0, min(distance_m, self.total_distance_m))
        prev, cur = self._bracket(distance_m)
        if cur.distance_m == prev.distance_m:
            return prev.elevation_m
        ratio = (distance_m - prev.distance_m) / (cur.distance_m - prev.distance_m)
        return prev.elevation_m + (cur.elevation_m - prev.elevation_m) * ratio

    def position_at_distance(self, distance_m: float) -> tuple[float, float]:
        if not self.points:
            return 0.0, 0.0
        distance_m = max(0.0, min(distance_m, self.total_distance_m))
        prev, cur = self._bracket(distance_m)
        if cur.distance_m == prev.distance_m:
            return prev.lat, prev.lon
        ratio = (distance_m - prev.distance_m) / (cur.distance_m - prev.distance_m)
        return (
            prev.lat + (cur.lat - prev.lat) * ratio,
            prev.lon + (cur.lon - prev.lon) * ratio,
        )

    def grade_at_distance(self, distance_m: float, smoothing_m: float = 50.0) -> float:
        """Helning i prosent, glattet over et vindu (rå GPS-høyde er støyete
        punkt-til-punkt - uten glatting hopper motstanden urealistisk mye)."""
        if not self.points or len(self.points) < 2:
            return 0.0
        half = smoothing_m / 2
        d_before = max(0.0, distance_m - half)
        d_after = min(self.total_distance_m, distance_m + half)
        if d_after == d_before:
            return 0.0
        ele_before = self.elevation_at_distance(d_before)
        ele_after = self.elevation_at_distance(d_after)
        return ((ele_after - ele_before) / (d_after - d_before)) * 100.0


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def parse_gpx_file(path: str) -> Route:
    tree = ET.parse(path)
    root = tree.getroot()

    name_el = root.find(".//{*}trk/{*}name")
    name = name_el.text.strip() if name_el is not None and name_el.text else "Ukjent løype"

    raw_points = []
    for trkpt in root.findall(".//{*}trkpt"):
        lat = float(trkpt.get("lat"))
        lon = float(trkpt.get("lon"))
        ele_el = trkpt.find("{*}ele")
        elevation = float(ele_el.text) if ele_el is not None and ele_el.text else 0.0
        raw_points.append((lat, lon, elevation))

    if len(raw_points) < 2:
        raise ValueError("Fant for få punkter i GPX-filen (trenger minst 2 trkpt)")

    return route_from_points(name, raw_points)


def route_from_points(name: str, raw_points: list[tuple[float, float, float]]) -> Route:
    """Bygger en Route fra (lat, lon, høyde)-punkter og regner ut
    akkumulert distanse. Brukes både av GPX-lesing og løypeplanleggeren."""
    if len(raw_points) < 2:
        raise ValueError("Løypa trenger minst 2 punkter")

    points: list[RoutePoint] = []
    cumulative_distance = 0.0
    prev_lat, prev_lon, prev_ele = raw_points[0]
    points.append(RoutePoint(0.0, prev_ele, prev_lat, prev_lon))

    for lat, lon, ele in raw_points[1:]:
        cumulative_distance += _haversine_m(prev_lat, prev_lon, lat, lon)
        points.append(RoutePoint(cumulative_distance, ele, lat, lon))
        prev_lat, prev_lon = lat, lon

    return Route(name=name, points=points)
