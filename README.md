# Golden Rock Stone AI v1.7

Status (11 Dec 2026): app 1.7.0 with login/roles (see the v1.7.0 section at the end), plus the
GRES shop-drawing work listed below. Tests: `python -m unittest discover` and
`python -m unittest discover -s gres_engine` (CI runs both and reports the counts). Everything is still a
coordination draft: no fabrication or ordering release. Known gaps measured against the
reference videos and supplier set: `WEAKNESSES_REVIEW_AR.md`.

## Merged drawing frameworks (11 Dec 2026)

The detail work below and the drawing-method / drafting-standard / DQ house-style work (v1.7 to
v2.8 sections further down) now run in one engine:

- Every detail is drawn at a standard scale (ISO 5455) with standard lettering heights; the
  typical sections, crown and level-based fire stop are SECTION views (1:10 to 1:50), the rest
  DETAIL views (1:1 to 1:10). Dimensions are written in cm.
- The method audit (`drawing_methods`) checks every drawn detail, including the details built by
  `project_details` from their own confirmed-data schemas (`engine_detail_types` in
  `methods.json`: crown, typical sections, edge fixing, junction, movement joint). Lengths computed
  only from verified values (the crown's sloped face) are listed as `derived_mm` with their
  formula in `derived_from`; nothing else may be dimensioned unless it is a verified value.
- Dimensions whose figures would overlap move out by whole rows; survey markers at one point fan
  out until clear.
- Internal corners are their own detail type (`INTERNAL_CORNER`). Two input schemas exist for
  some details and are routed by their input: `wall.corners` with `BUTT_JOINT` + `running_leg`
  vs `wall.details` corners; `wall.fire_stops` (level-based) vs `wall.details` kind `FIRE_STOP`.

## Since 1.7.0 (8 Dec 2026)

- **Opening sections at shop-drawing quality** (JAMB_LEFT / JAMB_RIGHT as its mirror / HEAD /
  SILL / THRESHOLD): filled stone, hatched substrate, waterproofing, optional confirmed rockwool,
  U-channel + spring nut, frame by others, sealant, ordered non-crossing leaders, title bubble.
- **DT sheets plot readably**: A3, content inside the printable area, 2 full-width details per
  sheet, labels >= 1.8 mm, label widths budgeted with AutoCAD's font.
- **External wall corner** (plan section): `45_DEGREE_MITRE` or `5MM_THEN_45_BIRDS_MOUTH`.
  **Internal corner** (plan section): `45_DEGREE_MITRE`, or `BUTT_JOINT` with `joint_mm`,
  `sealant` and `running_leg` (`THIS_WALL` | `ADJACENT_WALL`, never assumed).
- **Wall base / first course**: ground clearance, load-bearing start angle, restraint U-channel,
  optional mortar backfill and insulation termination; bearing >= t/2 and not beyond the face.
- **Typical crown and roof-at-balustrade crown** (reference p.8): `wall.crown = {kind TYPICAL|BALUSTRADE,
  crown_height_mm, top_projection_mm, bottom_projection_mm, waterproofing}`, plus `balustrade`
  (spec, BALUSTRADE only) and optional groups `face_split_mm + face_joint_mm` (+ `led`) and
  `groove_width_mm + groove_depth_mm + groove_offset_mm`. Projections are measured from the
  finished wall stone face to the outer edge of each return; the groove offset is measured down
  the sloped face from its top. Vertical section: top return, sloped face (one piece or split),
  bottom return, U-channel frame box, spring nuts, L angles + fix bolts (design pending),
  substrate, waterproofing, confirmed rockwool. Checks: height > two returns, face fits both
  projections, split/groove fit the face, groove depth < t/2, room for the frame; any failure
  is an RFI in `coordination.wall_rfis` and blocks release.
- **Typical vertical and horizontal sections** of the plain wall: `wall.typical_sections =
  {horizontal_joint_mm, vertical_joint_mm, channel_edge_offset_mm, waterproofing}`. Panel
  module = the wall's most common engine panel; with `kerf_mm` 0 the stone is module - joint,
  with `kerf_mm` > 0 the kerf must equal the joint (`JOINT_KERF_CONFLICT`). The vertical section
  labels the fixing at each panel bottom as SUPPORT and at its top as RESTRAINT (design pending).
- **Movement joints** (vertical / horizontal): `wall.movement_joints[] = {id, orientation,
  position_mm, joint_mm, backer_rod_mm, sealant_depth_mm, sealant, waterproofing}`. The joint
  must sit on a panel joint line; backer rod larger than the joint and fitting behind the
  sealant within the stone; one channel each side, none across the joint.
- **Stone edge groove and anchor**: `wall.edge_fixing = {groove_width_mm, groove_depth_mm,
  anchor_thickness_mm, anchor_engagement_mm, adhesive}`. The typical vertical section then draws
  the adhesive-filled groove in each stone edge and one anchor blade per joint engaging the
  stone below and above (support at the panel bottom, restraint at its top), plus an enlarged
  joint detail (EDGE_FIXING). Hold `EDGE_AND_GROOVE_DESIGN_PENDING` becomes
  `ANCHOR_CAPACITY_PENDING`. RFIs: blade wider than the groove or deeper than it
  (`ANCHOR_GROOVE_CONFLICT`), groove >= t/2 (`GROOVE_STONE_CONFLICT`), blade not passing the
  joint (`ANCHOR_JOINT_CONFLICT`). Warnings: groove < 15 mm deep, anchor < 3 mm.
- **Fire stop at slab edge**: `wall.fire_stops[] = {id, level_mm, slab_depth_mm,
  firestop_depth_mm, closure_thickness_mm, firestop, closure, sealant, waterproofing}`. Vertical
  section: slab edge, rockwool fire stop across the cavity on its closure, fire sealant at the
  stone, channel passing through (sealed). Warning `FIRE_STOP_MISSING_AT_LEVEL` for any project
  level inside a wall without a fire stop. Dimension texts are now written explicitly (ezdxf
  had rounded 1.5 to 2).
- **Stone to glass / metal junction**: `wall.junctions[] = {id, orientation, adjacent_kind
  GLASS|METAL, position_mm, joint_mm, backer_rod_mm, sealant_depth_mm, adjacent_thickness_mm,
  adjacent_face_offset_mm, adjacent, sealant, waterproofing}`. Must lie on the edge of the stone
  field (stone one side only); sealant and backer rod must fit where both faces exist; adjacent
  system on its own support, either panel replaceable without removing the other.
- **Five-stage drafting chain** (`gres_engine/drafting_chain.py`, `chain` on every generate() and
  operator result, also through the API): 1 INTAKE (verified data, site survey), 2 DRAFTSMAN (DXF,
  details the engine cannot draw yet), 3 VISUAL_CHECK, 4 ENGINEERING_CHECK (video rules, weights;
  structural holds for the engineer of record), 5 RELEASE_CONTROL (sheets / panels / stone marks /
  SV consistency, release blockers). Each stage is PASS, RETURNED, HOLD or NOT_REACHED; each
  finding names who it goes back to (PROJECT_TEAM, SITE_SURVEY, DRAFTSMAN, ENGINEER_OF_RECORD,
  OPERATOR). No stage edits an earlier stage's work. `current_stage` and `next_action` (ar/en)
  say where the package is stuck.
- **Visual checker, stage 3 of the drafting chain** (`gres_engine/visual_check.py`, `visual_check`
  in the result): reads the DT/GN/SN/SV sheets as they plot (blocks and dimensions expanded, text
  measured with font metrics) and returns findings to the draftsman: text under 1.8 mm, texts
  overlapping, text leaving its frame or running into the summary column, crossing leaders. It never
  edits the drawing. Any finding adds the blocker `VISUAL_CHECK_RETURNED`; `VISUAL_QA_PENDING` stays
  until a person checks the plot. `python gres_engine/visual_check.py file.dxf outdir` writes PNGs
  with the problems boxed in red. On first run it found small dimension figures (typical vertical,
  corners), a 0.75 mm note on the opening sections and crossing leaders; all fixed, and every
  detail fixture must now pass. Labels are stacked with `_stack`, which swaps crossing leaders.
- **L and Z bracket systems in the typical sections** (`installation.bracket_leg_mm`,
  `bracket_thickness_mm`, `bracket_width_mm`, Z also `bracket_clearance_mm` = outer flange to stone
  back; `typical_sections.bracket_edge_offset_mm` replaces the channel offset). One bracket at each
  horizontal joint (support below the stone, restraint above), bolted to the substrate; the stone
  fixing is the `edge_fixing` anchor when given, otherwise a hold. Conflicts: thickness vs leg,
  Z flange vs cavity, offset vs bracket width and stone size. Omega and the other details (corner,
  base, crown, joints, fire stop, junction) on bracket walls stay `SYSTEM_DETAIL_NOT_IMPLEMENTED`.
- **Site survey (SV-A..SV-D)** (`gres_engine/site_survey.py`, `site_survey` in the result):
  every missing millimetre value of a detail (shared installation values once per wall) plus six
  substrate offset points per wall (corners and mid-span, bottom and top), numbered `?n` on the
  wall elevation with a table. Marked DO NOT ORDER BEFORE THIS SURVEY IS RETURNED.
- **Reference-video rules as code** (`gres_engine/facade_rules.py`): 23 rules citing video and
  time. Non-blocking warnings in `facade_review.warnings` (base / top closure missing, stone
  < 25 mm, panels > 800 mm wide or > 1 m2); weights per panel / stone type / total only from a
  verified `stone_density_kg_m3` (unit `kg/m3`); sheet **GN-01** with general notes, site
  inspection checklist, warnings and sources.
- **Stone numbering**: one `ST-xx` mark per distinct material/thickness/size/edge work, marks
  under each panel on the elevations, paginated SN schedule (NOT FOR ORDERING).
- **Geometry picked in AutoCAD** (`GRPICKWALL` / `GRPICKOPENING`): each value records its drawing
  source; `POST /api/gres/picks/submission` builds a submission with one confirmed system
  template; page `/picks`. Opening terminations remain open items, never filled.
- **Slab cutting plan** (slabs to order, yield, S04 sheet): implemented and tested, parked
  (not enabled in the workflow).

## Fourteen more typical details (v2.8)

`gres_engine/wall_details.py` draws the details a facade package needs beyond openings, base
and external corners, each from verified data only: internal corner (mitre / butt), coping /
parapet (fall, overhangs, optional bed and drip), bracket + anchor (concrete or AAC block hatch),
typical horizontal section (vertical joint, channel distance from the stone edge), typical
vertical section (horizontal joint, kerfs, clip), fire stop at slab, vertical and horizontal
movement joints (sealant + backer rod), weep holes, soffit (hung channel, safety fixing),
column and beam cladding, interface with another finish, drip groove at head, service
penetration (elevation). External corners also take BUTT and QUIRK MITRE.

Input: `wall['details'] = [{id, kind, x_mm?, y_mm?, <field>: datum ...}]`. Fields, specs and
the physical conflict rules (bracket short of the channel, clip thicker than the joint, drip
outside the overhang, weep below the stone ...) are in `drawing_methods/methods.json`
(datum groups + rule set DETAILS); `drawing_methods.resolve()` decides draw or RFI, and the
method and drafting audits check every block. Wall-level RFIs go to the coordination register.

## Irregular parts in the engine (v2.7)

A wall can now carry its panels explicitly (`wall['panels'] = {value, verified, source}`):
irregular parts, return and TOP strips, L-shaped stones. `gres_engine/explicit_parts.py`
checks them (verified and sourced, inside the part, unique ids, true-shape overlaps; a corner
square up to 60 mm where two returns cross, or a rounding sliver under 1 mm, is a warning,
anything else stops the package) and the engine draws, numbers and schedules exactly those
panels. In the DQ style a package may have any number of walls / parts (HL two per sheet,
PL / FL per part, SN and QT from the stone schedule; CL dropped). Missing levels and an
unconfirmed substrate no longer stop a DQ drawing: no level is drawn, and both stay open as
release blockers (`LEVELS_NOT_PROVIDED`, `SUBSTRATE_NOT_CONFIRMED`, `deferred_rfis`). The
default style still requires the four facades A-D.
D139 substrate (client, 2026-12-10): concrete and AAC block, mixed, drawing unaffected. The
profile's `substrate` fills every wall and its `anchor_rule` goes on NT-01 (wedge anchor in
concrete, universal frame anchor / facade screw in AAC block, chosen at each fixing on site).

