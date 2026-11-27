"""booking_service: the SOLE writer of booking changes.
rebook(): ownership -> eligibility -> atomic seat decrement -> connection feasibility -> idempotency ->
update original (REBOOKED) + new assignment + notification + audit, inside one transaction.
Offers (after controller approval): the passenger accepts the held seat, picks another flight, or cancels the ticket.
Family members travelling together are always handled as one party."""
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import config
from ..database.models import Asset, Booking, Notification, PassengerOffer, Transport
from . import audit_service
from .clock import now
from .transport_service import eff_arr, eff_dep


class BookingError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or {}


def itinerary(db: Session, booking: Booking) -> dict:
    t = db.get(Transport, booking.transport_id)
    out = {"booking_id": booking.id, "passenger_id": booking.passenger_id, "status": booking.status, "group_id": booking.group_id,
           "transport_id": t.id, "operator": t.operator, "origin": t.origin, "destination": t.destination,
           "dep_time": eff_dep(t).isoformat(), "arr_time": eff_arr(t).isoformat(), "transport_status": t.status,
           "delay_minutes": t.delay_minutes, "previous_transport_id": booking.previous_transport_id, "onward": None}
    if booking.onward_booking_id:
        ob = db.get(Booking, booking.onward_booking_id)
        if ob:
            ot = db.get(Transport, ob.transport_id)
            out["onward"] = {"booking_id": ob.id, "transport_id": ot.id, "dep_time": eff_dep(ot).isoformat(), "destination": ot.destination}
    return out


def _next_id(db: Session) -> str:
    n = len(db.scalars(select(Booking.id).where(Booking.id.like("RB%"))).all())
    return f"RB{n + 1:05d}"


def check_target(db: Session, booking: Booking, target: Transport, need_seats: int | None = None) -> str | None:
    """Return a rejection reason or None (no writes). need_seats=0 means the seat is already held."""
    cur = db.get(Transport, booking.transport_id)
    need = booking.seat_count if need_seats is None else need_seats
    if target.id == cur.id:
        return "this is your current flight"
    if (target.origin, target.destination) != (cur.origin, cur.destination):
        return "different route"
    if target.status == "CANCELLED":
        return "flight cancelled"
    asset = db.get(Asset, target.assigned_asset_id) if target.assigned_asset_id else None
    if asset and asset.status == "UNAVAILABLE":
        return "aircraft unavailable"
    if eff_dep(target) < now():
        return "already departed"
    if need and target.seats_available < need:
        return "no seats left"
    mct = timedelta(minutes=config.MIN_CONNECTION_MIN[target.mode])
    if booking.onward_booking_id:
        ob = db.get(Booking, booking.onward_booking_id)
        if ob and ob.status == "CONFIRMED":
            ot = db.get(Transport, ob.transport_id)
            if eff_arr(target) + mct > eff_dep(ot):
                return f"you would miss your connection {ot.id}"
    inbound = db.scalars(select(Booking).where(Booking.onward_booking_id == booking.id, Booking.status == "CONFIRMED")).first()
    if inbound:
        it = db.get(Transport, inbound.transport_id)
        if eff_arr(it) + mct > eff_dep(target):
            return f"your inbound flight {it.id} arrives too late"
    return None


def _move(db: Session, b: Booking, target: Transport, key: str, actor: str, plan_id: int | None, seat_held: bool) -> Booking:
    """Core of every booking change (caller handles the transaction)."""
    if not seat_held:
        res = db.execute(update(Transport).where(Transport.id == target.id, Transport.seats_available >= b.seat_count)
                         .values(seats_available=Transport.seats_available - b.seat_count, version=Transport.version + 1))
        if res.rowcount != 1:
            raise BookingError("FULL", "no seats left on that flight")
    old = db.get(Transport, b.transport_id)
    old.seats_available += b.seat_count
    nb = Booking(id=_next_id(db), passenger_id=b.passenger_id, transport_id=target.id, seat_count=b.seat_count, status="CONFIRMED",
                 onward_booking_id=b.onward_booking_id, previous_transport_id=b.transport_id, idempotency_key=key,
                 group_id=b.group_id, updated_at=now())
    db.add(nb)
    b.status, b.updated_at = "REBOOKED", now()
    db.flush()
    for inbound in db.scalars(select(Booking).where(Booking.onward_booking_id == b.id)):
        inbound.onward_booking_id = nb.id
    db.refresh(target)
    db.add(Notification(passenger_id=b.passenger_id, booking_id=nb.id, plan_id=plan_id, channel="IN_APP", kind="CONFIRMED",
                        message=f"Booking confirmed: {target.id} {target.origin}→{target.destination} departing {eff_dep(target):%H:%M}. New reference {nb.id}.",
                        status="DELIVERED", created_at=now()))
    for n in db.scalars(select(Notification).where(Notification.booking_id == b.id, Notification.status != "ACTED")):
        n.status = "ACTED"
    audit_service.log(db, actor, "BOOKING_REBOOKED", "booking", b.id,
                      {"new_booking_id": nb.id, "from": old.id, "to": target.id, "idempotency_key": key, "plan_id": plan_id})
    return nb


