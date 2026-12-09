# Reference shop drawing DQ-26-801 (Villa D139) - what the engine learned

Source: `DRAWING 2.dxf` (AutoCAD 2018 DXF exported from `DRAWING 2.dwg`), shop drawing by
Eng. Khalil for DOUBLE Q, project no. DQ-26-801, Rev 2. Reviewed 2026-12-09.

## Package
25 A3 sheets drawn as frames in model space (paper-space layouts empty).
Group numbering `<group>-<n>`: 1 wall finish (highlighted elevations 1-1/1-2, key plans 1-3..1-5,
parts layouts with every panel dimensioned and area per part, U-channel section details 1-10/1-11),
2 landscape flooring, 3 steps, 5 external ceilings (undercut system), 6 pergola, 7 roof parapet
coping (104.5 RM), 8 pool coping. Title block: company, project title, location, client,
sheet title, sheet no., rev., date, project no.

## Adopted (client decision 2026-12-09)
- Dimensions in **cm**, levels in m (model stays mm; displayed with DIMLFAC 0.1).
- Every panel joint dimensioned on the elevations (chain dimensions) + stone face area per elevation.
- Material legend (codes EWMB-01, EWST-02) on the elevation sheets; code in each elevation title.
- Title block: client, location, project no.; company per project (DOUBLE Q for D139).
- Sheets numbered by group (1-1, 1-2 ...); detail callouts show the printed sheet number.
- Approved fixing components (sheets 1-10/1-11) as project data -> fixing schedule sheet (FX-01);
  labels read "SEE FIXING SCHEDULE" instead of "DESIGN PENDING". Profile: `projects/D139.json`.

## Kept from our rules (the reference drawing differs)
- Standard scales stated on every view (the reference frames are scaled 1:52 / 1:109 / 1:122 / 1:161, no scale field).
- Dimensions from verified data on section details (the reference sections are NTS without dimensions).
- Organised layers (the reference has 369 layers, most bound from xrefs; most content on layer 0).

## Notes for the drawing's author
- Two sheets without a sheet number ("PARTS LAYOUT 2" dated 05/08/2026, "External Ceilings").
- Mixed dates on the same revision (30/11/2026, 12/04/2026, 05/08/2026).
- DWG units set to inches ($INSUNITS 1) while the drawing is in metres.
- Spelling on 1-10/1-11: "CEMENTITIOUS INSLULATION COAT".
- Labels on 1-10 look crowded in our render, possibly due to font substitution (Century Gothic): check in AutoCAD.
- Material EWST-02 has no description on the drawing.

## Parts imported from the reference (2026-12-09)
`reference_import.py` read sheets 1-6..1-9: every part as panels in mm, the engineer's own
dimensions (explicit values take precedence), and the stated area. Result in
`D139_parts_from_reference.json` (status DRAFT_FROM_REFERENCE_NOT_APPROVED):

| Part | Stated | Drawn | Diff | Dims on panel edges | Status |
|---|---|---|---|---|---|
| PART 1 | 81.8 | 81.18 | -0.75 % | 98.6 % | matches (1 % tolerance) |
| PART 2 | 35.8 | 35.75 | -0.14 % | 100 % | matches |
| PART 3 | 48.7 | 48.58 | -0.26 % | 97.7 % | matches |
| PART 4 | 37.8 | 33.90 | -10.3 % | 98.1 % | **RFI**: drawn panels do not reach the stated area (open outlines at the 95 cm piece, the 50 cm extension below, the notch) |
| PART 5 | 37.6 | 37.59 | -0.03 % | 100 % | matches |
| PART 6 | 37.6 | 37.59 | -0.03 % | 100 % | matches |

Redrawn in the DQ style (`redraw_dq`): all 220 of his dimension values reproduced exactly; drafting
audit passed. Our standard scales apply (PART 1, 3, 4 at 1:100; the reference used ~1:52 to fit A3).