`gres_engine/parts_payload.py` turns the parts read off DQ-26-801 into engine input
(`projects/D139_payload_DRAFT.json`): PART 1, 2, 3, 5, 6; PART 4 left out (area RFI).
D139 engine package: 20 sheets, 559 stones, 240.69 of 241.5 m2 stated (-0.33 %),
511.78 m U-channel, 1 195 clips (PART 5: 153 = the reference).

## RFI register from the review (v2.6)

`gres_engine/rfi_register.py` builds the questions for the reference drawing's author from the
checks themselves (area mismatch, oversized stones, channel positions vs the learned rule,
missing bracket / anchor layout, plus document-control notes), each with sheet, evidence and
impact, draws them on DQ sheets and exports a PDF. D139: 8 RFIs (`projects/D139_RFI_register.json`).
Correction in this version: mirrored clip symbols are the clip orientation, one clip per point
(D139: 1 556 clips; PART 5: 153 = the reference).

## Stone schedule and quantities from parts (v2.5)

`gres_engine/parts_schedule.py`: stones from the parts' panels (thin faces are the stone's own
returns), one mark per identical stone, oversized stones flagged; quantities per part (stated vs
drawn area, stones, channel metres, clips) with a total. `redraw_dq` now adds the marks on the
parts sheets, SN stone schedule sheets and a QT quantities sheet. D139 draft: 652 stones /
106 marks / 638.64 m channel / 1 556 clips.

