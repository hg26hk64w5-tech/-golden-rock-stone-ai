from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from .fixing import INTERFACES, get_assembly


@dataclass(frozen=True)
class DetailAssembly:
    id: str
    interface: str
    fixing_system: str
    components: List[str]
    notes: List[str]
    required_verifications: List[str]


INTERFACE_COMPONENTS: Dict[str, List[str]] = {
    "WINDOW_JAMB": ["substrate return", "waterproofing return", "window frame by others", "stone jamb", "perimeter sealant"],
    "WINDOW_HEAD": ["substrate", "waterproofing", "window head", "stone head", "drip/groove if approved"],
    "WINDOW_SILL": ["substrate", "waterproofing turn-up", "stone sill", "outward fall", "drip/groove if approved"],
    "EXTERNAL_CORNER": ["substrate corner", "waterproofing continuity", "stone corner", "approved mitre/bird's mouth"],
    "INTERNAL_CORNER": ["substrate corner", "waterproofing continuity", "stone return", "joint if specified"],
    "PARAPET": ["parapet substrate", "waterproofing termination", "coping/stone", "fall", "drip"],
    "CROWN": ["substrate", "waterproofing", "stone crown", "LED recess when applicable"],
    "BALUSTRADE_CROWN": ["balustrade substrate", "waterproofing", "crown stone", "rail interface by others"],
    "SOFFIT": ["soffit substrate", "waterproofing", "stone soffit", "edge return"],
    "SLAB_EDGE": ["slab edge", "waterproofing", "cavity/fixing", "stone return"],
    "GROUND_START": ["substrate", "waterproofing termination", "starter fixing", "stone", "finished level clearance"],
    "MATERIAL_TRANSITION": ["stone edge", "adjacent material by others", "movement/sealant joint if specified"],
    "POOL": ["pool structure", "waterproofing by specialist", "stone interface", "movement joint"],
    "LOUVRE": ["louvre frame by others", "waterproofing return", "stone return", "clearance"],
    "GLASS_RAIL": ["rail fixing by others", "waterproofing", "stone interface", "clearance"],
    "LED_RECESS": ["substrate recess", "waterproofing", "LED profile by others", "stone edge"],
}


def compile_detail(interface: str, fixing_system: str, wall_id: str) -> DetailAssembly:
    interface = interface.upper()
    if interface not in INTERFACES:
        raise ValueError(f"Unsupported interface: {interface}")
    fixing = get_assembly(fixing_system)
    components = INTERFACE_COMPONENTS[interface] + fixing.components
    return DetailAssembly(
        id=f"DET-{wall_id}-{interface}-{fixing.code}", interface=interface,
        fixing_system=fixing.code, components=components,
        notes=["Do not scale drawing", "Verify site dimensions", "Use approved project specification"],
        required_verifications=list(fixing.engineering_checks),
    )


def compile_wall_detail_register(wall_id: str, fixing_system: str, interfaces: List[str]) -> List[DetailAssembly]:
    return [compile_detail(interface, fixing_system, wall_id) for interface in interfaces]
