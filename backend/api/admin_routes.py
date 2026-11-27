from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import config
from ..database.database import get_db
from ..database.models import Asset, Passenger, User, WorkOrder
from ..orchestrator import live
from ..orchestrator import workflow as wf
from ..services import auth_service, clock, llm_client

router = APIRouter(tags=["admin"], prefix="/admin")


class NewUser(BaseModel):
    username: str
    display_name: str
    role: str = "controller"
    password: str


class FeedToggle(BaseModel):
    auto_incidents: bool


@router.get("/status")
def status(_=Depends(auth_service.admin_only)):
    return {"llm": llm_client.provider(), "llm_model": llm_client.model_name(), "feed": live.public_status(),
            "weather_alerts": live.state["alerts"], "sim_time": clock.now().isoformat()}


@router.post("/llm-test")
def llm_test(_=Depends(auth_service.admin_only)):
    text, src = llm_client.chat("Reply with exactly: AIR-RESCUE connected.", "ping", "templates only (no API key)")
    return {"source": src, "reply": text}


@router.post("/feed")
def feed_toggle(body: FeedToggle, db: Session = Depends(get_db), user=Depends(auth_service.admin_only)):
    live.set_auto_incidents(body.auto_incidents)
    wf.audit_service.log(db, user["sub"], "FEED_AUTO_INCIDENTS", "system", "feed", {"on": body.auto_incidents})
    db.commit()
    return live.public_status()


@router.get("/users")
def users(db: Session = Depends(get_db), _=Depends(auth_service.admin_only)):
    return [{"id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role, "active": u.active,
             "language": u.language} for u in db.scalars(select(User).order_by(User.id))]


@router.post("/users")
def create_user(body: NewUser, db: Session = Depends(get_db), user=Depends(auth_service.admin_only)):
    if body.role not in ("admin", "controller"):
        raise wf.WorkflowError("BAD_ROLE", "role must be admin or controller", 422)
    if len(body.password) < 6:
        raise wf.WorkflowError("WEAK_PASSWORD", "password must be at least 6 characters", 422)
    uname = body.username.strip().lower()
    if not uname or db.scalars(select(User).where(User.username == uname)).first():
        raise wf.WorkflowError("USERNAME_TAKEN", "username empty or already taken", 409)
    db.add(User(username=uname, display_name=body.display_name.strip() or uname, role=body.role,
                password_hash=auth_service.hash_password(body.password), language="EN", created_at=clock.now()))
    wf.audit_service.log(db, user["sub"], "USER_CREATED", "user", uname, {"role": body.role})
    db.commit()
    return {"username": uname, "role": body.role}


@router.get("/passengers")
def passengers(q: str = "", limit: int = 30, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    stmt = select(Passenger).order_by(Passenger.id).limit(limit)
    if q:
        stmt = select(Passenger).where(or_(Passenger.id.ilike(f"%{q}%"), Passenger.name.ilike(f"%{q}%"))).order_by(Passenger.id).limit(limit)
    return [{"id": p.id, "name": p.name, "surname": p.name.split()[-1], "priority": config.PRIORITY_LABEL.get(p.priority, p.priority),
             "language": p.language} for p in db.scalars(stmt)]


@router.get("/fleet")
def fleet(db: Session = Depends(get_db), _=Depends(auth_service.admin_only)):
    out = []
    for a in db.scalars(select(Asset).order_by(Asset.id)):
        wo = db.scalars(select(WorkOrder).where(WorkOrder.asset_id == a.id, WorkOrder.status.notin_(["CLEARED", "CLOSED"]))).first()
        out.append({"id": a.id, "type": a.asset_type, "capacity": a.capacity, "status": a.status, "spare": a.is_spare,
                    "maintenance_status": a.maintenance_status, "work_order": wf.work_order_dict(wo) if wo else None})
    return out


@router.post("/fleet/{asset_id}/clear")
def clear(asset_id: str, db: Session = Depends(get_db), user=Depends(auth_service.admin_only)):
    return wf.clear_aircraft(db, asset_id, user["sub"])
