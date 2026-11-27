"""Orchestrator: state machine, persistence, staleness, cascading issues, passenger offers.

event (live feed or scenario) -> Detection agent -> CONFIRMED? -> Impact agent -> Recovery agent (>=3 plans, auto)
-> controller approves ONE plan -> executed immediately -> passengers asked to accept / reschedule / cancel
-> disruption RESOLVED. A later failure becomes a NEW (cascading) disruption - an approved plan is never re-planned."""
import hashlib
import json
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..agents import disruption_agent, impact_agent, maintenance_agent, notification_agent, recovery_agent
from ..agents.schemas import (AssetV, BookingV, CrewV, Event, ImpactResult, PassengerV, SensorReading, TransportV)
from ..database.models import (Asset, AssetEvent, AuditLog, Booking, Crew, DailyRecord, Disruption, ImpactReport, Notification,
                               Passenger, PassengerOffer, RecoveryPlan, SimEvent, Transport, WeatherReading, WorkOrder)
from ..services import asset_service, audit_service, booking_service, clock, llm_client, transport_service, weather_service

MODE = "AIR"


class WorkflowError(Exception):
    def __init__(self, code: str, message: str, status: int = 409, details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details or {}


ACTIVE_BOOKING = ("CONFIRMED",)
OPEN_PLAN = ("PROPOSED",)
_auto = {"plan": True}      # agents plan automatically; suspended while a scenario injects several events


@contextmanager
def manual_planning():
    prev = _auto["plan"]
    _auto["plan"] = False
    try:
        yield
    finally:
        _auto["plan"] = prev


# ------------------------------------------------------------------ loading
def _load(db: Session, mode: str = MODE):
    transports = [TransportV.model_validate(t) for t in db.scalars(select(Transport).where(Transport.mode == mode))]
    tids = {t.id for t in transports}
    bookings = [BookingV.model_validate(b) for b in db.scalars(select(Booking).where(Booking.status.in_(ACTIVE_BOOKING)))
                if b.transport_id in tids]
    pids = {b.passenger_id for b in bookings}
    passengers = {p.id: PassengerV.model_validate(p) for p in db.scalars(select(Passenger)) if p.id in pids}
    crew = [CrewV.model_validate(c) for c in db.scalars(select(Crew).where(Crew.mode == mode))]
    assets = {a.id: AssetV.model_validate(a) for a in db.scalars(select(Asset).where(Asset.mode == mode))}
    return transports, bookings, passengers, crew, assets


def _get(db: Session, model, key, what: str):
    obj = db.get(model, key)
    if not obj:
        raise WorkflowError("NOT_FOUND", f"{what} {key} not found", 404)
    return obj


# ------------------------------------------------------------------ detection
def _events(db: Session, mode: str) -> list[Event]:
    return [Event(source=e.source, mode=e.mode, location=e.location, ts=e.ts, data=e.data)
            for e in db.scalars(select(SimEvent).where(SimEvent.mode == mode, SimEvent.consumed.is_(False)).order_by(SimEvent.id))]


def _cascade_parent(db: Session, asset_ids: list[str]) -> int | None:
    """Was one of these assets put into service by an executed recovery plan? Then this is a cascading issue."""
    if not asset_ids:
        return None
    for p in db.scalars(select(RecoveryPlan).where(RecoveryPlan.status == "EXECUTED").order_by(RecoveryPlan.id.desc())):
        used = {s["to_asset"] for s in p.actions.get("asset_swaps", [])}
        used |= {db.get(Transport, r["transport_id"]).assigned_asset_id for r in p.actions.get("reinstate", []) if db.get(Transport, r["transport_id"])}
        if used & set(asset_ids):
            return p.disruption_id
    return None


def run_detection(db: Session, mode: str = MODE) -> list[Disruption]:
    out = []
    result = disruption_agent.detect(_events(db, mode))
    for r in result.results:
        d = db.scalars(select(Disruption).where(Disruption.mode == mode, Disruption.location == r.location,
                                                Disruption.status != "RESOLVED")).first()
        ev = [e.model_dump(mode="json") for e in r.evidence]
        if d is None:
            d = Disruption(mode=mode, type=r.type, location=r.location, severity=r.severity, status=r.status,
                           confidence=r.confidence, evidence=ev, affected_window_start=r.affected_window_start,
                           affected_window_end=r.affected_window_end, detected_at=clock.now(),
                           source_events=[e.kind for e in r.evidence], affected_asset_ids=r.affected_asset_ids,
                           affected_transport_ids=r.affected_transport_ids, recovery_meta={})
            parent = _cascade_parent(db, r.affected_asset_ids)
            if parent:
                d.parent_id = parent
                d.title = f"Cascading issue from #{parent}: {default_title(d)}"
                d.description = (f"{', '.join(r.affected_asset_ids)} was brought into service by the recovery plan approved for "
                                 f"disruption #{parent} and has now failed. Handled as a new issue; the earlier decision stands.")
            db.add(d)
            db.flush()
            audit_service.log(db, "disruption_agent", "DISRUPTION_DETECTED", "disruption", d.id,
                              {"status": r.status, "type": r.type, "evidence": len(ev), "cascade_of": parent})
        else:
            changed = len(ev) != len(d.evidence) or r.status != d.status
            status = "CONFIRMED_DISRUPTION" if "CONFIRMED" in (d.status + r.status) else r.status
            d.type, d.severity, d.confidence, d.evidence, d.status = r.type, r.severity, r.confidence, ev, status
            d.source_events = [e.kind for e in r.evidence]
            d.affected_asset_ids = sorted(set(d.affected_asset_ids) | set(r.affected_asset_ids))
            d.affected_transport_ids = sorted(set(d.affected_transport_ids) | set(r.affected_transport_ids))
            if changed:
                audit_service.log(db, "disruption_agent", "DISRUPTION_UPDATED", "disruption", d.id, {"status": status, "evidence": len(ev)})
        out.append(d)
    db.flush()
    return out


def resolve_disruption(db: Session, d: Disruption, reason: str, actor: str = "orchestrator") -> None:
    d.status = "RESOLVED"
    for e in db.scalars(select(SimEvent).where(SimEvent.mode == d.mode, SimEvent.location == d.location, SimEvent.consumed.is_(False))):
        e.consumed = True
    audit_service.log(db, actor, "DISRUPTION_RESOLVED", "disruption", d.id, {"reason": reason})


def _add_event(db: Session, source: str, mode: str, location: str, data: dict) -> None:
    db.add(SimEvent(source=source, mode=mode, location=location, ts=clock.now(), data=data))
    db.flush()


def _auto_plan(db: Session, ds: list[Disruption], staled: list[dict]) -> None:
    """Agents work in real time: plan newly confirmed disruptions, refresh plans whose assumptions changed."""
    if not _auto["plan"]:
        return
    todo = {d.id for d in ds if d.status == "CONFIRMED_DISRUPTION"
            and not db.scalars(select(RecoveryPlan.id).where(RecoveryPlan.disruption_id == d.id)).first()}
    todo |= {db.get(RecoveryPlan, s["plan_id"]).disruption_id for s in staled}
    for did in sorted(todo):
        d = db.get(Disruption, did)
        if d and d.status == "CONFIRMED_DISRUPTION":
            generate_recovery(db, did, actor="orchestrator", reason="auto-refresh: assumptions changed" if did not in {x.id for x in ds} else "auto")


def _after_event(db: Session, trigger: str) -> dict:
    ds = run_detection(db)
    staled = check_staleness(db, trigger)
    db.commit()
    _auto_plan(db, ds, staled)
    update_daily(db)
    db.commit()
    return {"disruptions": [disruption_dict(d) for d in ds], "staled_plans": staled}


def weather_condition(w: dict) -> str | None:
    if w.get("rainfall_mm_h", 0) >= config.RAINFALL_MM_H_ALERT:
        return "rain"
    if w.get("wind_gust_kmh", 0) >= config.WIND_GUST_KMH_ALERT:
        return "wind"
    if w.get("visibility_km", 99) <= config.VISIBILITY_KM_ALERT:
        return "visibility"
    return None


def inject_weather(db: Session, location: str, scenario: str = "storm", values: dict | None = None, source: str = "scenario") -> dict:
    """A weather alert at an airport (from the live feed or a scenario): detection + real-time passenger advisories."""
    w = weather_service.set_simulated(location, scenario) if values is None else {"location": location, **values}
    data = {k: w[k] for k in ("rainfall_mm_h", "wind_gust_kmh", "visibility_km")}
    _add_event(db, "weather", MODE, location, data)
    audit_service.log(db, source, "WEATHER_ALERT", "airport", location, {**data, "source": source})
    sent = weather_advisories(db, location, data)
    return {"weather": w, "advisories_sent": sent, **_after_event(db, f"weather at {location}")}


def weather_advisories(db: Session, location: str, data: dict) -> int:
    cond = weather_condition(data)
    if not cond:
        return 0
    now, n = clock.now(), 0
    already = {x.booking_id for x in db.scalars(select(Notification).where(Notification.kind == "WEATHER_ALERT"))}
    for t in db.scalars(select(Transport).where(Transport.operator == config.OWN_AIRLINE, Transport.status != "CANCELLED")):
        if location not in (t.origin, t.destination) or not (now <= transport_service.eff_dep(t) <= now + timedelta(hours=6)):
            continue
        for b in db.scalars(select(Booking).where(Booking.transport_id == t.id, Booking.status == "CONFIRMED")):
            if b.id in already:
                continue
            p = db.get(Passenger, b.passenger_id)
            db.add(Notification(passenger_id=p.id, booking_id=b.id, plan_id=None, channel="IN_APP", kind="WEATHER_ALERT",
                                message=notification_agent.weather_message(PassengerV.model_validate(p), location, cond, TransportV.model_validate(t)),
                                status="DELIVERED", created_at=now))
            n += 1
    if n:
        audit_service.log(db, "notification_agent", "WEATHER_ADVISORIES_SENT", "airport", location, {"count": n, "condition": cond})
    return n


def weather_cleared(db: Session, location: str) -> int:
    """Weather back to normal: close weather-only potential disruptions at that airport."""
    n = 0
    for d in db.scalars(select(Disruption).where(Disruption.mode == MODE, Disruption.location == location,
                                                 Disruption.status == "POTENTIAL_DISRUPTION")):
        if all(e.get("kind") == "WEATHER" for e in d.evidence or []):
            resolve_disruption(db, d, "weather cleared", "disruption_agent")
            n += 1
    weather_service.clear_simulated(location)
    db.commit()
    return n


def inject_transport_status(db: Session, transport_id: str, delay_minutes: int, status: str | None = None, source: str = "simulator") -> dict:
    t = _get(db, Transport, transport_id, "transport")
    transport_service.apply_delay(db, t, delay_minutes, status, source)
    _add_event(db, "flight_feed", MODE, t.origin, {"transport_id": t.id, "status": t.status, "delay_minutes": t.delay_minutes})
    return {"transport": transport_dict(t), **_after_event(db, f"{t.id} {t.status} {t.delay_minutes} min")}


def inject_asset_fault(db: Session, asset_id: str, metric: str | None = None, readings: list[float] | None = None) -> dict:
    a = _get(db, Asset, asset_id, "asset")
    metric = metric or "engine_vibration"
    readings = readings or ([7.8, 8.4, 9.1] if metric == "engine_vibration" else [1.0, 1.0, 1.0])
    for v in readings:
        db.add(AssetEvent(asset_id=a.id, metric=metric, value=v, recorded_at=clock.now(),
                          abnormal=v > maintenance_agent.METRIC_FAULT.get(metric, ("", 0))[1]))
    res = maintenance_agent.assess(SensorReading(asset_id=a.id, mode=a.mode, metric=metric, readings=readings))
    wo = None
    loc = fault_location(db, a)
    if res.persistent:
        wo = _create_work_order(db, a, res)
    _add_event(db, "sensor", a.mode, loc, {"asset_id": a.id, "metric": metric, "readings": readings,
                                           "threshold": maintenance_agent.METRIC_FAULT.get(metric, ("", 1.0))[1]})
    out = _after_event(db, f"{a.id} {res.fault or 'reading'}")
    return {"maintenance": res.model_dump(), "work_order": work_order_dict(wo) if wo else None, **out}


def next_leg(db: Session, asset_id: str) -> Transport | None:
    legs = [t for t in db.scalars(select(Transport).where(Transport.assigned_asset_id == asset_id, Transport.status != "CANCELLED"))
            if transport_service.eff_dep(t) >= clock.now()]
    return min(legs, key=lambda t: t.dep_time) if legs else None


def fault_location(db: Session, a: Asset) -> str:
    """Where a vehicle fault bites: the origin of its next departure (else its base)."""
    leg = next_leg(db, a.id)
    return leg.origin if leg else a.location


# ------------------------------------------------------------------ maintenance (work orders + clearance)
def _create_work_order(db: Session, a: Asset, res) -> WorkOrder:
    existing = db.scalars(select(WorkOrder).where(WorkOrder.asset_id == a.id, WorkOrder.status.notin_(["CLEARED", "CLOSED"]))).first()
    if existing:
        return existing
    lo, hi = res.estimated_repair_hours
    wo = WorkOrder(asset_id=a.id, mode=a.mode, fault=res.fault, component=res.component, procedure=res.procedure,
                   priority=res.priority, repair_hours_min=lo, repair_hours_max=hi, team=res.team,
                   status="PENDING_REVIEW", created_at=clock.now(), updated_at=clock.now(), simulated=True)
    db.add(wo)
    db.flush()
    audit_service.log(db, "maintenance_agent", "WORK_ORDER_CREATED", "work_order", wo.id,
                      {"asset_id": a.id, "fault": res.fault, "priority": res.priority, "estimate_h": [lo, hi]})
    if res.ground_asset:
        asset_service.mark_unavailable(db, a, "maintenance_agent", res.fault)
    return wo


WO_TRANSITIONS = {"START": ("PENDING_REVIEW", "IN_PROGRESS"), "COMPLETE": ("IN_PROGRESS", "AWAITING_CLEARANCE"),
                  "CLEAR": ("AWAITING_CLEARANCE", "CLEARED"), "CLOSE": ("CLEARED", "CLOSED")}


def update_work_order(db: Session, wo_id: int, action: str, actor: str, actor_role: str) -> dict:
    wo = _get(db, WorkOrder, wo_id, "work order")
    if action not in WO_TRANSITIONS:
        raise WorkflowError("BAD_ACTION", f"unknown action {action}", 422)
    src, dst = WO_TRANSITIONS[action]
    if wo.status != src:
        raise WorkflowError("BAD_TRANSITION", f"cannot {action} a work order in {wo.status}", 409)
    if action == "CLEAR" and actor_role not in asset_service.AUTHORISED_CLEARANCE_ROLES:
        raise WorkflowError("FORBIDDEN", "only an authorised maintenance user can record clearance", 403)
    wo.status, wo.updated_at = dst, clock.now()
    audit_service.log(db, actor, f"WORK_ORDER_{action}", "work_order", wo.id, {"status": dst, "role": actor_role})
    if action == "CLEAR":
        asset_service.clear_asset(db, db.get(Asset, wo.asset_id), wo, actor, actor_role)
        check_staleness(db, f"{wo.asset_id} cleared by maintenance")
    db.commit()
    return {"work_order": work_order_dict(wo)}


def clear_aircraft(db: Session, asset_id: str, actor: str) -> dict:
    """Admin, acting as the authorised maintenance engineer, signs off the open work order and returns the
    aircraft to service. The AI path can never do this."""
    a = _get(db, Asset, asset_id, "aircraft")
    if a.status != "UNAVAILABLE":
        raise WorkflowError("NOT_GROUNDED", f"{asset_id} is already in service", 409)
    wo = db.scalars(select(WorkOrder).where(WorkOrder.asset_id == asset_id, WorkOrder.status.notin_(["CLEARED", "CLOSED"]))).first()
    if not wo:
        raise WorkflowError("NO_WORK_ORDER", f"{asset_id} has no open work order", 409)
    for action in ("START", "COMPLETE", "CLEAR"):
        if wo.status == WO_TRANSITIONS[action][0]:
            update_work_order(db, wo.id, action, actor, "maintenance")
    return {"asset_id": asset_id, "status": db.get(Asset, asset_id).status, "work_order": work_order_dict(wo)}


# ------------------------------------------------------------------ impact
def analyze_impact(db: Session, disruption_id: int, actor: str = "impact_agent") -> ImpactReport:
    d = _get(db, Disruption, disruption_id, "disruption")
    transports, bookings, passengers, crew, assets = _load(db, d.mode)
    res = impact_agent.analyze(d.mode, clock.now(), _ddict(d), transports, bookings, passengers, crew, assets)
    rep = ImpactReport(disruption_id=d.id, mode=d.mode, created_at=clock.now(),
                       affected_transports=[a.model_dump(mode="json") for a in res.affected_transports],
                       unavailable_assets=res.unavailable_assets, impacted_passengers=res.impacted_passengers,
                       connecting_passengers=res.connecting_passengers, missed_connections=res.missed_connections,
                       priority_passengers=res.priority_passengers, assistance_passengers=res.assistance_passengers,
                       affected_crew=res.affected_crew, crew_violations=[v.model_dump() for v in res.crew_violations],
                       alternatives_available=res.alternatives_available,
                       passenger_list=[p.model_dump(mode="json") for p in res.passenger_list])
    db.add(rep)
    db.flush()
    audit_service.log(db, actor, "IMPACT_ANALYZED", "disruption", d.id, {"impact_report_id": rep.id, "passengers": res.impacted_passengers})
    db.commit()
    return rep


def _ddict(d: Disruption) -> dict:
    return {"location": d.location, "status": d.status, "affected_asset_ids": d.affected_asset_ids or [],
            "affected_transport_ids": d.affected_transport_ids or [], "affected_window_start": d.affected_window_start,
            "affected_window_end": d.affected_window_end}


# ------------------------------------------------------------------ staleness (only plans still awaiting a decision)
def build_assumptions(db: Session, deps: dict, mode: str = MODE) -> dict:
    a: dict[str, str] = {}
    for aid in deps.get("assets", []):
        x = db.get(Asset, aid)
        legs = sorted(t.id for t in db.scalars(select(Transport).where(Transport.assigned_asset_id == aid, Transport.status != "CANCELLED")))
        a[f"asset:{aid}"] = f"{x.status}/{x.maintenance_status}/legs:{','.join(legs) or 'none'}" if x else "missing"
    for tid in deps.get("transports", []):
        t = db.get(Transport, tid)
        a[f"transport:{tid}"] = f"{t.status}/{t.delay_minutes}min/{t.assigned_asset_id}"
    for tid, need in deps.get("seats", {}).items():
        t = db.get(Transport, tid)
        a[f"seats:{tid}"] = "OK" if t.seats_available >= need else f"SHORT({t.seats_available}<{need})"
    for cid in deps.get("crew", []):
        c = db.get(Crew, cid)
        a[f"crew:{cid}"] = "standby" if c.available and c.assigned_transport_id is None else f"assigned:{c.assigned_transport_id}"
    touched = set(deps.get("assets", []))
    for tid in list(deps.get("transports", [])) + list(deps.get("seats", {}).keys()):
        t = db.get(Transport, tid)
        if t and t.assigned_asset_id:
            touched.add(t.assigned_asset_id)
    a["unavailable_assets"] = ",".join(sorted(x for x in touched if (db.get(Asset, x) and db.get(Asset, x).status == "UNAVAILABLE"))) or "none"
    if deps.get("disruption_id"):
        d = db.get(Disruption, deps["disruption_id"])
        a["disruption"] = f"{d.status}/{','.join(sorted(d.affected_asset_ids or []))}" if d else "missing"
    return a


def assumptions_hash(a: dict) -> str:
    return hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest()


def _diff(old: dict, new: dict) -> list[str]:
    return [f"{k}: '{old.get(k, '-')}' -> '{new.get(k, '-')}'" for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)]


