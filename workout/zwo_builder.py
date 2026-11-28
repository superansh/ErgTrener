"""
Bygger gyldig .zwo-XML fra en liste med segment-beskrivelser. Delt mellom
seed_library.py (innebygde programmer) og workout builder-GUI-et (egne
håndbygde økter), slik at begge produserer XML som vår egen parser
(workout/parser.py) garantert forstår.
"""


def build_zwo(name: str, description: str, body_xml: str) -> str:
    """body_xml er de ferdig-formaterte <SteadyState/>, <IntervalsT/> osv.
    -taggene, allerede satt sammen av kalleren."""
    return f"""<workout_file>
  <author>ErgTrener</author>
  <name>{name}</name>
  <description>{description}</description>
  <sportType>bike</sportType>
  <workout>
{body_xml}
  </workout>
</workout_file>"""


def steady_state_tag(duration_s: int, power_fraction: float) -> str:
    return f'    <SteadyState Duration="{duration_s}" Power="{power_fraction}"/>'


def warmup_tag(duration_s: int, power_low: float, power_high: float) -> str:
    return f'    <Warmup Duration="{duration_s}" PowerLow="{power_low}" PowerHigh="{power_high}"/>'


def cooldown_tag(duration_s: int, power_low: float, power_high: float) -> str:
    return f'    <Cooldown Duration="{duration_s}" PowerLow="{power_low}" PowerHigh="{power_high}"/>'


def intervals_tag(
    repeat: int, on_duration_s: int, off_duration_s: int, on_power: float, off_power: float
) -> str:
    return (
        f'    <IntervalsT Repeat="{repeat}" OnDuration="{on_duration_s}" '
        f'OffDuration="{off_duration_s}" OnPower="{on_power}" OffPower="{off_power}"/>'
    )


def free_ride_tag(duration_s: int) -> str:
    return f'    <FreeRide Duration="{duration_s}"/>'
