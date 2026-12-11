---
name: add-gres-detail
description: Add a new typical detail (coping/crown, movement joint, internal corner, parapet, soffit...) to the GRES shop-drawing engine in gres_engine/project_details.py, test first. Use when the user asks for a new detail type, a new wall-level section, or to extend an existing detail with new verified fields.
---

# Add a GRES detail

Code workflow for a new detail in `gres_engine/`. For the drafting method itself (layer order,
hatches, standard label texts, fixing logic) also follow the `golden-rock-stone-detailing`
skill when it is available. Talk to the user in Arabic; code, DXF text and commit messages in English.

Worked examples to copy from: the wall base (`_base_details` / `draw_base` / `test_base_detail.py`,
commit c2a36ed) and the corner (`_corner_details` / `draw_corner` / `test_corner_detail.py`, commit 2b579b6).

## 0. Agree the data contract first (no code yet)

Write it down and confirm it with the user before coding:
- Where it lives on the wall: one object (`wall.base`, `wall.<name>`) or a list with ids (`wall.corners[]`).
- **Required** fields, **optional** fields (drawn only when confirmed), approved **option names**
  (like `CORNER_JOINTS`). Each value is a datum: `{value, unit: 'mm', verified: true, source}`;
  `coordination._usable(field, datum)` is the only check for "confirmed".
- Shared installation values come from `_fixing_values(fix)` (cavity, channel, optional rockwool).
- The **conflict checks** (geometry that cannot be built), each with an UPPERCASE code
  (`START_ANGLE_TOO_SHORT`, `INSULATION_TERMINATION_CONFLICT`, ...).
- Never pick a "typical" number for anything missing. If the user doesn't know a value,
  it is an RFI, not a default.

## 1. Tests first: `gres_engine/test_<name>_detail.py`

Start from `test_base_detail.py`: `detailed_fixture()` from `test_project_details`, `lookup` from
`test_merge_guard`, `generate` from `guarded_draftsman`, a `datum()` helper whose source says
`'SYNTHETIC <NAME> TEST ONLY'`. Cover at least:
1. Drawn from verified data: expected `GR-SECTION-*` hatch layers, the title text from `TITLES`,
   the standard label texts, every dimension measured equals a verified value, `doc.audit()` clean.
2. Optional items absent -> their layers are not in the block.
3. Each required field missing -> `'<key>.<field>'` in `missing`, **no block** in `doc.blocks`,
   and the RFI listed in the right `r['coordination']` list.
4. Each conflict check -> its code in `missing`.
5. Non-`U_CHANNEL` system -> `SYSTEM_DETAIL_NOT_IMPLEMENTED`.
6. Readable on the sheet: copy `test_on_sheet_readable` (label height >= 1.8 mm plotted, text inside the sheet).

Run `cd gres_engine && python -m unittest test_<name>_detail` and see every test fail for the right reason.

## 2. Compile: `_<name>_details(raw, wall, panels, fix, cursor)` in `project_details.py`

- Return `[]` when the wall has no such data; `raise ValueError` for a malformed shape (not an RFI).
- `values, missing = _fixing_values(fix)`, then add required/optional fields and conflict codes.
- `wall['fixing_system'] != 'U_CHANNEL'` -> `missing.append('SYSTEM_DETAIL_NOT_IMPLEMENTED')`.
- Stable id: `'D-' + sha256(raw['id'] + '\0' + wall['id'] + '\0' + <object id or SIDE>)[:12].upper()`.
- Return dicts with the same keys as the base/corner details: `id, wall_id, opening_id, side,
  missing (sorted set), status ('RFI_REQUIRED' if missing else 'COORDINATION_DRAFT'), values,
  stone_thickness_mm, point_mm, panel_ids, opening_kind, substrate, specs, sources, holds`.
  `sources` maps every used field to its datum source. Keep the three `holds`.
- Call it from `compile_package` next to `_corner_details` / `_base_details`.

## 3. Draw: `draw_<name>(block, d)`

- Block units are mm at 1:1. Draw only from `d['values']`; display extents are graphic and never dimensioned.
- Reuse `_fill`, `_dim`, `_label`, `_channel`, `_title_bubble`; labels in capitals, leaders not crossing
  (sort by target height), `height=LABEL_H*K`.
- Layers are `GR-SECTION-<NAME>`. A new layer also needs a colour in `annotate_package`'s `colors`.
- Add the title to `TITLES` (`'SECTION: TYPICAL ... DETAIL'`).

## 4. Wire it up

- `annotate_package`: add the side to the draw dispatch dict and give it its own summary lines
  (only verified values) and a sensible leader direction (`dy`).
- `coordination.add_section_rfis`: route its RFIs (`wall_rfis` for wall-level details, or a new list)
  and include them in `section_rfi_count`, so an RFI blocks release.
- Run the whole engine suite (`cd gres_engine && python -m unittest discover`) and the root suite.

## 5. Finish

- Ask the `gres-rules-reviewer` agent to review the diff; fix what it finds.
- Commit as `feat(details): typical <name> detail`, body: the data contract
  (`wall.<key> = {...}`), what the section shows, the checks, where RFIs go.
