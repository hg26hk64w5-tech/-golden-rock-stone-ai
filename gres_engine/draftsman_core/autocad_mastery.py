from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional


class ExecutionMode(str, Enum):
    DATABASE_API = "DATABASE_API"
    COMMAND = "COMMAND"
    AUTOLISP = "AUTOLISP"
    ACTIVEX = "ACTIVEX"


class Risk(str, Enum):
    SAFE = "SAFE"
    REVIEW = "REVIEW"
    DESTRUCTIVE = "DESTRUCTIVE"


@dataclass(frozen=True)
class CommandSkill:
    name: str
    category: str
    purpose: str
    preferred_mode: ExecutionMode = ExecutionMode.DATABASE_API
    risk: Risk = Risk.SAFE
    preconditions: List[str] = field(default_factory=list)
    verification: List[str] = field(default_factory=list)


@dataclass
class CADAction:
    command: str
    purpose: str
    target_ids: List[str] = field(default_factory=list)
    parameters: Dict[str, object] = field(default_factory=dict)
    expected_effect: Optional[str] = None


@dataclass
class CADPlan:
    goal: str
    actions: List[CADAction]
    checkpoints: List[str]
    rollback_required: bool = True


@dataclass(frozen=True)
class AutoCADEnvironment:
    version: str
    product: str
    platform: str
    language: str
    units: str
    active_layout: str


def parse_environment_probe(payload: str) -> AutoCADEnvironment:
    if not payload.startswith("GRES_PROBE|"):
        raise ValueError("invalid GRES AutoCAD probe payload")
    values = {}
    for item in payload.strip().split("|")[1:]:
        if "=" in item:
            key, value = item.split("=", 1)
            values[key] = value
    required = ["ACADVER", "PRODUCT", "PLATFORM", "LANGUAGE", "INSUNITS", "CTAB"]
    missing = [key for key in required if key not in values]
    if missing:
        raise ValueError(f"incomplete AutoCAD probe: {missing}")
    return AutoCADEnvironment(values["ACADVER"], values["PRODUCT"], values["PLATFORM"], values["LANGUAGE"], values["INSUNITS"], values["CTAB"])


def _skills(category: str, names: str, mode=ExecutionMode.DATABASE_API, risk=Risk.SAFE) -> Dict[str, CommandSkill]:
    return {name: CommandSkill(name, category, f"AutoCAD {name} operation", mode, risk,
            ["active document", "known coordinate system", "correct target layer"],
            ["entity count/type", "layer", "geometry extents"]) for name in names.split()}


COMMANDS: Dict[str, CommandSkill] = {}
COMMANDS.update(_skills("DRAW", "LINE PLINE XLINE RAY RECTANG POLYGON ARC CIRCLE ELLIPSE SPLINE DONUT POINT HATCH BOUNDARY REGION WIPEOUT MLINE"))
COMMANDS.update(_skills("MODIFY", "MOVE COPY ROTATE SCALE STRETCH OFFSET MIRROR ARRAY TRIM EXTEND BREAK JOIN FILLET CHAMFER LENGTHEN ALIGN EXPLODE PEDIT OVERKILL", risk=Risk.REVIEW))
COMMANDS.update(_skills("ANNOTATION", "TEXT MTEXT MLEADER DIM DIMLINEAR DIMALIGNED DIMANGULAR DIMRADIUS DIMDIAMETER DIMCONTINUE DIMBASELINE TOLERANCE TABLE FIELD"))
COMMANDS.update(_skills("LAYERS_PROPERTIES", "LAYER LAYISO LAYUNISO LAYFRZ LAYOFF LAYON MATCHPROP CHPROP PROPERTIES SETBYLAYER", risk=Risk.REVIEW))
COMMANDS.update(_skills("BLOCKS_XREF", "BLOCK WBLOCK INSERT BEDIT REFEDIT ATTDEF EATTEDIT BATTMAN XREF XATTACH XCLIP BIND", risk=Risk.REVIEW))
COMMANDS.update(_skills("LAYOUT_PLOT", "LAYOUT MVIEW VPORTS PSPACE MSPACE PAGESETUP PLOT PUBLISH EXPORTPDF", risk=Risk.REVIEW))
COMMANDS.update(_skills("INQUIRY_QA", "DIST AREA ID LIST MEASUREGEOM QUICKCALC AUDIT RECOVER PURGE DWGUNITS UNITS STATUS TIME", mode=ExecutionMode.COMMAND))
COMMANDS.update(_skills("SELECTION", "SELECT QSELECT FILTER SELECTSIMILAR GROUP UNGROUP ISOLATEOBJECTS UNISOLATEOBJECTS", risk=Risk.REVIEW))
COMMANDS.update(_skills("COORDINATES", "UCS PLAN DVIEW 3DORBIT ZOOM PAN REGEN REGENALL", risk=Risk.REVIEW))
COMMANDS.update(_skills("DATA_IO", "DXFIN DXFOUT DWGCONVERT ETRANSMIT DATAEXTRACTION DATALINK PDFIMPORT IMPORT EXPORT", risk=Risk.REVIEW))

