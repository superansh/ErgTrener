# ErgTrener – brukerveiledning

ErgTrener styrer en smart sykkelrulle (Tacx og andre rulle med FTMS) fra Mac eller
Windows. Du kan kjøre strukturerte økter der rulla holder wattmålet for deg, eller
sykle virtuelle løyper på kart og i 3D der rulla kjennes tyngre i motbakkene.

**Innhold**

1. [Kom i gang](#1-kom-i-gang)
2. [Hovedvinduet](#2-hovedvinduet)
3. [Strukturerte økter](#3-strukturerte-økter)
4. [Løyper på kart](#4-løyper-på-kart)
5. [3D-visning](#5-3d-visning)
6. [Mobilen som fjernkontroll](#6-mobilen-som-fjernkontroll)
7. [Sykle sammen](#7-sykle-sammen)
8. [Treningsplan](#8-treningsplan)
9. [Fremgang og restitusjon](#9-fremgang-og-restitusjon)
10. [Garmin Connect](#10-garmin-connect)
11. [Verktøy-menyen](#11-verktøy-menyen)
12. [Lagring, sikkerhetskopi og deling](#12-lagring-sikkerhetskopi-og-deling)
13. [Nye versjoner](#13-nye-versjoner)
14. [Problemer og løsninger](#14-problemer-og-løsninger)

---

## 1. Kom i gang

**Første gang du åpner appen**

- **Mac:** appen er ikke signert av Apple. Høyreklikk på ErgTrener og velg «Åpne»
  første gang. Gi tillatelse til Bluetooth når Mac-en spør (eller i
  Systeminnstillinger → Personvern og sikkerhet → Bluetooth).
- **Windows:** trykk «Mer informasjon» → «Kjør likevel» hvis SmartScreen advarer.
  Rulla og pulsbeltet skal **ikke** pares i Windows' Bluetooth-innstillinger; appen
  kobler til dem selv.

**Koble til rulla og pulsbeltet** (gjøres én gang)

1. Trykk **Innstillinger** i sidemenyen til venstre.
2. Trå litt på sykkelen så rulla våkner, og trykk **Søk etter trainer**.
3. Velg rulla i lista og trykk **Koble til**. La «Husk denne traineren» stå på, så
   kobler appen til automatisk neste gang.
4. Har du pulsbelte: **Søk etter pulsbelte** → velg → **Koble til pulsbelte**.
   Uten belte brukes pulsen fra rulla hvis den har det.
5. Fyll inn **FTP (watt)** og **Totalvekt rytter+sykkel (kg)**. FTP brukes til å
   regne ut watt i øktene, vekten til hvor tunge bakkene blir og til farten.

Nederst i sidemenyen ser du hele tiden hva som er tilkoblet, for eksempel
«Trainer: Tacx Neo | Pulsbelte: HRM-Pro | FTP: 250 W».

**Første økt på 1 minutt:** trykk **Økter** i sidemenyen, velg en økt i lista
(f.eks. «Sweet Spot 2x20»), trykk **Last valgt økt** og så **Start økt**.

---

## 2. Hovedvinduet

Hovedvinduet har en **sidemeny** til venstre og innholdet til høyre.

### Sidemenyen

Fra toppen og ned:

| Del | Hva den gjør |
|---|---|
| **I dag** | Dagens økt fra treningsplanen og resten av uka (se under). |
| **Økter** | Økt-biblioteket og selve øktvisningen ([kap. 3](#3-strukturerte-økter)). |
| **Løyper** | Virtuelle turer på kart og i 3D ([kap. 4](#4-løyper-på-kart)). |
| **Sykle sammen** | Sykle samme løype som andre over internett ([kap. 7](#7-sykle-sammen)). |
| **Fremgang** | Åpner en dialog med FTP over tid, belastning per uke og alle fullførte økter ([kap. 9](#9-fremgang-og-restitusjon)). |
| **Restitusjon** | Åpner en dialog med HRV, søvn og hvilepuls fra Garmin ([kap. 9](#9-fremgang-og-restitusjon)). |
| **Treningsplan** | Åpner ukekalenderen med planlagte økter ([kap. 8](#8-treningsplan)). |
| Tilkoblingsstatus | Viser rulle, pulsbelte og FTP. |
| **Innstillinger** | Rulle, pulsbelte, FTP, vekt, lyd og Garmin-innlogging. |
| **Verktøy** | Lage økter, import/eksport, løyper, mobil, data ([kap. 11](#11-verktøy-menyen)). |
| **Hjelp** | Åpner denne veiledningen. |

**I dag**, **Økter**, **Løyper** og **Sykle sammen** er sider du bytter mellom. **Fremgang**,
**Restitusjon** og **Treningsplan** åpner egne dialoger oppå vinduet.

### Startsiden

Er en treningsplan aktiv, det vil si at dagens dato ligger innenfor planperioden,
starter appen på **I dag**. Ellers starter den på **Økter**.

### «I dag»

- Øverst står dato, planens navn og hvilken uke du er i («uke 3 av 8»).
- **Dagens økt** vises som et kort med beskrivelse. Trykk **▶  Last dagens økt** for å
  laste den på rulla, og kryss av **Fullført** når den er gjort. Har økta ingen
  .zwo-fil knyttet til seg, står det «Ingen .zwo-økt knyttet til denne».
- **Denne uka** viser resten av ukas økter, med samme **Fullført**-avkrysning og
  last-knapp.
- På en **hviledag** står det at det ikke er planlagt noe, og du ser hvilken økt som
  kommer neste gang.
- Er ingen plan aktiv, står det «Ingen aktiv treningsplan». Trykk **Åpne treningsplanen**
  for å velge eller starte en plan.

### Live-tall

Mens du sykler vises live-tall som fliser: **Effekt**, **Mål**, **Puls**, **Kadens**
og **Fart**. På Effekt-flisen vises i tillegg snittet de siste 3 sekundene, for
eksempel «(3 s: 212)». «---» betyr ingen data.

Under flisene står **tidskortet** for strukturerte økter. Øverst ser du hva du holder
på med: «Drag 2 av 3», «Pause før drag 3 av 3», «Oppvarming» eller «Nedtrapping».
**Steg igjen** teller ned med store tall, og **Gjenstår totalt** viser resten av
økta. Linjene viser hvor langt du har kommet i steget og i hele økta. Kortet er
oransje under drag, grønt i pauser og gult når økta er satt på pause.

### Lagret-banner

Når en økt er lagret, kommer et banner øverst: «✓ Økta er lagret: …» med knappen
**Last opp til Garmin**. Trykk **✕** for å skjule banneret.

Har du kjørt samme økt før, viser banneret også en sammenligning, for eksempel
«Forrige gang (12.11): 238 W snitt · 148 bpm → i dag 245 W · 145 bpm».

Under står **Hvordan var økta?** med knappene 1–10 (opplevd anstrengelse, RPE:
1–2 svært lett, 3–4 lett, 5–6 moderat, 7–8 hardt, 9–10 maks). Ett trykk på et tall
lagrer med en gang. Du kan også skrive et kort notat og trykke **Lagre**. Fra
mobilen kan du gi RPE i 30 minutter etter økta ([kap. 6](#6-mobilen-som-fjernkontroll)).
Vil du endre senere, gjør du det i **Fremgang** (dobbeltklikk på økta eller
**Anstrengelse og notat …**).

### Låste knapper

Mens en økt eller løype pågår, er knappene som laster en ny økt eller løype låst,
slik at du ikke bytter underveis. De åpnes igjen når økta er avsluttet.

---

## 3. Strukturerte økter

En strukturert økt er en serie steg med watt-mål (oppvarming, intervaller,
nedtrapping). Øktene er i .zwo-format, samme som Zwift og TrainerRoad bruker.

**Knapper og valg under økta**

| Knapp / valg | Forklaring |
|---|---|
| **Start økt** | Starter. Krever at rulla er tilkoblet. |
| **Pause** / **Fortsett** | Klokka og opptaket stopper. Rulla går ned til 40 W. Etter pause trappes watten mykt opp igjen. |
| **Avslutt og lagre** | Kan trykkes når som helst. Det du har gjort lagres. |
| **ERG-modus (automatisk motstand)** | **På:** rulla holder wattmålet uansett gir og tråkkfrekvens. **Av:** du styrer selv med girene (rulla står på 1 % stigning). |
| **−1 W / +1 W** | Juster wattmålet litt for resten av økta. |
| **−5 % / +5 %** | Gjør hele økta lettere eller tyngre (50–150 %). Står i «Justering: +0 W · 100 %». |
| **Pulsstyrt** | Kryss av og velg målpuls. Appen justerer watten sakte (hvert 15. sekund) for å holde pulsen. Krever pulsdata. |
| **Hopp over steg ⏭** | Går rett til neste steg. |

### Vis økta som Vanlig, Kart eller 3D

På **Økter**-siden kan en strukturert økt vises på tre måter:

| Visning | Hva du ser |
|---|---|
| **Vanlig** | Profil av økta og graf over watt i sanntid. |
| **Kart** | ERG styrer som vanlig, men du «sykler» langs en løype på kartet. |
| **3D** | Som Kart, og åpner 3D-visningen i nettleseren. |

I **Kart** og **3D** velger du løype i nedtrekkslista **Løype:**, som viser GPX-filene
i løypemappa. Du kan også trykke **Last inn GPX …** for å hente en annen fil. I **3D**
åpner du visningen med **🏔 Åpne 3D**. Valget av visning huskes til neste gang.

- Wattmålet styres fortsatt av økta, og helningen påvirker **ikke** motstanden.
- Farten på kartet regnes ut fra watt, vekt og bakken.
- Når du kommer til enden av løypa, begynner en ny runde.

Under knappene ser du steg, tid i steget, tid igjen, distanse og fart, hva som kommer
**Neste**, en profil av hele økta med markør, og en graf over faktisk watt (gul)
mot mål (cyan). Det piper 3 sekunder før hvert stegbytte (kan slås av i
Innstillinger).

**FTP-test:** kjør «FTP-test 20 min» fra **Økter**. Testdelen kjøres uten ERG, så
du styrer selv. Etterpå regner appen ut ny FTP (95 % av snittet) og **spør** om den
skal brukes. FTP endres aldri uten at du sier ja.

**Når økta er ferdig** lagres den automatisk som .fit-fil (se
[kap. 12](#12-lagring-sikkerhetskopi-og-deling)). Du får valget **Last opp til
Garmin**, **Lagre kopi …** eller **Lukk**. Etterpå ligger banneret med **Last opp til
Garmin** igjen øverst i vinduet.

---

## 4. Løyper på kart

Her sykler du en virtuell tur. Rulla simulerer stigningen langs løypa, og et ekte
kart følger deg.

### Lage en løype

Trykk **🗺  Lag løype på kart** øverst på **Løyper**-siden (også under **Verktøy → Lag løype på kart (f.eks. Trondheim)**).

- **Ferdige turer:** velg for eksempel «Torvet – Skistua» i lista.
- **Egen tur:** klikk på kartet for å sette punkter. Ruta følger veiene automatisk
  et øyeblikk etter hvert klikk. **Angre siste** og **Tøm** retter feil.
- **Søk** etter et sted («Gråkallen», «Bakklandet») og velg «Legg til som punkt».
- **Profil:** Landevei, Tursykkel / sykkelvei eller Grus.
- **Tur-retur:** samme vei tilbake.
- Under ser du lengde, høydemeter og bratteste stigning, og en høydeprofil.
- Gi løypa et navn og trykk **Lagre og bruk**.

Høyden på broer og tunneler rettes automatisk, så du ikke «sykler ned i elva» på en
bro. Planleggeren trenger internett.

### Bruke en GPX-fil

**📂  Last inn GPX** øverst på **Løyper**-siden (eller **Verktøy → Last inn GPX-løype**) åpner en .gpx-fil, for eksempel en løype fra Strava,
Komoot eller et løp (Efjord-løypene ligger klare i mappa `loyper`).

### Sykle løypa

| Knapp | Forklaring |
|---|---|
| **Start løype** | Rulla går i simuleringsmodus. Motstanden følger stigningen. |
| **Pause** / **Fortsett** | Stopper klokka. Rulla går til flatt. |
| **↩ Snu** | Snur deg på stedet. Du sykler motsatt vei, og motbakke blir nedoverbakke. Trykk **↪ Snu tilbake** for å snu igjen. Perfekt til bakkeintervaller: kjør opp, snu og trill ned, snu. |
| **Avslutt løype** | Lagrer turen når som helst. |
| **🏔 3D-visning** | Åpner løypa i 3D i nettleseren ([kap. 5](#5-3d-visning)). |

Har du snudd, stopper ikke løypa av seg selv ved enden. Da står det «Syklet: x km»,
og det er hele distansen du har syklet som lagres.

**Kartet:** velg kartbakgrunn (Kartverket topo, Kartverket gråtone eller
OpenStreetMap) under kartet. **+** og **−** zoomer. Dra i kartet for å se deg rundt,
og trykk **◎** for å følge deg igjen. Tilbakelagt strekning er oransje.

Turen lagres med kartspor, så den vises på kart i Garmin Connect og Strava (som
«virtuell tur»).

---

## 5. 3D-visning

Trykk **🏔 3D-visning** i løypemodus (eller **🏔 Åpne 3D** på **Økter** i 3D-visning). Løypa åpnes i nettleseren med terreng,
Kartverkets kart og bygninger i 3D, og kameraet følger deg mens du sykler.

| Knapp | Visning |
|---|---|
| **Nær** | Lavt kamera tett bak sykkelen, mellom husene. |
| **Bak** | Kamera litt høyere bak sykkelen. |
| **Ovenfra** | Kartet rett ovenfra. |
| **Oversikt** | Hele løypa. |
| **⛶** | Fullskjerm. |

Siden husker hvilken visning du brukte sist. Drar du i kartet, slutter kameraet å
følge til du trykker en av knappene igjen. Øverst ser du watt, puls, kadens, fart,
helning og høyde, og nederst høydeprofilen.

**På TV eller nettbrett:** slå på mobilstyring ([kap. 6](#6-mobilen-som-fjernkontroll)),
og åpne samme adresse som mobilen bruker, med `/3d` på slutten (f.eks.
`http://192.168.1.20:8765/3d`). Tast PIN-koden første gang. Mange smart-TV-er har en
nettleser som klarer dette; ellers kan du speile skjermen fra Mac-en.

3D-visningen trenger internett.

---

## 6. Mobilen som fjernkontroll

Styr økta fra telefonen mens du sitter på sykkelen.

1. **Verktøy → Mobilstyring…** → **Slå på mobilstyring**.
2. Telefonen må være på **samme wifi**. Skann QR-koden eller skriv adressen som vises.
3. Tast den 6-sifrede PIN-koden. Telefonen huskes etterpå. Legg gjerne siden på
   Hjem-skjermen.

Første gang spør Mac-en om nettverkstilgang (svar **Tillat**), og Windows-brannmuren
spør (tillat på **Private nettverk**).

**På telefonen** ser du effekt og mål, puls, kadens, fart, tid og fremdrift. Du kan
**Start**, **Pause/Fortsett**, **Hopp over steg** (i løype: **↩ Snu**), **Stopp**,
justere watt (−5, −1, +1, +5) og slå ERG av og på. Når ingen økt går, kan du laste
neste planøkt eller en økt fra biblioteket. Skjermen holdes våken.

Etter at en økt er lagret, kan du gi **anstrengelse (RPE) 1–10** fra telefonen i
30 minutter.

Mens telefonen er koblet til, vises meldinger (som «Økt lagret») på telefonen i
stedet for som vinduer på datamaskinen.

**Sikkerhet:** bruk bare på hjemmenett. **Ny PIN** logger ut alle telefoner.

---

## 7. Sykle sammen

Sykle samme løype over internett sammen med andre. Alle må ha ErgTrener 2026.11.29b
eller nyere. Du trenger ingen konto.

**Lag eller bli med i en gruppe**

1. Trykk **Sykle sammen** i sidemenyen og skriv navnet ditt under **Ditt navn**.
2. Enten trykk **Lag gruppe**. Da får du en kode på 6 tegn som du sender til de
   andre (**Kopier** legger den på utklippstavla). Eller skriv inn koden du har fått
   og trykk **Bli med**.
3. Det er plass til 12 i gruppa. **Forlat gruppe** tar deg ut igjen.

**Leder og løype**

Den som lager gruppa er **leder** og velger løypa. Løypa sendes automatisk til de
andre. Mens du er med i en gruppe som deltaker, kan du ikke laste din egen løype.
Forsvinner lederen i mer enn 20 sekunder, blir den som har vært lengst i gruppa ny
leder.

**Start sammen**

Når lederen trykker **Start løype**, får alle som har **Hold følge** på (og rulla
tilkoblet) en nedtelling på 5 sekunder og starter automatisk.

**Hold følge**

- **På:** du holder lederens posisjon uansett hvor mange watt du trår. Motstanden
  følger bakken der du er.
- **Av:** du kjører i eget tempo, for eksempel et terskeldrag. Du ser fortsatt de
  andre som fargede prikker med navn på kartet, i høydeprofilen og i 3D.
- **På igjen:** du trekkes jevnt inn til lederen i løpet av ca. 20 sekunder. Er du
  mer enn 2 km unna, hopper du rett dit.
- Når lederen snur, snur de som holder følge. **↩ Snu** er av mens du følger.
- Hold følge kan også slås av og på fra mobilen ([kap. 6](#6-mobilen-som-fjernkontroll)).

**Deltakerlista** viser watt, avstand foran eller bak deg og om de andre holder følge
(«holder følge» eller «eget tempo»). Et kompakt gruppepanel med **Åpne**-knapp og
Hold følge vises også ved siden av kartet på **Løyper**-siden.

**Personvern:** bare visningsnavnet ditt og posisjon i løypa, watt, puls og kadens
sendes, via et relé på Cloudflare. Ingenting lagres etter at gruppa er tom.

**Eksempel:** dere sykler sammen opp mot Skistua med Hold følge på. Når du vil kjøre
et terskeldrag, slår du Hold følge av og tråkker i eget tempo mens du ser de andre
på kartet. Så slår du det på igjen og triller ned sammen med dem.

---

## 8. Treningsplan

Trykk **Treningsplan** i sidemenyen for en ukekalender. Dagens økt og resten av uka ser du også på **I dag**.

- Velg **Plan** øverst. Tre planer følger med: 8-ukers FTP-bygging, 8-ukers
  Utholdenhet/Grunntrening og 4-ukers Vedlikeholdsplan.
- **Sett startdato:** planen starter mandagen i uka du velger.
- **← Forrige uke / Denne uka / Neste uke →** blar.
- **Dra** en økt til en annen dag for å flytte den.
- Kryss av **Fullført** på kortet.
- **▶ Last inn** (eller dobbeltklikk) laster en sykkeløkt på rulla.
- Løpeøkter kan sendes til Garmin-klokka: **⌚ Send til Garmin-klokka** på én økt,
  eller **⌚ Send ukas løpeøkter til Garmin** for resten av uka.

**Lag din egen plan med AI:** trykk **🤖 Kopier AI-prompt**, lim inn hos for eksempel
Claude, fyll inn opplysningene om deg, og last ned planfila du får tilbake. Trykk
**Importer plan-fil** og velg den. Planen kan inneholde sykkel, løp, svømming og
styrke. Er noe galt i fila, sier appen hvilken økt som er feil, og meldingen kan
limes rett inn i AI-samtalen.

**Eksporter** lagrer planen som fil. **Slett plan** fjerner planen, men sykkeløktene
blir liggende i biblioteket.

**Planen på telefonen:** appen skriver fila **Treningsplan.html** i datamappa
([kap. 12](#12-lagring-sikkerhetskopi-og-deling)) når den starter, når du krysser av
**Fullført**, når du lukker treningsplanen og når du endrer FTP. Ligger datamappa i
iCloud Drive, åpner du den på iPhone i **Filer → iCloud Drive → ErgTrener →
Treningsplan.html**. Mac-en trenger ikke å være på. Fila viser denne og kommende
planer uke for uke, med dagens økter markert, ✓ for fullførte økter og stegene i
sykkeløktene med watt etter FTP-en din. Trykk på en økt for å se detaljene. Tips:
legg fila til som favoritt i Filer.

---

## 9. Fremgang og restitusjon

**Fremgang** (i sidemenyen) åpner en dialog som viser:

- FTP over tid (røde punkter er FTP-tester).
- Belastning per uke (TSS og timer) de siste 6 ukene.
- Alle fullførte økter med snitt- og maks-watt, NP, IF, TSS og puls, samt
  anstrengelse (RPE) og notat. Dobbeltklikk på en økt, eller velg
  **Anstrengelse og notat …**, for å endre dem.

**Restitusjon** (i sidemenyen) åpner en dialog som henter HRV, søvn, hvilepuls, Body Battery og stress fra Garmin:

1. Hent en **Personal API Key** i Garmin Connect (Innstillinger → Personal API Key).
2. Lim den inn og trykk **Lagre nøkkel** (og eventuelt **Test nøkkel**).
3. Trykk **⟳ Hent data fra Garmin (siste 42 dager)**.

Du får en dagsform (grønn, gul eller rød) ut fra dine egne normalverdier, grafer
og en tabell for de siste 14 dagene. **Lagre rapport for analyse …** lagrer en fil
du kan gi til Claude når treningen skal vurderes. Dette er veiledende, ikke
medisinske råd.

---

## 10. Garmin Connect

- Legg inn e-post og passord under **Innstillinger → Garmin Connect**, trykk
  **Lagre pålogging** og **Test pålogging**.
- Kryss av **Last opp til Garmin Connect automatisk når økta er lagret** for å slippe
  å trykke selv.
- Ellers: trykk **Last opp til Garmin** i banneret som vises når økta er lagret.
- **Verktøy → Importer fra Garmin** henter økter du har laget i Garmin Connect inn i
  biblioteket.
- Kryss av **Registrer økter som Garmin-enhet (for treningsbelastning og restitusjon)**
  under **Innstillinger**. Garmin regner bare ut treningsbelastning, restitusjonstid og
  treningsstatus for økter fra Garmin-enheter. Med dette valget sier .fit-filen at den
  kommer fra en Garmin Edge 840. Det krever puls i økta. Ikke sykle med klokka i
  aktivitetsmodus samtidig, ellers telles økta to ganger. Dette er en omvei mange bruker,
  og ikke offisielt støttet av Garmin. Økta vises i Garmin Connect med «Edge 840» som enhet.

Passordet lagres bare på denne maskinen, i klartekst. Garmin-koblingen bruker et
uoffisielt bibliotek, så den kan slutte å virke hvis Garmin endrer noe.

---

## 11. Verktøy-menyen

**Økter**

- **Design egen økt:** bygg en økt av segmenter (jevn effekt, oppvarming,
  nedtrapping, intervaller) i % av FTP. Se profilen mens du bygger, og **Lagre i
  biblioteket**.
- **Importer fra Garmin:** se [kap. 10](#10-garmin-connect).

**Import og eksport**

- **Importer mappe med .zwo-filer:** legger alle .zwo-filene i en mappe inn i
  biblioteket (f.eks. økter eksportert fra TrainingPeaks eller Zwift).
- **Last inn enkelt .zwo-fil:** kjør én fil uten å legge den i biblioteket.
- **Eksporter valgt økt:** lagre økta som er valgt på **Økter** som .zwo.

**Eksport**

- **Eksport til Obsidian/Claude…:** se [Eksport til Obsidian/Claude](#eksport-til-obsidianclaude) under.

**Løype**

- **Lag løype på kart**, **Last inn GPX-løype** og **Vis løypa i 3D (nettleser)**:
  se [kap. 4](#4-løyper-på-kart) og [kap. 5](#5-3d-visning).

**Mac / Mobil og data**

- **Mobilstyring…:** se [kap. 6](#6-mobilen-som-fjernkontroll).
- **Datamappe og synkronisering…:** se [kap. 12](#12-lagring-sikkerhetskopi-og-deling).
- **Se etter ny versjon:** se [kap. 13](#13-nye-versjoner).
- **Brukerveiledning:** åpner denne siden.

### Eksport til Obsidian/Claude

Her kan ErgTrener holde en mappe med oppdaterte treningstall som Claude, ChatGPT
eller en annen KI-assistent kan lese, slik at den fungerer som treningsassistent.

1. **Verktøy → Eksport til Obsidian/Claude…**
2. Trykk **Velg mappe …** og velg for eksempel Obsidian-hvelvet ditt.
3. Trykk **Eksporter nå**. **Vis i Finder** åpner mappa.

ErgTrener skriver bare i undermappa **ErgTrener/**:

- `Månedsoversikt.md`
- `Økter/ÅÅÅÅ-MM.md` (alle økter i måneden)
- `ErgTrener-fakta.md` (FTP, vekt, aktiv plan m.m.)
- `Restitusjon.md` (bare hvis du har slått på restitusjonsdata)

Med **Oppdater automatisk etter hver økt** (på som standard i dialogen) holdes
filene oppdatert uten at du gjør noe. ErgTrener-filene overskrives ved hver
oppdatering, så skriv egne notater i andre filer. Egne filer du har lagt i mappa,
overskrives eller slettes aldri. **Eksporter nå** regner også ut sonetider for
eldre økter fra .fit-filene (kan ta litt tid første gang).

**Soner og hardøkter:** lav sone er under 75 % av FTP, moderat 75–100 % og høy
over 100 %. En økt regnes som hard hvis IF er minst 0,85 eller du har minst
8 minutter i høy sone.

**Personvern:** filene ligger lokalt på maskinen din, men det Claude leser sendes
til Anthropic. Restitusjonsdata (HRV, søvn, hvilepuls) er bare med hvis du krysser
av for **Ta med restitusjonsdata fra Garmin**. Slår du det av, fjernes fila igjen.

---

## 12. Lagring, sikkerhetskopi og deling

**Hver økt lagres automatisk** som .fit-fil i mappa `fit_filer`, med navn som
`2026-11-28_1730_Sweet Spot 2x20.fit`. Fila har én runde per steg og kan lastes
opp til Garmin, Strava og TrainingPeaks.

**Strømbrudd eller krasj:** økta skrives til disk hvert sekund. Neste gang du
starter appen spør den «Fant en økt som ikke ble lagret» – trykk **Gjenopprett**.

**Sikkerhetskopi:** biblioteket, planene og historikken kopieres automatisk én gang
om dagen (de 10 siste beholdes, i mappa `backup`).

**Hvor ligger dataene?**

- **Mac:** `~/Library/Application Support/ErgTrener/`, eller i iCloud Drive hvis du
  har valgt deling.
- **Windows:** i samme mappe som ErgTrener.exe.

**Dele mellom flere Mac-er (iCloud):** **Verktøy → Datamappe og synkronisering…** →
**Bruk iCloud Drive**. Bibliotek, planer, historikk, .fit-filer og løyper deles.
Bluetooth-oppsett, Garmin-innlogging og mobilstyring er alltid per maskin. Bruk
bare én Mac om gangen; appen advarer hvis den er åpen et annet sted. Endringen
gjelder etter omstart.

---

## 13. Nye versjoner

Når appen starter, ser den etter en ny versjon på GitHub. Finnes det en, får du en
melding med hva som er nytt og knappene **Last ned**, **Senere** og **Hopp over
denne versjonen**. Pågår det en økt, venter meldingen til du er ferdig.

- **Windows:** last ned zip-fila, lukk ErgTrener og pakk ut over den gamle mappa
  (svar ja til å erstatte filer). Øktene og innstillingene dine blir liggende.
- **Mac:** last ned, lukk ErgTrener og erstatt den gamle appen.

Du kan også sjekke selv under **Verktøy → Se etter ny versjon**. Alle versjoner
ligger på <https://github.com/superansh/ErgTrener/releases>.

---

## 14. Problemer og løsninger

| Problem | Løsning |
|---|---|
| Finner ikke rulla | Trå på pedalene så den våkner. Lukk Zwift, Garmin-appen og andre apper som kan holde på rulla. Windows: fjern rulla fra Bluetooth-innstillingene. Mac: sjekk Bluetooth-tillatelsen. |
| Rulla mistet forbindelsen | Appen prøver å koble til igjen (opptil 10 ganger) mens økta fortsetter. Står det at den ga opp, koble til på nytt i Innstillinger. |
| Tallene viser «---» | Ingen data de siste sekundene – sjekk at du tråkker og at enheten er tilkoblet. |
| Kartet eller 3D er tomt | Krever internett. Kartbiter du har sett før, vises også uten nett. |
| «3D-visning er ikke tilgjengelig» | Sjekk Verktøy → Mobilstyring. |
| Får ikke koblet til gruppa | Sjekk at du har internett, at koden er riktig skrevet og at alle har nyeste versjon av ErgTrener. |
| Mobilen får ikke kontakt | Samme wifi? Riktig adresse og PIN? Tillat nettverkstilgang/brannmur. |
| Garmin-opplasting feiler | Trykk **Test pålogging** i Innstillinger. Fila ligger uansett i `fit_filer`. |
| Noe annet rart | Se `app.log` i datamappa, og send den gjerne med når du spør om hjelp. |