def _stale_check(db: Session, p: RecoveryPlan, trigger: str) -> list[str]:
    new = build_assumptions(db, p.validation_report.get("dependencies", {}), p.mode)
    if assumptions_hash(new) == p.assumptions_hash:
        return []
    reasons = _diff(p.assumptions, new)
    p.status, p.stale_reasons, p.recommended = "STALE", reasons, False
    audit_service.log(db, "orchestrator", "PLAN_STALE", "plan", p.id, {"trigger": trigger, "reasons": reasons})
    return reasons


def check_staleness(db: Session, trigger: str) -> list[dict]:
    out = []
    for p in db.scalars(select(RecoveryPlan).where(RecoveryPlan.status.in_(OPEN_PLAN), RecoveryPlan.valid.is_(True))):
        reasons = _stale_check(db, p, trigger)
        if reasons:
            out.append({"plan_id": p.id, "reasons": reasons, "trigger": trigger})
    db.flush()
    return out


# ------------------------------------------------------------------ recovery planning
def _ctx(db: Session, d: Disruption, excluded: set[str] | None = None) -> tuple[recovery_agent.RecoveryContext, ImpactReport]:
    rep = analyze_impact(db, d.id, actor="orchestrator")
    transports, bookings, passengers, crew, assets = _load(db, d.mode)
    impact = ImpactResult(mode=d.mode, affected_transports=rep.affected_transports, unavailable_assets=rep.unavailable_assets,
                          impacted_passengers=rep.impacted_passengers, connecting_passengers=rep.connecting_passengers,
                          missed_connections=rep.missed_connections, priority_passengers=rep.priority_passengers,
                          assistance_passengers=rep.assistance_passengers, affected_crew=rep.affected_crew,
                          crew_violations=rep.crew_violations, alternatives_available=rep.alternatives_available,
                          passenger_list=rep.passenger_list)
    ctx = recovery_agent.RecoveryContext(
        mode=d.mode, clock=clock.now(), disruption_confidence=d.confidence, transports={t.id: t for t in transports},
        bookings={b.id: b for b in bookings}, passengers=passengers, crew=crew, assets=assets, impact=impact,
        excluded_assets=excluded or set())
    return ctx, rep


