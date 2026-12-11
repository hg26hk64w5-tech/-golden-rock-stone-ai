"""/api/fabrication/*: fabrication outputs per stone built on the wall planner (cladding.plan).

Every route needs a signed-in user (auth.auth_middleware in main.py), like the rest of /api.
All outputs are PRELIMINARY - NOT FOR FABRICATION; missing inputs come back as RFIs.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict

from cladding import PlanRequest, plan
from cnc_dxf import parts_zip
from fixing_holes import HolePattern, hole_layout, holes_csv, holes_sheet_svg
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
