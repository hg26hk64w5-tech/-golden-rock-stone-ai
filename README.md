# Golden Rock Stone AI v1.7

Status (9 Dec 2026): app 1.7.0 with login/roles (see the v1.7.0 section at the end), plus the
GRES shop-drawing work listed below. Suite: 167 tests (`python -m unittest discover`) + 167 GRES
engine tests (`python -m unittest discover -s gres_engine`), all passing. Everything is still a
coordination draft: no fabrication or ordering release. Known gaps measured against the
reference videos and supplier set: `WEAKNESSES_REVIEW_AR.md`.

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

Current (9 Dec 2026): 167 + 167 GRES engine tests pass; CI (`.github/workflows/gres.yml`) runs
both. The paragraphs below are the historical v1.4/v1.5 record.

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
