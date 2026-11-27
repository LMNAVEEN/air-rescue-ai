from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database.database import get_db
from ..database.models import Disruption
from ..orchestrator import workflow as wf
from ..services import auth_service

router = APIRouter(tags=["disruptions"])


class SimulateRequest(BaseModel):
    kind: Literal["weather", "delay", "cancel", "sensor"]
    location: Optional[str] = None
    scenario: str = "storm"
    transport_id: Optional[str] = None
    delay_minutes: int = 45
    asset_id: Optional[str] = None
    metric: Optional[str] = None
    readings: Optional[list[float]] = None


class AssetSimBody(BaseModel):
    asset_id: str
    metric: Optional[str] = None
    readings: Optional[list[float]] = None


@router.get("/scenarios")
def scenarios(db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return wf.list_scenarios(db)


@router.post("/scenarios/{key}/start")
def start_scenario(key: str, db: Session = Depends(get_db), user=Depends(auth_service.staff)):
    return wf.start_scenario(db, key, actor=user["sub"])


@router.post("/disruptions/simulate")
def simulate(req: SimulateRequest, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    if req.kind == "weather":
        return wf.inject_weather(db, (req.location or "MAA").upper(), req.scenario)
    if req.kind == "delay":
        return wf.inject_transport_status(db, req.transport_id or "FL101", req.delay_minutes)
    if req.kind == "cancel":
        return wf.inject_transport_status(db, req.transport_id, 0, "CANCELLED")
    return wf.inject_asset_fault(db, req.asset_id or "AC101", req.metric, req.readings)


@router.post("/assets/simulate")
def simulate_asset(body: AssetSimBody, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return wf.inject_asset_fault(db, body.asset_id, body.metric, body.readings)


@router.get("/disruptions")
def list_disruptions(db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return [wf.disruption_dict(d, db) for d in db.scalars(select(Disruption).order_by(Disruption.id.desc()))]


@router.get("/disruptions/{disruption_id}")
def get_disruption(disruption_id: int, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return wf.disruption_dict(wf._get(db, Disruption, disruption_id, "disruption"), db)


@router.get("/disruptions/{disruption_id}/ripple")
def ripple(disruption_id: int, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return wf.ripple(db, disruption_id)


@router.get("/disruptions/{disruption_id}/offers")
def offers(disruption_id: int, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    from ..database.models import Passenger, PassengerOffer
    from ..services import booking_service
    out = []
    for o in db.scalars(select(PassengerOffer).where(PassengerOffer.disruption_id == disruption_id).order_by(PassengerOffer.id)):
        p = db.get(Passenger, o.passenger_id)
        out.append({**booking_service.offer_dict(db, o), "passenger_name": p.name, "priority": p.priority, "language": p.language})
    return {"stats": wf.offer_stats(db, disruption_id), "offers": out}