## Fixing layout learned from the reference (v2.4)

`gres_engine/fixing_layout.py` + `drawing_styles/DQ_fixing.json`: the U-channel rule measured on
the reference fixing sheets (two channels 200 mm from the panel edges, one centre channel under
540 mm, each stone with its own return, one clip at every horizontal joint, 100 mm overhang).
Reproduces 80 of the reference's 89 channels (PART 3/5/6 exactly). FL fixing layout sheets with
channel positions in cm, channel metres and clip count are drawn in the DQ package and in
`redraw_dq`; the rest is listed for the engineer in `projects/D139_reference_review.md`.

## Reading a reference shop drawing (v2.3)

`gres_engine/reference_import.py "<drawing>.dxf" out.json` reads the parts sheets of a reference
shop drawing (A3 frames in model space, panel grid as lines, "PART n" + "<area> SQM"): each part
becomes panels in mm with the engineer's own dimension rows, checked against the stated area
(1 % tolerance, else RFI) and against the panel edges. `redraw_dq()` redraws the parts in the DQ
style with his dimension values. D139: 5 of 6 parts match; PART 4 is an RFI
(`projects/D139_reference_review.md`). Needs `shapely` (requirements-dev).

## DQ drawing style (v2.2) - drawing like Eng. Khalil

`drawing_style: "DQ"` (set by `projects/D139.json`) makes the engine produce the sheet set of the
reference shop drawing DQ-26-801, from verified project data. The title strip and frames were
measured from his DXF (`gres_engine/drawing_styles/DQ.json`); `gres_engine/house_style_dq.py` draws:
HL highlighted elevations (stone filled per material, legend with swatches, view titles, levels,
detail callouts in rows outside the facade), PL parts layouts per wall (every joint dimensioned in
cm, overall dimensions, stone marks, PART n + SQM), NT general notes, and puts the DQ frame and
strip on the detail, fixing, schedule and RFI sheets. Sheets are numbered 1-1 ... in his order.
Our rules stay on: standard scales stated, STATUS / SCALE / DRAWN / CHECKED in the strip's logo
cell, audits must pass. Without a style the default GRES sheet set is produced as before.

