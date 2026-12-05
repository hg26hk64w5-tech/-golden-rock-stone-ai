from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class FixingAssembly:
    code: str
    projection_mm: float
    components: List[str]
    engineering_checks: List[str]


ASSEMBLIES: Dict[str, FixingAssembly] = {
    "L_BRACKET": FixingAssembly(
        "L_BRACKET", 50,
        ["SS316 L bracket", "slotted hole", "anchor/bolt candidate Ø10", "stone fixing"],
        ["anchor type/length", "bracket thickness", "spacing", "substrate capacity", "loads"],
    ),
    "Z_BRACKET": FixingAssembly(
        "Z_BRACKET", 70,
        ["SS316 Z bracket", "anchor", "stone fixing"],
        ["anchor specification", "bracket thickness", "spacing", "substrate capacity", "loads"],
    ),
    "OMEGA": FixingAssembly(
        "OMEGA", 70,
        ["SS316 Omega bracket", "anchor", "stone fixing"],
        ["anchor specification", "bracket thickness", "spacing", "substrate capacity", "loads"],
    ),
    "U_CHANNEL": FixingAssembly(
        "U_CHANNEL", 110,
        [
            "Deep hot-dip galvanized steel U-channel 41x41x41",
            "top 2 brackets 100x100", "bottom 2 brackets 100x100",
            "4 reversed brackets 50x100", "stone pin Ø5 embedment 20",
            "optional rock wool 50",
        ],
        ["channel thickness", "anchor specification", "spacing", "substrate capacity", "loads"],
    ),
}


INTERFACES = [
    "WINDOW_JAMB", "WINDOW_HEAD", "WINDOW_SILL", "EXTERNAL_CORNER",
    "INTERNAL_CORNER", "PARAPET", "CROWN", "BALUSTRADE_CROWN",
    "SOFFIT", "SLAB_EDGE", "GROUND_START", "MATERIAL_TRANSITION",
    "POOL", "LOUVRE", "GLASS_RAIL", "LED_RECESS",
]


def get_assembly(code: str) -> FixingAssembly:
    normalized = code.strip().upper().replace("-", "_").replace(" ", "_")
    if normalized not in ASSEMBLIES:
        raise ValueError(f"Unsupported fixing system: {code}")
    return ASSEMBLIES[normalized]