def _recovered(db: Session, d: Disruption) -> bool:
    return db.scalars(select(RecoveryPlan.id).where(RecoveryPlan.disruption_id == d.id, RecoveryPlan.status == "EXECUTED")).first() is not None


def generate_recovery(db: Session, disruption_id: int, actor: str = "orchestrator", reason: str = "initial") -> dict:
    d = _get(db, Disruption, disruption_id, "disruption")
    if _recovered(db, d):
        raise WorkflowError("ALREADY_RECOVERED", "a plan was already approved for this disruption; new problems are handled as new issues", 409)
    if d.status != "CONFIRMED_DISRUPTION":
        raise WorkflowError("NOT_CONFIRMED", "recovery planning needs a confirmed disruption", 409)
    unavailable = {a.id for a in db.scalars(select(Asset).where(Asset.status == "UNAVAILABLE"))}
    ctx, rep = _ctx(db, d, excluded=unavailable)
    out = recovery_agent.generate_plans(ctx)
    prev = list(db.scalars(select(RecoveryPlan).where(RecoveryPlan.disruption_id == d.id)))
    batch = max([p.batch for p in prev], default=0) + 1
    for p in prev:
        if p.status in OPEN_PLAN:
            p.status, p.recommended = "STALE", False
            p.stale_reasons = (p.stale_reasons or []) + [f"Superseded by refreshed plans ({reason})"]
    rows = []
    first_valid = True
    for c in out.candidates:
        c.dependencies["disruption_id"] = d.id
        failed_details = [f"{ch.constraint}: {ch.detail}" for ch in c.checks if not ch.passed]
        row = RecoveryPlan(
            disruption_id=d.id, batch=batch, mode=d.mode, strategy=c.strategy, label=c.label,
            status="PROPOSED" if c.valid else "INVALID", valid=c.valid, recommended=c.valid and first_valid,
            created_at=clock.now(), affected_transport_ids=c.affected_transport_ids, actions=c.actions, metrics=c.metrics,
            delay_reduction_min=c.delay_reduction_min, passengers_recovered=c.passengers_recovered, cost=c.cost,
            crew_feasibility=c.crew_feasibility[:200], asset_availability=c.asset_availability[:200], score=c.score,
            confidence=c.confidence, score_breakdown=c.score_breakdown,
            validation_report={"checks": [ch.model_dump() for ch in c.checks], "failed": c.failed_constraints, "dependencies": c.dependencies},
            advantages=c.advantages, disadvantages=c.disadvantages, explanation=c.explanation,
            rejected_reason=("Rejected by validation - " + "; ".join(failed_details)) if not c.valid else None)
        if c.valid:
            first_valid = False
            row.assumptions = build_assumptions(db, c.dependencies, d.mode)
            row.assumptions_hash = assumptions_hash(row.assumptions)
        db.add(row)
        rows.append(row)
    db.flush()
    for row in rows:
        audit_service.log(db, actor, "PLAN_PROPOSED" if row.valid else "PLAN_INVALID", "plan", row.id,
                          {"strategy": row.strategy, "score": row.score, "failed": row.validation_report["failed"]})
    d.recovery_meta = {"batch": batch, "baseline": out.baseline, "note": out.note, "impact_report_id": rep.id}
    if batch > 1:
        audit_service.log(db, actor, "REPLAN", "disruption", d.id, {"batch": batch, "reason": reason})
    db.commit()
    return plans_view(db, d.id)