## Company house style (v2.1) - from the approved shop drawing DQ-26-801

Learned from Eng. Khalil's Villa D139 shop drawing and the client's decisions (see
`gres_engine/projects/D139_reference_review.md`): dimensions in cm (levels in m; model stays mm),
every panel joint dimensioned on the elevations with the stone face area, material legend and
code on the elevations, client / location / project no. in the title block with the company per
project, sheets numbered by group (1-1, 1-2 ...) and used by the detail callouts, approved fixing
components as project data with a fixing schedule sheet (FX-01). Per-project data lives in
`gres_engine/projects/<code>.json` (D139 = DOUBLE Q); `project_profiles.apply_profile()` fills it
into a payload without overwriting it. The audit also checks every dimension reads its measured
length in cm and that no text runs outside the printable area.

## General drafting rules (v2.0)

`gres_engine/drafting_standards/standards.json` holds the rules drafting textbooks teach, from the
standards they are based on (ISO 128 lines and hatching, ISO 129-1 dimensions, ISO 3098 lettering,
ISO 5455 scales, ISO 5457/216 sheets, ISO 7200 title block, ISO 7519/4157/4069 construction
drawings, ISO 13567 layers, ISO 19650 naming). `drafting_standards/__init__.py` applies them on
every `generate()`:

