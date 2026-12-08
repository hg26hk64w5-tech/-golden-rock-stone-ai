# Slab cutting plan — spec (8 Dec 2026, app 1.8.0)

## Why
The planner sizes panels and lists them, but never says how many slabs to order or how much
stone is wasted. The quantity takeoff said "slab stock/nesting ... require project details".
Example (the project's own regression case): a 3200 × 2100 mm wall with 2500 × 1400 mm slabs,
3 mm kerf, 10 mm trim gives six 1600 × 700 mm panels — and only ONE fits per slab, so 6 slabs
are needed and about 68 % of the stone is waste. Nothing showed that.

## What
`plan()` returns `slab_plan` and the quantity takeoff gains `slabs_required`,
`stone_order_m2`, `slab_yield_pct`, `slab_waste_m2`:
- Panels are placed on the slab chosen by the panelizer, inside the trimmed area
  (`edge_trim_mm` on every side), separated by the saw `kerf_mm`.
- **Guillotine cuts only** (rip the slab into strips, cross-cut each strip) — how a bridge saw
  cuts stone. Strips are filled first-fit, tallest panels first.
- **No rotation**: grain/vein direction is preserved (the UI already says "Slab orientation is
  preserved; enter width in the approved grain direction").
- Each slab lists its panels with x/y on the slab (slab lower-left = 0,0).
- A panel bigger than the trimmed slab is reported in `unplaced` with an RFI, never forced.
- `slab_yield_pct` < 60 adds a review warning (not an RFI) suggesting another panel module
  or slab size — the panelizer optimises panel count, not slab yield.
- Drawing sheet **S04 – SLAB CUTTING PLAN** on layers GR_SLAB (slab outline), GR_SLAB_TRIM
  (trim line), GR_SLAB_PANEL (panels + ids). In the DXF, the SVG viewer and the AutoCAD add-in
  (it draws drawing_package entities as they come).
- Status stays PRELIMINARY: real slabs have defects, veins and bookmatch rules this does not
  know.

## Out of scope
Defect mapping, bookmatch sequencing, rotation by approval, mixed slab sizes in one plan,
offcut reuse across walls.

## Acceptance tests (test_slab_nesting.py)
S1 regression wall → 6 slabs, 1 panel each, yield ≈ 32 %, low-yield warning.
S2 small panels pack several per slab in strips; counts match the closed-form grid formula.
S3 independent geometry check: every panel inside the trim border, no overlaps, kerf gap
   between neighbours, no rotation.
S4 panel larger than trimmed slab → unplaced + RFI, no crash.
S5 no panels (unverified dimensions) → slab_plan None, takeoff fields None.
S6 mixed heights use strips first-fit tallest first and never exceed slab height.
S7 S04 entities on the three GR_SLAB* layers, present in the exported DXF.
