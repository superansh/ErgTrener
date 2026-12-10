# Enkel ERG-trener (Zwift/TrainerRoad-erstatning)

**Versjonen** vises i vindustittelen og i app.log. Se [BRUKERVEILEDNING.md](BRUKERVEILEDNING.md) for hvordan appen brukes.

### Nytt i 2026.12.10
- Nytt tidskort i økta, som på mobilsiden: «Drag 2 av 3» / «Pause før drag 3 av 3», stor nedtelling for «Steg igjen», «Gjenstår totalt» og fremdriftslinjer. Oransje under drag, grønt i pauser. Mobilsiden viser også drag/pause.
- Treningsplanen på telefonen: appen skriver `Treningsplan.html` i datamappa (f.eks. iCloud Drive/ErgTrener) med dagens og kommende økter, steg og watt. Åpnes i Filer-appen uten at Mac/PC er på.
- Egen versjon for Mac med Intel-prosessor: `ErgTrener-v…-mac-intel.zip`.

### Nytt i 2026.12.05
- Farten i Kart/3D-visning har nå treghet (totalvekt og hjul), som utendørs og i Zwift: den bygges opp gradvis, faller gradvis i motbakke og bærer deg et stykke inn i neste bakke. ERG-watten påvirkes ikke.
- Byneset-runden følger nå sykkelløypa fra Trondheim Triatlon (Ila – Flakk – ytre Byneset – Spongdal og tilbake, ca. 48 km) i stedet for snarveien opp Steinberget.

### Nytt i 2026.12.02
- Eksport til Obsidian/Claude (Verktøy-menyen): en mappe med månedsoversikt, økter og nøkkeltall som Claude eller en annen KI-assistent kan lese.
- «Hvordan var økta?»: opplevd anstrengelse 1–10 og notat etter økta, også fra mobilen i 30 minutter. Kan endres senere i Fremgang.
- Sammenligning med forrige gang du kjørte samme økt, og sonetider (lav/moderat/høy) per økt.
- Strukturerte økter i Kart/3D-visning lagres nå med posisjon og høyde fra kartløypa, så de vises som virtuell tur med kart i Garmin og Strava (som fra Zwift).

### Nytt i 2026.11.29c
- Nytt valg i Innstillinger: «Registrer økter som Garmin-enhet». Da kan Garmin Connect regne ut treningsbelastning, restitusjon og treningsstatus for øktene. .fit-filene har nå også enhetsinfo, timer-hendelser og kalorier.
- Rettet: QR-koden i Mobilstyring ble delvis dekket av adressen.

### Nytt i 2026.11.29b
- «Sykle sammen»: lag en gruppe (kode på 6 tegn) eller bli med, lederen deler løypa, start sammen med nedtelling.
- Hold følge: hold lederens posisjon uansett watt; slå av for å kjøre i eget tempo og se de andre som prikker på kart, høydeprofil og i 3D.
- Relé på Cloudflare (mappa `relay/`, se `relay/README.md`). Ingen konto trengs for å bli med.

### Nytt i 2026.11.29
- Nytt hovedvindu med sidemeny: I dag, Økter, Løyper, Fremgang, Restitusjon, Treningsplan, Innstillinger, Verktøy, Hjelp.
- «I dag» er startside når en treningsplan er aktiv: dagens økt, «Last dagens økt», Fullført og resten av uka.
- Live-tall som store fliser (Effekt, Mål, Puls, Kadens, Fart).
- Strukturert økt kan vises som Vanlig, Kart eller 3D: ERG styrer som før, mens du sykler langs en valgt løype på kartet/3D.
- Banner med Garmin-opplasting etter lagret økt.

### Nytt i 2026.11.28b

* **Brukerveiledning:** [BRUKERVEILEDNING.md](BRUKERVEILEDNING.md) forklarer alle
  menyer og knapper. Åpnes med knappen «Hjelp» i appen.

### Nytt i 2026.11.28

* **Broer og tunneler:** terrengdata kjenner bare bakken, så på en bro gikk løypa ned
  mot elva og opp igjen (og i tunneler opp over fjellet). Appen henter nå broer og
  tunneler fra OpenStreetMap og retter høyden der, både i løypeplanleggeren og når
  en løype lastes. Svaret lagres i `broer/` i den lokale mappa, så hvert område
  spørres bare én gang. Uten nett brukes løypa som den er. I 3D holder kameraet seg
  på broen i stedet for å dukke ned i elva.
* **Varsel om ny versjon:** ved oppstart ser appen etter en nyere release på GitHub
  (`GITHUB_REPO` i `version.py`) og sier fra, med knapp for å laste ned. Under en
  økt venter den til økta er ferdig. Kan også sjekkes under Verktøy → «Se etter ny
  versjon».

### Slik gis en ny versjon ut

1. Øk `VERSION` i `version.py` og skriv hva som er nytt i README/LES_MEG.
2. `git commit` og `git push`.
3. Lag en release med taggen `v<versjon>` (f.eks. `gh release create v2026.11.28 --notes "…"`).
   GitHub bygger da Windows-versjonen automatisk (`.github/workflows/bygg-windows.yml`)
   og legger `ErgTrener-v…-windows.zip` ved releasen. Intel-Mac-versjonen bygges også
   automatisk (`.github/workflows/bygg-mac-intel.yml`) som `ErgTrener-v…-mac-intel.zip`.
   Mac-appen for Apple Silicon bygges lokalt og lastes opp som `ErgTrener-v…-mac.zip`
   (`ditto -c -k --keepParent dist/ErgTrener.app …`).