def replan(db: Session, disruption_id: int, actor: str = "controller") -> dict:
    return generate_recovery(db, disruption_id, actor=actor, reason="requested by controller")


def _require_fresh(db: Session, p: RecoveryPlan, action: str) -> None:
    if p.status == "STALE":
        raise WorkflowError("PLAN_STALE", f"plan {p.id} is out of date; refreshed plans are available", 409, {"reasons": p.stale_reasons})
    reasons = _stale_check(db, p, f"pre-{action} check")
    if reasons:
        db.commit()
        generate_recovery(db, p.disruption_id, actor="orchestrator", reason="auto-refresh before approval")
        raise WorkflowError("PLAN_STALE", f"plan {p.id} went out of date just now; plans were refreshed - please review", 409, {"reasons": reasons})


def _guard_decision(db: Session, p: RecoveryPlan, action: str) -> None:
    if not p.valid:
        raise WorkflowError("PLAN_INVALID", "this plan failed validation and cannot be approved", 409, {"reason": p.rejected_reason})
    if p.status == "EXECUTED" or _recovered(db, db.get(Disruption, p.disruption_id)):
        raise WorkflowError("ALREADY_DECIDED", "a plan has already been approved for this disruption", 409)
    _require_fresh(db, p, action)
    if p.status != "PROPOSED":
        raise WorkflowError("BAD_STATE", f"plan is {p.status}; only proposed plans can be approved", 409)


def approve(db: Session, plan_id: int, actor: str = "controller") -> dict:
    """Controller approval executes the plan immediately (no separate execute step, no re-planning afterwards)."""
    p = _get(db, RecoveryPlan, plan_id, "plan")
    _guard_decision(db, p, "approved")
    p.status = "APPROVED"
    audit_service.log(db, actor, "PLAN_APPROVED", "plan", p.id, {"strategy": p.strategy, "score": p.score})
    return _execute(db, p, actor)


def reject(db: Session, plan_id: int, reason: str, actor: str = "controller") -> dict:
    p = _get(db, RecoveryPlan, plan_id, "plan")
    if p.status != "PROPOSED":
        raise WorkflowError("BAD_STATE", f"plan is {p.status}; only proposed plans can be rejected", 409)
    p.status, p.recommended, p.rejected_reason = "REJECTED", False, f"Rejected by controller: {reason}"
    audit_service.log(db, actor, "PLAN_REJECTED", "plan", p.id, {"reason": reason})
    nxt = db.scalars(select(RecoveryPlan).where(RecoveryPlan.disruption_id == p.disruption_id, RecoveryPlan.batch == p.batch,
                                                RecoveryPlan.status == "PROPOSED").order_by(RecoveryPlan.score.desc())).first()
    for q in db.scalars(select(RecoveryPlan).where(RecoveryPlan.disruption_id == p.disruption_id)):
        q.recommended = nxt is not None and q.id == nxt.id
    msg = f"Next best plan is now recommended: #{nxt.id} ({nxt.label})" if nxt else "No other feasible plan remains - use an override."
    db.commit()
    return {"plan": plan_dict(p), "next_recommended": plan_dict(nxt) if nxt else None, "message": msg}