- line width per layer class (cut stone 0.5, cut substrate/channel 0.35, beyond/by others 0.25, dimensions/leaders 0.18, extension and hatch lines 0.13, border 0.7); viewports never plot; ISO linetypes in mm (GR-CENTER, GR-HIDDEN, GR-PHANTOM); metric units; GR-ISO dimension style.
- details drawn at a standard scale (1:5, 1:10 ...) chosen to fit, with annotation sized for that scale: labels 2.5 mm, titles 3.5 mm, notes 1.8 mm, dimensions 2.5 mm on paper; the scale is written under the detail and beside it.
- `audit()` checks every sheet (DT, SD, CL, SN, RFI): lettering sizes, line widths, standard detail scales, title block, content inside the paper. A failure stops publication (`drafting_audit`).
- elevation sheets are A1 (they were drawn at A1 on an A3 page setup, so text printed at half size); elevations and the setting-out plan are at standard scales with the scale in the view title; panel IDs 1.8 mm where they fit (else see SN sheets); opening labels inside the opening.
- detail callout bubbles on the SD elevations (view number over DT sheet number, leader to where the detail applies); a detail still waiting for data gets an RFI bubble in the same place.
- one dimension terminator style in the whole drawing (architectural tick); the audit checks it, and checks that no two texts print on top of each other on any sheet.
- every sheet has an ISO 7200 title block (owner, project, title, drawing number, revision, date, status, scale, drawn / checked / approved, type); checked and approved stay '-' until a person signs.
- helpers: `choose_scale`, `text_height`, `format_level`, `grid_labels`, `drawing_number`, `general_notes`.

## Stone episodes of the Chinese facade course (v1.9)

The stone episodes (5-12, 16, 18, 19, 21, 22) of the 28-episode course
幕墙设计师高效精品课 (bilibili BV1gCSkBZETM) are now 31 more lessons in
`video_knowledge/videos.json`, cited by episode. `video_knowledge/course.py` turns them into
checks and calculations: stone material, short-slot and back-bolt anchors, pin limits, anchor
types, mechanical corners, open-joint rain screen, bolt sets and bimetallic isolation, brackets,
post-installed anchors, mullion splices, standoff, bottom clearance and fire stops, panel size,
`parapet_anchor()`, `stone_design_weight_kg_m2()`, `wind_zones()`, `assign_marks()`,
`cut_length_with_allowance()`, change-order and ordering checks, and a bilingual
`package_review_form()`. They run inside `DigitalEngineer.review()` on whatever project data is
present. All figures are Chinese practice (JGJ 102 / JGJ 133): they flag values for the engineer,
they are never drawn.

## Reference-video knowledge (v1.8)

The lessons taken from the eight reference videos (ventilated facade brackets and anchors,
mechanical fixing, groove and anchor practice, loads and restraint, steel frame take-off,
stone paving, shop-drawing workflow) are in `gres_engine/video_knowledge/videos.json`: each
lesson has its English and Arabic text and the video + timestamps it comes from.
`gres_engine/video_knowledge/__init__.py` makes them executable for the digital engineer:

- `search(question)` (Arabic or English) and `explain(lesson, 'ar'|'en')` answer from the lessons with a link to the exact moment of the video.
- Checks with cited findings (BLOCK / WARN / INFO): `review_fixing_method`, `review_stone_edge`, `review_supports` (support below + restraint above for every stone), `review_pinned_stone`, `review_rail_system`, `review_paving`, `check_sequence`.
- `steel_frame_takeoff()`: frame on an elevation at the panel module, no members through openings, piece-by-piece lengths, steel weight and stone face area; `member_insertion_offset()`.
- `installation_sequence()`, `inspection_form()` (bilingual checklist).
- `DigitalEngineer.review(raw)` runs on every `generate()`; the result carries `engineer_review`, and a BLOCK finding adds `ENGINEER_REVIEW_BLOCK` to the blockers. Site-practice figures only flag values for review; they never replace project data.

## Drawing methods database (v1.7)

The house drawing method is now data, not prose: `gres_engine/drawing_methods/methods.json`
holds the layers and colours, the hatch per material, label templates, the drafting workflow
(with AutoCAD commands), the verified data each detail needs, the conflict rules, sheet/plot
rules, fixing principles, pre-installation notes and site-practice take-off checks.
`gres_engine/drawing_methods/__init__.py` turns it into code:

- `resolve(detail, data, context)` applies the golden rule: verified data in, values + RFIs out.
- `plan(decision)` returns an ordered, validated AutoCAD plan (DXFIN, layers, PLINE back to front, TRIM/STRETCH, HATCH, verified-only dimensions, MLEADER labels, title bubble, AUDIT).
- `layer_script()` writes an AutoCAD `.scr` that creates every GR-SECTION layer.
- `audit_document(doc, package)` checks a generated DXF against the method. `generate()` now refuses to publish a drawing that fails it (`status: QA_FAILED`, `method_audit.findings`).
- `coverage()`, `general_notes()`, `panel_weight_kg()`, `rough_quantities()`, `check_takeoff()`.

