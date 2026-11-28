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
7. [Treningsplan](#7-treningsplan)
8. [Fremgang og restitusjon](#8-fremgang-og-restitusjon)
9. [Garmin Connect](#9-garmin-connect)
10. [Verktøy-menyen](#10-verktøy-menyen)
11. [Lagring, sikkerhetskopi og deling](#11-lagring-sikkerhetskopi-og-deling)
12. [Nye versjoner](#12-nye-versjoner)
13. [Problemer og løsninger](#13-problemer-og-løsninger)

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

1. Trykk **⚙ Innstillinger** øverst til venstre.
2. Trå litt på sykkelen så rulla våkner, og trykk **Søk etter trainer**.
3. Velg rulla i lista og trykk **Koble til**. La «Husk denne traineren» stå på, så
   kobler appen til automatisk neste gang.
4. Har du pulsbelte: **Søk etter pulsbelte** → velg → **Koble til pulsbelte**.
   Uten belte brukes pulsen fra rulla hvis den har det.
5. Fyll inn **FTP (watt)** og **Totalvekt rytter+sykkel (kg)**. FTP brukes til å
   regne ut watt i øktene, vekten til hvor tunge bakkene blir og til farten.

Øverst i vinduet ser du hele tiden hva som er tilkoblet, for eksempel
«Trainer: Tacx Neo | Pulsbelte: HRM-Pro | FTP: 250 W».

**Første økt på 1 minutt:** velg en økt i bibliotek-lista (f.eks. «Sweet Spot 2x20»),
trykk **Last valgt økt** og så **Start økt**.

---

## 2. Hovedvinduet

Fra toppen og ned:

| Del | Hva den gjør |
|---|---|
| **⚙ Innstillinger** | Rulle, pulsbelte, FTP, vekt, lyd og Garmin-innlogging. |
| **Bibliotek** | Velg kategori og økt, og trykk **Last valgt økt**. |
| **Treningsplan** | Ukekalender med planlagte økter ([kap. 7](#7-treningsplan)). |
| **Fremgang** | FTP over tid, belastning per uke og alle fullførte økter. |
| **Restitusjon** | HRV, søvn og hvilepuls fra Garmin. |
| **Verktøy** | Alt annet: lage økter, import/eksport, løyper, mobil, data ([kap. 10](#10-verktøy-menyen)). |
| **Hjelp** | Åpner denne veiledningen. |
| Effekt / Kadens / Puls | Live-tall. «(3 s: 212)» er snittet de siste 3 sekundene. «---» betyr ingen data. |
| **Last opp siste økt til Garmin** | Sender sist lagrede økt til Garmin Connect. |

Under dette vises enten **📋 Strukturert økt** eller **🗺 GPX-løype**, avhengig av hva
du har lastet sist.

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

Under knappene ser du steg, tid i steget, tid igjen, distanse og fart, hva som kommer
**Neste**, en profil av hele økta med markør, og en graf over faktisk watt (gul)
mot mål (cyan). Det piper 3 sekunder før hvert stegbytte (kan slås av i
Innstillinger).

**FTP-test:** kjør «FTP-test 20 min» fra biblioteket. Testdelen kjøres uten ERG, så
du styrer selv. Etterpå regner appen ut ny FTP (95 % av snittet) og **spør** om den
skal brukes. FTP endres aldri uten at du sier ja.

**Når økta er ferdig** lagres den automatisk som .fit-fil (se
[kap. 11](#11-lagring-sikkerhetskopi-og-deling)). Du får valget **Last opp til
Garmin**, **Lagre kopi …** eller **Lukk**.

---

## 4. Løyper på kart

Her sykler du en virtuell tur. Rulla simulerer stigningen langs løypa, og et ekte
kart følger deg.

### Lage en løype

**Verktøy → Lag løype på kart (f.eks. Trondheim)**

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

**Verktøy → Last inn GPX-løype** åpner en .gpx-fil, for eksempel en løype fra Strava,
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

Trykk **🏔 3D-visning** i løypemodus. Løypa åpnes i nettleseren med terreng,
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

Mens telefonen er koblet til, vises meldinger (som «Økt lagret») på telefonen i
stedet for som vinduer på datamaskinen.

**Sikkerhet:** bruk bare på hjemmenett. **Ny PIN** logger ut alle telefoner.

---

## 7. Treningsplan

Trykk **Treningsplan** for en ukekalender.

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

---

## 8. Fremgang og restitusjon

**Fremgang** viser:

- FTP over tid (røde punkter er FTP-tester).
- Belastning per uke (TSS og timer) de siste 6 ukene.
- Alle fullførte økter med snitt- og maks-watt, NP, IF, TSS og puls.

**Restitusjon** henter HRV, søvn, hvilepuls, Body Battery og stress fra Garmin:

1. Hent en **Personal API Key** i Garmin Connect (Innstillinger → Personal API Key).
2. Lim den inn og trykk **Lagre nøkkel** (og eventuelt **Test nøkkel**).
3. Trykk **⟳ Hent data fra Garmin (siste 42 dager)**.

Du får en dagsform (grønn, gul eller rød) ut fra dine egne normalverdier, grafer
og en tabell for de siste 14 dagene. **Lagre rapport for analyse …** lagrer en fil
du kan gi til Claude når treningen skal vurderes. Dette er veiledende, ikke
medisinske råd.

---

## 9. Garmin Connect

- Legg inn e-post og passord under **⚙ Innstillinger → Garmin Connect**, trykk
  **Lagre pålogging** og **Test pålogging**.
- Kryss av **Last opp til Garmin Connect automatisk når økta er lagret** for å slippe
  å trykke selv.
- Ellers: **Last opp siste økt til Garmin** i hovedvinduet, eller **Last opp til
  Garmin** når økta er lagret.
- **Verktøy → Importer fra Garmin** henter økter du har laget i Garmin Connect inn i
  biblioteket.

Passordet lagres bare på denne maskinen, i klartekst. Garmin-koblingen bruker et
uoffisielt bibliotek, så den kan slutte å virke hvis Garmin endrer noe.

---

## 10. Verktøy-menyen

**Økter**

- **Design egen økt:** bygg en økt av segmenter (jevn effekt, oppvarming,
  nedtrapping, intervaller) i % av FTP. Se profilen mens du bygger, og **Lagre i
  biblioteket**.
- **Importer fra Garmin:** se [kap. 9](#9-garmin-connect).

**Import og eksport**

- **Importer mappe med .zwo-filer:** legger alle .zwo-filene i en mappe inn i
  biblioteket (f.eks. økter eksportert fra TrainingPeaks eller Zwift).
- **Last inn enkelt .zwo-fil:** kjør én fil uten å legge den i biblioteket.
- **Eksporter valgt økt:** lagre økta som er valgt i biblioteket som .zwo.

**Løype**

- **Lag løype på kart**, **Last inn GPX-løype** og **Vis løypa i 3D (nettleser)**:
  se [kap. 4](#4-løyper-på-kart) og [kap. 5](#5-3d-visning).

**Mac / Mobil og data**

- **Mobilstyring…:** se [kap. 6](#6-mobilen-som-fjernkontroll).
- **Datamappe og synkronisering…:** se [kap. 11](#11-lagring-sikkerhetskopi-og-deling).
- **Se etter ny versjon:** se [kap. 12](#12-nye-versjoner).
- **Brukerveiledning:** åpner denne siden.

---

## 11. Lagring, sikkerhetskopi og deling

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

## 12. Nye versjoner

Når appen starter, ser den etter en ny versjon på GitHub. Finnes det en, får du en
melding med hva som er nytt og knappene **Last ned**, **Senere** og **Hopp over
denne versjonen**. Pågår det en økt, venter meldingen til du er ferdig.

- **Windows:** last ned zip-fila, lukk ErgTrener og pakk ut over den gamle mappa
  (svar ja til å erstatte filer). Øktene og innstillingene dine blir liggende.
- **Mac:** last ned, lukk ErgTrener og erstatt den gamle appen.

Du kan også sjekke selv under **Verktøy → Se etter ny versjon**. Alle versjoner
ligger på <https://github.com/superansh/ErgTrener/releases>.

---

## 13. Problemer og løsninger

| Problem | Løsning |
|---|---|
| Finner ikke rulla | Trå på pedalene så den våkner. Lukk Zwift, Garmin-appen og andre apper som kan holde på rulla. Windows: fjern rulla fra Bluetooth-innstillingene. Mac: sjekk Bluetooth-tillatelsen. |
| Rulla mistet forbindelsen | Appen prøver å koble til igjen (opptil 10 ganger) mens økta fortsetter. Står det at den ga opp, koble til på nytt i Innstillinger. |
| Tallene viser «---» | Ingen data de siste sekundene – sjekk at du tråkker og at enheten er tilkoblet. |
| Kartet eller 3D er tomt | Krever internett. Kartbiter du har sett før, vises også uten nett. |
| «3D-visning er ikke tilgjengelig» | Sjekk Verktøy → Mobilstyring. |
| Mobilen får ikke kontakt | Samme wifi? Riktig adresse og PIN? Tillat nettverkstilgang/brannmur. |
| Garmin-opplasting feiler | Trykk **Test pålogging** i Innstillinger. Fila ligger uansett i `fit_filer`. |
| Noe annet rart | Se `app.log` i datamappa, og send den gjerne med når du spør om hjelp. |
