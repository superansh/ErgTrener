"""Versjonsnummer for ErgTrener. Format: ÅÅÅÅ.MM.DD (+ bokstav ved flere bygg samme dag).
Oppdateres ved hver ny leveranse - se også claude/ErgTrener_status.md i prosjektet."""
VERSION = "2026.11.29c"

# GitHub-repoet appen sjekker for nye versjoner (Releases). Tom streng = ingen sjekk.
GITHUB_REPO = "superansh/ErgTrener"

# Relé for «Sykle sammen» (Cloudflare Worker, se relay/). Kan overstyres med
# miljøvariabelen ERGTRENER_RELAY_URL, f.eks. ws://127.0.0.1:8787 for lokal test.
GROUP_RELAY_URL = "wss://ergtrener-gruppe.purr-ahead-1z.workers.dev"