def override(db: Session, plan_id: int, reason: str, asset_id: str | None = None, actor: str = "controller") -> dict:
    """Manual decision, validated, recorded and executed. With asset_id: a specific replacement aircraft."""
    p = _get(db, RecoveryPlan, plan_id, "plan")
    d = db.get(Disruption, p.disruption_id)
    if asset_id:
        if _recovered(db, d):
            raise WorkflowError("ALREADY_DECIDED", "a plan has already been approved for this disruption", 409)
        unavailable = {a.id for a in db.scalars(select(Asset).where(Asset.status == "UNAVAILABLE"))}
        ctx, _ = _ctx(db, d, excluded=unavailable)
        cands = [c for c in recovery_agent._swap_candidates(ctx, False) + recovery_agent._swap_candidates(ctx, True)
                 if any(s["to_asset"] == asset_id for s in c.actions["asset_swaps"])]
        if not cands:
            raise WorkflowError("OVERRIDE_INVALID", f"{asset_id} is not a candidate replacement aircraft", 422)
        c = next((x for x in cands if x.valid), cands[0])
        if not c.valid:
            raise WorkflowError("OVERRIDE_INVALID", "manual decision failed validation", 422,
                                {"failed": [f"{ch.constraint}: {ch.detail}" for ch in c.checks if not ch.passed]})
        ref = recovery_agent.unrecovered_reference(ctx)
        c.dependencies["disruption_id"] = d.id
        c.delay_reduction_min = int(ref["total_delay_min"] - c.metrics["total_delay_min"])
        c.score, c.score_breakdown = recovery_agent.score(ctx, c.metrics, ref, len(c.actions["crew_swaps"]), 1,
                                                          c.dependencies["min_margin"] < config.CREW_LOW_MARGIN_H, False)
        c.confidence = recovery_agent.confidence(ctx, c.metrics, c.dependencies["min_margin"])
        c.score_breakdown["resilience"] = recovery_agent.stress_test(ctx, c)
        new = RecoveryPlan(disruption_id=d.id, batch=p.batch, mode=d.mode, strategy=c.strategy, label=f"Override: {c.label}",
                           status="PROPOSED", valid=True, recommended=False, created_at=clock.now(),
                           affected_transport_ids=c.affected_transport_ids, actions=c.actions, metrics=c.metrics,
                           delay_reduction_min=c.delay_reduction_min, passengers_recovered=c.passengers_recovered,
                           cost=c.cost, crew_feasibility=c.crew_feasibility[:200], asset_availability=c.asset_availability[:200],
                           score=c.score, confidence=c.confidence, score_breakdown=c.score_breakdown,
                           validation_report={"checks": [ch.model_dump() for ch in c.checks], "failed": [], "dependencies": c.dependencies},
                           explanation=f"Controller override: {reason}")
        new.assumptions = build_assumptions(db, c.dependencies, d.mode)
        new.assumptions_hash = assumptions_hash(new.assumptions)
        db.add(new)
        db.flush()
        p = new
    _guard_decision(db, p, "overridden")
    p.status = "OVERRIDDEN"
    audit_service.log(db, actor, "PLAN_OVERRIDDEN", "plan", p.id, {"reason": reason, "asset_id": asset_id})
    return _execute(db, p, actor)


def _execute(db: Session, p: RecoveryPlan, actor: str) -> dict:
    acts = p.actions
    d = db.get(Disruption, p.disruption_id)
    try:
        for s in acts.get("asset_swaps", []):
            t = db.get(Transport, s["transport_id"])
            t.assigned_asset_id = s["to_asset"]
            transport_service.apply_delay(db, t, s["new_delay"], None, f"plan-{p.id}")
        for cs in acts.get("crew_swaps", []):
            out_c, in_c = db.get(Crew, cs["out_crew"]), db.get(Crew, cs["in_crew"])
            out_c.assigned_transport_id, in_c.assigned_transport_id = None, cs["transport_id"]
            out_c.available = False
            audit_service.log(db, f"plan-{p.id}", "CREW_REASSIGNED", "crew", in_c.id, cs)
        for r in acts.get("reinstate", []):
            t = db.get(Transport, r["transport_id"])
            transport_service.apply_delay(db, t, r["new_delay"], "DELAYED", f"plan-{p.id}")
            audit_service.log(db, f"plan-{p.id}", "TRANSPORT_REINSTATED", "transport", t.id, {"new_delay": r["new_delay"]})
        if acts.get("ferry"):
            audit_service.log(db, f"plan-{p.id}", "AIRCRAFT_FERRY", "asset", acts["ferry"]["asset_id"], acts["ferry"])
        for tid in acts.get("cancel_transports", []):
            t = db.get(Transport, tid)
            t.status, t.version = "CANCELLED", t.version + 1
            audit_service.log(db, f"plan-{p.id}", "TRANSPORT_CANCELLED", "transport", tid, {"plan_id": p.id})
        offers = _create_offers(db, p, d)
        p.status = "EXECUTED"
        for q in db.scalars(select(RecoveryPlan).where(RecoveryPlan.disruption_id == p.disruption_id, RecoveryPlan.status == "PROPOSED")):
            q.status, q.recommended, q.rejected_reason = "REJECTED", False, f"Not chosen - plan #{p.id} was approved"
        resolve_disruption(db, d, f"recovered by plan #{p.id}", actor)
        n = notify_for_plan(db, p, d, offers)
        audit_service.log(db, actor, "PLAN_EXECUTED", "plan", p.id, {"offers": len(offers), "notifications": n})
        db.flush()
        staled = check_staleness(db, f"plan {p.id} executed")
        db.commit()
    except booking_service.BookingError as e:
        db.rollback()
        raise WorkflowError("EXECUTION_FAILED", f"execution rolled back: {e.message}", 409, e.details)
    _auto_plan(db, [], staled)
    update_daily(db)
    db.commit()
    return {"plan": plan_dict(p), "offers_created": len(offers), "notifications_sent": n, "staled_plans": staled}


def _create_offers(db: Session, p: RecoveryPlan, d: Disruption) -> list[PassengerOffer]:
    """Passengers decide: a seat is held on the proposed flight; they accept, pick another flight or cancel."""
    out = []
    for o in p.actions.get("outcomes", []):
        b = db.get(Booking, o["booking_id"])
        if not b or b.status != "CONFIRMED":
            continue
        kind, target, held = None, None, False
        if o["status"] == "MOVE":
            target = db.get(Transport, o["to"])
            if target and target.seats_available >= b.seat_count:
                target.seats_available -= b.seat_count
                target.version += 1
                kind, held = "MOVE", True
            else:
                kind, target = "NO_SEAT", None
        elif o["status"] == "STAY" and o["delay_min"] > 0:
            kind = "DELAY"
        elif o["status"] == "STRANDED":
            kind = "NO_SEAT"
        if not kind:
            continue
        offer = PassengerOffer(booking_id=b.id, passenger_id=b.passenger_id, plan_id=p.id, disruption_id=d.id, kind=kind,
                               proposed_transport_id=target.id if target else None, delay_min=o["delay_min"] if kind == "DELAY" else 0,
                               seat_held=held, status="PENDING", created_at=clock.now())
        db.add(offer)
        out.append(offer)
    db.flush()
    audit_service.log(db, "orchestrator", "PASSENGER_OFFERS_CREATED", "plan", p.id,
                      {"count": len(out), "seats_held": sum(1 for x in out if x.seat_held)})
    return out


# ------------------------------------------------------------------ notifications
def notify_for_plan(db: Session, p: RecoveryPlan, d: Disruption, offers: list[PassengerOffer]) -> int:
    n = 0
    for off in offers:
        pax = db.get(Passenger, off.passenger_id)
        b = db.get(Booking, off.booking_id)
        orig = db.get(Transport, b.transport_id)
        target = db.get(Transport, off.proposed_transport_id) if off.proposed_transport_id else None
        msg = notification_agent.offer_message(PassengerV.model_validate(pax), off.kind, TransportV.model_validate(orig),
                                               TransportV.model_validate(target) if target else None, off.delay_min, d.type)
        for ch in notification_agent.CHANNELS:
            db.add(Notification(passenger_id=pax.id, booking_id=b.id, plan_id=p.id, channel=ch, kind="ACTION_REQUIRED",
                                message=msg, status="DELIVERED", created_at=clock.now()))
            n += 1
    audit_service.log(db, "notification_agent", "NOTIFICATIONS_SENT", "plan", p.id, {"count": n})
    return n


# ------------------------------------------------------------------ views
def transport_dict(t: Transport) -> dict:
    return {"id": t.id, "mode": t.mode, "code": t.code, "origin": t.origin, "destination": t.destination,
            "dep_time": t.dep_time.isoformat(), "arr_time": t.arr_time.isoformat(), "capacity": t.capacity,
            "seats_available": t.seats_available, "status": t.status, "delay_minutes": t.delay_minutes,
            "assigned_asset_id": t.assigned_asset_id, "operator": t.operator, "version": t.version}


