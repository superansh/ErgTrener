"""
Seeder for innebygde treningsprogrammer i biblioteket. Kjøres automatisk
ved oppstart (main.py) - idempotent, trygt å kalle flere ganger, siden
den hopper over programmer som allerede finnes (på navn).

Øktene er bygget på veletablert treningsvitenskap for sykling, ikke
enkeltstudier plukket tilfeldig:

- Sweet spot / terskel: Konsensus om 84-97% FTP for sweet spot (Overton/
  FasCat-opphavet begrepet; Coggans power zones) og ~95-105% FTP for
  ren terskeltrening.
- VO2maks: Rønnestad et al. sitt 30/15-format (korte drag, kort pause -
  mer akkumulert tid nær VO2maks enn tradisjonelle lange intervaller),
  og den mye validerte norske 4x4-protokollen (Helgerud et al. 2007).
- Utholdenhet: Seiler & Tønnessens polariserte modell (~80% lav
  intensitet, ~20% høy, lite i "gråsonen" - Zone 2 defineres som
  arbeid ved/under første ventilatoriske terskel).
- Anaerob/sprint: klassisk sprint interval training (SIT)-tradisjon
  (Gibala-gruppen m.fl.), samt over/under-intervaller for
  laktattoleranse.

Effektverdier er brøkdeler av FTP, samme format som .zwo bruker.
"""
from data import library_db
from workout.parser import parse_zwo_string


def _zwo(name: str, description: str, body: str) -> str:
    return f"""<workout_file>
  <author>Innebygd bibliotek</author>
  <name>{name}</name>
  <description>{description}</description>
  <sportType>bike</sportType>
  <workout>
{body}
  </workout>
</workout_file>"""


