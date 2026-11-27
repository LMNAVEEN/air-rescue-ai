from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database.database import get_db
from ..orchestrator import workflow as wf
from ..services import auth_service

router = APIRouter(tags=["recovery"])


class DecisionBody(BaseModel):
    reason: str = ""
    asset_id: Optional[str] = None


@router.post("/recovery/generate/{disruption_id}")
def generate(disruption_id: int, db: Session = Depends(get_db), user=Depends(auth_service.staff)):
    return wf.generate_recovery(db, disruption_id, actor=user["sub"])


@router.get("/recovery/{disruption_id}/plans")
def plans(disruption_id: int, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return wf.plans_view(db, disruption_id)


@router.post("/recovery/approve/{plan_id}")
def approve(plan_id: int, db: Session = Depends(get_db), user=Depends(auth_service.staff)):
    return wf.approve(db, plan_id, user["sub"])


@router.post("/recovery/reject/{plan_id}")
def reject(plan_id: int, body: DecisionBody = DecisionBody(), db: Session = Depends(get_db), user=Depends(auth_service.staff)):
    return wf.reject(db, plan_id, body.reason or "not specified", user["sub"])


@router.post("/recovery/override/{plan_id}")
def override(plan_id: int, body: DecisionBody = DecisionBody(), db: Session = Depends(get_db), user=Depends(auth_service.staff)):
    return wf.override(db, plan_id, body.reason or "controller decision", body.asset_id, user["sub"])


@router.post("/workflow/replan/{disruption_id}")
def replan(disruption_id: int, db: Session = Depends(get_db), user=Depends(auth_service.staff)):
    return wf.replan(db, disruption_id, user["sub"])