Rules are expressions evaluated by a whitelisted evaluator (no `eval`). A test proves the
database gives exactly the same RFIs as the detail engine for ready, missing and conflicting data.
Unimplemented details (crown, coping, soffit, movement joints, typical sections, internal corner)
are listed with the data they need and always resolve to RFI.

## Automatic work-area detection (v1.6)

Batch upload now proposes selectable external-wall work areas from elevation, facade,
cladding and wall-section text even when the finish legend is located on another sheet.
Each proposal reports its source, confidence, detected opening count and boundary hint.
These proposals are review aids: exact wall runs, corner returns, window/door jambs,
material code and dimensions remain `RFI_REQUIRED` until verified against the project DWG
and site survey. Sheets labelled ECLM-01 remain excluded from external-stone proposals.

Merged release: v1.3 drawing/white-interface work plus the supplied developer v0.3.1 upload/analyzer fixes (this was v1.4), plus a v1.5 review pass that extends the same explicit-geometry drawing approach from the U-Channel system to the L-Bracket/Z-Bracket/Omega systems. Prepared for manual GitHub upload; not deployed.

## What changed in v1.5 (this review)

- L-Bracket/Z-Bracket/Omega systems previously only produced a generic "confirm bracket quantity and arrangement" RFI on the S02/S03 sheets, with no geometry at all — every other installation system was silently left out of the drawing package. S02 now draws an actual bracket setting-out for these systems, and S03 (the build-up section) is now generated for any selected system instead of only U.
- 4-fixing arrangements (Z-Bracket, Omega, or L-Bracket set to 4) place one bracket at each stone panel corner using the fixing top/bottom/side offsets already confirmed in Fixing Details — no new input is required, the sheet only visualises what was already approved.
- 3-fixing arrangements (L-Bracket) drop one corner, and which side keeps the pair of brackets is a real engineering choice with no safe default — it is never assumed. A new "3-point arrangement" field states it explicitly, exactly like channel_layout never inferring channel positions.
- The build-up section's cavity figure now reflects the actual surveyed cavity for L/Z/Omega instead of the U-Channel system's fixed 110mm; it is withheld (not defaulted to 110) until the cavity and reference face are confirmed.
- `drawing_package` now also reports `brackets` and `bracket_quantities`, alongside the existing `channels`/`channel_quantities`, and the exported DXF carries the new bracket geometry on its own `GR_BRACKET` layer.
- 10 new tests cover both the 4-point and 3-point cases, the missing-input RFI paths, and the corrected cavity figure; all 12 original drawing-engine tests and the full previously-passing suite are re-verified unchanged (see Verification).

## What changed (v1.4 merge)

- White interface with dark text, plus separate sheet selection.
- Optional wall-first module: client-selectable preferred stone width (initial suggestion 800–1000mm), optional column count, and explicit channel edge offset. Wall length is always the supplied length; 4m is only a test example.
- Two channel centre lines per horizontal stone bay, from the corner to the stated end boundary. Slab usable size, kerf, trim and 700mm panel-height limit remain enforced. No fixed minimum width when the module is disabled.
- Separate stone elevation, U-channel setting-out sheet, and enlarged schematic waterproofing/insulation/stone section from a shared geometry model used by SVG, DXF and the AutoCAD bridge.
- Channel base, 2800mm length, 41mm profile bounds and four large/four small bracket levels validated. Missing/invalid levels withhold bracket symbols. Positions are not a structural design.
- Corrected final stone face to use selected thickness; fixed the erroneous conflict for the 30mm profile.
- English review notice states that compliance requires verification and is not certified.

## Run and test

Requires Python 3.11/3.12 and Poppler (`pdftotext`) on PATH. Dockerfile installs poppler-utils for Railway. For local Windows testing, install a Poppler build separately and add its bin directory to PATH. The bundled project fixture is included so no tests are skipped.

```text
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
python -m unittest discover -p "test_*.py"
python -m unittest discover -s gres_engine
python -m uvicorn main:app --host 127.0.0.1 --port 8133
```

The second command runs the GRES engine suite, which CI also runs. Current test counts are in the summary of each GitHub Actions run (Python 3.11 and 3.12, plus a Docker build and `/health` check); the counts quoted under Verification below are from the v1.4/v1.5 releases.

