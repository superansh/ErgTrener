"""
3D-visning av løypa i nettleseren (http://127.0.0.1:8765/3d på Mac-en,
eller samme adresse som mobilstyringen fra nettbrett/TV med PIN).

Bygget på åpne data og bibliotek:
* MapLibre GL JS - 3D-kart i nettleseren
* Terrarium-høydefliser (AWS Open Data / Mapzen) - terrenget
* Kartverket topo - kartet som legges oppå terrenget
* OpenFreeMap (OpenStreetMap) - bygninger i 3D

Siden henter løypa én gang og deretter avstanden langs løypa hvert
sekund. Posisjonen mellom målingene regnes ut lokalt fra farten, slik at
kameraet glir jevnt i stedet for å hoppe én gang i sekundet.
"""

PAGE_3D_HTML = r"""<!doctype html>
<html lang="no">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>ErgTrener 3D</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.1/dist/maplibre-gl.css">
<script src="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.1/dist/maplibre-gl.js"></script>
<style>
  :root { --panel: rgba(16,20,24,.72); --text: #fff; --muted: #b0bec5; --accent: #ff7043; }
  html, body { margin: 0; height: 100%; background: #10161b; color: var(--text);
    font-family: -apple-system, "Segoe UI", Roboto, sans-serif; overflow: hidden; }
  #map { position: absolute; inset: 0; background: linear-gradient(#7fb8ec, #e4eef6 60%); }
  .panel { position: absolute; background: var(--panel); border-radius: 14px;
    backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); }
  #stats { top: 14px; left: 14px; display: flex; gap: 22px; padding: 12px 18px; }
  #stats2 { top: 14px; right: 14px; display: flex; gap: 22px; padding: 12px 18px; }
  .stat .v { font-size: 34px; font-weight: 700; line-height: 1.05; font-variant-numeric: tabular-nums; }
  .stat .u { font-size: 13px; color: var(--muted); margin-left: 3px; font-weight: 500; }
  .stat .l { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .06em; }
  #bottom { left: 14px; right: 14px; bottom: 14px; padding: 10px 14px 12px; }
  #toprow { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
  #name { font-weight: 600; font-size: 15px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #dist { font-variant-numeric: tabular-nums; color: var(--muted); font-size: 14px; white-space: nowrap; }
  #profile { width: 100%; height: 70px; display: block; margin-top: 6px; }
  #buttons { position: absolute; right: 14px; bottom: 132px; display: flex; flex-direction: column; gap: 8px; }
  button { background: var(--panel); color: #fff; border: 1px solid rgba(255,255,255,.18);
    border-radius: 10px; padding: 9px 12px; font-size: 14px; cursor: pointer; }
  button.on { background: var(--accent); border-color: var(--accent); }
  #msg { top: 50%; left: 50%; transform: translate(-50%,-50%); padding: 18px 24px; font-size: 17px;
    text-align: center; max-width: 80vw; display: none; }
  #riderdot { position: absolute; width: 22px; height: 22px; margin: -14px 0 0 -14px; border-radius: 50%;
    background: #e53935; border: 3px solid #fff; display: none; pointer-events: none;
    box-shadow: 0 0 0 3px rgba(229,57,53,.35), 0 2px 8px rgba(0,0,0,.5); }
  #flash { top: 38%; left: 50%; transform: translate(-50%,-50%); padding: 14px 26px; font-size: 26px;
    font-weight: 700; opacity: 0; transition: opacity .4s; pointer-events: none; }
  #flash.show { opacity: 1; }
  #login { display: none; flex-direction: column; gap: 10px; align-items: center; }
  #login input { font-size: 22px; width: 160px; text-align: center; padding: 6px; border-radius: 8px; border: 0; }
  .other { display: flex; align-items: center; gap: 5px; pointer-events: none; }
  .other .dot { width: 14px; height: 14px; border-radius: 50%; border: 2.5px solid #fff;
    box-shadow: 0 1px 5px rgba(0,0,0,.5); flex: none; }
  .other .tag { background: rgba(16,20,24,.72); color: #fff; font-size: 12px; font-weight: 600;
    padding: 2px 7px; border-radius: 8px; white-space: nowrap; }
  .grade-up { color: #ff8a65; } .grade-down { color: #81d4fa; }
  .maplibregl-ctrl-attrib { font-size: 10px; }
  @media (max-width: 700px) {
    .stat .v { font-size: 24px; } #stats, #stats2 { gap: 12px; padding: 8px 12px; }
    #stats2 { top: 86px; left: 14px; right: auto; }
  }
</style>
</head>
<body>
<div id="map"></div>

<div id="stats" class="panel">
  <div class="stat"><div class="l">Watt</div><div><span class="v" id="power">–</span></div></div>
  <div class="stat"><div class="l">Puls</div><div><span class="v" id="hr">–</span></div></div>
  <div class="stat"><div class="l">Kadens</div><div><span class="v" id="cad">–</span></div></div>
</div>
<div id="stats2" class="panel">
  <div class="stat"><div class="l">Fart</div><div><span class="v" id="speed">–</span><span class="u">km/t</span></div></div>
  <div class="stat"><div class="l">Helning</div><div><span class="v" id="grade">–</span><span class="u">%</span></div></div>
  <div class="stat"><div class="l">Høyde</div><div><span class="v" id="ele">–</span><span class="u">moh</span></div></div>
</div>

<div id="buttons">
  <button id="b-near" title="Lavt kamera tett bak sykkelen - mellom husene">Nær</button>
  <button id="b-chase" class="on" title="Kamera bak sykkelen">Bak</button>
  <button id="b-top" title="Kart rett ovenfra">Ovenfra</button>
  <button id="b-over" title="Hele løypa">Oversikt</button>
  <button id="b-full" title="Fullskjerm">⛶</button>
</div>

<div id="bottom" class="panel">
  <div id="toprow"><div id="name">Laster …</div><div id="dist"></div></div>
  <canvas id="profile"></canvas>
</div>

<div id="riderdot"></div>
<div id="flash" class="panel"></div>
<div id="msg" class="panel">
  <div id="msgtext"></div>
  <form id="login">
    <div>Skriv inn PIN-koden fra ErgTrener (Verktøy → Mobilstyring)</div>
    <input id="pin" inputmode="numeric" autocomplete="off" maxlength="6">
    <button type="submit">Logg inn</button>
  </form>
</div>

<script>
"use strict";
const $ = (id) => document.getElementById(id);

const KARTVERKET = "https://cache.kartverket.no/v1/wmts/1.0.0/topo/default/webmercator/{z}/{y}/{x}.png";
const TERRARIUM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";

const style = {
  version: 8,
  sources: {
    topo: { type: "raster", tiles: [KARTVERKET], tileSize: 256, maxzoom: 18,
            attribution: "© Kartverket" },
    dem: { type: "raster-dem", tiles: [TERRARIUM], tileSize: 256, maxzoom: 15, encoding: "terrarium",
           attribution: "Terreng: Mapzen/AWS Open Data" },
    demhs: { type: "raster-dem", tiles: [TERRARIUM], tileSize: 256, maxzoom: 15, encoding: "terrarium" },
    ofm: { type: "vector", url: "https://tiles.openfreemap.org/planet",
           attribution: "Bygg: OpenFreeMap © OpenStreetMap" },
  },
  layers: [
    { id: "bg", type: "background", paint: { "background-color": "#dfe6da" } },
    { id: "topo", type: "raster", source: "topo", paint: { "raster-fade-duration": 200 } },
    { id: "hs", type: "hillshade", source: "demhs",
      paint: { "hillshade-exaggeration": 0.35, "hillshade-shadow-color": "#3a4a3a" } },
    { id: "bygg", type: "fill-extrusion", source: "ofm", "source-layer": "building", minzoom: 14,
      filter: ["!=", ["get", "hide_3d"], true],
      paint: {
        "fill-extrusion-color": ["interpolate", ["linear"], ["coalesce", ["get", "render_height"], 6],
                                 0, "#e3d6c6", 12, "#d4c3b0", 30, "#bfc6cf", 80, "#a9b4c2"],
        "fill-extrusion-vertical-gradient": true,
        "fill-extrusion-height": ["coalesce", ["get", "render_height"], 6],
        "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
        "fill-extrusion-opacity": 0.88,
      } },
  ],
  terrain: { source: "dem", exaggeration: 1.25 },
  sky: {
    "sky-color": "#7fb8ec", "horizon-color": "#e4eef6", "fog-color": "#e4eef6",
    "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.75,
  },
};

const map = new maplibregl.Map({
  container: "map", style, center: [10.3951, 63.4305], zoom: 12.5, pitch: 60, bearing: 0,
  maxPitch: 85, attributionControl: { compact: true },
});

// ---------- løypa ----------
const R = { id: null, coords: [], dist: [], total: 0, name: "", minE: 0, maxE: 1, flat: [] };

function bracket(d) {
  const a = R.dist; let lo = 0, hi = a.length - 1;
  if (d <= 0) return [0, Math.min(1, hi), 0];
  if (d >= R.total) return [hi - 1, hi, 1];
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (a[m] <= d) lo = m; else hi = m; }
  const span = a[hi] - a[lo];
  return [lo, hi, span > 0 ? (d - a[lo]) / span : 0];
}
function posAt(d) {
  if (!R.coords.length) return null;
  const [i, j, t] = bracket(d), p = R.coords[i], q = R.coords[j];
  return [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, p[2] + (q[2] - p[2]) * t];
}
function bearing(a, b) {
  const r = Math.PI / 180, dl = (b[0] - a[0]) * r;
  const y = Math.sin(dl) * Math.cos(b[1] * r);
  const x = Math.cos(a[1] * r) * Math.sin(b[1] * r) - Math.sin(a[1] * r) * Math.cos(b[1] * r) * Math.cos(dl);
  return (Math.atan2(y, x) / r + 360) % 360;
}
function headingAt(d, back) {
  if (back) return (headingAt(d) + 180) % 360;
  const a = posAt(Math.max(0, Math.min(d, R.total - 60)));
  const b = posAt(Math.max(0, Math.min(d, R.total - 60)) + 60);
  return a && b ? bearing(a, b) : 0;
}
function sliceTo(d) {
  const out = [];
  for (let k = 0; k < R.coords.length && R.dist[k] <= d; k++) out.push(R.coords[k].slice(0, 2));
  const p = posAt(d); if (p) out.push([p[0], p[1]]);
  return out;
}

let mapReady = false;
map.on("load", () => {
  map.addSource("route", { type: "geojson", data: emptyLine() });
  map.addSource("done", { type: "geojson", data: emptyLine() });
  map.addLayer({ id: "route-casing", type: "line", source: "route",
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 4, 17, 14], "line-opacity": 0.85 } });
  map.addLayer({ id: "route-line", type: "line", source: "route",
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": "#1e88e5", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 2.5, 17, 9] } });
  map.addLayer({ id: "done-line", type: "line", source: "done",
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": "#ff7043", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 2.5, 17, 9] } });
  mapReady = true;
  if (R.coords.length) showRoute();
});
function emptyLine() { return { type: "Feature", geometry: { type: "LineString", coordinates: [] } }; }
function line(coords) { return { type: "Feature", geometry: { type: "LineString", coordinates: coords } }; }

const riderEl = document.createElement("div");
riderEl.style.cssText = "width:22px;height:22px;border-radius:50%;background:#e53935;border:3px solid #fff;box-shadow:0 0 0 3px rgba(229,57,53,.35),0 2px 8px rgba(0,0,0,.5)";
const rider = new maplibregl.Marker({ element: riderEl });

function showRoute() {
  if (!mapReady) return;
  map.getSource("route").setData(line(R.coords.map(c => [c[0], c[1]])));
  map.getSource("done").setData(emptyLine());
  const p = posAt(0);
  rider.setLngLat([p[0], p[1]]).addTo(map);
  drawProfileBase();
  S.dispD = 0; S.heading = headingAt(0);
  if (S.mode === "over") overview();
}

async function loadRoute() {
  const r = await api("/api/3d/route");
  if (!r) return;
  if (!r.route) {
    R.id = null; R.coords = []; R.dist = []; R.total = 0;
    $("name").textContent = "Ingen løype lastet";
    $("dist").textContent = "";
    message("Ingen løype er lastet i ErgTrener.<br>Velg Verktøy → «Lag løype på kart» i appen.");
    return;
  }
  updateOthers([]);
  Object.assign(R, { id: r.route.id, coords: r.route.coords, dist: r.route.dist,
                     total: r.route.total_m, name: r.route.name, flat: r.route.flat || [] });
  const es = R.coords.map(c => c[2]);
  R.minE = Math.min(...es); R.maxE = Math.max(...es);
  $("name").textContent = `${R.name} · ${(R.total / 1000).toFixed(1).replace(".", ",")} km · ${r.route.gain_m} hm`;
  message(null);
  showRoute();
}

// ---------- høydeprofil ----------
const cv = $("profile"), ctx = cv.getContext("2d", { willReadFrequently: true });
let profileImg = null;
function drawProfileBase() {
  const dpr = window.devicePixelRatio || 1;
  cv.width = cv.clientWidth * dpr; cv.height = cv.clientHeight * dpr;
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);
  if (!R.coords.length) { profileImg = null; return; }
  const span = Math.max(20, R.maxE - R.minE);
  const X = d => d / R.total * W, Y = e => H - 4 * dpr - (e - R.minE) / span * (H - 10 * dpr);
  ctx.beginPath(); ctx.moveTo(0, H);
  R.coords.forEach((c, k) => ctx.lineTo(X(R.dist[k]), Y(c[2])));
  ctx.lineTo(W, H); ctx.closePath();
  ctx.fillStyle = "rgba(141,110,99,.55)"; ctx.fill();
  profileImg = ctx.getImageData(0, 0, W, H);
  profileImg._X = X; profileImg._Y = Y;
}
function drawProfile(d) {
  if (!profileImg) return;
  const W = cv.width, H = cv.height, dpr = window.devicePixelRatio || 1;
  ctx.putImageData(profileImg, 0, 0);
  const X = profileImg._X, Y = profileImg._Y;
  ctx.save(); ctx.beginPath(); ctx.rect(0, 0, X(d), H); ctx.clip();
  ctx.beginPath(); ctx.moveTo(0, H);
  R.coords.forEach((c, k) => ctx.lineTo(X(R.dist[k]), Y(c[2])));
  ctx.lineTo(W, H); ctx.closePath(); ctx.fillStyle = "rgba(255,112,67,.85)"; ctx.fill();
  ctx.restore();
  const p = posAt(d);
  ctx.beginPath(); ctx.arc(X(d), Y(p[2]), 5 * dpr, 0, Math.PI * 2);
  ctx.fillStyle = "#e53935"; ctx.fill(); ctx.lineWidth = 2 * dpr; ctx.strokeStyle = "#fff"; ctx.stroke();
}
window.addEventListener("resize", () => { drawProfileBase(); });

// ---------- tilstand og kamera ----------
const S = { last: null, lastAt: 0, dispD: 0, heading: 0, mode: "chase", lastDoneUpdate: 0 };
// Kameraene som følger rytteren: zoom, vinkel og hvor høyt rytteren står i bildet
const CAMS = {
  near:  { zoom: 18.6, pitch: 76, top: 0.50 },
  chase: { zoom: 16.8, pitch: 68, top: 0.38 },
};

function setMode(m) {
  S.mode = m;
  for (const [id, mm] of [["b-near", "near"], ["b-chase", "chase"], ["b-top", "top"], ["b-over", "over"]])
    $(id).classList.toggle("on", mm === m);
  if (m !== "free") { try { localStorage.setItem("ergtrener3dMode", m); } catch (e) {} }
  if (!(m in CAMS)) {
    $("riderdot").style.display = "none"; riderEl.style.visibility = "visible";
    map.setCenterClampedToGround(true);
  }
  if (m === "over") overview();
}
function overview() {
  if (!R.coords.length) return;
  const b = new maplibregl.LngLatBounds();
  R.coords.forEach(c => b.extend([c[0], c[1]]));
  // Følgekameraet setter en vedvarende toppmarg - nullstill den først
  map.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });
  map.fitBounds(b, { padding: { top: 120, bottom: 170, left: 60, right: 90 }, pitch: 55,
                     bearing: map.getBearing(), duration: 1500 });
}
function flash(t) {
  const f = $("flash"); f.textContent = t; f.classList.add("show");
  clearTimeout(flash._t); flash._t = setTimeout(() => f.classList.remove("show"), 1800);
}
try { const m = localStorage.getItem("ergtrener3dMode"); if (m && m !== "over" && (m in CAMS || m === "top")) setMode(m); } catch (e) {}
$("b-near").onclick = () => setMode("near");
$("b-chase").onclick = () => setMode("chase");
$("b-top").onclick = () => setMode("top");
$("b-over").onclick = () => setMode("over");
$("b-full").onclick = () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else (document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen)
        ?.call(document.documentElement);
};
// Drar du i kartet, slutter kameraet å følge til du velger en modus igjen
map.on("dragstart", () => { if (S.mode !== "over") setMode("free"); });

// Terrengmodellen kjenner ikke broer: der løypa går på bro eller i tunnel
// holdes kameraet på en rett linje mellom terrenghøyden ved endene.
function flatElevation(d) {
  for (const [a, b] of R.flat) {
    if (d > a && d < b) {
      const pa = posAt(a), pb = posAt(b);
      const ea = map.queryTerrainElevation([pa[0], pa[1]]);
      const eb = map.queryTerrainElevation([pb[0], pb[1]]);
      if (ea === null || eb === null || ea === undefined || eb === undefined) return null;
      return ea + (eb - ea) * (d - a) / (b - a);
    }
  }
  return null;
}

function angleLerp(a, b, t) {
  const diff = ((b - a + 540) % 360) - 180;
  return (a + diff * t + 360) % 360;
}

let prevFrame = performance.now();
function frame(now) {
  const dt = Math.min(0.25, (now - prevFrame) / 1000); prevFrame = now;
  if (R.coords.length && S.last) {
    const moving = S.last.running && !S.last.paused;
    const age = Math.min(3, (now - S.lastAt) / 1000);
    const dir = S.last.reversed ? -1 : 1;
    const pred = Math.max(0, Math.min(R.total, S.last.distance_m + (moving ? dir * S.last.speed_kmh / 3.6 * age : 0)));
    if (Math.abs(pred - S.dispD) > 300) S.dispD = pred;
    else S.dispD += (pred - S.dispD) * Math.min(1, dt * 3);
    const d = S.dispD, p = posAt(d);
    rider.setLngLat([p[0], p[1]]);
    // Nært kamera ser kortere fram, så kursen glattes over kortere strekning
    S.heading = angleLerp(S.heading, headingAt(d, dir < 0), Math.min(1, dt * 1.5));
    const cam = CAMS[S.mode];
    const dot = $("riderdot");
    if (cam) {
      const flatE = flatElevation(d);
      map.setCenterClampedToGround(flatE === null);
      map.jumpTo({ center: [p[0], p[1]], bearing: S.heading, pitch: cam.pitch, zoom: cam.zoom,
                   padding: { top: window.innerHeight * cam.top, bottom: 0, left: 0, right: 0 } });
      if (flatE !== null) map.setCenterElevation(flatE);
      // Rytteren står alltid i kameraets midtpunkt; tegnes der (markøren
      // ville ellers ligge på terrenget under broen)
      const top = window.innerHeight * cam.top;
      dot.style.left = (window.innerWidth / 2) + "px";
      dot.style.top = (top + (window.innerHeight - top) / 2) + "px";
      dot.style.display = "block";
      riderEl.style.visibility = "hidden";
    } else if (S.mode === "top") {
      dot.style.display = "none"; riderEl.style.visibility = "visible";
      map.setCenterClampedToGround(true);
      map.jumpTo({ center: [p[0], p[1]], bearing: 0, pitch: 0, zoom: 15.5,
                   padding: { top: 0, bottom: 0, left: 0, right: 0 } });
    }
    for (const o of Object.values(OTHERS)) {
      const oage = Math.min(3, (now - o.at) / 1000);
      const opred = Math.max(0, Math.min(R.total, o.d + (o.rev ? -1 : 1) * o.speed / 3.6 * oage));
      if (o.disp === null || Math.abs(opred - o.disp) > 300) o.disp = opred;
      else o.disp += (opred - o.disp) * Math.min(1, dt * 3);
      const op = posAt(o.disp);
      if (op) o.marker.setLngLat([op[0], op[1]]);
    }
    if (now - S.lastDoneUpdate > 500) {
      S.lastDoneUpdate = now;
      map.getSource("done")?.setData(line(sliceTo(d)));
      drawProfile(d);
      $("dist").textContent = `${S.last.reversed ? "◀ " : ""}${(d / 1000).toFixed(2).replace(".", ",")} / ${(R.total / 1000).toFixed(2).replace(".", ",")} km`;
    }
  }
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

// ---------- andre ryttere (Sykle sammen) ----------
const OTHERS = {};
function updateOthers(list) {
  const seen = new Set();
  for (const o of (list || [])) {
    const key = o.id || o.name;
    seen.add(key);
    let e = OTHERS[key];
    if (!e) {
      const el = document.createElement("div");
      el.className = "other";
      el.innerHTML = '<div class="dot"></div><div class="tag"></div>';
      const marker = new maplibregl.Marker({ element: el, anchor: "left", offset: [-9, 0] });
      e = OTHERS[key] = { el, marker, disp: null, added: false };
    }
    e.el.querySelector(".dot").style.background = o.color;
    e.el.querySelector(".tag").textContent = (o.leader ? "★ " : "") + o.name;
    e.d = o.distance_m; e.rev = !!o.reversed; e.speed = o.speed_kmh || 0; e.at = performance.now();
    if (!e.added && R.coords.length) {
      const p = posAt(e.d); e.marker.setLngLat([p[0], p[1]]).addTo(map); e.added = true; e.disp = e.d;
    }
  }
  for (const key of Object.keys(OTHERS)) {
    if (!seen.has(key)) { OTHERS[key].marker.remove(); delete OTHERS[key]; }
  }
}

function fmt(v) { return v === null || v === undefined ? "–" : v; }
function applyPos(pos) {
  S.last = pos; S.lastAt = performance.now();
  updateOthers(pos.others);
  $("power").textContent = fmt(pos.power);
  $("hr").textContent = fmt(pos.hr);
  $("cad").textContent = fmt(pos.cadence);
  $("speed").textContent = pos.running ? pos.speed_kmh.toFixed(1).replace(".", ",") : "–";
  const g = $("grade");
  if (pos.grade === null || pos.grade === undefined) { g.textContent = "–"; g.className = "v"; }
  else {
    g.textContent = (pos.grade > 0 ? "+" : "") + pos.grade.toFixed(1).replace(".", ",");
    g.className = "v " + (pos.grade > 0.5 ? "grade-up" : pos.grade < -0.5 ? "grade-down" : "");
  }
  const p = R.coords.length ? posAt(S.dispD) : null;
  $("ele").textContent = pos.elevation_m ?? (p ? Math.round(p[2]) : "–");
  if (R.coords.length) {
    if (S.prevReversed !== undefined && pos.running && S.prevReversed !== !!pos.reversed)
      flash(pos.reversed ? "↩ Snudd" : "↪ Fremover igjen");
    S.prevReversed = !!pos.reversed;
    if (!pos.running) message("Klar – start løypa i ErgTrener", true);
    else if (pos.paused) message("Pause", true);
    else message(null);
  }
}

// ---------- nett ----------
let needLogin = false;
async function api(path) {
  try {
    const r = await fetch(path, { cache: "no-store", credentials: "same-origin" });
    if (r.status === 401) { showLogin(); return null; }
    if (!r.ok) return null;
    return await r.json();
  } catch (e) {
    message("Får ikke kontakt med ErgTrener. Kjører appen?");
    return null;
  }
}
function message(html, small) {
  if (needLogin) return;
  const m = $("msg");
  if (!html) { m.style.display = "none"; return; }
  $("msgtext").innerHTML = html;
  m.style.display = "block";
  m.style.top = small ? "28%" : "50%";
}
function showLogin() {
  needLogin = true;
  $("msgtext").innerHTML = "";
  $("login").style.display = "flex";
  $("msg").style.display = "block";
}
$("login").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" },
                                        body: JSON.stringify({ pin: $("pin").value }) });
  if (r.ok) location.reload();
  else { $("pin").value = ""; $("pin").placeholder = "Feil PIN"; }
});

async function poll() {
  const pos = await api("/api/3d/pos");
  if (pos) {
    if (!S.checked || pos.route_id !== R.id) { await loadRoute(); S.checked = true; }
    if (R.id !== null) applyPos(pos);
  }
  setTimeout(poll, 1000);
}
poll();
</script>
</body>
</html>
"""