def default_title(d: Disruption) -> str:
    kinds = (d.type or "").split("+")
    main = next((k for k in ("ASSET_FAULT", "CANCELLATION", "LONG_DELAY", "DELAY", "WEATHER") if k in kinds), kinds[0])
    label = {"ASSET_FAULT": "Aircraft fault", "CANCELLATION": "Cancellation", "LONG_DELAY": "Major delay", "DELAY": "Delay",
             "WEATHER": "Weather alert"}.get(main, main.title())
    extra = " with bad weather" if "WEATHER" in kinds and main != "WEATHER" else ""
    return f"{label}{extra} at {d.location}"


def offer_stats(db: Session, disruption_id: int) -> dict:
    offs = list(db.scalars(select(PassengerOffer).where(PassengerOffer.disruption_id == disruption_id)))
    stats = {s: sum(1 for o in offs if o.status == s) for s in ("PENDING", "ACCEPTED", "RESCHEDULED", "CANCELLED")}
    return {"total": len(offs), **{k.lower(): v for k, v in stats.items()}}


def workflow_state(db: Session, d: Disruption) -> dict:
    plans = list(db.scalars(select(RecoveryPlan).where(RecoveryPlan.disruption_id == d.id)))
    batch = max((p.batch for p in plans), default=0)
    cur = [p for p in plans if p.batch == batch]
    return {
        "confirmed": d.status in ("CONFIRMED_DISRUPTION", "RESOLVED") and any(e.get("kind") != "WEATHER" for e in d.evidence or []),
        "impact_done": db.scalars(select(ImpactReport.id).where(ImpactReport.disruption_id == d.id)).first() is not None,
        "plans_total": len(plans), "batch": batch,
        "awaiting": sum(1 for p in cur if p.valid and p.status == "PROPOSED"),
        "executed": sum(1 for p in plans if p.status == "EXECUTED"),
        "offers": offer_stats(db, d.id),
    }


def disruption_dict(d: Disruption, db: Session | None = None) -> dict:
    out = {"id": d.id, "title": d.title or default_title(d), "description": d.description, "sample": bool(d.sample_key),
           "parent_id": d.parent_id, "transport_mode": d.mode, "type": d.type, "location": d.location, "severity": d.severity,
           "status": d.status, "confidence": d.confidence, "evidence": d.evidence,
           "affected_window": [d.affected_window_start.isoformat(), d.affected_window_end.isoformat()],
           "detected_at": d.detected_at.isoformat(), "affected_asset_ids": d.affected_asset_ids,
           "affected_transport_ids": d.affected_transport_ids,
           "recovery_meta": {k: v for k, v in (d.recovery_meta or {}).items() if k != "baseline"}}
    if db is not None:
        out["workflow"] = workflow_state(db, d)
        rep = db.scalars(select(ImpactReport).where(ImpactReport.disruption_id == d.id).order_by(ImpactReport.id.desc())).first()
        best = _best_plan(db, d)
        out["summary"] = {"passengers": rep.impacted_passengers if rep else 0, "flights": len([a for a in rep.affected_transports if a["reason"] != "AT_RISK"]) if rep else 0,
                          "priority": rep.priority_passengers if rep else 0, "connecting": rep.connecting_passengers if rep else 0,
                          "cost": best.cost if best else None, "delay_min": best.metrics.get("total_delay_min") if best else None,
                          "best_plan": best.label if best else None}
    return out


def _best_plan(db: Session, d: Disruption) -> RecoveryPlan | None:
    plans = list(db.scalars(select(RecoveryPlan).where(RecoveryPlan.disruption_id == d.id)))
    return (next((p for p in plans if p.status == "EXECUTED"), None)
            or next((p for p in plans if p.recommended and p.status == "PROPOSED"), None))


def plan_dict(p: RecoveryPlan) -> dict:
    acts = {k: v for k, v in p.actions.items() if k != "outcomes"}
    return {"id": p.id, "disruption_id": p.disruption_id, "batch": p.batch, "mode": p.mode, "strategy": p.strategy,
            "label": p.label, "status": p.status, "valid": p.valid, "recommended": p.recommended,
            "affected_transport_ids": p.affected_transport_ids, "delay_reduction_min": p.delay_reduction_min,
            "passengers_recovered": p.passengers_recovered, "cost": p.cost, "crew_feasibility": p.crew_feasibility,
            "asset_availability": p.asset_availability, "score": p.score, "confidence": p.confidence,
            "score_breakdown": p.score_breakdown, "validation_report": {k: v for k, v in p.validation_report.items() if k != "dependencies"},
            "advantages": p.advantages, "disadvantages": p.disadvantages, "explanation": p.explanation, "metrics": p.metrics,
            "actions_summary": {"asset_swaps": acts.get("asset_swaps", []), "crew_swaps": acts.get("crew_swaps", []),
                                "cancel_transports": acts.get("cancel_transports", []), "reinstate": acts.get("reinstate", []),
                                "ferry": acts.get("ferry"), "moves": len(acts.get("moves", []))},
            "stale_reasons": p.stale_reasons, "rejected_reason": p.rejected_reason, "created_at": p.created_at.isoformat()}


def plans_view(db: Session, disruption_id: int) -> dict:
    d = _get(db, Disruption, disruption_id, "disruption")
    plans = list(db.scalars(select(RecoveryPlan).where(RecoveryPlan.disruption_id == d.id)
                            .order_by(RecoveryPlan.batch.desc(), RecoveryPlan.valid.desc(), RecoveryPlan.score.desc())))
    meta = d.recovery_meta or {}
    latest = meta.get("batch", 0)
    cur = [p for p in plans if p.batch == latest]
    best = (next((p for p in plans if p.status == "EXECUTED"), None) or next((p for p in cur if p.recommended), None)
            or next((p for p in cur if p.valid), None))
    comparison = None
    if best and meta.get("baseline"):
        b = meta["baseline"]
        comparison = {k: {"baseline": b.get(k, 0), "ai": best.metrics.get(k, 0)} for k in
                      ("stranded", "total_delay_min", "missed_connections", "families_split", "cost")}
        comparison["ai_plan_id"] = best.id
    return {"disruption": disruption_dict(d, db), "batch": latest, "note": meta.get("note", ""), "baseline": meta.get("baseline"),
            "comparison": comparison, "plans": [plan_dict(p) for p in plans if p.batch == latest or p.status == "EXECUTED"]}


def work_order_dict(w: WorkOrder) -> dict:
    return {"id": w.id, "asset_id": w.asset_id, "fault": w.fault, "component": w.component, "procedure": w.procedure,
            "priority": w.priority, "estimated_repair_hours": [w.repair_hours_min, w.repair_hours_max], "team": w.team,
            "status": w.status, "created_at": w.created_at.isoformat(), "updated_at": w.updated_at.isoformat()}