Open http://127.0.0.1:8133 on the same computer. Railway uses the existing Dockerfile/railway.toml. The web ZIP contains source files at its root: unpack and upload the files, not the ZIP itself. The AutoCAD bridge is supplied separately; update the backend before using GRDETAILS.

## Workflow

Enter the verified width and height of one solid wall segment, choose the system/material/slab sizes, then enable the wall module under Panelization. For U-Channel: enter the approved channel centre-line offset from the stone edge, and use Fixing Details for channel base/bracket levels. For L-Bracket/Z-Bracket/Omega: enter the fixing top/bottom/side offsets in Fixing Details as usual; if 3 fixings per piece is selected, also state the 3-point arrangement (which side takes the pair of brackets) since that has no default. Calculate, then choose the desired sheet in Shop Drawing. DXF contains all sheets on separate layers. A door/window end boundary identifies the stop only; regions above/below the opening require separate zones.

## Explicit limits

- This is not a complete project shop-drawing package or an approved structural design.
- Window/door heads, jambs, sills, thresholds, anchor/rail interfaces and corner fabrication sections are not generated as construction-ready details. Missing geometry remains RFI_REQUIRED.
- The 2800mm channel must fit the zone. No automatic cutting, splice or extension is inferred for shorter/taller walls.
- Two continuous channel lines per horizontal bay can serve several stone rows. This differs from the earlier request for two separate 2.8m pieces per individual stone. An RFI records this unresolved stock/continuity basis. Drawn channel quantities are separately reported under drawing_package.channel_quantities and are preliminary.
- L/Z/Omega bracket positions follow the confirmed fixing offsets, not a structural design; loads, bracket size/gauge, anchor capacity, substrate and edge distances still require engineering verification, same as the channel system. Drawn bracket quantities are separately reported under drawing_package.bracket_quantities and are preliminary.
- Bracket coordinates, substrate, capacity, loads, fire and waterproofing compatibility still require engineering verification. No fabrication release is issued.
- PDFs, including those inside a ZIP, are analysed for text evidence. DWG/DXF/images and nested ZIPs are catalogued only, not interpreted as verified wall geometry. Original uploads are not retained. The live PDF register is process-memory only, not durable or isolated project storage.
- The legacy 25mm project profile still carries its explicit project-specific joint/groove requirements. Do not copy those into a different project without confirmation.

## Merged upload fixes

- Preserves the original PDF basename for correct sheet identification, including Windows paths and ZIP member names.
- Reads PDF members of a ZIP; nested ZIPs remain catalogued only. Does not extract archive paths into the project filesystem.
- Handles corrupt/unreadable members and rejects oversized archives before reading members. Limits: 100 input files / 200MB per batch; ZIP 200 members / 50MB per member / 500MB expanded total; single PDF 50MB.
- Keeps the complete archive/member path in evidence while using only the PDF basename for sheet detection.
- Clears the prior in-memory register when a new batch has no valid analysis, avoiding a stale project appearing as the new result.
- Preserves drawing_engine.py, wall_module, explicit channel layout, variable wall widths, thickness setting-out correction, RFI logic, SVG sheet selection and DXF export.

## Verification

CI (`.github/workflows/gres.yml`) runs both suites and reports the counts. The paragraphs below are the historical v1.4/v1.5 record.

61 tests passed, zero skipped, using the actual supplied fixtures/AR-509.pdf and real FastAPI TestClient (see test-results.txt; this is the v1.4 merge run, reproduced independently by a second review pass using direct calls into cladding.py/drawing_engine.py against the same fixture and assertions, since a real FastAPI install was unavailable in that review environment). JavaScript syntax passed. White interface and module inputs checked in a local browser. Tests include PDF/ZIP processing, correct sheet numbering, natural-stone filtering (ECLM-01 is not a proposed stone zone), archive failures/limits, variable wall widths, separate channel layers, and 30mm survey setting-out.

v1.5 adds 10 tests for the new L/Z/Omega bracket setting-out (4-point corner placement, 3-point arrangement with no default, missing-input RFIs, and the corrected non-U cavity figure) in test_drawing_engine.py, bringing the suite to 71 tests. All were run and pass; the original 61 were re-run unchanged to confirm no regression.

Docker/Railway deployment was not run locally (Docker is unavailable). AutoCAD Bridge v1.3 is a separate package from ChatGPT, out of scope for this review (not supplied, not examined here); per its own status report its GRDETAILS command still requires a live AutoCAD check before relying on it. The DXF export built into this app (Download AutoCAD DXF) is the verified way to get drawings into AutoCAD today. This merge does not complete project-specific opening or anchor sections.

