from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..database.database import get_db
from ..database.models import Booking, Notification, Passenger, PassengerOffer
from ..orchestrator import workflow as wf
from ..services import auth_service, booking_service, llm_client

router = APIRouter(tags=["passenger"])


class RebookBody(BaseModel):
    booking_id: str
    passenger_id: str
    target_transport_id: str
    idempotency_key: str
    confirm: bool = False


class RescheduleBody(BaseModel):
    target_transport_id: str
    confirm: bool = False


class ConfirmBody(BaseModel):
    confirm: bool = False


class ChatBody(BaseModel):
    message: str


def notif_dict(n: Notification) -> dict:
    return {"id": n.id, "passenger_id": n.passenger_id, "booking_id": n.booking_id, "plan_id": n.plan_id, "channel": n.channel,
            "kind": n.kind, "message": n.message, "status": n.status, "created_at": n.created_at.isoformat()}


def _trips(db: Session, pid: str) -> dict:
    p = wf._get(db, Passenger, pid, "passenger")
    bookings = list(db.scalars(select(Booking).where(Booking.passenger_id == p.id).order_by(Booking.updated_at, Booking.id)))
    family = []
    for b in bookings:
        if b.group_id and b.status == "CONFIRMED":
            family = [db.get(Passenger, x.passenger_id).name for x in db.scalars(select(Booking).where(Booking.group_id == b.group_id,
                                                                                                      Booking.passenger_id != p.id))]
    offers = [booking_service.offer_dict(db, o) for o in db.scalars(select(PassengerOffer).where(PassengerOffer.passenger_id == p.id)
                                                                     .order_by(PassengerOffer.id.desc()))]
    return {"passenger": {"id": p.id, "name": p.name, "priority": p.priority, "priority_label": config.PRIORITY_LABEL.get(p.priority, p.priority),
                          "language": p.language, "family": family},
            "bookings": [booking_service.itinerary(db, b) for b in bookings], "offers": offers}


@router.get("/me/trips")
def my_trips(db: Session = Depends(get_db), user=Depends(auth_service.require("passenger"))):
    return _trips(db, user["pid"])


@router.get("/passengers/{passenger_id}/bookings")
def bookings(passenger_id: str, db: Session = Depends(get_db), user=Depends(auth_service.any_user)):
    auth_service.own_passenger(passenger_id, user)
    return _trips(db, passenger_id)


@router.get("/passengers/{passenger_id}/alternatives")
def alternatives(passenger_id: str, booking_id: str, seats: int = 0, db: Session = Depends(get_db), user=Depends(auth_service.any_user)):
    auth_service.own_passenger(passenger_id, user)
    b = db.get(Booking, booking_id)
    if not b or b.passenger_id != passenger_id:
        raise wf.WorkflowError("NOT_OWNER", "booking not found for this passenger", 404)
    return {"booking_id": b.id, "alternatives": booking_service.alternatives(db, b, seats or None)}


@router.post("/offers/{offer_id}/accept")
def accept(offer_id: int, body: ConfirmBody, db: Session = Depends(get_db), user=Depends(auth_service.require("passenger"))):
    if not body.confirm:
        raise wf.WorkflowError("CONFIRMATION_REQUIRED", "please confirm your choice", 400)
    return booking_service.accept_offer(db, offer_id, user["pid"])


@router.post("/offers/{offer_id}/reschedule")
def reschedule(offer_id: int, body: RescheduleBody, db: Session = Depends(get_db), user=Depends(auth_service.require("passenger"))):
    if not body.confirm:
        raise wf.WorkflowError("CONFIRMATION_REQUIRED", "please confirm your choice", 400)
    return booking_service.reschedule_offer(db, offer_id, user["pid"], body.target_transport_id)


@router.post("/offers/{offer_id}/cancel")
def cancel(offer_id: int, body: ConfirmBody, db: Session = Depends(get_db), user=Depends(auth_service.require("passenger"))):
    if not body.confirm:
        raise wf.WorkflowError("CONFIRMATION_REQUIRED", "please confirm your choice", 400)
    return booking_service.cancel_ticket(db, offer_id, user["pid"])


