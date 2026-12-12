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

## 2. Clean DXF per stone part for CNC / CAM (`cnc_dxf.py`)
Like the plain outline + holes that EasySTONE and Alphacam import. No CAM, no toolpaths.
- `POST /api/fabrication/cnc-dxf.zip` with `{"plan", "holes", "view"}`; `view` has no default:
  `back` = stone face down on the bed (x mirrored), `front` = face up. Which one the factory's
  CNC uses is still to be confirmed with the factory.
- One DXF per part (mark + identical holes; a mark whose stones have different holes becomes
  `ST-xx-V2` ...), R2000, millimetres, fixed layers: `GR_CNC_OUTLINE`,
  `GR_CNC_DRILL_BACK_D<dia>_Z<depth>`, `GR_CNC_EDGE_PIN_<TOP|BOTTOM>_D<dia>_Z<depth>_B<from back>`,
  `GR_REF_TEXT` (notes, not machined). Plus `index.csv` and `README.txt` (layers, open RFIs).
- Parts whose holes are withheld are exported as outline only and named `_NO-HOLES-RFI`.
- Edge work (chamfers, rebates, grooves) is not in the wall plan and is not drawn.
- Not verified: import into EasySTONE or Alphacam themselves (no licence here). Checked with
  ezdxf: read back, layer names, coordinates, `audit()` with no errors.

## 3. Installation sequence and QR stone labels (`install_labels.py`)
Like EasySTONE's XLabel piece labels (part tracking) and the numbered installation drawings
that detailing firms such as BluEnt deliver. Own implementation; QR text is plain, no web address.
- Body: `{"plan", "sequence"?, "label"?}`.
- `POST /api/fabrication/install-sequence` JSON, `.svg` front elevation with the numbers,
  `POST /api/fabrication/labels.pdf` one label page per stone (page size = label size).
- `sequence` has no default: `order` (`courses` row by row bottom up, or `columns` each bottom
  up), `start_corner` (`bottom-left` | `bottom-right`), `alternate` (snake) and an optional
  `source`. Without it the stones stay unnumbered, labels print `RFI - no sequence` and the
  JSON returns RFI `sequence.rule`.
- `label`: `width_mm` (50-210, default 100), `height_mm` (30-297, default 60), optional
  `project` (40 chars). The defaults are a common thermal label size; set the printer's size.
- QR text: `GRS1;W=<wall>;P=<panel>;M=<mark>;S=<sequence or ->;D=<w>x<h>x<t>`, error
  correction M (survives some dirt), 4-module quiet zone.
- The label font prints Latin text only; a wall name in Arabic is refused with 422 (no
  guessing or transliteration). Use a Latin wall name for printing.
- Checked: page count and size, printed text (pdftotext), QR text; the sample labels were read
  back with a QR decoder (OpenCV, outside the repo). Not printed on a real label printer.

## 4. Revision comparison (`revision_diff.py`)
Like the parametric update in AGACAD and HiCAD (panels follow a changed building), but as a
check: compare two versions and show which stones changed, before anything is re-cut.
- `POST /api/fabrication/revision-diff` JSON, `.csv` changed stones only, `.svg` new elevation
  coloured by change. Body `{"before", "after", "holes_before"?, "holes_after"?}`.
- Matching: same position and size = same stone; else same lower-left = resized; else same
  panel id = moved; the rest are removed / added. Changes per pair: size, thickness, position,
  material, holes, mark, panel_id.
- Factory actions: `cut_new` (added, or size / thickness / material changed), `cancel`
  (removed), `redrill` (holes only), `move_only`, `relabel` (mark, id or place changed).
- Holes are compared only when both versions give a hole pattern; otherwise a note says so.
- `input_changes` lists every plan / hole input that differs (e.g. `plan.height_mm`).

## 5. Irregular shape nesting with rotation (`irregular_nesting.py`)
Like the true-shape nesting in HS工具箱 (T5 typesetting) and Alphacam: place the real outlines
(triangles, L shapes, trapezoids) on the slab instead of their bounding rectangles.
- `POST /api/fabrication/irregular-nesting` JSON, `.svg` slabs with the parts placed.
  Body `{"parts": [{"id", "outline_mm", "quantity", "no_grain"}], "slab": {...},
  "rotation_step_deg": 90 | 45 | 15}`.
- Outlines are drawn with the grain along +y. A part turns only when `no_grain` is true; every
  other part keeps its drawn orientation (current behaviour, so veining stays in line).
- Method: largest part first, bottom-left fill with sliding, exact kerf gap between parts, edge
  trim kept. Heuristic, not a proven minimum.
- The answer compares with the current way (bounding rectangles, guillotine strips, no
  rotation): `slabs_saved`, yield of both.
- Limits per request: 300 parts; with no-grain parts, 150 at 45° and 60 at 15° steps (finer
  steps try more orientations and take longer).
- These outlines need a CNC or waterjet; a bridge saw cannot follow them. Slab defects and vein
  matching are not modelled here.

## 6. Stones on a photo of the real slab, and a facade preview from it (`slab_photo.py`)
Like the slab-photo layout described for DDL, EasySTONE (DDXPhoto) and HS工具箱 (彩排): see the
stones on the actual slab, keep them off its defects, and see the wall with that slab's veining.
- Multipart `POST /api/fabrication/slab-photo` (JSON), `/slab-photo/layout.png` (photo with the
  stones and defects drawn), `/slab-photo/facade.png` (wall, each stone filled with its own piece
  of the photo). Fields: `photo` (JPEG/PNG) and `request` (JSON text).
- `request`: `slab` (size, kerf, edge trim), `defects` (outlines marked by hand, `unit` `mm` =
  slab coordinates from the bottom-left, or `px` = photo pixels from the top-left as an image
  viewer shows), and either `plan` (wall plan, needed for the facade) or `parts` (loose outlines).
  `no_grain` lets plan stones turn; parts carry their own flag. `rotation_step_deg` as in 5.
- Scale: the photo must be cropped to the slab edges and taken straight on. Its shape must match
  the slab within 3 %; otherwise it is refused, not stretched. Lens distortion and colour are not
  corrected.
- Placement: one slab, largest stone first, bottom-left fill, kerf kept from parts and from
  defects, edge trim kept. Stones that do not fit are listed with the reason.
- Limits: 25 MB and 40 MP per photo (checked before decoding), phone EXIF rotation applied,
  nothing is stored on the server.
- Not in this first slice: clicking defects on the photo in the browser (they are typed as
  coordinates), several slabs in one request, matching veins across neighbouring stones.