## GitHub upload

Extract Golden-Rock-v1.4-GitHub.zip. Upload the contents directly into the repository root, including drawing_engine.py and the fixtures folder; there is no extra enclosing application folder in the archive. Replace same-named application files. Do not upload the ZIP as the application. Dockerfile/railway.toml retain the existing Railway PORT and /health behavior. This update does not publish anything automatically from this workspace; your existing GitHub-to-Railway integration may deploy after you commit the upload.
### Confirmed connection geometry (client input, revision 1.6)

The coordinate reference is the structural wall face. For U-Channel, the 110 mm dimension terminates at the **outer channel face**. The waterproofing build-up (2 coats × 2 mm) and optional 50 mm Rock Wool are contained within this distance and are not added again. U/Z/Omega screw projection is 40 mm from the outer support face; L-Bracket projection is 50 mm. Stone penetration is 8 mm for 20 mm stone and 14 mm for 30 mm stone; 25 mm remains `RFI_REQUIRED`. Therefore the rear-fixing U example is stone back = 110 + 40 − 8 = 142 mm and finished face = 162 mm for 20 mm stone (30 mm: 136 / 166 mm). Top-pin horizontal stone-back coordinates must be entered separately because vertical penetration cannot be subtracted from a horizontal projection.

Opening closures are sized from the verified architectural return (for example 70 mm) plus the measured distance to the finished stone face. The program does not invent a return or frame depth: missing jamb, head, sill/threshold and corner-return dimensions remain `RFI_REQUIRED`. Corner returns use the same finished-face offset so adjacent stones close consistently.

## v1.7.0 — Login, roles and AutoCAD access keys (8 Dec 2026)

Every page and API now needs a signed-in user (except `/health`). Roles: **engineer**
(workspace, GRES generation), **reviewer** (also approves/revokes GRES shop drawings — the
approval records the signed-in reviewer), **admin** (also manages users at `/admin/users`).
Each user can create a personal **AutoCAD access key** on `/account`; the GoldenRockBridge
add-in v1.12 uses it (`GRLOGIN`). The last calculated plan and the uploaded-drawings register
are now kept per user. Design and acceptance tests: `AUTH_SPEC.md`, `test_auth.py`,
`test_bridge_access.py`.

**Before deploying, set on Railway:** `GR_SECRET_KEY` (long random string), `GR_ADMIN_EMAIL`,
`GR_ADMIN_PASSWORD` (12+ characters), optionally `GR_ADMIN_NAME`. The first admin is created
on startup only while there are no users. Mount a Railway Volume at `/app/data` so users and
approvals survive redeploys. `GRES_APPROVAL_KEY` is no longer used. AutoCAD add-in v1.11 and
older cannot reach a 1.7.0 server (no key support) — install v1.12 first.

## Since 1.7.0 (on main, app version still 1.7.0)

- **Shop-drawing details (GRES DT sheets):** opening sections (jambs, head, sill/threshold) drawn
  to the client reference style, typical external wall corner (45 mitre / 5 mm bird's mouth) and
  typical wall base / first course. Every dimension comes from verified data; anything missing
  or conflicting is an RFI and no geometry is drawn. Sheets fit the AutoCAD A3 printable area.
- **Stone numbering (SN sheets):** one stone mark per material, thickness, size and edge work,
  drawn under each panel ID, with a schedule marked NOT FOR ORDERING until survey and approval.
- **Slab cutting plan (S04):** slabs to order and yield. Parked, tested.
- **Geometry picked in AutoCAD:** `GRPICKWALL` / `GRPICKOPENING` keep a per-user draft of wall
  elevations and openings, each value with its drawing source. `/picks` page and
  `POST /api/gres/picks/submission` build a submission from the picks plus one confirmed system
  template; opening terminations stay open items.
- **Phone app (PWA):** installable from the sign-in page. Manifest, service worker and icons are
  public files with no project data; the service worker caches nothing.
- **`/health`** also reports the deployed commit (`RAILWAY_GIT_COMMIT_SHA`).
- **Development:** CI tests Python 3.11 and 3.12, lints, builds the Docker image and checks
  `/health`. `.github/workflows/smoke.yml` checks production after each deploy and daily.
  Claude Code setup in `CLAUDE.md` and `.claude/`.

Railway variables: `GR_ADMIN_EMAIL` / `GR_ADMIN_PASSWORD` are only needed to create the first
admin while there are no users; once users exist in the `/app/data` volume they can be removed.
