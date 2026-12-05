from __future__ import annotations

from pathlib import Path
from typing import Dict, List

import ezdxf

from .fixing import get_assembly
from .models import Panel, ProjectSpec, WallSpec


LAYERS = {
    "GR-STONE": 7, "GR-JOINT": 8, "GR-OPENING": 3,
    "GR-DIMS": 2, "GR-TEXT": 7, "GR-FIXING": 1,
    "GR-TITLE": 7, "GR-RFI": 6,
}


def _setup(doc):
    for name, color in LAYERS.items():
        if name not in doc.layers:
            doc.layers.add(name=name, color=color)
    if "GR-TEXT" not in doc.styles:
        doc.styles.add("GR-TEXT", font="arial.ttf")


def _draw_wall(msp, wall: WallSpec, panels: List[Panel], origin=(0.0, 0.0)):
    ox, oy = origin
    msp.add_lwpolyline([(ox,oy),(ox+wall.width.value,oy),(ox+wall.width.value,oy+wall.height.value),(ox,oy+wall.height.value)], close=True, dxfattribs={"layer":"GR-STONE"})
    for op in wall.openings:
        x, y = ox+op.x.value, oy+op.y.value
        msp.add_lwpolyline([(x,y),(x+op.width.value,y),(x+op.width.value,y+op.height.value),(x,y+op.height.value)], close=True, dxfattribs={"layer":"GR-OPENING"})
        msp.add_text(op.id, height=80, dxfattribs={"layer":"GR-TEXT"}).set_placement((x+50,y+50))
    for panel in panels:
        x, y = ox+panel.x, oy+panel.y
        msp.add_lwpolyline([(x,y),(x+panel.width,y),(x+panel.width,y+panel.height),(x,y+panel.height)], close=True, dxfattribs={"layer":"GR-JOINT"})
        msp.add_text(panel.id, height=55, dxfattribs={"layer":"GR-TEXT"}).set_placement((x+panel.width/2,y+panel.height/2), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
    msp.add_linear_dim(base=(ox,oy-250), p1=(ox,oy), p2=(ox+wall.width.value,oy), angle=0, dimstyle="EZDXF", dxfattribs={"layer":"GR-DIMS"}).render()
    msp.add_linear_dim(base=(ox-250,oy), p1=(ox,oy), p2=(ox,oy+wall.height.value), angle=90, dimstyle="EZDXF", dxfattribs={"layer":"GR-DIMS"}).render()
    msp.add_text(f"ELEVATION {wall.elevation} | {wall.material_code}", height=120, dxfattribs={"layer":"GR-TITLE"}).set_placement((ox,oy+wall.height.value+220))


def _sheet_note(layout, title: str, subtitle: str):
    layout.add_lwpolyline([(10,10),(410,10),(410,287),(10,287)], close=True, dxfattribs={"layer":"GR-TITLE"})
    layout.add_text(title, height=5, dxfattribs={"layer":"GR-TITLE"}).set_placement((20,270))
    layout.add_text(subtitle, height=3, dxfattribs={"layer":"GR-TEXT"}).set_placement((20,262))
    layout.add_text("VERIFY ALL SITE DIMENSIONS BEFORE PRODUCTION", height=2.5, dxfattribs={"layer":"GR-RFI"}).set_placement((20,18))


def generate_dxf(project: ProjectSpec, panels_by_wall: Dict[str, List[Panel]], output: str) -> List[str]:
    doc = ezdxf.new("R2013", setup=True)
    _setup(doc)
    msp = doc.modelspace()
    cursor_x = 0.0
    for wall in project.walls:
        _draw_wall(msp, wall, panels_by_wall[wall.id], (cursor_x, 0.0))
        cursor_x += wall.width.value + 2000
    sheets = ["SD-01", "SD-02", "SD-03", "SD-04", "SD-05"]
    subtitles = ["GENERAL ARRANGEMENT", "ELEVATIONS A/B", "ELEVATIONS C/D", "SECTIONS & CALLOUTS", "TYPICAL FIXING DETAILS"]
    for name, subtitle in zip(sheets, subtitles):
        layout = doc.layouts.new(name)
        layout.page_setup(size=(420,297), margins=(10,10,10,10), units="mm")
        _sheet_note(layout, f"{project.drawing_prefix} | {project.name} | REV {project.revision}", subtitle)
    # A deterministic fixing legend makes the selected systems visible in CAD.
    y = -1500
    for wall in project.walls:
        assy = get_assembly(wall.fixing_system or "")
        msp.add_text(f"{wall.id}: {assy.code}, PROJECTION {assy.projection_mm:g} mm", height=90, dxfattribs={"layer":"GR-FIXING"}).set_placement((0,y))
        y -= 150
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(path)
    # Reopen is the first audit gate; AutoCAD visual inspection remains required.
    reopened = ezdxf.readfile(path)
    assert all(name in reopened.layouts.names() for name in sheets)
    return sheets
