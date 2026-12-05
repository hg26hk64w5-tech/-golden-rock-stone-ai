from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import ezdxf


REQUIRED_LAYERS = {"GR-STONE", "GR-JOINT", "GR-OPENING", "GR-DIMS", "GR-TEXT", "GR-FIXING", "GR-TITLE", "GR-RFI"}
REQUIRED_LAYOUTS = {"SD-01", "SD-02", "SD-03", "SD-04", "SD-05"}


def audit_dxf(path: str) -> Dict[str, Any]:
    target = Path(path)
    report: Dict[str, Any] = {"path": str(target), "exists": target.exists(), "pass": False, "errors": []}
    if not target.exists():
        report["errors"].append("DXF_NOT_FOUND")
        return report
    try:
        doc = ezdxf.readfile(target)
    except Exception as exc:
        report["errors"].append(f"DXF_REOPEN_FAILED: {exc}")
        return report
    layers = {layer.dxf.name for layer in doc.layers}
    auditor = doc.audit()
    report["audit_errors"] = [str(e) for e in auditor.errors]
    report["audit_fixes"] = [str(e) for e in auditor.fixes]
    if auditor.errors or auditor.fixes:
        report["errors"].append("DXF_REQUIRES_REPAIR_OR_REVIEW")
    report["release_ready"] = False
    report["release_blockers"] = ["DETAIL_GEOMETRY_INCOMPLETE", "SHEET_COMPOSITION_INCOMPLETE", "VISUAL_QA_PENDING", "ENGINEERING_APPROVAL_PENDING", "AUTOCAD_TEST_PENDING"]
    layouts = set(doc.layouts.names())
    missing_layers = sorted(REQUIRED_LAYERS - layers)
    missing_layouts = sorted(REQUIRED_LAYOUTS - layouts)
    if missing_layers:
        report["errors"].append(f"MISSING_LAYERS: {missing_layers}")
    if missing_layouts:
        report["errors"].append(f"MISSING_LAYOUTS: {missing_layouts}")
    report.update({
        "layers": sorted(layers), "layouts": sorted(layouts),
        "modelspace_entities": len(doc.modelspace()),
        "paperspace_entity_counts": {name: len(doc.layouts.get(name)) for name in REQUIRED_LAYOUTS if name in layouts},
    })
    report["pass"] = not report["errors"] and report["modelspace_entities"] > 0
    return report