# Commands that require explicit protection. The agent must never run these
# merely because a language model suggested them.
for name in "ERASE DELETEALL NEW CLOSE QUIT RESETBLOCK DETACH".split():
    COMMANDS[name] = CommandSkill(name, "PROTECTED", f"Protected AutoCAD {name} operation", ExecutionMode.COMMAND, Risk.DESTRUCTIVE,
                                  ["explicit user-approved target", "recoverable backup", "transaction/undo mark"],
                                  ["approved target only", "document remains valid"])


SHOP_DRAWING_RECIPES = {
    "PROJECT_SETUP": ["UNITS", "LAYER", "DWGUNITS", "PAGESETUP"],
    "STONE_ELEVATION": ["PLINE", "OFFSET", "TRIM", "PEDIT", "HATCH", "TEXT", "DIM", "MLEADER"],
    "OPENING": ["RECTANG", "TRIM", "HATCH", "DIMLINEAR", "MLEADER"],
    "SECTION_DETAIL": ["PLINE", "OFFSET", "HATCH", "BLOCK", "MLEADER", "DIMALIGNED"],
    "PANEL_NUMBERING": ["BLOCK", "ATTDEF", "INSERT", "EATTEDIT", "DATAEXTRACTION"],
    "SHEET_COMPOSITION": ["LAYOUT", "MVIEW", "PSPACE", "MSPACE", "PAGESETUP", "PLOT"],
    "FINAL_QA": ["REGENALL", "OVERKILL", "AUDIT", "PURGE", "ZOOM", "PLOT"],
}


def validate_cad_plan(plan: CADPlan, approved_destructive: bool = False) -> List[str]:
    errors: List[str] = []
    for index, action in enumerate(plan.actions, 1):
        name = action.command.upper().lstrip("_.-")
        skill = COMMANDS.get(name)
        if not skill:
            errors.append(f"Action {index}: command {name} is not in the validated registry")
            continue
        if skill.risk == Risk.DESTRUCTIVE and not approved_destructive:
            errors.append(f"Action {index}: destructive command {name} requires explicit approval")
        if not action.purpose:
            errors.append(f"Action {index}: purpose is required")
        if not action.expected_effect:
            errors.append(f"Action {index}: expected_effect is required")
    if not plan.checkpoints:
        errors.append("CAD plan requires verification checkpoints")
    return errors


def command_coverage(required: Iterable[str]) -> Dict[str, object]:
    wanted = {name.upper() for name in required}
    known = wanted & set(COMMANDS)
    return {
        "requested": len(wanted), "known": len(known),
        "coverage": 1.0 if not wanted else len(known) / len(wanted),
        "missing": sorted(wanted - known),
    }