4. Alle som har appen får beskjed neste gang de starter den.

### Nytt i 2026.11.27e

* **Snu i løypa:** knappen «↩ Snu» (også på mobil-fjernkontrollen) snur deg på stedet.
  Du sykler da motsatt vei, og helningen får motsatt fortegn, så en bakke opp blir en
  utforkjøring. Fint til bakkeintervaller: kjør opp, snu og trill ned, snu igjen.
  Har du snudd, avslutter ikke løypa av seg selv ved enden. «Syklet» viser total
  distanse, og det er den som lagres i .fit-filen.
* **Nærkamera i 3D:** knappen «Nær» gir et lavt kamera tett bak sykkelen, så du ser
  husene langs veien. Valget huskes. I 2D-kartet kan du zoome to trinn lenger inn.

### Nytt i 2026.11.27b

* **3D-visning:** knappen «🏔 3D-visning» i løypemodus (eller Verktøy) åpner løypa
  i nettleseren med terreng, Kartverkets kart og bygninger i 3D. Kameraet følger
  bak sykkelen og viser watt, puls, kadens, fart, helning og høydeprofil. Du kan
  også velge «Ovenfra» eller «Oversikt», og fullskjerm.
  * Åpne data: MapLibre, Terrarium-høydedata (AWS Open Data), Kartverket og
    OpenFreeMap/OpenStreetMap.
  * Siden ligger på `http://127.0.0.1:8765/3d` og virker uten PIN på denne
    maskinen. Fra nettbrett eller TV bruker du adressen til mobilstyringen med
    `/3d` bak, og logger inn med PIN.
  * Er mobilstyring slått av, kjører webserveren bare lokalt, så 3D-visningen
    virker likevel.

### Nytt i 2026.11.27

* **Virtuell sykling på ekte kart:** Verktøy → «Lag løype på kart». Klikk inn
  punkter, søk etter steder eller velg en ferdig tur i Trondheim (Skistua, Lian,
  Lade, Stjørdal, Klæbu, Byneset). Ruten følger veinettet og får høydedata fra
  BRouter. Løypa lagres som .gpx i `loyper/` i datamappen.
* **Kart under økta:** løypevisningen viser Kartverkets topokart (eller gråtone
  eller OpenStreetMap). Kartet følger en pil i kjøreretningen, og tilbakelagt del
  blir oransje i både kartet og høydeprofilen. Flisene lagres i `kartfliser/` i
  den lokale mappen og lastes på forhånd langs løypa.
* **GPS-spor i .fit:** løypeøkter får virtuell posisjon og høyde, og lagres som
  «virtuell tur». Garmin Connect og Strava viser dermed turen på kartet.

### Nytt i 2026.11.10

* **Krasjsikkert opptak:** økta skrives fortløpende til `opptak/` i den lokale
  mappen. Blir den ikke lagret (krasj, strømbrudd, appen lukket), tilbys den
  gjenopprettet ved neste oppstart.
* **BLE-brudd stopper ikke økta:** klokka og opptaket går videre, og wattmålet
  sendes på nytt straks rulla er tilbake. Tall som ikke oppdateres vises som `---`.
* **.fit:** én runde per steg, pluss NP, IF, TSS, arbeid, maks effekt/puls og
  snittkadens. «Fremgang» viser NP/IF/TSS per økt og belastning per uke.
* **Under økta:** 3 sekunders snittwatt, neste steg, kadensmål, tekstmeldinger
  fra `.zwo`, lydsignal 3 s før stegbytte, ±5 % intensitet, myk opptrapping
  (5 s) etter pause, og **pulsstyrt** modus (effekten justeres for å holde en
  målpuls, mellom 30 og 100 % av FTP).
* **Innstillinger:** lydsignal av/på, automatisk opplasting til Garmin.
* Mac-en holdes våken under økta, og `library.db` sikkerhetskopieres lokalt
  (`backup/`, én per dag, siste 10).
* Rettet: «Importer fra Garmin» gjorde ingenting; kadens i hviledelen av
  intervaller ble lest feil.

Minimal Python-app for strukturert ERG-trening mot Bluetooth-baserte
smarte trainere (Tacx/Garmin m.fl.) via FTMS-protokollen. Importerer
`.zwo`-workoutfiler, viser sanntidsgraf, og eksporterer fullførte
økter til `.fit` for Strava/Garmin Connect.

## Mac-versjonen (dette er en egen utgave)

Denne mappen er Mac-utgaven av appen. Windows-utgaven er en egen mappe og
er uendret. Mac-utgaven har tre tillegg:

### 1. Dele data mellom flere Mac-er (iCloud Drive)

Første gang appen starter på en Mac med iCloud Drive, spør den om
bibliotek, treningsplaner, historikk, FTP/vekt og lagrede .fit-filer
skal ligge i iCloud Drive (mappen **ErgTrener**). Svarer du ja, kopieres
eksisterende data dit, og alle Mac-ene dine bruker de samme dataene.
Endre senere under **Verktøy → Datamappe og synkronisering**
(iCloud / annen mappe / lokal). Endringen gjelder etter omstart.

