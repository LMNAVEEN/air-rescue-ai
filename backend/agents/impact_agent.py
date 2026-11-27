"""Impact Analysis Agent (pure). AIR and RAIL share the pipeline; mode rules supply min connection time."""
from datetime import datetime, timedelta

from .. import config
from ..rules import rules_for
from ..services import crew_service
from .schemas import (AffectedTransport, AssetV, BookingV, CrewV, CrewViolation, ImpactedPassenger, ImpactResult,
                      PassengerV, TransportV)

ASSISTANCE = {"ELDERLY", "MOBILITY", "MEDICAL", "UNACCOMPANIED_MINOR"}


def eff_dep(t: TransportV) -> datetime:
    return t.dep_time + timedelta(minutes=t.delay_minutes)


def eff_arr(t: TransportV) -> datetime:
    return t.arr_time + timedelta(minutes=t.delay_minutes)


def connection_missed(arr: datetime, onward_dep: datetime, mct_min: int) -> bool:
    """Missed if arrival + min connection time > onward departure."""
    return arr + timedelta(minutes=mct_min) > onward_dep


def is_alternative(t: TransportV, origin: str, dest: str, excluded_ids: set[str], unavailable: set[str],
                   clock: datetime, partner_ok: bool = False) -> bool:
    return (t.origin == origin and t.destination == dest and t.id not in excluded_ids and t.status != "CANCELLED"
            and (partner_ok or t.operator == config.OWN_AIRLINE)
            and (t.assigned_asset_id not in unavailable) and eff_dep(t) >= clock + timedelta(minutes=30)
            and eff_dep(t) <= clock + timedelta(hours=config.ALT_HORIZON_HOURS))


def analyze(mode: str, clock: datetime, disruption: dict, transports: list[TransportV], bookings: list[BookingV],
            passengers: dict[str, PassengerV], crew: list[CrewV], assets: dict[str, AssetV]) -> ImpactResult:
    rules = rules_for(mode)
    transports = [t for t in transports if t.operator == config.OWN_AIRLINE]   # partner flights are capacity only
    tmap = {t.id: t for t in transports}
    unavailable = {a.id for a in assets.values() if a.status == "UNAVAILABLE" and a.mode == mode}
    down_assets = {a for a in disruption.get("affected_asset_ids", []) if a in unavailable}
    loc = disruption.get("location")
    win_start = disruption.get("affected_window_start", clock)
    affected: dict[str, AffectedTransport] = {}
    by_t: dict[str, list[BookingV]] = {}
    for b in bookings:
        by_t.setdefault(b.transport_id, []).append(b)

    def add(t: TransportV, reason: str, delay: int):
        if t.id not in affected:
            affected[t.id] = AffectedTransport(transport_id=t.id, reason=reason, delay_min=delay,
                                               asset_id=t.assigned_asset_id, passengers=sum(b.seat_count for b in by_t.get(t.id, [])),
                                               origin=t.origin, destination=t.destination, dep_time=t.dep_time)

    for t in transports:
        if t.mode != mode or t.status == "CANCELLED" and t.id not in disruption.get("affected_transport_ids", []):
            continue
        if t.assigned_asset_id in down_assets and eff_dep(t) >= clock:
            add(t, "ASSET_UNAVAILABLE", t.delay_minutes)
    confirmed = disruption.get("status") == "CONFIRMED_DISRUPTION"
    for t in transports:
        if t.mode != mode or t.id in affected:
            continue
        local = t.id in disruption.get("affected_transport_ids", []) or loc in (t.origin, t.destination, t.corridor)
        recent = eff_dep(t) >= win_start - timedelta(hours=1)
        if local and recent and t.status == "CANCELLED":
            add(t, "CANCELLED", t.delay_minutes)
        elif local and recent and t.delay_minutes >= config.DELAY_CONFIRM_MINUTES:
            add(t, "DELAYED", t.delay_minutes)
        elif not confirmed and loc in (t.origin, t.destination) and win_start <= t.dep_time <= disruption.get("affected_window_end", clock):
            add(t, "AT_RISK", 0)

    bmap = {b.id: b for b in bookings}
    plist: list[ImpactedPassenger] = []
    for tid, at in affected.items():
        if at.reason == "AT_RISK":
            continue
        t = tmap[tid]
        for b in by_t.get(tid, []):
            p = passengers[b.passenger_id]
            missed = False
            if b.onward_booking_id and b.onward_booking_id in bmap:
                onward = tmap[bmap[b.onward_booking_id].transport_id]
                missed = (at.reason in ("ASSET_UNAVAILABLE", "CANCELLED")
                          or connection_missed(eff_arr(t), eff_dep(onward), rules.MIN_CONNECTION_MIN))
            plist.append(ImpactedPassenger(
                booking_id=b.id, passenger_id=p.id, name=p.name, priority=p.priority, transport_id=tid,
                reason=at.reason, expected_delay_min=None if at.reason in ("ASSET_UNAVAILABLE", "CANCELLED") else at.delay_min,
                onward_booking_id=b.onward_booking_id, connection_missed=missed, needs_assistance=p.priority in ASSISTANCE))

    hit = {k for k, v in affected.items() if v.reason != "AT_RISK"}
    crew_hit = [c for c in crew if c.assigned_transport_id in hit]
    violations = []
    for c in crew_hit:
        t = tmap[c.assigned_transport_id]
        leg_h = crew_service.leg_hours(t.dep_time, t.arr_time)
        proj = crew_service.projected_duty(c.duty_hours_before, leg_h, t.delay_minutes)
        if proj > c.max_duty_hours:
            violations.append(CrewViolation(crew_id=c.id, name=c.name, role=c.role, transport_id=t.id,
                                            projected_duty_h=round(proj, 2), max_duty_h=c.max_duty_hours))
    alt_ids = set()
    for tid in hit:
        t = tmap[tid]
        for o in transports:
            if o.seats_available > 0 and is_alternative(o, t.origin, t.destination, hit, unavailable, clock):
                alt_ids.add(o.id)
    pax_ids = {p.passenger_id for p in plist}
    return ImpactResult(
        mode=mode, affected_transports=sorted(affected.values(), key=lambda a: a.dep_time),
        unavailable_assets=sorted(unavailable), impacted_passengers=len(pax_ids),
        connecting_passengers=sum(1 for p in plist if p.onward_booking_id),
        missed_connections=sum(1 for p in plist if p.connection_missed),
        priority_passengers=sum(1 for p in plist if p.priority != "NONE"),
        assistance_passengers=sum(1 for p in plist if p.needs_assistance),
        affected_crew=len(crew_hit), crew_violations=violations, alternatives_available=len(alt_ids),
        passenger_list=plist)
