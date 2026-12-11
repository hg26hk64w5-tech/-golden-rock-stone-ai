"""Wall and opening geometry picked in AutoCAD (add-in GRPICKWALL / GRPICKOPENING).

Each signed-in user keeps one draft: walls (rectangular elevations) with their openings, in mm,
relative to the wall's lower-left corner. Every value records where it came from (drawing file,
entity handle, layer, who picked it, when) in `geometry_source`, so geometry in a GRES submission
is traceable to the architect's drawing instead of typed by hand. The draft is not an approval:
it is copied into a submission, which is then approved as usual.
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

PICKS_DIR = Path(os.environ.get("GR_PICKS_DIR", str(Path(__file__).resolve().parent / "data" / "picks")))
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
KINDS = ("WINDOW", "DOOR", "GLASS")
_lock = threading.Lock()


class PickError(ValueError):
    pass


def _source_text(source: Dict[str, str], actor: str) -> str:
    for k in ("file", "handle", "layer"):
        v = source.get(k)
        if not isinstance(v, str) or not v.strip() or len(v) > 260:
            raise PickError(f"source.{k} is required")
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (f"DWG {source['file'].strip()} handle {source['handle'].strip()} layer {source['layer'].strip()}"
            f" - picked in AutoCAD by {actor} {when}")


def _num(name: str, v: Any, positive: bool = True) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        raise PickError(f"{name} must be a number")
    if (positive and v <= 0) or (not positive and v < 0):
        raise PickError(f"{name} must be {'> 0' if positive else '>= 0'}")
    if v > 200000:
        raise PickError(f"{name} is larger than 200 m - check the drawing units are mm")
    return round(float(v), 1)


class PickStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def _path(self, user_id: str) -> Path:
        if not ID_RE.fullmatch(user_id or ""):
            raise PickError("bad user id")
        return self.folder / f"{user_id}.json"

    def _load(self, user_id: str) -> Dict[str, Any]:
        p = self._path(user_id)
        return json.loads(p.read_text("utf-8")) if p.exists() else {"walls": {}}

    def _save(self, user_id: str, data: Dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        p = self._path(user_id); tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), "utf-8"); os.replace(tmp, p)

    def put_wall(self, user_id: str, actor: str, body: Dict[str, Any]) -> Dict[str, Any]:
        wid = body.get("wall_id")
        if not isinstance(wid, str) or not ID_RE.fullmatch(wid):
            raise PickError("wall_id: letters, digits, - and _ only")
        if body.get("elevation") not in ("A", "B", "C", "D"):
            raise PickError("elevation must be A, B, C or D")
        w, h = _num("width_mm", body.get("width_mm")), _num("height_mm", body.get("height_mm"))
        source = _source_text(body.get("source") or {}, actor)
        with _lock:
            data = self._load(user_id)
            old = data["walls"].get(wid, {"openings": {}})
            outside = [o["id"] for o in old["openings"].values() if o["x"] + o["width"] > w or o["y"] + o["height"] > h]
            if outside:
                raise PickError(f"new wall size would leave openings outside it: {', '.join(outside)} - delete or re-pick them first")
            data["walls"][wid] = {"id": wid, "elevation": body["elevation"], "width": w, "height": h,
                                  "geometry_source": source, "openings": old["openings"]}
            self._save(user_id, data)
            return data["walls"][wid]

    def put_opening(self, user_id: str, actor: str, body: Dict[str, Any]) -> Dict[str, Any]:
        oid = body.get("opening_id")
        if not isinstance(oid, str) or not ID_RE.fullmatch(oid):
            raise PickError("opening_id: letters, digits, - and _ only")
        if body.get("kind") not in KINDS:
            raise PickError("kind must be WINDOW, DOOR or GLASS")
        x, y = _num("x_mm", body.get("x_mm"), False), _num("y_mm", body.get("y_mm"), False)
        w, h = _num("width_mm", body.get("width_mm")), _num("height_mm", body.get("height_mm"))
        source = _source_text(body.get("source") or {}, actor)
        with _lock:
            data = self._load(user_id)
            wall = data["walls"].get(body.get("wall_id"))
            if wall is None:
                raise PickError("pick the wall (GRPICKWALL) before its openings")
            if x + w > wall["width"] + 0.05 or y + h > wall["height"] + 0.05:
                raise PickError(f"opening {oid} must be inside wall {wall['id']} ({wall['width']:g} x {wall['height']:g})")
            for other in wall["openings"].values():
                if other["id"] == oid:
                    continue
                if x < other["x"] + other["width"] and other["x"] < x + w and y < other["y"] + other["height"] and other["y"] < y + h:
                    raise PickError(f"opening {oid} would overlap {other['id']}")
            wall["openings"][oid] = {"id": oid, "kind": body["kind"], "x": x, "y": y, "width": w, "height": h,
                                     "geometry_source": source}
            self._save(user_id, data)
            return wall["openings"][oid]

    def delete_wall(self, user_id: str, wall_id: str) -> bool:
        with _lock:
            data = self._load(user_id)
            found = data["walls"].pop(wall_id, None) is not None
            self._save(user_id, data)
            return found

    def clear(self, user_id: str) -> None:
        with _lock:
            self._save(user_id, {"walls": {}})

    def draft(self, user_id: str) -> Dict[str, Any]:
        data = self._load(user_id)
        walls = []
        for w in sorted(data["walls"].values(), key=lambda w: (w["elevation"], w["id"])):
            walls.append({**w, "openings": sorted(w["openings"].values(), key=lambda o: o["id"])})
        return {"walls": walls,
                "note": "Geometry picked from the architect's drawing. Copy into a GRES submission; "
                        "materials, installation and termination data are added there. Not an approval."}


INSTALL_REQUIRED = ("cavity_mm", "channel_width_mm", "channel_depth_mm", "channel_gauge_mm", "channel_clearance_mm")
INSTALL_OPTIONAL = ("insulation_mm",)


def build_submission(draft: Dict[str, Any], actor: str, t: Dict[str, Any]) -> Dict[str, Any]:
    """GRES submission = picked geometry (with its drawing sources) + one system template the
    engineer confirms once for all four walls. Template values become verified datums whose source
    names the template and who confirmed it. Opening terminations are NOT filled: listed as open."""
    if t.get("confirm") is not True:
        raise PickError("confirm must be true: the engineer confirms the template values are the project's approved system")
    walls = {w["elevation"]: w for w in draft["walls"]}
    missing = [e for e in "ABCD" if e not in walls]
    if missing:
        raise PickError("pick a wall for elevation(s) " + ", ".join(missing) + " first (GRPICKWALL)")
    if len(draft["walls"]) != 4:
        raise PickError("exactly one wall per elevation A-D is needed; delete the extra picked walls")
    for k in ("project_id", "name", "revision", "material_code", "fixing_system", "substrate"):
        if not isinstance(t.get(k), str) or not t[k].strip():
            raise PickError(f"template.{k} is required")
    nums = {}
    for k in ("stone_thickness_mm", "preferred_panel_width_mm"):
        nums[k] = _num("template." + k, t.get(k))
    nums["max_panel_height_mm"] = _num("template.max_panel_height_mm", t.get("max_panel_height_mm", 700.0))
    # Cutting allowances are never assumed: 0 is a valid answer but must be entered.
    for k in ("kerf_mm", "edge_trim_mm"):
        if t.get(k) is None:
            raise PickError(f"template.{k} is required (enter 0 if the approved value is zero)")
        nums[k] = _num("template." + k, t[k], positive=False)
    # The picked walls are drawn from their bottom edge (y = 0). That edge is only labelled
    # FFL +-0.000 when the engineer enters that level; it is never assumed.
    ffl = t.get("ffl_level_m")
    if ffl is None:
        raise PickError("template.ffl_level_m is required: enter the FFL level (m) at the bottom of the picked walls")
    if isinstance(ffl, bool) or not isinstance(ffl, (int, float)) or ffl != ffl or ffl in (float("inf"), float("-inf")):
        raise PickError("template.ffl_level_m must be a number")
    if ffl != 0:
        raise PickError("template.ffl_level_m: picked walls are drawn from FFL +-0.000 (wall bottoms); "
                        "a wall base at another level is not supported yet - raise an RFI")
    inst_in = t.get("installation") or {}
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    source = f"SYSTEM TEMPLATE {t['project_id']} {t['revision']} - confirmed by {actor} {when}"
    inst = {}
    for k in INSTALL_REQUIRED:
        if k not in inst_in:
            raise PickError(f"template.installation.{k} is required")
        inst[k] = {"value": _num("template.installation." + k, inst_in[k], positive=(k != "channel_clearance_mm")),
                   "unit": "mm", "verified": True, "source": source}
    for k in INSTALL_OPTIONAL:
        if inst_in.get(k) not in (None, ""):
            inst[k] = {"value": _num("template.installation." + k, inst_in[k]), "unit": "mm", "verified": True, "source": source}
    inst["secondary_frame"] = False
    out_walls, open_items = [], []
    for e in "ABCD":
        w = walls[e]
        ops = []
        for o in w["openings"]:
            ops.append({"id": o["id"], "kind": o["kind"], "x": o["x"], "y": o["y"], "width": o["width"],
                        "height": o["height"], "termination": {}, "geometry_source": o["geometry_source"]})
            open_items.append(f"{w['id']}/{o['id']} {o['kind']}: termination data (return, joint, frame, sealant...) needed for its jamb/head/sill details")
        out_walls.append({"id": w["id"], "elevation": e, "width": w["width"], "height": w["height"],
            "material_code": t["material_code"].strip(), "stone_thickness_mm": nums["stone_thickness_mm"],
            "fixing_system": t["fixing_system"].strip(), "substrate": t["substrate"].strip(),
            "preferred_panel_width_mm": nums["preferred_panel_width_mm"], "max_panel_height_mm": nums["max_panel_height_mm"],
            "kerf_mm": nums["kerf_mm"], "edge_trim_mm": nums["edge_trim_mm"],
            "openings": ops, "installation": dict(inst), "geometry_source": w["geometry_source"]})
        open_items.append(f"{w['id']}: corners and base details are optional - add them if this wall has them")
    sub = {"id": t["project_id"].strip(), "name": t["name"].strip(), "revision": t["revision"].strip(),
           "approval_id": "placeholder", "source_drawing": "Picked in AutoCAD (see geometry_source)",
           "levels": [{"name": "FFL", "value_m": 0, "y_mm": 0, "verified": True, "source": source + " (wall bottoms at FFL)"}],
           "walls": out_walls}
    return {"submission": sub, "open_items": open_items,
            "next": "Review, then a reviewer approves it (POST /api/gres/approvals) before generation."}


def _esc(v: Any) -> str:
    import html
    return html.escape(str(v), quote=True)


def picks_page(user: Dict[str, Any], draft: Dict[str, Any]) -> str:
    rows = []
    for w in draft["walls"]:
        rows.append(f"<tr><td><b>{_esc(w['id'])}</b></td><td>{_esc(w['elevation'])}</td><td>{w['width']:g} x {w['height']:g}</td>"
                    f"<td>-</td><td class=s>{_esc(w['geometry_source'])}</td></tr>")
        for o in w["openings"]:
            rows.append(f"<tr><td>&nbsp;&nbsp;{_esc(o['id'])}</td><td>{_esc(o['kind'])}</td><td>{o['width']:g} x {o['height']:g}</td>"
                        f"<td>x {o['x']:g}, y {o['y']:g}</td><td class=s>{_esc(o['geometry_source'])}</td></tr>")
    table = "".join(rows) or "<tr><td colspan=5>Nothing picked yet. In AutoCAD run GRPICKWALL, then GRPICKOPENING.</td></tr>"
    fields = [("project_id", "Project ID", "text", ""), ("name", "Project name", "text", ""), ("revision", "Revision", "text", "R1"),
              ("material_code", "Material code", "text", ""), ("stone_thickness_mm", "Stone thickness mm", "number", ""),
              ("fixing_system", "Fixing system", "text", "U_CHANNEL"), ("substrate", "Substrate", "text", ""),
              ("preferred_panel_width_mm", "Preferred panel width mm", "number", ""), ("max_panel_height_mm", "Max panel height mm", "number", "700"),
              ("kerf_mm", "Joint inset (kerf) mm", "number", ""), ("edge_trim_mm", "Edge trim mm", "number", ""),
              ("ffl_level_m", "FFL level at wall bottoms (m)", "number", "")]
    inst = [(k, k, "number", "") for k in (*INSTALL_REQUIRED, *INSTALL_OPTIONAL)]
    def inp(k, label, typ, val, group=""):
        return f"<label>{_esc(label)}<input name='{group}{k}' type='{typ}' step='any' value='{_esc(val)}'></label>"
    form = "".join(inp(*f) for f in fields) + "<h3>Installation (all walls)</h3>" + "".join(inp(*f, group="installation.") for f in inst)
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Picked geometry - Golden Rock</title>
<style>body{{font-family:system-ui,sans-serif;margin:24px;color:#20252a;background:#f4f5f6}}table{{border-collapse:collapse;background:#fff;width:100%}}
td,th{{border:1px solid #d6dce1;padding:6px 8px;text-align:left}}.s{{font-size:12px;color:#555}}form{{background:#fff;border:1px solid #d6dce1;padding:16px;margin-top:16px;max-width:760px}}
label{{display:inline-block;width:46%;margin:6px 2% 6px 0;font-size:13px}}input{{width:100%;padding:6px}}button{{margin-top:12px;padding:10px 18px;background:#1f5f8b;color:#fff;border:0;border-radius:6px}}
pre{{background:#fff;border:1px solid #d6dce1;padding:12px;max-height:420px;overflow:auto}}</style></head><body>
<p><a href='/'>Back</a> &middot; Signed in as {_esc(user.get('email',''))}</p>
<h1>Geometry picked in AutoCAD</h1>
<table><tr><th>ID</th><th>Elevation / kind</th><th>Size mm</th><th>Position mm</th><th>Source</th></tr>{table}</table>
<form id=f><h2>System template - confirmed once for all four walls</h2>{form}
<label style='width:100%'><input type=checkbox name=confirm style='width:auto'> I confirm these values are the project's approved system</label>
<button type=submit>Create GRES submission</button></form>
<h2>Result</h2><ul id=open></ul><pre id=out>-</pre>
<script>
document.getElementById('f').onsubmit=async ev=>{{ev.preventDefault();const fd=new FormData(ev.target);const t={{installation:{{}}}};
for(const [k,v] of fd.entries()){{ if(k==='confirm'){{t.confirm=true;continue}} if(v==='')continue;
 const num=ev.target.elements[k].type==='number'?Number(v):v; if(k.startsWith('installation.'))t.installation[k.slice(13)]=num; else t[k]=num;}}
if(!('confirm' in t))t.confirm=false;
const r=await fetch('/api/gres/picks/submission',{{method:'POST',headers:{{'content-type':'application/json'}},body:JSON.stringify(t)}});
const j=await r.json(); if(!r.ok){{document.getElementById('out').textContent='Not created: '+j.detail;return}}
document.getElementById('open').innerHTML=j.open_items.map(i=>'<li>'+i.replace(/</g,'&lt;')+'</li>').join('');
document.getElementById('out').textContent=JSON.stringify(j.submission,null,1);
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(j.submission,null,1)],{{type:'application/json'}}));
a.download=(j.submission.id||'gres')+'-submission.json';a.textContent='Download submission JSON';document.getElementById('open').before(a);}};
</script></body></html>"""


_store = PickStore(PICKS_DIR)


def get_store() -> PickStore:
    return _store