def ripple(db: Session, disruption_id: int) -> dict:
    """Wow factor 2: how the failure spreads - asset -> flights -> onward connections -> passengers - and how much
    of that spread the chosen plan contains."""
    d = _get(db, Disruption, disruption_id, "disruption")
    rep = db.scalars(select(ImpactReport).where(ImpactReport.disruption_id == d.id).order_by(ImpactReport.id.desc())).first()
    if not rep:
        return {"available": False}
    legs = [a for a in rep.affected_transports if a["reason"] != "AT_RISK"]
    leg_ids = {a["transport_id"] for a in legs}
    pax = rep.passenger_list
    onward: dict[str, dict] = {}
    for p in pax:
        if p["onward_booking_id"]:
            ob = db.get(Booking, p["onward_booking_id"])
            if ob:
                o = onward.setdefault(ob.transport_id, {"id": ob.transport_id, "passengers": 0, "at_risk": 0})
                o["passengers"] += 1
                o["at_risk"] += 1 if p["connection_missed"] else 0
    feeders: dict[str, int] = {}
    for b in db.scalars(select(Booking).where(Booking.status == "CONFIRMED", Booking.onward_booking_id.isnot(None))):
        ob = db.get(Booking, b.onward_booking_id)
        if ob and ob.transport_id in leg_ids:
            feeders[b.transport_id] = feeders.get(b.transport_id, 0) + 1
    groups = {db.get(Booking, p["booking_id"]).group_id for p in pax if db.get(Booking, p["booking_id"]) and db.get(Booking, p["booking_id"]).group_id}
    meta = d.recovery_meta or {}
    best = _best_plan(db, d)
    ref = (meta.get("baseline") or {}).get("unrecovered_reference") or {}
    return {
        "available": True,
        "origin": {"location": d.location, "assets": d.affected_asset_ids, "cause": default_title(d)},
        "rings": [
            {"name": "Grounded / failed", "items": [{"id": a, "kind": "aircraft"} for a in d.affected_asset_ids]
             or [{"id": d.location, "kind": "airport"}]},
            {"name": "Flights hit", "items": [{"id": a["transport_id"], "kind": "flight", "passengers": a["passengers"],
                                                "label": f"{a['origin']}→{a['destination']}"} for a in legs]},
            {"name": "Knock-on flights", "items": [{"id": k, "kind": "onward", "passengers": v["passengers"], "at_risk": v["at_risk"]}
                                                    for k, v in onward.items()]
             + [{"id": k, "kind": "feeder", "passengers": v} for k, v in feeders.items()]},
        ],
        "people": {"passengers": rep.impacted_passengers, "priority": rep.priority_passengers, "families": len(groups),
                   "connecting": rep.connecting_passengers},
        "containment": {
            "without_plan": {"stranded": ref.get("stranded", 0), "missed_connections": ref.get("missed_connections", 0)},
            "naive": {k: (meta.get("baseline") or {}).get(k, 0) for k in ("stranded", "missed_connections", "families_split")},
            "with_plan": {k: best.metrics.get(k, 0) for k in ("stranded", "missed_connections", "families_split")} if best else None,
            "plan_label": best.label if best else None, "plan_status": best.status if best else None,
        },
    }


def update_daily(db: Session) -> None:
    """Keep today's row in the daily records store current."""
    day = clock.now().strftime("%Y-%m-%d")
    rec = db.get(DailyRecord, day) or DailyRecord(day=day)
    own = list(db.scalars(select(Transport).where(Transport.operator == config.OWN_AIRLINE)))
    ds = list(db.scalars(select(Disruption)))
    on_time = sum(1 for t in own if t.status != "CANCELLED" and t.delay_minutes < config.AIR_DELAY_STATUS_MIN)
    affected = 0
    for d in ds:
        r = db.scalars(select(ImpactReport).where(ImpactReport.disruption_id == d.id).order_by(ImpactReport.id.desc())).first()
        affected += r.impacted_passengers if r else 0
    rec.flights = len(own)
    rec.on_time_pct = round(100 * on_time / max(1, len(own)), 1)
    rec.disruptions = sum(1 for d in ds if any(e.get("kind") != "WEATHER" for e in d.evidence or []))
    rec.passengers_affected = affected
    rec.plans_approved = len(db.scalars(select(RecoveryPlan.id).where(RecoveryPlan.status == "EXECUTED")).all())
    rec.weather_alerts = len(db.scalars(select(AuditLog.id).where(AuditLog.action == "WEATHER_ALERT")).all())
    rec.feed_readings = len(db.scalars(select(WeatherReading.id)).all()) + len(db.scalars(select(AssetEvent.id)).all())
    delays = [t.delay_minutes for t in own if t.status != "CANCELLED"]
    rec.avg_delay_min = round(sum(delays) / max(1, len(delays)), 1)
    db.merge(rec)


def dashboard_summary(db: Session) -> dict:
    own = list(db.scalars(select(Transport).where(Transport.operator == config.OWN_AIRLINE)))
    active = list(db.scalars(select(Disruption).where(Disruption.status != "RESOLVED")))
    affected = 0
    for d in active:
        rep = db.scalars(select(ImpactReport).where(ImpactReport.disruption_id == d.id).order_by(ImpactReport.id.desc())).first()
        affected += rep.impacted_passengers if rep else 0
    assets = list(db.scalars(select(Asset)))
    plans = list(db.scalars(select(RecoveryPlan)))
    offers = list(db.scalars(select(PassengerOffer)))
    from . import live
    return {
        "sim_time": clock.now().isoformat(), "total_transports": len(own),
        "by_status": {s: sum(1 for t in own if t.status == s) for s in ("SCHEDULED", "DELAYED", "CANCELLED")},
        "active_disruptions": len(active), "awaiting_decision": sum(1 for d in active if workflow_state(db, d)["awaiting"] > 0),
        "affected_passengers": affected,
        "available_assets": sum(1 for a in assets if a.status == "AVAILABLE"), "total_assets": len(assets),
        "unavailable_assets": [a.id for a in assets if a.status == "UNAVAILABLE"],
        "plans_awaiting_approval": sum(1 for p in plans if p.status == "PROPOSED" and p.valid),
        "plans_executed": sum(1 for p in plans if p.status == "EXECUTED"),
        "offers": {"total": len(offers), **{s.lower(): sum(1 for o in offers if o.status == s) for s in ("PENDING", "ACCEPTED", "RESCHEDULED", "CANCELLED")}},
        "notifications_sent": len(db.scalars(select(Notification.id)).all()),
        "weather_alerts": live.state["alerts"], "disruption_locations": [{"id": d.id, "location": d.location, "status": d.status, "severity": d.severity} for d in active],
        "weather_alert": bool(live.state["alerts"]) or any(any(e.get("kind") == "WEATHER" for e in d.evidence or []) for d in active),
        "llm": llm_client.provider(), "feed": live.public_status(),
    }


def demo_reset(db: Session) -> dict:
    from ..database.seed import reset_and_seed, validate_seed
    from . import live
    with live.busy:
        weather_service.reset()
        clock.reset()
        live.reset()
        db.close()
        summary = reset_and_seed(db)
        errors = validate_seed(db)
    return {"seed": summary, "seed_errors": errors}


# ------------------------------------------------------------------ the 5 selectable scenarios
SCENARIOS = [
    {"key": "maa-storm", "title": "Storm at Chennai hub grounds AC101",
     "description": "Heavy rain at Chennai, FL101 delayed 45 minutes, then persistent engine vibration on aircraft AC101. "
                    "Three signals correlate into one disruption across AC101's four flights."},
    {"key": "hyd-fault", "title": "Hydraulic fault at an outstation",
     "description": "A hydraulic over-temperature grounds an A320-family aircraft away from Chennai. Spares must be ferried in."},
    {"key": "bird-strike", "title": "Bird strike on an A320-family jet",
     "description": "Engine vibration after a bird strike grounds a second jet at another airport, competing for the same spares."},
    {"key": "atr-avionics", "title": "Avionics fault on an ATR turboprop",
     "description": "Only compatible ATR spares can replace a regional turboprop; jets are rejected by validation."},
    {"key": "fog-del", "title": "Dense fog at Delhi cancels a flight",
     "description": "Visibility drops to 0.6 km at Delhi, one evening flight is cancelled and another delayed. Rebook, use a partner "
                    "airline, or re-time the flight once fog lifts."},
]