@router.post("/bookings/rebook")
def rebook(body: RebookBody, db: Session = Depends(get_db), user=Depends(auth_service.any_user)):
    auth_service.own_passenger(body.passenger_id, user)
    if not body.confirm:
        raise wf.WorkflowError("CONFIRMATION_REQUIRED", "explicit passenger confirmation required (confirm=true)", 400)
    return booking_service.rebook(db, body.booking_id, body.passenger_id, body.target_transport_id, body.idempotency_key)


@router.get("/notifications")
def all_notifications(limit: int = 300, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return [notif_dict(n) for n in db.scalars(select(Notification).order_by(Notification.id.desc()).limit(limit))]


@router.get("/notifications/{passenger_id}")
def notifications(passenger_id: str, db: Session = Depends(get_db), user=Depends(auth_service.any_user)):
    auth_service.own_passenger(passenger_id, user)
    return [notif_dict(n) for n in db.scalars(select(Notification).where(Notification.passenger_id == passenger_id,
                                                                         Notification.channel == "IN_APP").order_by(Notification.id.desc()))]


FALLBACK = {
    "EN": {"none": "You have no pending decisions. Your trips are listed on the My trips page.",
           "pending": "You have {n} decision(s) waiting on the My trips page: accept the held seat, choose another flight, or cancel for a full refund."},
    "TA": {"none": "உங்களுக்கு நிலுவையில் எந்த முடிவும் இல்லை. உங்கள் பயணங்கள் 'என் பயணங்கள்' பக்கத்தில் உள்ளன.",
           "pending": "'என் பயணங்கள்' பக்கத்தில் {n} முடிவு(கள்) காத்திருக்கின்றன: ஒதுக்கப்பட்ட இருக்கையை ஏற்கலாம், வேறு விமானத்தைத் தேர்ந்தெடுக்கலாம் அல்லது முழுப் பணத்திற்கு ரத்து செய்யலாம்."},
    "HI": {"none": "आपके पास कोई लंबित निर्णय नहीं है। आपकी यात्राएँ 'मेरी यात्राएँ' पेज पर हैं।",
           "pending": "'मेरी यात्राएँ' पेज पर {n} निर्णय बाकी हैं: रोकी गई सीट स्वीकार करें, दूसरी उड़ान चुनें या पूरे रिफ़ंड के साथ रद्द करें।"},
}
LANG_NAME = {"EN": "English", "TA": "Tamil", "HI": "Hindi"}


@router.post("/assistant/chat")
def assistant(body: ChatBody, db: Session = Depends(get_db), user=Depends(auth_service.require("passenger"))):
    """Passenger travel assistant (Groq). It explains facts from the database in the passenger's language and never
    changes a booking - choices are made with the buttons on My trips."""
    trips = _trips(db, user["pid"])
    lang = trips["passenger"]["language"] if trips["passenger"]["language"] in FALLBACK else "EN"
    pending = [o for o in trips["offers"] if o["status"] == "PENDING"]
    facts = {"passenger": trips["passenger"], "bookings": [b for b in trips["bookings"] if b["status"] == "CONFIRMED"],
             "pending_decisions": pending, "now": wf.clock.now().isoformat()}
    fallback = FALLBACK[lang]["pending"].format(n=len(pending)) if pending else FALLBACK[lang]["none"]
    system = (f"You are the AIR-RESCUE airline assistant. Reply ONLY in {LANG_NAME[lang]}, in at most 4 short sentences. "
              "Use only the facts in the JSON (flights, times, offers). Never invent flights or promise anything. You cannot change "
              "bookings: tell the passenger to use the Accept / Choose another flight / Cancel buttons on the My trips page.")
    text, src = llm_client.chat(system, f"FACTS: {facts}\n\nPassenger asks: {body.message}", fallback)
    return {"reply": text, "source": src, "language": lang}
