from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config
from ..database.database import get_db
from ..database.models import Passenger, User
from ..orchestrator.workflow import WorkflowError
from ..services import auth_service

router = APIRouter(tags=["auth"])


class LoginBody(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    passenger_id: Optional[str] = None
    surname: Optional[str] = None


class LangBody(BaseModel):
    language: str


@router.post("/auth/login")
def login(body: LoginBody, db: Session = Depends(get_db)):
    if body.passenger_id:
        res = auth_service.login_passenger(db, body.passenger_id, body.surname or "")
        if not res:
            raise WorkflowError("BAD_LOGIN", "Passenger ID and surname do not match", 401)
        return res
    res = auth_service.login_staff(db, body.username or "", body.password or "")
    if not res:
        raise WorkflowError("BAD_LOGIN", "Wrong username or password", 401)
    return res


@router.get("/auth/me")
def me(user: dict = Depends(auth_service.current_user)):
    return user


@router.get("/auth/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)):
    """Shown on the login page so judges can sign in with every role (synthetic data only)."""
    from sqlalchemy import select
    from ..database.models import PassengerOffer
    pax, seen = [], set()
    for o in db.scalars(select(PassengerOffer).where(PassengerOffer.status == "PENDING").order_by(PassengerOffer.id).limit(40)):
        if o.passenger_id in seen or len(pax) >= 5:
            continue
        p = db.get(Passenger, o.passenger_id)
        seen.add(p.id)
        pax.append({"id": p.id, "surname": p.name.split()[-1], "note": f"has a decision waiting · {p.language}"})
    for pid in ("P0001", "P0002", "P0003"):
        p = db.get(Passenger, pid)
        if p and p.id not in seen and len(pax) < 7:
            pax.append({"id": p.id, "surname": p.name.split()[-1], "note": f"regular traveller · {p.language}"})
    return {"staff": [{"username": u, "role": r, "name": n, "password": p} for u, n, r, p in config.STAFF_ACCOUNTS], "passengers": pax}


@router.post("/auth/language")
def set_language(body: LangBody, user: dict = Depends(auth_service.current_user), db: Session = Depends(get_db)):
    lang = body.language.upper()
    if lang not in ("EN", "TA", "HI"):
        raise WorkflowError("BAD_LANGUAGE", "supported languages: EN, TA, HI", 422)
    if user["role"] == "passenger":
        p = db.get(Passenger, user["pid"])
        p.language = lang
    else:
        u = db.query(User).filter(User.username == user["sub"]).first()
        if u:
            u.language = lang
    db.commit()
    return {"language": lang}
