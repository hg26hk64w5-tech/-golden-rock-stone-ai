from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class EvidenceType(str, Enum):
    USER_VERIFIED = "USER_VERIFIED"
    PROJECT_SPEC = "PROJECT_SPEC"
    EXPLICIT_DRAWING = "EXPLICIT_DRAWING"
    GOLDEN_ROCK_RULE = "GOLDEN_ROCK_RULE"
    DERIVED = "DERIVED"
    AI_DETECTED = "AI_DETECTED"
    REFERENCE_EVIDENCE = "REFERENCE_EVIDENCE"


class VerificationState(str, Enum):
    VERIFIED = "VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    CONFLICTED = "CONFLICTED"


class JobState(str, Enum):
    NEW = "NEW"
    READY_FOR_ENGINEERING = "READY_FOR_ENGINEERING"
    RFI_HOLD = "RFI_HOLD"
    ENGINEERING_VERIFICATION_HOLD = "ENGINEERING_VERIFICATION_HOLD"
    READY_FOR_CAD = "READY_FOR_CAD"
    CAD_GENERATED = "CAD_GENERATED"
    QA_FAILED = "QA_FAILED"
    RELEASE_CANDIDATE = "RELEASE_CANDIDATE"


@dataclass(frozen=True)
class SourceRef:
    file: str
    drawing: str
    page: Optional[int] = None
    view: Optional[str] = None
    note: Optional[str] = None


@dataclass(frozen=True)
class VerifiedValue:
    value: float
    unit: str = "mm"
    evidence_type: EvidenceType = EvidenceType.AI_DETECTED
    verification_state: VerificationState = VerificationState.UNVERIFIED
    controlling: bool = False
    source: Optional[SourceRef] = None

    @property
    def usable_for_drawing(self) -> bool:
        return (
            self.controlling
            and self.verification_state == VerificationState.VERIFIED
            and self.evidence_type in {EvidenceType.USER_VERIFIED, EvidenceType.PROJECT_SPEC, EvidenceType.EXPLICIT_DRAWING}
            and self.source is not None
            and bool(self.source.file.strip() and self.source.drawing.strip())
        )


@dataclass
class OpeningSpec:
    id: str
    kind: str
    x: VerifiedValue
    y: VerifiedValue
    width: VerifiedValue
    height: VerifiedValue


@dataclass
class WallSpec:
    id: str
    elevation: str
    width: VerifiedValue
    height: VerifiedValue
    material_code: str
    stone_thickness_mm: VerifiedValue
    openings: List[OpeningSpec] = field(default_factory=list)
    max_panel_height_mm: float = 700.0
    panel_height_override: Optional[VerifiedValue] = None
    preferred_panel_width_mm: Optional[float] = None
    fixing_system: Optional[str] = None
    substrate: Optional[str] = None
    # Fabrication/setting-out allowances. Zero keeps nominal geometry (no gap between panels,
    # no perimeter margin); non-zero values are subtracted from each panel's nominal cell during
    # panelization. Project-verified inputs, never assumed: None means "not supplied" and
    # validate_project() turns it into an RFI before anything is drawn.
    kerf_mm: Optional[float] = None
    edge_trim_mm: Optional[float] = None


@dataclass
class ProjectSpec:
    id: str
    name: str
    revision: str
    walls: List[WallSpec]
    client: Optional[str] = None
    drawing_prefix: str = "GR-SD"
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Panel:
    id: str
    wall_id: str
    x: float
    y: float
    width: float
    height: float
    material_code: str
    status: str = "DRAFT_PANEL"

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0


@dataclass
class RFI:
    id: str
    category: str
    question: str
    affected_objects: List[str]
    blocking: bool = True


@dataclass
class QAItem:
    code: str
    severity: str
    message: str
    object_id: Optional[str] = None


@dataclass
class DraftingResult:
    project_id: str
    state: JobState
    panels: List[Panel] = field(default_factory=list)
    rfis: List[RFI] = field(default_factory=list)
    qa: List[QAItem] = field(default_factory=list)
    dxf_path: Optional[str] = None
    layouts: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
