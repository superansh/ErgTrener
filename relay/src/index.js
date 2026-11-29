// Relé for «Sykle sammen» i ErgTrener.
//
// Én Durable Object (Room) per gruppekode. Klientene kobler til med
// WebSocket på /rom/<KODE>. Reléet videresender tilstand, løype og
// hendelser mellom deltakerne i rommet. Det logges ikke noe innhold, og
// lagret data (løypa) slettes når siste deltaker går.
//
// Bruker WebSocket Hibernation API, slik at rommet ikke koster noe mens
// det bare står og venter på meldinger.

import { DurableObject } from "cloudflare:workers";

const CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
const CODE_RE = new RegExp(`^[${CODE_ALPHABET}]{6}$`);
const MAX_MEMBERS = 12;
const MAX_ROUTE_BYTES = 900 * 1024;
const MAX_ROUTE_POINTS = 40000;
const STATE_MIN_INTERVAL_MS = 400;     // maks ~2 state-meldinger per sekund per klient
const LEADER_GRACE_MS = 20000;        // lederen beholder rollen så lenge etter et brudd
const ROUTE_CHUNK = 100 * 1024;        // løypa lagres i biter (grense per verdi i storage)
const COLORS = [
  "#E53935", "#1E88E5", "#43A047", "#FB8C00", "#8E24AA", "#00ACC1",
  "#FDD835", "#6D4C41", "#D81B60", "#3949AB", "#7CB342", "#546E7A",
];

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/" || url.pathname === "") {
      return new Response("ErgTrener-relé\n", { headers: { "content-type": "text/plain; charset=utf-8" } });
    }
    const m = url.pathname.match(/^\/rom\/([^/]+)\/?$/);
    if (!m) return new Response("Ikke funnet\n", { status: 404 });
    const code = m[1].toUpperCase();
    if (!CODE_RE.test(code)) return new Response("Ugyldig gruppekode\n", { status: 400 });
    if (request.headers.get("Upgrade") !== "websocket") {
      return new Response("Forventet WebSocket\n", { status: 426 });
    }
    const stub = env.ROOMS.get(env.ROOMS.idFromName(code));
    return stub.fetch(request);
  },
};

// ---------- hjelpere for validering ----------

function num(v, lo, hi) {
  if (typeof v !== "number" || !Number.isFinite(v)) return null;
  return Math.max(lo, Math.min(hi, v));
}
function bool(v) { return v === true; }
function str(v, maxLen) {
  if (typeof v !== "string") return "";
  return v.replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, maxLen);
}

function cleanState(msg) {
  const out = { t: "state" };
  const fields = { pos: [0, 1e6], ridden: [0, 1e7], spd: [0, 200], pw: [0, 3000], hr: [0, 260], cad: [0, 250] };
  for (const [k, [lo, hi]] of Object.entries(fields)) {
    const v = num(msg[k], lo, hi);
    out[k] = v === null ? null : v;
  }
  for (const k of ["rev", "hold", "run", "paused"]) out[k] = bool(msg[k]);
  out.rid = str(msg.rid, 16);
  return out;
}

function cleanRoute(msg) {
  if (!Array.isArray(msg.pts) || msg.pts.length < 2 || msg.pts.length > MAX_ROUTE_POINTS) return null;
  const pts = [];
  for (const p of msg.pts) {
    if (!Array.isArray(p) || p.length < 2) return null;
    const lat = num(p[0], -90, 90), lon = num(p[1], -180, 180);
    const ele = p.length > 2 ? num(p[2], -1000, 9000) : 0;
    if (lat === null || lon === null) return null;
    pts.push([lat, lon, ele === null ? 0 : ele]);
  }
  const flat = [];
  if (Array.isArray(msg.flat)) {
    for (const f of msg.flat.slice(0, 2000)) {
      if (!Array.isArray(f) || f.length !== 2) continue;
      const a = num(f[0], 0, 1e7), b = num(f[1], 0, 1e7);
      if (a !== null && b !== null && b > a) flat.push([a, b]);
    }
  }
  return { t: "route", id: str(msg.id, 40), name: str(msg.name, 80) || "Løype", pts, flat };
}

// ---------- rommet ----------