* **Delt:** `library.db`, `app_settings.json` (FTP, vekt), `fit_filer/`.
* **Alltid lokalt per Mac:** Bluetooth-valg for rulle og pulsbelte
  (adressene er ulike på hver Mac), Garmin-pålogging (passord skal ikke i
  skyen), mobilstyring-innstillinger og `app.log`.
* Når du bytter til en delt mappe som allerede har data fra en annen Mac,
  brukes de eksisterende filene - de overskrives aldri.
* **Bruk én Mac om gangen.** En låsefil advarer hvis appen ser ut til å
  være åpen på en annen Mac. iCloud er ikke laget for at to maskiner
  skriver til samme database samtidig.
* Ligger filer bare i skyen ("avlastet"), varsler appen og ber deg vente
  til iCloud har lastet dem ned.
* Datamappen er `~/Library/Application Support/ErgTrener/` når ingen
  delt mappe er valgt.

### 2. Styre økten fra mobilen

Appen starter en liten webside på Mac-en. Åpne **Verktøy →
Mobilstyring**, skann QR-koden med mobilen (samme wifi) og tast
PIN-koden første gang. Telefonen husker innloggingen. Siden kan legges
på Hjem-skjermen.

Fra mobilen kan du: **start, pause/fortsett, stopp, hopp over steg,
±1 / ±5 watt, slå ERG av/på**, laste en økt fra biblioteket eller
neste økt i treningsplanene. Du ser watt mot mål, puls, kadens, fart,
distanse, tid i steget og tid igjen totalt (oppdateres hvert sekund).
GPX-løyper viser helning og høyde.

* Rulla og pulsbelte må kobles til på Mac-en først.
* Mens en telefon følger med, åpner appen ingen dialogvinduer på Mac-en
  (f.eks. "lagre .fit"): økten lagres automatisk i `fit_filer/` og
  meldingen vises på mobilen. FTP-forslag etter en FTP-test vises som
  melding på mobilen i stedet for et spørsmål.
* Sikkerhet: 6-sifret PIN, innlogging låses 60 sekunder etter 5 feil,
  "Ny PIN" logger ut alle telefoner. Trafikken er vanlig HTTP på
  hjemmenettverket - ikke bruk det på åpne/delte nett. Port (standard
  8765) og av/på kan endres i samme dialog.
* macOS spør første gang om appen får ta imot nettverkstilkoblinger -
  svar **Tillat**. Kommer ikke mobilen inn, sjekk at Mac-en og mobilen er
  på samme nett, og prøv IP-adressen i stedet for `.local`-navnet.

### 3. Pause

**Pause** stopper klokka og distansen, setter lett motstand (40 W i
ERG-modus, flat helning på GPX-løyper) og tar ikke opp data mens pausen
varer. **Fortsett** sender gjeldende måleffekt/helning umiddelbart. Pause
er tilgjengelig både på Mac-en og fra mobilen.

Python 3.15: `qasync` 0.28 er ikke kompatibel med Python 3.15 (feilen
`_add_reader() got an unexpected keyword argument 'context'`, og
mobilsiden laster aldri). Appen har en innebygd tilpasning for dette i
`main.py`; Python 3.12/3.13 fungerer uten den.

Ekstra krav i denne utgaven: `aiohttp` og `qrcode`
(`pip install -r requirements.txt`). Bygges til .app med
`pyinstaller trainer_app_mac.spec` (se "Bygge til .app (macOS)").

## Oppsett

