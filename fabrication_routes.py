"""/api/fabrication/*: fabrication outputs per stone built on the wall planner (cladding.plan).

Every route needs a signed-in user (auth.auth_middleware in main.py), like the rest of /api.
All outputs are PRELIMINARY - NOT FOR FABRICATION; missing inputs come back as RFIs.
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, ValidationError

from cladding import PlanRequest, plan
from cnc_dxf import parts_zip
from fixing_holes import HolePattern, hole_layout, holes_csv, holes_sheet_svg
from install_labels import LabelOptions, SequenceRule, install_sequence, labels_pdf, sequence_elevation_svg
from irregular_nesting import IrregularRequest, nest_irregular, nesting_svg
from slab_photo import MAX_PHOTO_BYTES, PhotoError, SlabPhotoRequest, facade_png, layout_png, load_photo, slab_layout
from revision_diff import diff_csv, diff_svg, revision_diff
from stone_set import stones_from_plan

router = APIRouter(prefix='/api/fabrication', tags=['fabrication'])


class HolesRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    plan: PlanRequest
    holes: HolePattern


def _layout(body: HolesRequest):
    return hole_layout(stones_from_plan(body.plan, plan(body.plan)), body.holes, body.plan)


@router.post('/fixing-holes')
def fixing_holes(body: HolesRequest):
    """Hole / pin coordinates for every stone of the plan, with their sources and RFIs."""
    return _layout(body)


@router.post('/fixing-holes.csv')
def fixing_holes_csv(body: HolesRequest):
    return Response(holes_csv(_layout(body)), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename=golden-rock-fixing-holes-PRELIMINARY.csv'})


@router.post('/fixing-holes.svg')
def fixing_holes_svg(body: HolesRequest):
    return Response(holes_sheet_svg(_layout(body)), media_type='image/svg+xml')


class CncRequest(HolesRequest):
    # No default: 'back' = stone face down on the CNC bed (x mirrored), 'front' = face up.
    view: Literal['back', 'front']


@router.post('/cnc-dxf.zip')
def cnc_dxf_zip(body: CncRequest):
    """One clean DXF per stone part (outline + holes on fixed GR_CNC_* layers) for CAM import."""
    data = parts_zip(_layout(body), view=body.view)
    return Response(data, media_type='application/zip',
                    headers={'Content-Disposition': 'attachment; filename=golden-rock-cnc-parts-PRELIMINARY.zip'})


class LabelsRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    plan: PlanRequest
    # No default rule: without one the stones stay unnumbered and an RFI is returned.
    sequence: Optional[SequenceRule] = None
    label: LabelOptions = LabelOptions()


def _sequenced(body: LabelsRequest):
    stones = stones_from_plan(body.plan, plan(body.plan))
    return stones, install_sequence(stones, body.sequence)


@router.post('/install-sequence')
def install_sequence_json(body: LabelsRequest):
    """Install number per stone (by the stated rule) with its mark, wall and panel id."""
    stones, seq = _sequenced(body)
    return dict(status='PRELIMINARY', sequence=seq, stones=stones)


@router.post('/install-sequence.svg')
def install_sequence_svg(body: LabelsRequest):
    stones, seq = _sequenced(body)
    return Response(sequence_elevation_svg(stones, seq), media_type='image/svg+xml')


@router.post('/labels.pdf')
def stone_labels_pdf(body: LabelsRequest):
    """One QR label page per stone: mark, wall, panel id, install number and size."""
    stones, _ = _sequenced(body)
    try:
        data = labels_pdf(stones, body.label)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return Response(data, media_type='application/pdf',
                    headers={'Content-Disposition': 'attachment; filename=golden-rock-stone-labels-PRELIMINARY.pdf'})


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    before: PlanRequest
    after: PlanRequest
    # Holes are compared only when both versions give a hole pattern.
    holes_before: Optional[HolePattern] = None
    holes_after: Optional[HolePattern] = None


def _version(p: PlanRequest, holes: Optional[HolePattern]):
    stones = stones_from_plan(p, plan(p))
    return hole_layout(stones, holes, p)['stones'] if holes is not None else stones


def _diff(body: RevisionRequest):
    both = body.holes_before is not None and body.holes_after is not None
    notes = []
    if (body.holes_before is None) != (body.holes_after is None):
        notes.append('Holes not compared: give a hole pattern for both versions.')
    return revision_diff(_version(body.before, body.holes_before if both else None),
                         _version(body.after, body.holes_after if both else None),
                         before_inputs=[('plan', body.before), ('holes', body.holes_before)],
                         after_inputs=[('plan', body.after), ('holes', body.holes_after)],
                         compare_holes=both, notes=notes)


@router.post('/revision-diff')
def revision_diff_json(body: RevisionRequest):
    """Stones added, removed, resized, moved, re-drilled or re-labelled between two plan versions."""
    return _diff(body)


@router.post('/revision-diff.csv')
def revision_diff_csv(body: RevisionRequest):
    return Response(diff_csv(_diff(body)), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename=golden-rock-revision-diff-PRELIMINARY.csv'})


@router.post('/revision-diff.svg')
def revision_diff_svg(body: RevisionRequest):
    return Response(diff_svg(_diff(body)), media_type='image/svg+xml')


def _nest(body: IrregularRequest):
    try:
        return nest_irregular(body)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post('/irregular-nesting')
def irregular_nesting(body: IrregularRequest):
    """Polygon parts on slabs; only parts flagged no_grain are rotated. Compared with the current
    rectangle / guillotine / no-rotation plan of the same parts."""
    return _nest(body)


@router.post('/irregular-nesting.svg')
def irregular_nesting_svg(body: IrregularRequest):
    return Response(nesting_svg(_nest(body)), media_type='image/svg+xml')


async def _slab_photo(photo: UploadFile, request: str, picture=None):
    """Read the photo with a hard size cap, then do the image work off the event loop."""
    try:
        req = SlabPhotoRequest.model_validate_json(request)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors(include_url=False, include_context=False))
    data = await photo.read(MAX_PHOTO_BYTES + 1)

    def work():
        img = load_photo(data)
        result = slab_layout(req, img.size)
        return result if picture is None else picture(img, result)
    try:
        return await run_in_threadpool(work)
    except PhotoError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@router.post('/slab-photo')
async def slab_photo(photo: UploadFile = File(...), request: str = Form(...)):
    """Stones placed on a photo of the real slab, clear of hand-marked defects.
    `photo`: JPEG/PNG cropped to the slab edges; `request`: SlabPhotoRequest as JSON text."""
    return await _slab_photo(photo, request)


@router.post('/slab-photo/layout.png')
async def slab_photo_layout_png(photo: UploadFile = File(...), request: str = Form(...)):
    return Response(await _slab_photo(photo, request, layout_png), media_type='image/png')


@router.post('/slab-photo/facade.png')
async def slab_photo_facade_png(photo: UploadFile = File(...), request: str = Form(...)):
    """The wall with each stone filled by its own piece of the slab photo (needs plan)."""
    return Response(await _slab_photo(photo, request, facade_png), media_type='image/png')
