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


_store = PickStore(PICKS_DIR)


def get_store() -> PickStore:
    return _store
