from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..database.database import get_db
from ..database.models import ImpactReport
from ..orchestrator import workflow as wf
from ..services import auth_service

router = APIRouter(tags=["impact"])


def report_dict(r: ImpactReport) -> dict:
    return {"id": r.id, "disruption_id": r.disruption_id, "created_at": r.created_at.isoformat(),
            "affected_transports": [a for a in r.affected_transports if a["reason"] != "AT_RISK"],
            "unavailable_assets": r.unavailable_assets, "impacted_passengers": r.impacted_passengers,
            "connecting_passengers": r.connecting_passengers, "missed_connections": r.missed_connections,
            "priority_passengers": r.priority_passengers, "assistance_passengers": r.assistance_passengers,
            "affected_crew": r.affected_crew, "crew_violations": r.crew_violations, "alternatives_available": r.alternatives_available,
            "passenger_list": [{**p, "priority_label": config.PRIORITY_LABEL.get(p["priority"], p["priority"])} for p in r.passenger_list]}


@router.post("/impact/analyze/{disruption_id}")
def analyze(disruption_id: int, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return report_dict(wf.analyze_impact(db, disruption_id))


@router.get("/impact/{disruption_id}")
def get_impact(disruption_id: int, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    r = db.scalars(select(ImpactReport).where(ImpactReport.disruption_id == disruption_id).order_by(ImpactReport.id.desc())).first()
    if not r:
        raise wf.WorkflowError("NOT_FOUND", "no impact report yet", 404)
    return report_dict(r)