def _hhmm(dt) -> str:
    return dt.strftime("%H:%M")


def list_scenarios(db: Session) -> list[dict]:
    out = []
    for s in SCENARIOS:
        d = db.scalars(select(Disruption).where(Disruption.sample_key == s["key"]).order_by(Disruption.id.desc())).first()
        state = "available" if not d else "done" if d.status == "RESOLVED" else "active"
        out.append({**s, "state": state, "disruption_id": d.id if d else None})
    return out


def _busy(db: Session) -> tuple[set, set]:
    active = list(db.scalars(select(Disruption).where(Disruption.status != "RESOLVED")))
    return {d.location for d in active}, {a for d in active for a in (d.affected_asset_ids or [])}


def _finalise(db: Session, key: str, location: str, title: str, description: str) -> Disruption:
    d = db.scalars(select(Disruption).where(Disruption.mode == MODE, Disruption.location == location, Disruption.status != "RESOLVED")).first()
    if not d:
        raise WorkflowError("SCENARIO_FAILED", "scenario events did not produce a disruption", 409)
    d.title, d.description, d.sample_key = title, description, key
    db.commit()
    return d


def _vehicle(db: Session, key: str, families: tuple, metric: str, readings: list[float], fault_text: str, prefer: str = "") -> Disruption:
    now = clock.now()
    locs, assets = _busy(db)
    locs |= {config.HUB_AIR}
    best = None
    for a in db.scalars(select(Asset).where(Asset.is_spare.is_(False), Asset.status == "AVAILABLE")):
        if a.compatibility not in families or a.id in assets or a.id == config.DEMO_ASSET_SIM:
            continue
        leg = next_leg(db, a.id)
        if not leg or leg.origin in locs or leg.origin == "DEL":
            continue
        if not (now + timedelta(minutes=60) <= leg.dep_time <= now + timedelta(hours=6)):
            continue
        load = leg.capacity - leg.seats_available
        rank = (leg.origin == prefer, load)        # preferred outstation first, then the fullest flight
        if best is None or rank > best[0]:
            best = (rank, a, leg)
    if not best:
        raise WorkflowError("SCENARIO_UNAVAILABLE", "no suitable aircraft is free for this scenario right now - reset the data to replay it", 409)
    (_, load), a, leg = best
    inject_asset_fault(db, a.id, metric, readings)
    return _finalise(db, key, leg.origin, f"{fault_text} grounds {a.id} at {leg.origin}",
                     f"Persistent {fault_text.lower()} on {a.id} ({a.asset_type}). Its next flight {leg.id} {leg.origin}→{leg.destination} "
                     f"at {_hhmm(leg.dep_time)} has {load} passengers booked. Spare aircraft are based at Chennai and must be ferried in.")


def _fog(db: Session) -> Disruption:
    from ..services import crew_service
    now = clock.now()
    locs, assets = _busy(db)
    if "DEL" in locs:
        raise WorkflowError("SCENARIO_ACTIVE", "Delhi already has an open disruption", 409)
    delay = config.REINSTATE_DELAY_MIN["AIR"]
    gap = timedelta(minutes=delay + config.MIN_TURNAROUND_MIN["AIR"])

    def retime_ok(t: Transport) -> bool:
        later = [x for x in db.scalars(select(Transport).where(Transport.assigned_asset_id == t.assigned_asset_id)) if x.dep_time > t.dep_time]
        if any(x.dep_time < t.arr_time + gap for x in later):
            return False
        leg_h = crew_service.leg_hours(t.dep_time, t.arr_time)
        return all(crew_service.duty_margin(c, leg_h, delay) >= 0
                   for c in db.scalars(select(Crew).where(Crew.assigned_transport_id == t.id)))

    flights = [t for t in db.scalars(select(Transport).where(Transport.operator == config.OWN_AIRLINE, Transport.origin == "DEL",
                                                             Transport.status == "SCHEDULED").order_by(Transport.dep_time))
               if now + timedelta(minutes=60) <= t.dep_time <= now + timedelta(hours=14)
               and t.assigned_asset_id not in assets and t.assigned_asset_id != config.DEMO_ASSET_SIM]
    if not flights:
        raise WorkflowError("SCENARIO_UNAVAILABLE", "no Delhi departures are left to disrupt - reset the data to replay it", 409)
    flights.sort(key=lambda t: (not retime_ok(t), t.dep_time))
    cancel, delayed = flights[0], (flights[1] if len(flights) > 1 else None)
    inject_weather(db, "DEL", "fog")
    inject_transport_status(db, cancel.id, 0, "CANCELLED")
    if delayed:
        inject_transport_status(db, delayed.id, 80)
    return _finalise(db, "fog-del", "DEL", f"Dense fog at Delhi: {cancel.id} cancelled",
                     f"Visibility at Delhi has dropped to 0.6 km. {cancel.id} DEL→{cancel.destination} ({_hhmm(cancel.dep_time)}, "
                     f"{cancel.capacity - cancel.seats_available} passengers) was cancelled" + (f" and {delayed.id} is delayed 80 minutes" if delayed else "")
                     + ". Rebook passengers, use the partner airline, or re-time the flight once the fog lifts.")


def _maa_storm(db: Session) -> Disruption:
    locs, assets = _busy(db)
    a = db.get(Asset, config.DEMO_ASSET_SIM)
    if config.HUB_AIR in locs or a.status != "AVAILABLE":
        raise WorkflowError("SCENARIO_ACTIVE", "Chennai already has an open disruption or AC101 is grounded - reset the data to replay it", 409)
    inject_weather(db, config.HUB_AIR, "storm")
    inject_transport_status(db, "FL101", 45)
    inject_asset_fault(db, config.DEMO_ASSET_SIM, "engine_vibration", [7.8, 8.4, 9.1])
    return _finalise(db, "maa-storm", config.HUB_AIR, "Storm at Chennai hub grounds AC101",
                     "Heavy rain at Chennai (32 mm/h), FL101 delayed 45 minutes, then engine vibration on AC101 above limits for three "
                     "readings. AC101's four flights today (FL101–FL104) are affected and its captain is close to the duty limit.")


def start_scenario(db: Session, key: str, actor: str = "controller") -> dict:
    makers = {
        "maa-storm": lambda: _maa_storm(db),
        "hyd-fault": lambda: _vehicle(db, "hyd-fault", ("A320FAM",), "hydraulic_temp", [97.5, 101.2, 104.8], "Hydraulic fault", prefer="BLR"),
        "bird-strike": lambda: _vehicle(db, "bird-strike", ("A320FAM",), "engine_vibration", [8.1, 9.0, 9.6], "Bird-strike engine damage", prefer="BOM"),
        "atr-avionics": lambda: _vehicle(db, "atr-avionics", ("ATRFAM",), "avionics_errors", [4.0, 5.0, 6.0], "Avionics fault", prefer="HYD"),
        "fog-del": lambda: _fog(db),
    }
    if key not in makers:
        raise WorkflowError("NOT_FOUND", f"unknown scenario {key}", 404)
    existing = db.scalars(select(Disruption).where(Disruption.sample_key == key, Disruption.status != "RESOLVED")).first()
    if existing:
        raise WorkflowError("SCENARIO_ACTIVE", "this scenario is already running", 409, {"disruption_id": existing.id})
    with manual_planning():          # inject every signal first, then plan once
        d = makers[key]()
    audit_service.log(db, actor, "SCENARIO_STARTED", "disruption", d.id, {"scenario": key})
    db.commit()
    generate_recovery(db, d.id, actor="orchestrator", reason="scenario")
    update_daily(db)
    db.commit()
    return disruption_dict(d, db)