def rebook(db: Session, booking_id: str, passenger_id: str, target_transport_id: str, idempotency_key: str,
           actor: str = "passenger", plan_id: int | None = None, commit: bool = True) -> dict:
    prior = db.scalars(select(Booking).where(Booking.idempotency_key == idempotency_key)).first()
    if prior:
        if prior.passenger_id != passenger_id:
            raise BookingError("IDEMPOTENCY_CONFLICT", "idempotency key already used by another passenger")
        return {**itinerary(db, prior), "idempotent_replay": True}
    b = db.get(Booking, booking_id)
    if not b or b.passenger_id != passenger_id:
        raise BookingError("NOT_OWNER", "booking not found for this passenger")
    if b.status != "CONFIRMED":
        raise BookingError("NOT_ELIGIBLE", f"booking is {b.status}; already changed")
    target = db.get(Transport, target_transport_id)
    if not target:
        raise BookingError("NOT_FOUND", "flight not found")
    reason = check_target(db, b, target)
    if reason:
        raise BookingError("REJECTED", reason, {"target": target_transport_id})
    try:
        nb = _move(db, b, target, idempotency_key, actor, plan_id, seat_held=False)
        if commit:
            db.commit()
        return itinerary(db, nb)
    except Exception:
        if commit:
            db.rollback()
        raise


def alternatives(db: Session, booking: Booking, seats_needed: int | None = None) -> list[dict]:
    cur = db.get(Transport, booking.transport_id)
    out = []
    for t in db.scalars(select(Transport).where(Transport.origin == cur.origin, Transport.destination == cur.destination,
                                                Transport.id != cur.id).order_by(Transport.dep_time)):
        if t.status == "CANCELLED" or eff_dep(t) < now() or eff_dep(t) > now() + timedelta(hours=config.ALT_HORIZON_HOURS):
            continue
        reason = check_target(db, booking, t, seats_needed)
        out.append({"transport_id": t.id, "operator": t.operator, "dep_time": eff_dep(t).isoformat(), "arr_time": eff_arr(t).isoformat(),
                    "seats_available": t.seats_available, "status": t.status, "delay_minutes": t.delay_minutes,
                    "feasible": reason is None, "reason": reason or "available"})
    return out


# ------------------------------------------------------------------ passenger offers (asked after approval)
def _party(db: Session, offer: PassengerOffer) -> list[PassengerOffer]:
    """The offer plus pending offers of family members on the same plan (they travel together)."""
    b = db.get(Booking, offer.booking_id)
    if not b.group_id:
        return [offer]
    mates = []
    for o in db.scalars(select(PassengerOffer).where(PassengerOffer.plan_id == offer.plan_id, PassengerOffer.status == "PENDING")):
        ob = db.get(Booking, o.booking_id)
        if ob and ob.group_id == b.group_id:
            mates.append(o)
    return mates or [offer]


def _own_offer(db: Session, offer_id: int, passenger_id: str) -> PassengerOffer:
    o = db.get(PassengerOffer, offer_id)
    if not o or o.passenger_id != passenger_id:
        raise BookingError("NOT_OWNER", "offer not found for this passenger")
    if o.status != "PENDING":
        raise BookingError("ALREADY_ANSWERED", f"you already answered this ({o.status.lower()})")
    return o


def _release_hold(db: Session, o: PassengerOffer) -> None:
    if o.seat_held and o.proposed_transport_id:
        t = db.get(Transport, o.proposed_transport_id)
        b = db.get(Booking, o.booking_id)
        t.seats_available += b.seat_count
        o.seat_held = False


