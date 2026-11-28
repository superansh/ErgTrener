"""
Seeder en flerukers, periodisert treningsplan i biblioteket. Kjøres
automatisk ved oppstart (etter seed_library, som må ha fylt inn
enkeltøktene planen refererer til) - idempotent, trygt å kalle flere
ganger.

Planen følger klassisk blokkperiodisering: en terskelblokk, en
avlastningsuke, en VO2maks-blokk, og en avsluttende taper/testuke -
prinsippet om regelmessig avlastning hver 3.-4. uke er godt dokumentert
i utholdenhetstrening (bl.a. Seiler & Tønnessens arbeid på periodisering
for langdistanseidretter). Ukemalen holder seg til 3-4 strukturerte
økter i uken, i tråd med en polarisert fordeling (mest lett, noe hardt)
og "tidsmessig effektiv" belastning fremfor maksimalt volum.

Ukedager: 0=mandag, 1=tirsdag, 2=onsdag, 3=torsdag, 4=fredag, 5=lørdag, 6=søndag
"""
from data import library_db

PLAN_NAME = "8-ukers FTP-bygging"

MANDAG, TIRSDAG, ONSDAG, TORSDAG, FREDAG, LORDAG, SONDAG = range(7)


def _workout_id(name: str) -> int:
    """Slår opp id-en til en innebygd økt på navn. Krever at
    seed_library.seed_builtin_workouts_if_needed() har kjørt først."""
    for record in library_db.list_workouts():
        if record.name == name:
            return record.id
    raise ValueError(
        f"Fant ikke økten '{name}' i biblioteket - seed_library må kjøres før seed_plans."
    )


def seed_ftp_building_plan_if_needed():
    if library_db.plan_name_exists(PLAN_NAME):
        return

    sweet_spot = _workout_id("Sweet Spot 2x20")
    terskel_3x10 = _workout_id("Terskelintervaller 3x10")
    zone2_kort = _workout_id("Zone 2 Grunntrening - kort (45 min)")
    zone2_lang = _workout_id("Zone 2 Grunntrening - lang (90 min)")
    norsk_4x4 = _workout_id("Norsk 4x4 VO2maks")
    intervaller_30_15 = _workout_id("30/15 VO2maks-intervaller")
    ftp_test = _workout_id("FTP-test 20 min")

    description = (
        "8-ukers plan for å bygge terskeleffekt (FTP): 3 uker terskelblokk "
        "(sweet spot + ren terskel), 1 avlastningsuke, 3 uker VO2maks-blokk "
        "(høyere intensitet, kortere drag), og en avsluttende taper-/testuke "
        "der du måler fremgangen med en ny FTP-test. 3-4 strukturerte økter "
        "per uke - resten er hvile eller fri, lett sykling."
    )
    plan_id = library_db.create_plan(
        name=PLAN_NAME, description=description, total_weeks=8, source="innebygd"
    )

    def add_build_week(week: int, hard_session_1: int, hard_session_2: int):
        """Standard byggeuke: to harde økter (tirsdag/torsdag), én lett
        midtuke-økt (onsdag), én lang rolig helgetur (lørdag)."""
        library_db.add_plan_session(plan_id, week, TIRSDAG, hard_session_1)
        library_db.add_plan_session(plan_id, week, ONSDAG, zone2_kort, note="Lett - aktiv restitusjon")
        library_db.add_plan_session(plan_id, week, TORSDAG, hard_session_2)
        library_db.add_plan_session(plan_id, week, LORDAG, zone2_lang)

    # --- Terskelblokk (uke 1-3) ---
    for week in (1, 2, 3):
        add_build_week(week, sweet_spot, terskel_3x10)

    # --- Avlastningsuke (uke 4) ---
    library_db.add_plan_session(
        plan_id, 4, TIRSDAG, zone2_kort, note="Avlastning - hold intensiteten lav"
    )
    library_db.add_plan_session(
        plan_id, 4, LORDAG, zone2_kort, note="Avlastning - hold intensiteten lav"
    )

    # --- VO2maks-blokk (uke 5-7) ---
    for week in (5, 6, 7):
        add_build_week(week, norsk_4x4, intervaller_30_15)

    # --- Taper og test (uke 8) ---
    library_db.add_plan_session(
        plan_id, 8, TIRSDAG, zone2_kort, note="Åpner - hold beina friske før testen"
    )
    library_db.add_plan_session(
        plan_id, 8, TORSDAG, ftp_test, note="Ny FTP-test - oppdater FTP-verdien i appen etterpå"
    )


ENDURANCE_PLAN_NAME = "8-ukers Utholdenhet/Grunntrening"


