from __future__ import annotations

from typing import Any, Dict, Protocol

from .models import ProjectSpec


class GRESProjectAdapter(Protocol):
    """Implement in the latest GRES release without changing the agent core."""
    def to_project_spec(self, gres_project: Dict[str, Any]) -> ProjectSpec: ...


class AutoCADAdapter(Protocol):
    """Connector contract for tomorrow's computer-side integration."""
    def open_and_audit(self, dxf_path: str) -> Dict[str, Any]: ...
    def save_as_dwg(self, dxf_path: str, dwg_path: str) -> Dict[str, Any]: ...
    def render_layouts(self, dwg_path: str, output_dir: str) -> Dict[str, Any]: ...
