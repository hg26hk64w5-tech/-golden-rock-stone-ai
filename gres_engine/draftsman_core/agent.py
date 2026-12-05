from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from .cad import generate_dxf
from .fixing import get_assembly
from .models import DraftingResult, JobState, Panel, ProjectSpec, QAItem, RFI
from .panelization import panelize_wall
from .policy import validate_wall_authority
from .qa import check_panels
from .audit import audit_dxf
from .validation import validate_project


class DigitalDraftsman:
    """Deterministic orchestration around verified engineering inputs."""

    def run(self, project: ProjectSpec, output_dxf: Optional[str] = None) -> DraftingResult:
        rfis = validate_project(project)
        if rfis:
            return DraftingResult(project.id, JobState.RFI_HOLD, rfis=rfis)
        for wall in project.walls:
            rfis.extend(validate_wall_authority(wall))
            if wall.fixing_system:
                try:
                    get_assembly(wall.fixing_system)
                except ValueError as exc:
                    rfis.append(RFI(
                        id=f"RFI-{wall.id}-FIXING-UNSUPPORTED",
                        category="FIXING_SYSTEM_SELECTION",
                        question=str(exc), affected_objects=[wall.id]))
        if rfis:
            return DraftingResult(project.id, JobState.RFI_HOLD, rfis=rfis)

        panels_by_wall: Dict[str, List[Panel]] = {}
        qa: List[QAItem] = []
        for wall in project.walls:
            panels = panelize_wall(wall)
            panels_by_wall[wall.id] = panels
            qa.extend(check_panels(wall, panels))
        all_panels = [p for values in panels_by_wall.values() for p in values]
        if any(item.severity == "ERROR" for item in qa):
            return DraftingResult(project.id, JobState.QA_FAILED, panels=all_panels, qa=qa)

        if not output_dxf:
            output_dxf = str(Path.cwd() / "output" / f"{project.id}_{project.revision}.dxf")
        layouts = generate_dxf(project, panels_by_wall, output_dxf)
        audit = audit_dxf(output_dxf)
        if not audit["pass"]:
            qa.append(QAItem("DXF_AUDIT_FAILED", "ERROR", "; ".join(audit["errors"])))
            return DraftingResult(project.id, JobState.QA_FAILED, panels=all_panels, qa=qa, dxf_path=output_dxf, layouts=layouts)
        return DraftingResult(
            project.id, JobState.CAD_GENERATED, panels=all_panels,
            qa=qa, dxf_path=output_dxf, layouts=layouts,
        )
