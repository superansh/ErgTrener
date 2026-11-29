# ErgTrener-relé («Sykle sammen»)

Liten Cloudflare Worker med én Durable Object per gruppe (rom). Appene kobler
seg til `wss://<adresse>/rom/<KODE>` og reléet sender meldingene videre til de
andre i rommet. Ingenting logges, og rommets data (løypa) slettes når siste
deltaker går.

## Lokal test (krever ikke innlogging)

    npm install
    npx wrangler dev --port 8787

Start appen med `ERGTRENER_RELAY_URL=ws://127.0.0.1:8787` for å bruke det
lokale reléet.

## Publisering

    npx wrangler login
    npx wrangler deploy

Adressen appen bruker står i `version.py` (`GROUP_RELAY_URL`).

## Protokoll (JSON, feltet `t` er typen)

Klient → relé: `hello {name, cid, ver}`, `state {...}` (maks ~2/s),
`route {id, name, pts, flat}` (kun leder, maks ~900 KB),
`event {kind: start|turn|stop, pos, rev}` (kun leder).

Relé → klient: `welcome {you, leader}`, `roster {members, leader}`,
`state {..., from}`, `route {...}`, `event {..., from}`, `error {msg, fatal}`.