export class Room extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.lastState = new WeakMap();   // ws -> tid for siste state (tapes ved dvale, ufarlig)
    // Klienten kan sende teksten "ping" som hjerteslag uten å vekke rommet
    this.ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  async fetch(request) {
    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);
    this.ctx.acceptWebSocket(server);
    server.serializeAttachment({ hello: false });
    return new Response(null, { status: 101, webSocket: client });
  }

  // Deltakere som har sagt hello og fortsatt er tilkoblet, eldste først
  members(exclude = null) {
    const out = [];
    for (const ws of this.ctx.getWebSockets()) {
      if (ws === exclude) continue;
      const a = ws.deserializeAttachment();
      if (a && a.hello && !a.gone) out.push({ ws, a });
    }
    out.sort((x, y) => x.a.joined - y.a.joined);
    return out;
  }

  send(ws, obj) {
    try { ws.send(typeof obj === "string" ? obj : JSON.stringify(obj)); } catch (e) { /* lukket */ }
  }

  broadcast(obj, except = null) {
    const text = JSON.stringify(obj);
    for (const { ws } of this.members()) if (ws !== except) this.send(ws, text);
  }

  async leaderCid(list) {
    let leader = await this.ctx.storage.get("leader");
    if (!list.some(m => m.a.cid === leader)) {
      // Nådetid: lederen som nettopp mistet forbindelsen er fortsatt leder
      const goneAt = await this.ctx.storage.get("leaderGoneAt");
      if (leader && goneAt && Date.now() - goneAt < LEADER_GRACE_MS) return leader;
      await this.ctx.storage.delete("leaderGoneAt");
      leader = list.length ? list[0].a.cid : null;
      if (leader) await this.ctx.storage.put("leader", leader);
      else await this.ctx.storage.delete("leader");
    }
    return leader;
  }

  // Nådetiden er ute: lederen kom ikke tilbake -> eldste gjenværende blir leder
  async alarm() {
    const goneAt = await this.ctx.storage.get("leaderGoneAt");
    if (!goneAt) return;
    if (Date.now() - goneAt < LEADER_GRACE_MS) {
      await this.ctx.storage.setAlarm(goneAt + LEADER_GRACE_MS);
      return;
    }
    await this.ctx.storage.delete("leaderGoneAt");
    if (this.members().length) await this.sendRoster();
  }

  async sendRoster() {
    const list = this.members();
    const leader = await this.leaderCid(list);
    this.broadcast({
      t: "roster",
      leader,
      members: list.map(m => ({ cid: m.a.cid, name: m.a.name, color: m.a.color })),
    });
  }

  async storeRoute(text) {
    const old = (await this.ctx.storage.get("route:n")) || 0;
    const n = Math.ceil(text.length / ROUTE_CHUNK);
    const entries = { "route:n": n };
    for (let i = 0; i < n; i++) entries[`route:${i}`] = text.slice(i * ROUTE_CHUNK, (i + 1) * ROUTE_CHUNK);
    await this.ctx.storage.put(entries);
    for (let i = n; i < old; i++) await this.ctx.storage.delete(`route:${i}`);
  }

  async loadRoute() {
    const n = await this.ctx.storage.get("route:n");
    if (!n) return null;
    const keys = [];
    for (let i = 0; i < n; i++) keys.push(`route:${i}`);
    const parts = await this.ctx.storage.get(keys);
    let text = "";
    for (const k of keys) {
      const p = parts.get(k);
      if (typeof p !== "string") return null;
      text += p;
    }
    return text;
  }

  async onHello(ws, a, msg) {
    const cid = str(msg.cid, 40);
    const name = str(msg.name, 24);
    if (!/^[A-Za-z0-9_-]{6,40}$/.test(cid) || !name) {
      this.send(ws, { t: "error", msg: "Ugyldig hello (mangler navn eller id)", fatal: true });
      ws.close(4001, "ugyldig hello");
      return;
    }
    const others = this.members(ws);
    // Samme deltaker koblet til på nytt (f.eks. nettbrudd): erstatt den gamle
    // forbindelsen og behold farge, rekkefølge og ev. lederrollen.
    const prev = others.find(m => m.a.cid === cid);
    if (!prev && others.length >= MAX_MEMBERS) {
      this.send(ws, { t: "error", msg: `Gruppa er full (maks ${MAX_MEMBERS})`, fatal: true });
      ws.close(4002, "full");
      return;
    }
    if (!prev && others.length === 0) {
      // Første i et tomt rom: rydd bort ev. rester etter en tidligere gruppe
      await this.ctx.storage.deleteAll();
    }
    let color, joined;
    if (prev) {
      color = prev.a.color;
      joined = prev.a.joined;
      prev.ws.serializeAttachment({ ...prev.a, gone: true });
      try { prev.ws.close(4000, "erstattet av ny forbindelse"); } catch (e) { /* */ }
    } else {
      // Samme farge som sist i denne gruppa (kort brudd), hvis den er ledig
      const used = new Set(others.map(m => m.a.color));
      const remembered = await this.ctx.storage.get(`color:${cid}`);
      color = (remembered && !used.has(remembered)) ? remembered
        : (COLORS.find(c => !used.has(c)) || COLORS[others.length % COLORS.length]);
      await this.ctx.storage.put(`color:${cid}`, color);
      const seq = ((await this.ctx.storage.get("seq")) || 0) + 1;
      await this.ctx.storage.put("seq", seq);
      joined = seq;
    }
    if (cid === (await this.ctx.storage.get("leader"))) {
      // Lederen er tilbake innen nådetiden
      await this.ctx.storage.delete("leaderGoneAt");
      await this.ctx.storage.deleteAlarm();
    }
    const att = { hello: true, cid, name, color, joined, ver: str(msg.ver, 20) };
    ws.serializeAttachment(att);

    const list = this.members();
    const leader = await this.leaderCid(list);
    this.send(ws, { t: "welcome", you: cid, leader, color });
    await this.sendRoster();
    const route = await this.loadRoute();
    if (route) this.send(ws, route);
  }

  async webSocketMessage(ws, data) {
    if (typeof data !== "string") {
      this.send(ws, { t: "error", msg: "Kun tekstmeldinger" });
      return;
    }
    if (data.length > MAX_ROUTE_BYTES + 4096) {
      this.send(ws, { t: "error", msg: "Meldingen er for stor" });
      return;
    }
    let msg;
    try { msg = JSON.parse(data); } catch (e) {
      this.send(ws, { t: "error", msg: "Ugyldig JSON" });
      return;
    }
    if (!msg || typeof msg !== "object") return;
    const a = ws.deserializeAttachment() || {};

    if (msg.t === "hello") {
      if (a.hello) return;  // allerede hilst
      await this.onHello(ws, a, msg);
      return;
    }
    if (!a.hello || a.gone) {
      this.send(ws, { t: "error", msg: "Send hello først" });
      return;
    }

    if (msg.t === "state") {
      const now = Date.now();
      const last = this.lastState.get(ws) || 0;
      if (now - last < STATE_MIN_INTERVAL_MS) return;  // dropp overskudd
      this.lastState.set(ws, now);
      const out = cleanState(msg);
      out.from = a.cid;
      this.broadcast(out, ws);
      return;
    }

    const list = this.members();
    const leader = await this.leaderCid(list);
    const isLeader = leader === a.cid;

    if (msg.t === "route") {
      if (!isLeader) { this.send(ws, { t: "error", msg: "Bare lederen kan dele løype" }); return; }
      if (data.length > MAX_ROUTE_BYTES) { this.send(ws, { t: "error", msg: "Løypa er for stor til å deles" }); return; }
      const route = cleanRoute(msg);
      if (!route) { this.send(ws, { t: "error", msg: "Ugyldig løype" }); return; }
      route.from = a.cid;
      const text = JSON.stringify(route);
      await this.storeRoute(text);
      for (const m of list) if (m.ws !== ws) this.send(m.ws, text);
      return;
    }

    if (msg.t === "event") {
      const kind = msg.kind;
      if (!["start", "turn", "stop"].includes(kind)) { this.send(ws, { t: "error", msg: "Ukjent hendelse" }); return; }
      if (!isLeader) { this.send(ws, { t: "error", msg: "Bare lederen kan sende denne hendelsen" }); return; }
      const out = { t: "event", kind, from: a.cid, rev: bool(msg.rev) };
      const pos = num(msg.pos, 0, 1e6);
      if (pos !== null) out.pos = pos;
      this.broadcast(out, ws);
      return;
    }

    this.send(ws, { t: "error", msg: "Ukjent meldingstype" });
  }

  async onGone(ws) {
    const a = ws.deserializeAttachment() || {};
    const wasMember = a.hello && !a.gone;
    ws.serializeAttachment({ ...a, gone: true });
    const remaining = this.members(ws);
    if (remaining.length === 0) {
      // Siste deltaker er gått: ingenting skal ligge igjen
      await this.ctx.storage.deleteAlarm();
      await this.ctx.storage.deleteAll();
      return;
    }
    if (wasMember && a.cid === (await this.ctx.storage.get("leader"))
        && !remaining.some(m => m.a.cid === a.cid)) {
      const now = Date.now();
      await this.ctx.storage.put("leaderGoneAt", now);
      await this.ctx.storage.setAlarm(now + LEADER_GRACE_MS);
    }
    if (wasMember) await this.sendRoster();
  }

  async webSocketClose(ws, code, reason, wasClean) {
    await this.onGone(ws);
    try { ws.close(1000, "farvel"); } catch (e) { /* allerede lukket */ }
  }

  async webSocketError(ws, error) {
    await this.onGone(ws);
  }
}
