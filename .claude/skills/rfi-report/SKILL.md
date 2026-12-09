---
name: rfi-report
description: Collect every RFI_REQUIRED / open item from a Golden Rock plan or GRES submission into one consultant RFI list (Excel or doc), and optionally draft (not send) the covering email. Use when the user asks for the RFI list, open items, or what is still missing for a wall or project.
---

# RFI report

Purpose: give the consultant one clear list of the dimensions and decisions the program
refused to invent, so the shop drawings can be completed.

## Sources (use what the user points to)

- A calculated plan (`/api/cladding/plan` result or `cladding.py` output): `rfi` lists,
  `drawing_package` notes, any value equal to `RFI_REQUIRED`.
- A GRES submission / picks result (`gres_picks.py`, `gres_routes.py`): open items such as
  opening terminations, missing elevations, unconfirmed template fields.
- Uploaded-drawing analysis (`analyzer.py`): work areas whose geometry is still unverified.

Never fill an RFI with an assumed value. If a value is in the source as confirmed, it is not
an RFI.

## Output

One row per item:

| No. | Wall / zone | Location (jamb, head, sill, corner, base...) | What is missing | Why it is needed | Drawing reference | Answer by |

- Number items `RFI-001`, `RFI-002`, ... in a stable order (wall, then location).
- Default output: Excel via the `anthropic-skills:xlsx` skill. If the user asks for a
  document, use the docs skill instead. Bilingual (English + Arabic) headers when the
  user writes in Arabic.
- Email: only if asked, create a **draft** with the Gmail tools, attach or link the list,
  and tell the user it is a draft. Never send it without the user's explicit instruction.