```bash
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

**macOS-notis:** Du må gi terminalen/appen Bluetooth-tilgang under
Systeminnstillinger → Personvern og sikkerhet → Bluetooth første gang
du kjører appen.

**Windows-notis:** Bluetooth må være aktivert og trainer må ikke være
paret/tilkoblet i Windows' egne Bluetooth-innstillinger samtidig (kan
gi konflikt med `bleak`).

## Hvordan bruke

1. Skru på trainer, trå litt for å "vekke" den. Hvis du har koblet til
   før og krysset av "Husk denne traineren", prøver appen å koble til
   automatisk ved oppstart - ingen manuell handling nødvendig.
2. "Søk etter trainer" → velg fra listen → "Koble til" (kun nødvendig
   første gang, eller hvis automatisk tilkobling feiler)
3. (Valgfritt) Samme for pulsbelte: "Søk etter pulsbelte" → velg →
   "Koble til pulsbelte". Dette er en helt separat BLE-tilkobling fra
   trainer. Er pulsbelte tilkoblet, brukes alltid dets verdi fremfor
   trainerens egen (hvis den har en).
4. Velg en økt - enten fra biblioteket (nedtrekksliste, filtrerbar på
   kategori) eller "Last inn .zwo-fil" for en enkeltstående fil.
   Biblioteket kommer ferdig fylt med 8 forskningsbaserte programmer
   (terskel/FTP, VO2maks, utholdenhet, anaerob/sprint) - se
   "Innebygde treningsprogrammer" under.
5. Sett riktig FTP (watt)
6. "Start økt" - trainer justeres automatisk (ERG-modus) gjennom økten.
   Under økten vises: hvilket steg du er i, tid brukt/igjen i
   gjeldende steg, gjenstående tid totalt, og en rød markør som
   beveger seg langs profilgrafen for hele økten.
   ERG-modus kan slås av når som helst med avkrysningsboksen i
   kontrollraden - nyttig for fri oppvarming/nedkjøring, eller for
   sprint-økter der traineren ikke rekker å justere motstand raskt nok.
7. Ved slutt: velg hvor `.fit`-filen skal lagres, last den opp til
   Strava/Garmin Connect manuelt

## Legge inn egne økter i biblioteket

"Importer mappe med .zwo-filer" leser inn alle `.zwo`-filer i en valgt
mappe og legger dem i biblioteket under kategorien "Egen". Allerede
importerte økter (matchet på navn) hoppes automatisk over ved gjentatt
import, så det er trygt å kjøre import på nytt av samme mappe.

## Innebygde treningsprogrammer

Biblioteket fylles automatisk med 8 programmer ved første oppstart,
bygget på etablert treningsvitenskap (ikke tilfeldig plukkede
enkeltstudier):

- **Terskel/FTP:** Sweet Spot 2x20 (88-94% FTP), Terskelintervaller 3x10 (100% FTP)
- **VO2maks:** Norsk 4x4 (Helgerud et al.), 30/15-intervaller (Rønnestad et al.)
- **Utholdenhet:** Zone 2 grunntrening, kort (45 min) og lang (90 min) variant,
  basert på Seiler & Tønnessens polariserte modell
- **Anaerob/sprint:** Sprint-intervaller 6x15s, Over-Under 3x12 (laktattoleranse)

Full begrunnelse for hver økt står i `data/seed_library.py` og vises
også som beskrivelse i biblioteket i appen.

## Treningsplan (ukekalender for all trening)

"Treningsplan" åpner en ukekalender med sju kolonner (mandag-søndag) som viser
**all** trening i planen - sykkel, løp, svøm og styrke - med fargekode og
ikon per idrett. En dag kan ha flere økter.

- **Klikk på en økt** for å se detaljene (intervaller, pace, øvelser) i
  panelet under kalenderen.
- **Sykkeløkter** med `.zwo` har en grønn "▶ Last inn"-knapp rett på kortet
  (eller dobbeltklikk på kortet), som laster økta inn i hovedvinduet. Dette
  gjelder også de innebygde 4- og 8-ukers sykkelplanene.
- **Flytt økter med drag and drop:** Dra et kort til en annen dag i samme
  uke. Er det en løpeøkt som allerede ligger i Garmin-kalenderen, spør appen
  om den skal flyttes der også (den gamle slettes i Garmin og legges inn på
  ny dato).
- **"Fullført"** krysses av per økt og lagres i `library.db`.
- **Ukesummen** øverst viser tid per idrett, totaltid og antall fullførte økter.
- **Startdato:** Har planen en startdato, vises datoene, dagens dato
  markeres, og kalenderen åpner automatisk på inneværende uke ("Denne uka"
  hopper tilbake dit). Sett eller endre den med "Sett startdato".
- **Løpeøkter til Garmin-klokka:** Velg en løpeøkt og trykk "⌚ Send til
  Garmin-klokka". Økta lastes opp til Garmin Connect som en strukturert
  treningsøkt (oppvarming, intervaller med pacemål, pauser, nedjogg) og
  legges i Garmin-kalenderen på riktig dato. Synkroniser klokka, så ligger
  den under Trening → Kalender. Bruker samme Garmin-pålogging som
  .fit-opplastingen. Økter i fortida lastes opp uten kalenderdato.
  "⌚ Send ukas løpeøkter til Garmin" sender alle løpeøkter fra i dag og ut
  uka i én operasjon. Sendte økter merkes med ⌚ på kortet, og sendes de på
  nytt, erstattes den gamle versjonen i Garmin i stedet for å lage duplikat.
  Pacemålet er bygget etter Garmins kjente JSON-format, men ikke verifisert
  mot en ekte klokke ennå - sjekk den første økta.
- **Slett plan** fjerner planen og fremdriften i den. Sykkeløktene i
  biblioteket beholdes.

De innebygde planene ("8-ukers FTP-bygging" m.fl.) vises i samme kalender.
Eksisterende `library.db` oppgraderes automatisk ved første oppstart -
gamle planer og avkrysninger beholdes.

### Lag egne planer med AI (f.eks. Claude)

Trykk "🤖 Kopier AI-prompt" i Treningsplan-vinduet (eller åpne
`AI_PROMPT_treningsplan.md`). Lim prompten inn i en ny samtale hos f.eks.
Claude, fyll inn delen "Om meg" (FTP, terskelpace, mål, timer per uke,
skader, startdato), og importer planfila du får tilbake med "Importer
plan-fil". Prompten dekker sykkeløkter for rulla (.zwo), løpeøkter med
pacemål for Garmin-klokka, og svøm/styrke.

Planfila sjekkes før import. Er noe galt (f.eks. ugyldig pace, dag utenfor
0-6 eller ødelagt .zwo-XML), avvises hele fila med en melding om hvilken
økt som er feil - lim meldingen inn i samme AI-samtale og be om en rettet
fil. Har en sykkeløkt samme navn som en eksisterende økt i biblioteket,
men annet innhold, legges den inn med et tall bak navnet i stedet for å
gjenbruke den gamle.

### Planfil-format (`ergtrener-plan-v2`)

```json
{
  "format": "ergtrener-plan-v2",
  "name": "Min plan",
  "description": "...",
  "total_weeks": 2,
  "start_date": "2026-10-12",
  "sessions": [
    {"week_number": 1, "day_of_week": 1, "sport": "sykkel",
     "workout_name": "VO2 5x3", "workout_category": "egen", "zwo_content": "<workout_file>...</workout_file>"},
    {"week_number": 1, "day_of_week": 2, "sport": "løp", "title": "Intervaller 5x3 min",
     "duration_min": 50, "details": "15 min oppvarming ...", "note": "",
     "garmin_steps": [
       {"type": "warmup", "duration_s": 900},
       {"type": "repeat", "count": 5, "steps": [
         {"type": "interval", "duration_s": 180, "pace": ["4:40", "4:35"]},
         {"type": "recovery", "duration_s": 120}]},
       {"type": "cooldown", "duration_s": 600}]},
    {"week_number": 1, "day_of_week": 3, "sport": "svøm", "order_in_day": 0,
     "title": "Svøm med klubben", "duration_min": 60}
  ]
}
```

`sport` er en av `sykkel`, `løp`, `svøm`, `styrke`, `annet`. `day_of_week`
er 0 = mandag ... 6 = søndag. `order_in_day` styrer rekkefølgen når flere
økter ligger på samme dag. Økter med `zwo_content` legges i biblioteket
(gjenbrukes hvis navnet finnes fra før). Eldre `ergtrener-plan-v1`-filer
kan fortsatt importeres.

`garmin_steps` (valgfritt, for løp) beskriver økta slik den sendes til
Garmin-klokka. Stegtyper: `warmup`, `interval`, `recovery`, `rest`,
`cooldown` og `repeat` (med `count` og `steps`). `pace` er min/km som
`[tregeste, raskeste]`. Uten `garmin_steps` sendes økta som ett steg på
planlagt varighet.

## Garmin Connect-opplasting

**Viktig å forstå:** Garmins offisielle Developer Program krever
partner-godkjenning (forretningssøknad) og er ikke tilgjengelig for
enkeltpersoner - nye søknader er dessuten rapportert satt på pause i
2026. Opplastingen her bruker i stedet det uoffisielle
`python-garminconnect`-biblioteket, som logger inn med din egen
Garmin-konto og snakker med de samme interne endepunktene som Garmin
Connect-nettsiden/appen selv bruker. Dette er mye brukt i praksis, men
er reverse-engineert - ikke en garantert stabil, offisiell API. Bruk på
eget ansvar.

Slik setter du det opp:
1. Fyll inn Garmin-epost og -passord i "Garmin Connect"-raden i Innstillinger
2. "Lagre pålogging" - lagres i klartekst i `garmin_credentials.json`
   ved siden av `main.py`. **Ikke del denne filen med noen.**
3. "Test pålogging" - logger inn (uten å laste opp noe) og bekrefter at
   e-post/passord faktisk fungerer, med tydelig grønn/rød tilbakemelding.
   Nyttig å sjekke først, i stedet for å oppdage feil pålogging etter en
   hel treningsøkt.
4. Etter en avsluttet økt: "Last opp siste økt til Garmin" laster opp
   den nyeste `.fit`-filen. Dette fungerer likt uansett om økten ble
   fullført eller avsluttet tidlig - "Avslutt og lagre"/"Avslutt løype"
   kan brukes når som helst, og det som er gjennomført så langt lagres
   og kan lastes opp (akkurat som å stoppe en opptak tidlig på en
   Garmin-klokke).

Opplasting skjer kun manuelt (ikke automatisk) når du trykker knappen.

## Bygge til .exe (Windows)

Dobbeltklikk `bygg_windows.bat` på en Windows-PC med Python 3.13. Skriptet
lager et eget Python-miljø, installerer pakkene og bygger med
`trainer_app_windows.spec`. Resultatet havner i `dist\ErgTrener\`. Se
`LES_MEG_WINDOWS.txt` for flytting av data fra en eldre versjon.

## Bygge til .exe (auto-py-to-exe, eldre fremgangsmåte)

`auto-py-to-exe-config.json` i prosjektroten kan importeres direkte:

1. `pip install auto-py-to-exe --break-system-packages`
2. `auto-py-to-exe`
3. I nettleservinduet som åpnes: fanen "Configuration" → "Import Config From JSON" → velg `auto-py-to-exe-config.json`
4. Sjekk at "Script Location" peker på riktig `main.py` på din maskin (stien var relativ ved eksport, kan trenge justering)
5. Trykk "Convert .py to .exe"

**Standardvalg i konfigurasjonen, og hvorfor:**
- **Onedir (ikke onefile):** raskere oppstart og enklere å feilsøke enn ett samlet exe-fil. Bytt til onefile i GUI-et når alt fungerer, hvis du vil ha én fil å distribuere.
- **Konsoll aktivert:** viser feilmeldinger direkte i et konsollvindu i tillegg til `app.log`. Skru av ("Window Based") for en ren GUI-opplevelse når du er trygg på at alt fungerer.
- **`collect_all` for bleak/winrt/pycycling/garminconnect/garth/pyqtgraph:** disse pakkene har en tendens til at PyInstaller ikke finner alle undermoduler automatisk. `collect_all` er en bred, litt "brute force"-tilnærming som tar med alt - tryggere enn å prøve å liste opp nøyaktig hvilke undermoduler som trengs.

**Mest sannsynlige feilkilde:** `bleak` sin Windows-backend (`winrt`) er kjent for å være vriene med PyInstaller, siden den laster undermoduler dynamisk. Hvis den bygde exe-filen ikke finner trainer ved skanning (men fungerte fint som vanlig Python-script), er det første stedet å se. Bygg da med **konsoll aktivert** og se etter `ModuleNotFoundError` i konsollvinduet - legg til den spesifikke modulen under "Hidden Imports" i GUI-et.

**Viktig teknisk detalj allerede løst:** appen lagrer database/innstillinger ved siden av selve programfilen. Dette håndterer nå både vanlig scriptkjøring og bygget exe riktig (se `config/app_paths.py`) - `library.db`, `device_profile.json`, `app_settings.json`, `garmin_credentials.json` og `app.log` havner i samme mappe som `ErgTrener.exe`, slik at de bevares mellom kjøringer.

## GPX-løyper med helningssimulering

"Last inn GPX-løype" leser en `.gpx`-fil (eksportert fra Strava, Garmin
Connect, Komoot e.l.) og bygger en løype med distanse/høyde/helning.
"Start løype" konfigurerer traineren for simuleringsmodus (basert på
totalvekt satt i Innstillinger) og begynner å style motstand etter
faktisk helning langs løypa mens du sykler.

**Slik fungerer det i praksis:** Fart hentes fra traineren selv (som
rapporterer den via FE-C `General FE Data`), ikke fra en egen
fartssensor. Etter hvert som du beveger deg fremover langs løypa
(fart × tid), regnes gjeldende helning ut og sendes til traineren.
Traineren simulerer selv realistisk treghet (akselerasjon/retardasjon)
ut fra innstilt totalvekt - samme prinsipp som Zwift bruker.

Kartvisningen er bevisst enkel og helt offline: en høydeprofil og en
topp-ned-form av traséen (ikke et ekte kartutsnitt med fliser/gater),
begge med en rød markør som følger posisjonen din langs løypa.

**Trainer-støtte:** helningssimulering fungerer for både Tacx
FE-C-over-BLE (Neo/Neo 2T) og standard FTMS-trainere (f.eks. Wahoo
KICKR-serien). Tilkobling, ERG-modus og effekt/kadence-avlesning bruker
allerede en generisk FTMS-vei, så disse fungerer for alle FTMS-trainere
uten noen trainer-spesifikk kode. FTMS-spesifikasjonen har ingen egen
"sett rytterens vekt"-kommando, så for FTMS-trainere hoppes selve
vekt-konfigurasjonen over (traineren bruker sin egen forhåndsinnstilte
verdi - sett den i produsentens app hvis relevant).

**Ikke testet mot ekte FTMS-maskinvare (Wahoo e.l.) ennå** - bygget mot
offisiell Bluetooth SIG-spesifikasjon og verifisert mot `pycycling`s
tilsvarende wrapper, men som med Tacx FE-C første gang, kan det hende
byte-oppløsning eller skalering trenger justering ved faktisk test.

## Bygge til .app (macOS)

**Må bygges på en Mac** - PyInstaller kryss-kompilerer ikke, så dette
kan ikke gjøres fra Windows/Linux. Bruker en tilpasset `.spec`-fil i
stedet for `auto-py-to-exe`s enkle JSON-konfig, fordi Bluetooth-
tillatelsen krever en `Info.plist`-nøkkel som ikke er tilgjengelig i
det enkle grensesnittet.

1. På en Mac: `pip install -r requirements.txt pyinstaller`
2. `pyinstaller trainer_app_mac.spec`
3. Resultatet er `dist/ErgTrener.app` - dobbeltklikk for å starte

**Bluetooth-tillatelse:** `trainer_app_mac.spec` inkluderer
`NSBluetoothAlwaysUsageDescription` i `Info.plist`. Uten denne nekter
macOS Bluetooth-tilgang stille, uten forklarende feilmelding - appen
vil bare aldri finne noen enheter ved skanning. Første gang du åpner
appen ber macOS om Bluetooth-tillatelse; godkjenn den i dialogboksen
(eller senere under Systeminnstillinger → Personvern og sikkerhet →
Bluetooth).

**Gatekeeper/sikkerhetsvarsel:** siden appen ikke er signert med et
Apple Developer ID-sertifikat, vil macOS trolig vise "kan ikke
verifiseres"/"skadet"-varsel ved første åpning. For bruk på din egen
Mac: høyreklikk `ErgTrener.app` → "Åpne" (ikke dobbeltklikk) første
gang, og bekreft i dialogen som dukker opp. Dette omgår varselet uten
å måtte signere appen. Skal du dele appen med andre, trenger du et
Apple Developer-abonnement for ordentlig signering/notarisering.

**Datalagring:** `library.db`, `app_settings.json` osv. havner i
`~/Library/Application Support/ErgTrener/` (standard macOS-konvensjon
for appdata), ikke inni selve `.app`-pakken - se `config/app_paths.py`.

**Ikke testet mot et faktisk macOS-bygg ennå** - `bleak` sin
CoreBluetooth-backend er generelt mer PyInstaller-vennlig enn Windows
sin WinRT-backend (mindre dynamisk modul-lasting), men skulle
skanning/tilkobling oppføre seg uventet i den bygde appen, er samme
fremgangsmåte som med Windows-exe-en verdt å følge: bygg med
`console=True` i spec-filen midlertidig, og se etter feilmeldinger i
terminalen du starter appen fra.

## Restitusjon: HRV, søvn og hvilepuls fra Garmin

"Restitusjon" i hovedvinduet henter helsedata fra Garmins **offisielle,
gratis Personal API** (lansert høsten 2026): HRV, søvn og søvnscore,
hvilepuls, Body Battery, stress og aktiviteter for de siste 42 dagene.

Vinduet viser:
- **Dagsform** (grønn/gul/rød) ut fra dine egne normalverdier: HRV i natt
  mot Garmins normalområde, hvilepuls mot snittet, HRV- og søvnsnitt siste
  7 dager. Veiledende, ikke medisinsk råd.
- Grafer for HRV (med normalområdet skravert) og hvilepuls.
- Tabell for de siste 14 dagene og Garmin-aktivitetene i samme periode.

Ingen ekstra installasjon trengs: appen har en innebygd klient med de
samme kallene som Garmins egen Python-pakke (som krever Python 3.12+).

**Oppsett:**
1. Lag en nøkkel på [Garmin Connect → Innstillinger → Personal API Key](https://connect.garmin.com/app/settings/personalApiToken)
   (velg utløp, f.eks. 1 år, og kopier nøkkelen - den vises bare én gang).
2. Lim den inn i Restitusjon-vinduet, kryss eventuelt av for utløpsdato,
   og trykk "Lagre nøkkel". Appen tester nøkkelen med en gang.
3. "Hent data fra Garmin".

Nøkkelen lagres i `garmin_personal_api_key.json` i programmappa (kun lesbar
for din bruker), og tokenet i `garmin_personal_token.json`. **Del aldri
disse filene, og lim aldri nøkkelen inn i en chat.** Appen varsler når det
er under 14 dager til nøkkelen utløper.

**Rapport for analyse:** Hver henting lagres i `rapporter/garmin_helse_<dato>.json`.
"Lagre rapport for analyse …" lagrer en kopi du kan laste opp til f.eks.
Claude før neste treningsblokk planlegges. Rapporten inneholder både
ErgTreners tolkning og Garmins rådata (men ikke nøkkelen).

**Begrensninger:** Personal API-et kan bare lese. Å sende løpeøkter til
klokka bruker fortsatt den uoffisielle Garmin-påloggingen (se under).
Garmin dokumenterer ikke alle JSON-feltene, så tolkningen er bygget på
feltnavnene Garmin Connect ellers bruker - mangler en verdi i tabellen,
ligger rådataene uansett i rapporten. Rate-grenser er ikke publisert, så
hent gjerne én gang om dagen, ikke oftere.

## Importere fra TrainingPeaks

Ingen egen kode for dette - TrainingPeaks sin offisielle API tar ikke
imot søknader for personlig bruk i det hele tatt (strengere enn Garmin),
og det finnes ingen stabilt vedlikeholdt uoffisielt bibliotek å bruke i
stedet (kun skjøre løsninger basert på nettleser-sesjonscookies som må
fornyes manuelt).

**Fungerende snarvei:** TrainingPeaks lar deg eksportere enkeltøkter
direkte som `.zwo`-filer fra nettsiden (høyreklikk økten i kalenderen
→ last ned). Last ned økten(e) til en mappe og bruk "Importer mappe
med .zwo-filer" - fungerer med det som allerede finnes i appen.

## Eksportere og dele økter/planer

- **"Eksporter valgt økt"** lagrer den valgte biblioteks-økten som en
  frittstående `.zwo`-fil, klar til å sendes til andre eller åpnes i
  Zwift/andre kompatible apper.
- **"Eksporter denne planen"** (i treningsplan-dialogen) lagrer en hel
  flerukersplan som én selvstendig JSON-fil - inkludert full `.zwo`-XML
  for hver økt i planen, slik at mottakeren ikke trenger å ha de samme
  øktene i biblioteket sitt fra før.
- **"Importer plan-fil"** leser en slik JSON-fil tilbake inn. Økter som
  allerede finnes (matchet på navn) gjenbrukes i stedet for å
  dupliseres. Navnekollisjon på selve planen løses automatisk med et
  tall i parentes (f.eks. "Min plan (2)").

Biblioteket støtter flere flerukersplaner side om side - plan-dialogen
har en nedtrekksliste for å bytte mellom dem.

## Historikk og fremgang over tid

Hver gang du avslutter en økt eller løype (uansett om den ble fullført
eller stoppet tidlig), lagres en oppsummeringsrad i `library.db`: dato,
navn, varighet, snitt-/maks-effekt, snittpuls/-kadence, og **FTP-verdien
som var aktiv akkurat da** - avgjørende for å tolke tallene riktig
senere.

**Automatisk FTP-testdeteksjon:** Kjører du "FTP-test 20 min" (eller en
annen økt med et FreeRide-segment på minst 10 minutter), gjenkjenner
appen automatisk testdraget og regner ut snitteffekt i akkurat det
tidsvinduet (ikke hele økten - oppvarmingen teller ikke med). Ny FTP
beregnes med samme 95%-faktor som selve testøkten er bygget på
(Coggan-protokollen), og du blir spurt om du vil oppdatere FTP-en din -
den endres aldri automatisk uten at du bekrefter.

**"Fremgang"-knappen** åpner en visning med:
- En trappetrinn-graf over FTP over tid, med røde markører der en
  faktisk FTP-test ble bekreftet
- En liste over alle gjennomførte økter med nøkkeltall

## Hopp over steg / distanse i strukturerte økter

**"Hopp over steg ⏭"** i kontrollraden hopper rett til starten av neste
steg i en pågående strukturert økt - nyttig hvis et intervall føles
unødvendig hardt/lett en gitt dag. Hopper du forbi siste steg, avsluttes
økten naturlig, akkurat som om den var fullført på vanlig vis.

**Distanse logges nå også for strukturerte økter** (tidligere kun for
GPX-løyper), basert på fart rapportert fra selve traineren. Vises live
i grensesnittet, og tas med i `.fit`-eksporten (både per datapunkt og
som totaldistanse) - Garmin Connect viser dermed distanse/fart for
økten i tillegg til effekt, ikke bare "0 km" slik ERG-økter vanligvis
fremstår andre steder.

## Automatisk reconnect ved brutt BLE-forbindelse

Hvis Bluetooth-forbindelsen til trainer eller pulsbelte brytes uventet
midt i en økt, prøver appen nå automatisk å koble til på nytt i
bakgrunnen (samme adresse, opptil 10 forsøk med noen sekunders
mellomrom), i stedet for at appen bare fryser eller mister kontakten
stille. Statuslinjen viser fremdriften ("Koblet fra - prøver på nytt
(3/10)..."). Lykkes ingen av forsøkene, får du beskjed om å koble til
manuelt i Innstillinger igjen. Bevisst frakobling (du trykker selv,
eller appen lukkes) trigger aldri disse forsøkene.

## Om fart i ERG-modus

I ERG-modus er effekt og kadence/gir frikoblet, og rullas egen fart er
bare en intern simulering som ikke gjenspeiler faktisk fremdrift
(særlig urealistisk lav ved lav effekt). Derfor **beregner appen nå
farten selv fra effekt og totalvekt** (Innstillinger) på flat vei, med
samme fysikkmodell som brukes ellers (rullemotstand, luftmotstand,
drivlinjetap). Den beregnede farten brukes til fartsvisning, distanse
(km) og verdiene som lagres i .fit-filen. Merkelappen i GUI viser
"(beregnet fra watt/vekt)".

Slår du av ERG-avkrysningen i en økt, brukes rullas egen fart igjen
hvis den rapporterer det. På GPX-løyper brukes alltid rullas fart (den
kommer fra reell helningssimulering).

Totalvekten sendes fortsatt til traineren ved oppstart av alle økter
(feiler dette, hindrer det aldri at økten starter).

## Fartsestimering uten fartssensor

Trainere som verken har FTMS-fart (Indoor Bike Data) eller Tacx
FE-C-fart (typisk enklere trainere med kun Cycling Power Service)
rapporterer normalt ingen fart i det hele tatt - noe som tidligere
gjorde både GPX-løyper og distanse-logging umulig for akkurat den
trainer-typen. Appen faller nå automatisk tilbake til en enkel
fysikkbasert fartsestimering (effekt + helning + typiske Crr/CdA-
verdier) når traineren selv ikke rapporterer fart. Presisjonen er ikke
kalibrert til din faktiske sykkelposisjon/dekk, så bruk det som en
fornuftig tilnærming - ikke konkurransepresis pacing.

## Flere innebygde flerukersplaner

Biblioteket har nå tre ferdige planer i stedet for én:
- **"8-ukers FTP-bygging"** - terskel- og VO2maks-fokusert
- **"8-ukers Utholdenhet/Grunntrening"** - polarisert, mest lav
  intensitet, kun én kvalitetsøkt i uken - god grunnperiode
- **"4-ukers Vedlikeholdsplan"** - kun 2 økter i uken, for travle
  perioder der målet er å holde formen ved like, ikke bygge videre

## Fri modus (ERG av / FreeRide, f.eks. FTP-testen)

Når ERG er slått av, eller økta er i et FreeRide-steg (testintervallene i
"FTP-test 20 min"), setter appen rulla i **simuleringsmodus** med 1 %
helning og gjentar kommandoen hvert 2. sekund - slik Zwift gjør. Motstanden
følger da fart og gir: du styrer effekten selv med gir og kadens. Tidligere
sendte appen ingenting i fri modus, og enkelte ruller sto da uten motstand.
Når ERG slås på igjen eller FreeRide-steget er ferdig, sendes ERG-målet
umiddelbart på nytt. Helningen kan endres med konstanten
`FREE_MODE_GRADE_PERCENT` i `workout/engine.py`. +/- watt-knappene har ingen
effekt i fri modus.

## Kjente begrensninger

- **Én trainer om gangen** - ingen støtte for flere samtidige trainer-tilkoblinger
- **FTMS-trainere (Wahoo, Elite m.fl.)** er bygget etter standarden, men bare Tacx er testet mot ekte maskinvare
- **Pacemål for løpeøkter til Garmin-klokka** er ikke verifisert mot ekte klokke ennå
