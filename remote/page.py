"""Mobilsiden (én HTML-fil som streng, slik at den følger med i .app-bygget
uten ekstra datafiler)."""

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="no">
<head>
<meta charset="utf-8">
<title>ErgTrener</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="ErgTrener">
<meta name="theme-color" content="#14181d">
<style>
:root{
  --bg:#14181d; --card:#1e242b; --line:#2c343d; --text:#e8edf2; --muted:#8b97a4;
  --accent:#4FC3F7; --ok:#4caf7d; --warn:#f0b429; --bad:#e5594f;
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;background:var(--bg);color:var(--text);
  font:16px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
body{padding:max(12px,env(safe-area-inset-top)) 16px max(90px,env(safe-area-inset-bottom))}
.wrap{max-width:520px;margin:0 auto}
h1{font-size:15px;font-weight:600;color:var(--muted);margin:0 0 10px;display:flex;justify-content:space-between;align-items:center}
.dots span{display:inline-block;width:9px;height:9px;border-radius:50%;background:var(--bad);margin-left:8px}
.dots span.on{background:var(--ok)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:12px}
.name{font-size:18px;font-weight:600;margin-bottom:2px}
.sub{color:var(--muted);font-size:14px}
.tiles{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px}
.tile .v{font-size:34px;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.1}
.tile .v small{font-size:15px;color:var(--muted);font-weight:500}
.tile .l{color:var(--muted);font-size:13px}
.tile.power .v{color:var(--accent)}
.bar{height:10px;background:var(--line);border-radius:6px;overflow:hidden;margin:10px 0 6px}
.bar>div{height:100%;background:var(--accent);width:0;transition:width .8s linear}
.row{display:flex;justify-content:space-between;font-variant-numeric:tabular-nums}
.big{font-size:26px;font-weight:700;font-variant-numeric:tabular-nums}
button,select,input{font:inherit;color:var(--text)}
button{border:1px solid var(--line);background:#2a323b;border-radius:12px;padding:14px 10px;font-weight:600;width:100%;touch-action:manipulation}
button:active{filter:brightness(1.25)}
button.primary{background:var(--ok);border-color:var(--ok);color:#06210f}
button.danger{background:transparent;border-color:var(--bad);color:var(--bad)}
button.warn{background:var(--warn);border-color:var(--warn);color:#2b2000}
button:disabled{opacity:.35}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.grid4{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.grid4 button{padding:14px 0}
select,input[type=password],input[type=tel]{width:100%;background:#10151a;border:1px solid var(--line);border-radius:12px;padding:13px;margin-bottom:10px}
.pill{display:inline-block;background:var(--line);border-radius:20px;padding:2px 10px;font-size:13px;color:var(--muted)}
.pill.paused{background:var(--warn);color:#2b2000;font-weight:700}
.toast{position:fixed;left:16px;right:16px;bottom:max(16px,env(safe-area-inset-bottom));background:#0b0e11;border:1px solid var(--line);
  border-radius:12px;padding:12px 14px;opacity:0;transition:opacity .25s;pointer-events:none;text-align:center}
.toast.show{opacity:1}
.hide{display:none!important}
.sw{display:flex;justify-content:space-between;align-items:center}
.plan{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 0;border-top:1px solid var(--line)}
.plan:first-of-type{border-top:0}
.plan button{width:auto;padding:9px 14px}
.grid5{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-top:10px}
.grid5 button{padding:14px 0}
.grid5 button.sel{background:var(--ok);border-color:var(--ok);color:#06210f}
</style>
</head>
<body>
<div class="wrap">
  <h1><span>ErgTrener</span><span class="dots" id="dots"><span id="dTr" title="Rulle"></span><span id="dHr" title="Puls"></span></span></h1>

  <!-- Innlogging -->
  <div id="login" class="card hide">
    <div class="name">Skriv inn PIN</div>
    <div class="sub" style="margin-bottom:12px">PIN-koden står i ErgTrener på datamaskinen: Verktøy → Mobilstyring.</div>
    <input id="pin" type="tel" inputmode="numeric" autocomplete="one-time-code" placeholder="6 siffer" maxlength="6">
    <button class="primary" id="loginBtn">Koble til</button>
  </div>

  <!-- Hovedvisning -->
  <div id="main" class="hide">
    <div class="card" id="head">
      <div class="row"><div class="name" id="title">–</div><span class="pill" id="statePill">Klar</span></div>
      <div class="sub" id="subtitle"></div>
    </div>

    <div class="tiles" style="margin-bottom:12px">
      <div class="tile power"><div class="v"><span id="power">–</span> <small>W</small></div><div class="l">Effekt · mål <b id="target">–</b> W</div></div>
      <div class="tile"><div class="v"><span id="hr">–</span> <small>bpm</small></div><div class="l">Puls</div></div>
      <div class="tile"><div class="v"><span id="cad">–</span> <small>rpm</small></div><div class="l">Kadens</div></div>
      <div class="tile"><div class="v"><span id="spd">–</span> <small>km/t</small></div><div class="l">Fart · <span id="dist">–</span> km</div></div>
    </div>

    <div class="card hide" id="progress">
      <div class="row"><span class="sub" id="stepLbl">Steg</span><span class="sub" id="stepTime"></span></div>
      <div class="bar"><div id="stepBar"></div></div>
      <div class="row" style="align-items:flex-end">
        <div><div class="sub">Gjenstår totalt</div><div class="big" id="remain">–</div></div>
        <div style="text-align:right"><div class="sub">Steg igjen</div><div class="big" id="stepRemain">–</div></div>
      </div>
      <div class="bar"><div id="totBar" style="background:var(--ok)"></div></div>
    </div>

    <div class="card hide" id="routeCard">
      <div class="row"><span class="sub">Helning</span><span class="big" id="grade">–</span></div>
      <div class="row"><span class="sub">Høyde</span><span id="elev">–</span></div>
    </div>

    <div class="card hide" id="groupCard">
      <div class="sw">
        <span><b>Hold følge</b><br><span class="sub" id="groupSub">Sykle sammen</span></span>
        <label><input type="checkbox" id="follow" style="width:22px;height:22px"></label>
      </div>
    </div>

    <div class="card" id="controls">
      <div class="grid2" style="margin-bottom:10px">
        <button class="primary" id="btnStart">Start</button>
        <button class="warn" id="btnPause">Pause</button>
      </div>
      <div class="grid2" style="margin-bottom:10px">
        <button id="btnSkip">Hopp over steg</button>
        <button class="danger" id="btnStop">Stopp</button>
      </div>
      <div class="grid4" id="adjust">
        <button data-d="-5">−5</button><button data-d="-1">−1</button>
        <button data-d="1">+1</button><button data-d="5">+5</button>
      </div>
      <div class="sub" style="text-align:center;margin-top:8px">Justering: <b id="offset">+0</b> W</div>
      <div class="sw" style="margin-top:10px" id="ergRow">
        <span>ERG-styring</span><label><input type="checkbox" id="erg" style="width:22px;height:22px"></label>
      </div>
    </div>

    <div class="card hide" id="rpeCard">
      <div class="name">Hvordan var økta?</div>
      <div class="sub" id="rpeSub">Anstrengelse 1–10: 1–2 svært lett · 3–4 lett · 5–6 moderat · 7–8 hardt · 9–10 maks</div>
      <div class="grid5" id="rpe"></div>
    </div>

    <div class="card" id="pickCard">
      <div class="name" style="margin-bottom:8px">Velg økt</div>
      <div id="plans"></div>
      <select id="wsel"></select>
      <button id="btnLoad">Last valgt økt</button>
    </div>

    <div class="sub" id="notice" style="text-align:center"></div>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
const $ = id => document.getElementById(id);
let st = null, listsLoaded = false, busy = false;

function fmt(s){ s = Math.max(0, Math.round(s||0)); const m=Math.floor(s/60), r=s%60;
  if (m>=60){ return Math.floor(m/60)+":"+String(m%60).padStart(2,"0")+":"+String(r).padStart(2,"0"); }
  return String(m).padStart(2,"0")+":"+String(r).padStart(2,"0"); }
function toast(msg, bad){ const t=$("toast"); t.textContent=msg; t.style.borderColor = bad?"var(--bad)":"var(--line)";
  t.classList.add("show"); clearTimeout(toast._t); toast._t=setTimeout(()=>t.classList.remove("show"),2200); }
function show(id,on){ $(id).classList.toggle("hide",!on); }

async function api(path, body){
  const opt = body ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)} : {};
  const r = await fetch(path, opt);
  if (r.status === 401){ showLogin(); throw new Error("401"); }
  return r.json();
}
function showLogin(){ show("login",true); show("main",false); }

async function cmd(c, extra){
  if (busy) return; busy = true;
  try { const r = await api("/api/cmd", Object.assign({cmd:c}, extra||{}));
        toast(r.message || (r.ok?"OK":"Feil"), !r.ok); if (navigator.vibrate) navigator.vibrate(15); poll(true);
  } catch(e){ if (e.message!=="401") toast("Ingen kontakt med datamaskinen", true); }
  finally { busy = false; }
}

async function loadLists(){
  try {
    const [ws, ps] = await Promise.all([api("/api/workouts"), api("/api/plans")]);
    const groups = {};
    ws.forEach(w => (groups[w.category] = groups[w.category]||[]).push(w));
    const sel = $("wsel"); sel.innerHTML = "";
    Object.keys(groups).sort().forEach(cat => {
      const og = document.createElement("optgroup"); og.label = cat;
      groups[cat].forEach(w => { const o=document.createElement("option"); o.value=w.id; o.textContent=`${w.name} (${w.minutes} min)`; og.appendChild(o); });
      sel.appendChild(og);
    });
    const box = $("plans"); box.innerHTML = "";
    ps.forEach(p => {
      const d = document.createElement("div"); d.className="plan";
      d.innerHTML = `<div><div><b></b></div><div class="sub"></div></div><button>Last</button>`;
      d.querySelector(".sub").textContent = `Uke ${p.week} ${p.day} · ${p.name} (${p.minutes} min)`;
      d.querySelector("b").textContent = p.plan;
      d.querySelector("button").onclick = () => cmd("load",{workout_id:p.workout_id});
      box.appendChild(d);
    });
    listsLoaded = true;
  } catch(e){}
}

function render(s){
  st = s;
  $("dTr").className = s.trainer_connected ? "on":""; $("dHr").className = s.hr_connected ? "on":"";
  const running = s.mode !== "idle";
  const paused = !!s.paused;

  $("power").textContent = s.power ?? "–";
  $("hr").textContent = s.hr ?? "–";
  $("cad").textContent = s.cadence ?? "–";
  $("spd").textContent = running ? (s.speed_kmh ?? "–") : "–";
  $("dist").textContent = running ? (s.distance_km ?? "–") : "–";
  $("target").textContent = (running && s.mode==="workout" && !s.free_ride) ? s.target : "–";

  const pill = $("statePill");
  if (!running){ pill.textContent="Klar"; pill.className="pill"; }
  else if (paused){ pill.textContent="Pause"; pill.className="pill paused"; }
  else { pill.textContent = s.mode==="route" ? "Løype" : "Pågår"; pill.className="pill"; }

  if (running){
    $("title").textContent = s.name || "";
    $("subtitle").textContent = s.mode==="workout" ? `Steg ${s.step} av ${s.step_count}` :
      `${s.reversed ? "◀ " : ""}${s.position_km} / ${s.route_total_km} km`;
  } else {
    $("title").textContent = s.workout_loaded || s.route_loaded || "Ingen økt lastet";
    $("subtitle").textContent = s.workout_loaded ? `${s.workout_loaded_min} min · FTP ${s.ftp} W` :
      (s.route_loaded ? "GPX-løype" : "Velg en økt nederst");
    if (!s.trainer_connected) $("subtitle").textContent = "Rulla er ikke tilkoblet – koble til på datamaskinen";
  }

  const isW = running && s.mode==="workout";
  show("progress", isW);
  if (isW){
    $("stepLbl").textContent = (s.step_role ? `${s.step_role} · ` : "") + `Steg ${s.step}/${s.step_count}` + (s.free_ride ? " · fri kjøring":"");
    $("stepTime").textContent = `${fmt(s.step_elapsed_s)} / ${fmt(s.step_duration_s)}`;
    $("stepBar").style.width = (s.step_duration_s ? 100*s.step_elapsed_s/s.step_duration_s : 0)+"%";
    $("remain").textContent = fmt(s.remaining_s);
    $("stepRemain").textContent = fmt(s.step_remaining_s);
    $("totBar").style.width = (s.total_s ? 100*s.elapsed_s/s.total_s : 0)+"%";
    $("offset").textContent = (s.offset_w>=0?"+":"")+s.offset_w;
    $("erg").checked = !!s.erg;
  }
  show("routeCard", running && s.mode==="route");
  if (running && s.mode==="route"){
    $("grade").textContent = (s.grade>=0?"+":"")+s.grade.toFixed(1)+" %"; $("elev").textContent = s.elevation_m+" m";
  }

  $("btnStart").disabled = running || !s.trainer_connected || !(s.workout_loaded || s.route_loaded);
  $("btnPause").disabled = !running;
  $("btnPause").textContent = paused ? "Fortsett" : "Pause";
  const isR = running && s.mode==="route";
  $("btnSkip").disabled = !(isW || isR);
  $("btnSkip").textContent = isR ? (s.reversed ? "↪ Snu tilbake" : "↩ Snu") : "Hopp over steg";
  $("btnStop").disabled = !running;
  document.querySelectorAll("#adjust button").forEach(b => b.disabled = !isW);
  $("erg").disabled = !isW;
  show("pickCard", !running);
  const g = s.group || {active:false};
  show("groupCard", !!g.active);
  if (g.active){
    $("follow").checked = !!g.hold;
    $("follow").disabled = !!g.leader;
    $("groupSub").textContent = `Gruppe ${g.code} · ${g.members} med` + (g.leader ? " · du er leder" : "") +
      (g.connected ? "" : " · kobler til …");
  }
  const fb = (!running && s.feedback) ? s.feedback : null;
  show("rpeCard", !!fb);
  if (fb){
    $("rpeSub").textContent = (fb.name ? fb.name + " · " : "") + "1–2 svært lett · 3–4 lett · 5–6 moderat · 7–8 hardt · 9–10 maks";
    document.querySelectorAll("#rpe button").forEach(b => b.classList.toggle("sel", Number(b.dataset.v) === fb.rpe));
  }
  $("notice").textContent = s.notice || "";
}

async function poll(once){
  try {
    const s = await api("/api/state");
    show("login",false); show("main",true);
    render(s);
    if (!listsLoaded) loadLists();
  } catch(e){ if (e.message!=="401") toast("Mistet kontakt med datamaskinen…", true); }
  if (!once) setTimeout(poll, 1000);
}

$("btnStart").onclick = () => cmd("start");
$("btnPause").onclick = () => cmd(st && st.paused ? "resume" : "pause");
$("btnSkip").onclick = () => cmd(st && st.mode==="route" ? "turn" : "skip");
$("btnStop").onclick = () => { if (confirm("Stoppe og lagre økten?")) cmd("stop"); };
$("btnLoad").onclick = () => { const v=$("wsel").value; if (v) cmd("load",{workout_id:Number(v)}); };
$("erg").onchange = e => cmd("erg",{enabled:e.target.checked});
$("follow").onchange = e => cmd("follow",{enabled:e.target.checked});
document.querySelectorAll("#adjust button").forEach(b => b.onclick = () => cmd("adjust",{delta:Number(b.dataset.d)}));
for (let v = 1; v <= 10; v++){
  const b = document.createElement("button"); b.textContent = v; b.dataset.v = v;
  b.onclick = () => cmd("rpe",{value:v}); $("rpe").appendChild(b);
}

$("loginBtn").onclick = async () => {
  const r = await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({pin:$("pin").value})});
  const j = await r.json();
  if (j.ok){ $("pin").value=""; listsLoaded=false; poll(); } else toast(j.message||"Feil PIN", true);
};
$("pin").addEventListener("keydown", e => { if (e.key==="Enter") $("loginBtn").click(); });

try { if (navigator.wakeLock) navigator.wakeLock.request("screen").catch(()=>{}); } catch(e){}
document.addEventListener("visibilitychange", () => { if (!document.hidden) { try{navigator.wakeLock && navigator.wakeLock.request("screen").catch(()=>{});}catch(e){} } });
poll();
</script>
</body>
</html>
"""