_BUILTIN_WORKOUTS = [
    {
        "name": "Sweet Spot 2x20",
        "category": "terskel",
        "description": (
            "Sweet spot-intervaller (88-94% FTP) bygger mye av samme terskeltilpasning "
            "som ren terskeltrening, men med lavere total belastning - effektivt når "
            "treningstiden er begrenset. To 20-minutters blokker med god pause mellom."
        ),
        "body": """    <Warmup Duration="600" PowerLow="0.5" PowerHigh="0.7"/>
    <SteadyState Duration="1200" Power="0.90"/>
    <SteadyState Duration="480" Power="0.5"/>
    <SteadyState Duration="1200" Power="0.90"/>
    <Cooldown Duration="600" PowerLow="0.6" PowerHigh="0.4"/>""",
    },
    {
        "name": "Terskelintervaller 3x10",
        "category": "terskel",
        "description": (
            "Klassiske terskelintervaller rett på FTP (100%). Oppleves hardere enn "
            "sweet spot til tross for liten forskjell i watt - passer godt for ryttere "
            "som primært er begrenset av terskeleffekt fremfor sprint/spurt."
        ),
        "body": """    <Warmup Duration="600" PowerLow="0.5" PowerHigh="0.75"/>
    <IntervalsT Repeat="3" OnDuration="600" OffDuration="300" OnPower="1.0" OffPower="0.5"/>
    <Cooldown Duration="600" PowerLow="0.6" PowerHigh="0.4"/>""",
    },
    {
        "name": "Norsk 4x4 VO2maks",
        "category": "vo2maks",
        "description": (
            "Den mye validerte norske 4x4-protokollen (Helgerud m.fl.): fire minutter "
            "hardt, fire minutter lett, fire ganger. Effekten avhenger mer av "
            "akkumulert tid nær VO2maks enn av toppeffekten i hvert drag."
        ),
        "body": """    <Warmup Duration="900" PowerLow="0.5" PowerHigh="0.75"/>
    <IntervalsT Repeat="4" OnDuration="240" OffDuration="240" OnPower="1.10" OffPower="0.5"/>
    <Cooldown Duration="600" PowerLow="0.6" PowerHigh="0.4"/>""",
    },
    {
        "name": "30/15 VO2maks-intervaller",
        "category": "vo2maks",
        "description": (
            "Rønnestads 30/15-format: 30 sekunder hardt, kun 15 sekunders pause. Den "
            "korte pausen holder oksygenopptaket oppe mellom draene, som gir mer "
            "akkumulert tid nær VO2maks enn lengre, tradisjonelle intervaller."
        ),
        "body": """    <Warmup Duration="900" PowerLow="0.5" PowerHigh="0.75"/>
    <IntervalsT Repeat="13" OnDuration="30" OffDuration="15" OnPower="1.20" OffPower="0.5"/>
    <SteadyState Duration="180" Power="0.5"/>
    <IntervalsT Repeat="13" OnDuration="30" OffDuration="15" OnPower="1.20" OffPower="0.5"/>
    <SteadyState Duration="180" Power="0.5"/>
    <IntervalsT Repeat="13" OnDuration="30" OffDuration="15" OnPower="1.20" OffPower="0.5"/>
    <Cooldown Duration="600" PowerLow="0.6" PowerHigh="0.4"/>""",
    },
    {
        "name": "Zone 2 Grunntrening - kort (45 min)",
        "category": "utholdenhet",
        "description": (
            "Ren utholdenhetstrening under første terskel (~65% FTP), i tråd med "
            "Seilers polariserte modell: mesteparten av volumet skal være genuint "
            "lett - samtaletempo, ikke 'komfortabelt ubehagelig'."
        ),
        "body": """    <Warmup Duration="480" PowerLow="0.5" PowerHigh="0.65"/>
    <SteadyState Duration="2100" Power="0.65"/>
    <Cooldown Duration="120" PowerLow="0.55" PowerHigh="0.4"/>""",
    },
    {
        "name": "Zone 2 Grunntrening - lang (90 min)",
        "category": "utholdenhet",
        "description": (
            "Samme prinsipp som den korte grunnøkten, men lengre varighet for å bygge "
            "aerob kapasitet. Skal føles lett gjennom hele økten - for hardt tempo her "
            "stjeler kvalitet fra de harde øktene senere i uken."
        ),
        "body": """    <Warmup Duration="600" PowerLow="0.5" PowerHigh="0.65"/>
    <SteadyState Duration="4500" Power="0.65"/>
    <Cooldown Duration="300" PowerLow="0.55" PowerHigh="0.4"/>""",
    },
    {
        "name": "Sprint-intervaller 6x15s",
        "category": "anaerob",
        "description": (
            "Korte, alt-ut sprinter med lang pause (klassisk sprint interval training). "
            "Bygger anaerob kapasitet og nevromuskulær kraft. Tips: slå av ERG-modus "
            "for denne økten - traineren rekker ikke justere motstand raskt nok til så "
            "kortvarige, eksplosive drag."
        ),
        "body": """    <Warmup Duration="900" PowerLow="0.5" PowerHigh="0.75"/>
    <IntervalsT Repeat="6" OnDuration="15" OffDuration="285" OnPower="2.0" OffPower="0.5"/>
    <Cooldown Duration="600" PowerLow="0.6" PowerHigh="0.4"/>""",
    },
    {
        "name": "Over-Under 3x12 (laktattoleranse)",
        "category": "anaerob",
        "description": (
            "Vekselvis rett over og rett under terskel (105%/95% FTP). Trener evnen "
            "til å rydde unna laktat mens du fortsatt jobber hardt - nyttig for "
            "ryttere som må tåle gjentatte harde drag i kupert terreng eller ritt."
        ),
        "body": """    <Warmup Duration="600" PowerLow="0.5" PowerHigh="0.8"/>
    <IntervalsT Repeat="6" OnDuration="120" OffDuration="120" OnPower="1.05" OffPower="0.95"/>
    <Cooldown Duration="600" PowerLow="0.6" PowerHigh="0.4"/>""",
    },
    {
        "name": "FTP-test 20 min",
        "category": "test",
        "description": (
            "Klassisk 20-minutters FTP-test (Coggan-protokollen): 5 minutter alt-ut for "
            "å prime systemet, hvile, så 20 minutter alt-ut. Ta 95% av snitteffekten fra "
            "20-minuttersdraget som din nye FTP. Testintervallene er FreeRide-segmenter - "
            "appen slår automatisk av ERG-styring for dem, så du styrer farten selv i "
            "stedet for at traineren gjetter på en FTP du nettopp skal finne ut av."
        ),
        "body": """    <Warmup Duration="600" PowerLow="0.5" PowerHigh="0.7"/>
    <SteadyState Duration="300" Power="0.75"/>
    <SteadyState Duration="300" Power="0.5"/>
    <FreeRide Duration="300"/>
    <SteadyState Duration="600" Power="0.5"/>
    <FreeRide Duration="1200"/>
    <Cooldown Duration="600" PowerLow="0.6" PowerHigh="0.4"/>""",
    },
]


def seed_builtin_workouts_if_needed():
    """Legger inn de innebygde programmene hvis de ikke allerede finnes i
    biblioteket (matches på navn). Trygt å kalle ved hver oppstart."""
    for entry in _BUILTIN_WORKOUTS:
        if library_db.workout_name_exists(entry["name"]):
            continue
        zwo_content = _zwo(entry["name"], entry["description"], entry["body"])
        # Parser XML-en vi nettopp bygde for å regne ut faktisk varighet,
        # så tallet garantert stemmer med det appen selv viser senere.
        workout = parse_zwo_string(zwo_content)
        library_db.add_workout(
            name=entry["name"],
            category=entry["category"],
            duration_s=workout.total_duration_s,
            description=entry["description"],
            source="innebygd",
            zwo_content=zwo_content,
        )