def accept_offer(db: Session, offer_id: int, passenger_id: str) -> dict:
    o = _own_offer(db, offer_id, passenger_id)
    if o.kind == "NO_SEAT":
        raise BookingError("CHOOSE_FLIGHT", "no seat was held for you - please choose a flight or cancel")
    party = _party(db, o)
    try:
        results = []
        for x in party:
            b = db.get(Booking, x.booking_id)
            if x.kind == "MOVE":
                target = db.get(Transport, x.proposed_transport_id)
                nb = _move(db, b, target, f"offer{x.id}", "passenger", x.plan_id, seat_held=x.seat_held)
                x.result_booking_id, x.seat_held = nb.id, False
                results.append(itinerary(db, nb))
            else:   # DELAY: keep the (re-timed) flight
                results.append(itinerary(db, b))
                x.result_booking_id = b.id
            x.status, x.responded_at = "ACCEPTED", now()
            audit_service.log(db, "passenger", "OFFER_ACCEPTED", "offer", x.id, {"booking_id": x.booking_id, "kind": x.kind})
        db.commit()
        return {"status": "ACCEPTED", "party_size": len(party), "itineraries": results}
    except Exception:
        db.rollback()
        raise


def reschedule_offer(db: Session, offer_id: int, passenger_id: str, target_transport_id: str) -> dict:
    o = _own_offer(db, offer_id, passenger_id)
    party = _party(db, o)
    target = db.get(Transport, target_transport_id)
    if not target:
        raise BookingError("NOT_FOUND", "flight not found")
    try:
        for x in party:
            _release_hold(db, x)
        db.flush()
        need = sum(db.get(Booking, x.booking_id).seat_count for x in party)
        if target.seats_available < need:
            raise BookingError("FULL", f"that flight has only {target.seats_available} seat(s) for your party of {need}")
        results = []
        for x in party:
            b = db.get(Booking, x.booking_id)
            reason = check_target(db, b, target)
            if reason:
                raise BookingError("REJECTED", reason, {"target": target_transport_id})
            nb = _move(db, b, target, f"offer{x.id}-r", "passenger", x.plan_id, seat_held=False)
            x.status, x.responded_at, x.result_booking_id = "RESCHEDULED", now(), nb.id
            audit_service.log(db, "passenger", "OFFER_RESCHEDULED", "offer", x.id, {"booking_id": x.booking_id, "to": target.id})
            results.append(itinerary(db, nb))
        db.commit()
        return {"status": "RESCHEDULED", "party_size": len(party), "itineraries": results}
    except Exception:
        db.rollback()
        raise


def cancel_ticket(db: Session, offer_id: int, passenger_id: str) -> dict:
    o = _own_offer(db, offer_id, passenger_id)
    party = _party(db, o)
    try:
        for x in party:
            _release_hold(db, x)
            b = db.get(Booking, x.booking_id)
            t = db.get(Transport, b.transport_id)
            t.seats_available += b.seat_count
            b.status, b.updated_at = "CANCELLED", now()
            x.status, x.responded_at = "CANCELLED", now()
            db.add(Notification(passenger_id=b.passenger_id, booking_id=b.id, plan_id=x.plan_id, channel="IN_APP", kind="REFUND",
                                message=f"Ticket {b.id} ({t.id} {t.origin}→{t.destination}) cancelled. A full refund has been initiated.",
                                status="DELIVERED", created_at=now()))
            audit_service.log(db, "passenger", "TICKET_CANCELLED", "booking", b.id, {"offer_id": x.id, "refund": "full"})
        db.commit()
        return {"status": "CANCELLED", "party_size": len(party)}
    except Exception:
        db.rollback()
        raise


def offer_dict(db: Session, o: PassengerOffer) -> dict:
    b = db.get(Booking, o.booking_id)
    t = db.get(Transport, o.proposed_transport_id) if o.proposed_transport_id else None
    party = len(_party(db, o)) if o.status == "PENDING" else 1
    return {"id": o.id, "booking_id": o.booking_id, "plan_id": o.plan_id, "disruption_id": o.disruption_id, "kind": o.kind,
            "status": o.status, "seat_held": o.seat_held, "delay_min": o.delay_min, "party_size": party, "group_id": b.group_id if b else None,
            "proposed": {"transport_id": t.id, "operator": t.operator, "dep_time": eff_dep(t).isoformat(), "arr_time": eff_arr(t).isoformat()} if t else None,
            "original": itinerary(db, b) if b else None, "created_at": o.created_at.isoformat(),
            "responded_at": o.responded_at.isoformat() if o.responded_at else None}
