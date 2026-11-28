"""
Parser for .zwo-filer (Zwift workout format, XML).

Zwift-workouts er bygget opp av segmenter som SteadyState, Ramp,
IntervalsT, FreeRide osv. Power-verdier i filen er alltid en brøkdel
av FTP (f.eks. 0.75 = 75% av FTP), så vi trenger brukerens FTP for å
regne om til watt.

Vi flater ut hele økten til en liste av tidsstemplede segmenter med
konstant eller lineært endrende måleffekt, som er enkelt for
workout-engine å konsumere sekund for sekund.
"""
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET


@dataclass
class WorkoutSegment:
    start_s: int          # sekund i økten segmentet starter
    duration_s: int        # varighet i sekunder
    power_low: float       # brøkdel av FTP ved segmentstart
    power_high: float      # brøkdel av FTP ved segmentslutt (ramp), = power_low hvis flatt
    cadence: int | None = None  # anbefalt kadence, hvis angitt i filen
    is_free_ride: bool = False  # True for FreeRide-segmenter - ingen ERG-styring uansett
    # Tekstmeldinger (textevent i .zwo): liste av (sekunder ut i segmentet, tekst)
    messages: list = field(default_factory=list)


@dataclass
class Workout:
    name: str
    description: str
    segments: list[WorkoutSegment]

    @property
    def total_duration_s(self) -> int:
        if not self.segments:
            return 0
        last = self.segments[-1]
        return last.start_s + last.duration_s

    def target_power_fraction_at(self, t_s: float) -> float:
        """Returnerer målt effekt (brøkdel av FTP) ved gitt tidspunkt i økten,
        med lineær interpolering for Ramp-segmenter."""
        for seg in self.segments:
            if seg.start_s <= t_s < seg.start_s + seg.duration_s:
                if seg.duration_s == 0:
                    return seg.power_low
                progress = (t_s - seg.start_s) / seg.duration_s
                return seg.power_low + (seg.power_high - seg.power_low) * progress
        return 0.0

    def message_at(self, t_s: float, show_s: float = 10) -> str:
        """Tekstmeldingen som skal vises ved t_s (den siste som startet
        for mindre enn show_s sekunder siden), eller tom streng."""
        if not self.segments:
            return ""
        seg = self.segments[self.segment_index_at(t_s)]
        offset = t_s - seg.start_s
        current = ""
        for msg_offset, text in seg.messages:
            if msg_offset <= offset < msg_offset + show_s:
                current = text
        return current

    def segment_index_at(self, t_s: float) -> int:
        """Returnerer index (0-basert) for segmentet som er aktivt ved t_s.
        Etter siste segment returneres index for siste segment."""
        for i, seg in enumerate(self.segments):
            if seg.start_s <= t_s < seg.start_s + seg.duration_s:
                return i
        return max(0, len(self.segments) - 1)


def _cadence_of(el) -> int | None:
    val = el.get("Cadence")
    return int(float(val)) if val else None


def _messages_of(el) -> list:
    """Leser <textevent timeoffset=".." message=".."/> inne i et steg."""
    out = []
    for child in el:
        if child.tag.lower() != "textevent":
            continue
        text = (child.get("message") or child.get("Message") or "").strip()
        if not text:
            continue
        try:
            offset = int(float(child.get("timeoffset") or child.get("TimeOffset") or 0))
        except ValueError:
            offset = 0
        out.append((offset, text))
    return sorted(out)


def _parse_zwo_tree(root) -> Workout:
    name_el = root.find("name")
    desc_el = root.find("description")
    name = name_el.text.strip() if name_el is not None and name_el.text else "Ukjent økt"
    description = desc_el.text.strip() if desc_el is not None and desc_el.text else ""

    workout_el = root.find("workout")
    if workout_el is None:
        raise ValueError("Fant ingen <workout>-blokk i .zwo-filen")

    segments: list[WorkoutSegment] = []
    t = 0

    for el in workout_el:
        tag = el.tag

        if tag == "SteadyState":
            duration = int(float(el.get("Duration", 0)))
            power = float(el.get("Power", 0))
            segments.append(WorkoutSegment(t, duration, power, power, _cadence_of(el), messages=_messages_of(el)))
            t += duration

        elif tag in ("Warmup", "Cooldown", "Ramp"):
            duration = int(float(el.get("Duration", 0)))
            power_low = float(el.get("PowerLow", el.get("Power", 0)))
            power_high = float(el.get("PowerHigh", el.get("Power", 0)))
            segments.append(WorkoutSegment(t, duration, power_low, power_high, _cadence_of(el), messages=_messages_of(el)))
            t += duration

        elif tag == "IntervalsT":
            repeat = int(el.get("Repeat", 1))
            on_duration = int(float(el.get("OnDuration", 0)))
            off_duration = int(float(el.get("OffDuration", 0)))
            on_power = float(el.get("OnPower", 0))
            off_power = float(el.get("OffPower", 0))
            resting = el.get("CadenceResting")
            cadence_off = int(float(resting)) if resting else None
            messages = _messages_of(el)
            for i in range(repeat):
                # Tekstmeldinger i en intervallblokk hører til første drag
                segments.append(WorkoutSegment(
                    t, on_duration, on_power, on_power, _cadence_of(el),
                    messages=messages if i == 0 else [],
                ))
                t += on_duration
                segments.append(WorkoutSegment(t, off_duration, off_power, off_power, cadence_off))
                t += off_duration

        elif tag == "FreeRide":
            duration = int(float(el.get("Duration", 0)))
            # Ekte fri kjøring - ingen ERG-mål. Markert eksplisitt (ikke bare
            # power=0) slik at motoren vet den skal la traineren være fri,
            # ikke tvinge den til 0 watt.
            segments.append(WorkoutSegment(t, duration, 0.0, 0.0, None, is_free_ride=True, messages=_messages_of(el)))
            t += duration

        # Ukjente/ustøttede tags (f.eks. TextEvent) hoppes stille over

    return Workout(name=name, description=description, segments=segments)


def parse_zwo_file(path: str) -> Workout:
    tree = ET.parse(path)
    return _parse_zwo_tree(tree.getroot())


def parse_zwo_string(xml_content: str) -> Workout:
    """Samme som parse_zwo_file, men fra en XML-streng i minnet - brukes
    når økten kommer fra biblioteket (SQLite) i stedet for en fil på disk."""
    root = ET.fromstring(xml_content)
    return _parse_zwo_tree(root)
