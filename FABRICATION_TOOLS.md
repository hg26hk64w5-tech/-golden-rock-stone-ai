# Fabrication tools per stone (Dec 2026)

Features modelled on what stone / facade CAD tools publish about their own behaviour
(faCADes, HS toolbox, HiCAD, AGACAD, DDL, EasySTONE, Alphacam). Our own code, written from
their public descriptions only. Everything is PRELIMINARY - NOT FOR FABRICATION, and a value
that the input does not give is an RFI, never a typical value.

Routes live in `fabrication_routes.py` under `/api/fabrication/` (login required, like all of
`/api`). The stone list comes from the wall planner (`cladding.plan`) through `stone_set.py`;
stone marks use the GRES numbering rule (`gres_engine/project_details._stone_types`).

## 1. Fixing hole / pin coordinates (`fixing_holes.py`)
Like HS toolbox's back-bolt holes per stone and HiCAD's drilling coordinates per panel.
- Body: `{"plan": <PlanRequest>, "holes": <HolePattern>}`.
- `POST /api/fabrication/fixing-holes` JSON, `.csv` one row per hole, `.svg` one drawing per mark.
- Kinds: `back_anchor` (back face; side / top / bottom edge distances) and `edge_pin` (top and
  bottom edges; side distance, distance from the back face).
- 3 holes need `three_point_side` and `single_hole_position`; no default.
- Offsets, diameter and holes per stone may come from the plan (`fabrication.fixing_*_offset_mm`,
  `fabrication.hole_diameter_mm`, `stone_fixings_per_piece`, `bracket_layout.three_point_side`).
  `depth_mm` (and `edge_hole_from_back_mm` for pins) must be given. Each value records its source.
- Checks: offsets that cross the stone, back-anchor depth through the stone, pin breaking out of
  a face, two pins meeting, and `min_edge_distance_mm` / `min_hole_spacing_mm` when given. A
  failing stone keeps no holes and gets an RFI.
- Coordinates: mm from the stone's lower-left corner seen from the front; `x_back_view_mm` is the
  same hole seen from the back (stone face down on a CNC bed).
