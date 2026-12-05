from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


Point = Tuple[float, float]


class ViewType(str, Enum):
    PLAN = "PLAN"
    ELEVATION = "ELEVATION"
    SECTION = "SECTION"
    DETAIL = "DETAIL"
    SCHEDULE = "SCHEDULE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class TextPrimitive:
    id: str
    text: str
    position: Point
    bbox: Tuple[float, float, float, float]


@dataclass(frozen=True)
class LinePrimitive:
    id: str
    start: Point
    end: Point

    @property
    def length(self) -> float:
        return math.dist(self.start, self.end)

    @property
    def horizontal(self) -> bool:
        return abs(self.start[1] - self.end[1]) <= max(0.5, self.length * 0.01)

    @property
    def vertical(self) -> bool:
        return abs(self.start[0] - self.end[0]) <= max(0.5, self.length * 0.01)


@dataclass
class DimensionBinding:
    text_id: str
    value: float
    dimension_line_id: str
    extension_line_ids: List[str]
    target_span: Tuple[Point, Point]
    confidence: float
    state: str = "AI_DETECTED"


@dataclass
class LeaderBinding:
    text_id: str
    leader_line_ids: List[str]
    target: Point
    confidence: float
    ambiguous: bool = False


@dataclass
class ViewRecord:
    id: str
    view_type: ViewType
    name: Optional[str] = None
    level: Optional[str] = None
    grids: List[str] = field(default_factory=list)
    material_codes: List[str] = field(default_factory=list)


def classify_page(text: str) -> ViewType:
    value = " ".join(text.upper().split())
    rules = {
        ViewType.SCHEDULE: [r"MATERIAL\s+SCHEDULE", r"FINISH\s+SCHEDULE"],
        ViewType.DETAIL: [r"TYPICAL\s+.*DETAIL", r"DETAIL\s+[A-Z0-9]"],
        ViewType.SECTION: [r"SECTION\s+[A-Z0-9]", r"BUILDING\s+SECTION"],
        ViewType.ELEVATION: [r"ELEVATION\s*[-:]?\s*[A-Z0-9]", r"FRONT\s+ELEVATION", r"REAR\s+ELEVATION"],
        ViewType.PLAN: [r"FLOOR\s+PLAN", r"ROOF\s+PLAN", r"SETTING\s+OUT\s+PLAN"],
    }
    scores: Dict[ViewType, int] = {kind: 0 for kind in rules}
    for kind, patterns in rules.items():
        scores[kind] = sum(1 for pattern in patterns if re.search(pattern, value))
    best = max(scores, key=scores.get)
    return best if scores[best] else ViewType.UNKNOWN


def _point_line_distance(point: Point, line: LinePrimitive) -> float:
    px, py = point
    x1, y1 = line.start
    x2, y2 = line.end
    dx, dy = x2-x1, y2-y1
    if dx == dy == 0:
        return math.dist(point, line.start)
    t = max(0.0, min(1.0, ((px-x1)*dx + (py-y1)*dy) / (dx*dx+dy*dy)))
    return math.dist(point, (x1+t*dx, y1+t*dy))


def bind_dimensions(texts: Sequence[TextPrimitive], lines: Sequence[LinePrimitive], tolerance: float = 12.0) -> List[DimensionBinding]:
    """Topology gate: requires a dimension line and two perpendicular extension lines."""
    results: List[DimensionBinding] = []
    for text in texts:
        normalized = text.text.replace(",", "").strip()
        if not re.fullmatch(r"\d+(?:\.\d+)?", normalized):
            continue
        candidates = [line for line in lines if _point_line_distance(text.position, line) <= tolerance]
        for dim_line in sorted(candidates, key=lambda line: _point_line_distance(text.position, line)):
            if not (dim_line.horizontal or dim_line.vertical):
                continue
            extensions = []
            for line in lines:
                if line.id == dim_line.id:
                    continue
                perpendicular = (dim_line.horizontal and line.vertical) or (dim_line.vertical and line.horizontal)
                if not perpendicular:
                    continue
                if min(math.dist(dim_line.start, line.start), math.dist(dim_line.start, line.end), math.dist(dim_line.end, line.start), math.dist(dim_line.end, line.end)) <= tolerance:
                    extensions.append(line)
            endpoint_hits = []
            for endpoint in [dim_line.start, dim_line.end]:
                hit = next((line for line in extensions if min(math.dist(endpoint, line.start), math.dist(endpoint, line.end), _point_line_distance(endpoint, line)) <= tolerance), None)
                if hit:
                    endpoint_hits.append(hit)
            if len({line.id for line in endpoint_hits}) == 2:
                results.append(DimensionBinding(text.id, float(normalized), dim_line.id, [line.id for line in endpoint_hits], (dim_line.start, dim_line.end), 0.9))
                break
    return results


def bind_leaders(texts: Sequence[TextPrimitive], lines: Sequence[LinePrimitive], tolerance: float = 12.0) -> List[LeaderBinding]:
    """Follows connected line chains; nearest-text alone cannot create a binding."""
    bindings: List[LeaderBinding] = []
    for text in texts:
        seed = [line for line in lines if _point_line_distance(text.position, line) <= tolerance]
        if not seed:
            continue
        visited, frontier = {}, list(seed)
        while frontier:
            current = frontier.pop()
            if current.id in visited:
                continue
            visited[current.id] = current
            for other in lines:
                if other.id in visited:
                    continue
                if min(math.dist(a, b) for a in [current.start, current.end] for b in [other.start, other.end]) <= tolerance:
                    frontier.append(other)
        endpoints: List[Point] = []
        for line in visited.values():
            endpoints.extend([line.start, line.end])
        target_candidates = [p for p in endpoints if math.dist(p, text.position) > tolerance * 2]
        if not target_candidates:
            continue
        target_candidates.sort(key=lambda p: math.dist(p, text.position), reverse=True)
        ambiguous = len(target_candidates) > 1 and abs(math.dist(target_candidates[0], text.position) - math.dist(target_candidates[1], text.position)) < tolerance
        bindings.append(LeaderBinding(text.id, sorted(visited), target_candidates[0], 0.65 if ambiguous else 0.85, ambiguous))
    return bindings


def link_views(views: Iterable[ViewRecord]) -> Dict[str, List[str]]:
    """Builds candidate cross-view links using shared grids, levels and material codes."""
    items = list(views)
    graph: Dict[str, List[str]] = {view.id: [] for view in items}
    for i, left in enumerate(items):
        for right in items[i+1:]:
            shared = bool(set(left.grids) & set(right.grids) or set(left.material_codes) & set(right.material_codes))
            level_match = bool(left.level and right.level and left.level == right.level)
            complementary = left.view_type != right.view_type
            if complementary and (shared or level_match):
                graph[left.id].append(right.id)
                graph[right.id].append(left.id)
    return graph