def seed_endurance_plan_if_needed():
    """Utholdenhetsfokusert plan - mest lav intensitet (polarisert
    fordeling à la Seiler/Tønnessen), kun én kvalitetsøkt i uken i
    stedet for to, for å bygge aerob base uten å stjele fra
    restitusjonen. Passer godt som grunnperiode tidlig i sesongen, eller
    for å bygge et fundament før en mer intensitetsfokusert plan."""
    if library_db.plan_name_exists(ENDURANCE_PLAN_NAME):
        return

    sweet_spot = _workout_id("Sweet Spot 2x20")
    zone2_kort = _workout_id("Zone 2 Grunntrening - kort (45 min)")
    zone2_lang = _workout_id("Zone 2 Grunntrening - lang (90 min)")
    ftp_test = _workout_id("FTP-test 20 min")

    description = (
        "8-ukers utholdenhetsfokusert grunnperiode: mesteparten av volumet "
        "er lav intensitet (polarisert fordeling), med kun én "
        "kvalitetsøkt i uken for å holde terskeleffekten ved like mens "
        "den aerobe basen bygges. God som oppstart av sesongen, eller "
        "som fundament før en mer intensitetsfokusert plan."
    )
    plan_id = library_db.create_plan(
        name=ENDURANCE_PLAN_NAME, description=description, total_weeks=8, source="innebygd"
    )

    def add_endurance_week(week: int):
        library_db.add_plan_session(plan_id, week, TIRSDAG, zone2_kort)
        library_db.add_plan_session(plan_id, week, TORSDAG, sweet_spot, note="Ukens eneste kvalitetsøkt")
        library_db.add_plan_session(plan_id, week, LORDAG, zone2_lang)
        library_db.add_plan_session(plan_id, week, SONDAG, zone2_kort, note="Ekstra rolig volum")

    for week in (1, 2, 3):
        add_endurance_week(week)

    library_db.add_plan_session(plan_id, 4, TIRSDAG, zone2_kort, note="Avlastning")
    library_db.add_plan_session(plan_id, 4, LORDAG, zone2_kort, note="Avlastning")

    for week in (5, 6, 7):
        add_endurance_week(week)

    library_db.add_plan_session(plan_id, 8, TIRSDAG, zone2_kort, note="Åpner")
    library_db.add_plan_session(
        plan_id, 8, TORSDAG, ftp_test, note="Ny FTP-test - oppdater FTP-verdien i appen etterpå"
    )


MAINTENANCE_PLAN_NAME = "4-ukers Vedlikeholdsplan"


def seed_maintenance_plan_if_needed():
    """Minimal tidsbruk (2 økter i uken), for travle perioder der målet
    er å holde formen ved like fremfor å bygge videre - f.eks. under
    reise, eksamensperioder eller andre høysesonger i livet forøvrig."""
    if library_db.plan_name_exists(MAINTENANCE_PLAN_NAME):
        return

    sweet_spot = _workout_id("Sweet Spot 2x20")
    norsk_4x4 = _workout_id("Norsk 4x4 VO2maks")
    zone2_kort = _workout_id("Zone 2 Grunntrening - kort (45 min)")
    ftp_test = _workout_id("FTP-test 20 min")

    description = (
        "4-ukers vedlikeholdsplan for travle perioder - kun 2 økter i "
        "uken. Målet er å holde både terskeleffekt og VO2maks ved like, "
        "ikke bygge videre. Alternerer mellom sweet spot og norsk 4x4 "
        "som ukens kvalitetsøkt, avsluttet med en FTP-test for å se hvor "
        "godt formen faktisk holdt seg."
    )
    plan_id = library_db.create_plan(
        name=MAINTENANCE_PLAN_NAME, description=description, total_weeks=4, source="innebygd"
    )

    library_db.add_plan_session(plan_id, 1, TIRSDAG, sweet_spot)
    library_db.add_plan_session(plan_id, 1, LORDAG, zone2_kort)

    library_db.add_plan_session(plan_id, 2, TIRSDAG, norsk_4x4)
    library_db.add_plan_session(plan_id, 2, LORDAG, zone2_kort)

    library_db.add_plan_session(plan_id, 3, TIRSDAG, sweet_spot)
    library_db.add_plan_session(plan_id, 3, LORDAG, zone2_kort)

    library_db.add_plan_session(plan_id, 4, TIRSDAG, zone2_kort, note="Åpner")
    library_db.add_plan_session(
        plan_id, 4, TORSDAG, ftp_test, note="Se hvor godt formen holdt seg"
    )
