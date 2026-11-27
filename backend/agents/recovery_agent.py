"""Recovery Planning Agent (pure Python decides): generate candidates -> VALIDATE (reject on failure)
-> score -> confidence -> explain. Also computes the naive baseline for comparison.

Rebooking optimiser: greedy search with an explicit objective - for each passenger (served in order of
assistance/priority, then connection risk) choose the feasible alternative with the EARLIEST ARRIVAL that keeps the
onward connection; i.e. minimise total arrival delay subject to seats, connections and priority ordering.
Naive baseline: first-available departure with a seat, no priority/connection/crew awareness."""
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .. import config
from ..rules import rules_for
from ..services import crew_service, llm_client
from .impact_agent import eff_arr, eff_dep, is_alternative
from .schemas import (AssetV, BookingV, Check, CrewV, ImpactResult, PassengerV, PlanCandidate, RecoveryOutput,
                      TransportV)


@dataclass
class RecoveryContext:
    mode: str
    clock: datetime
    disruption_confidence: float
    transports: dict[str, TransportV]
    bookings: dict[str, BookingV]
    passengers: dict[str, PassengerV]
    crew: list[CrewV]
    assets: dict[str, AssetV]
    impact: ImpactResult
    excluded_assets: set[str] = field(default_factory=set)

    def __post_init__(self):
        self.rules = rules_for(self.mode)
        self.inbound_of = {b.onward_booking_id: b for b in self.bookings.values() if b.onward_booking_id}
        self.unavailable = {a.id for a in self.assets.values() if a.status == "UNAVAILABLE"} | self.excluded_assets
        self.by_t: dict[str, list[BookingV]] = {}
        for b in self.bookings.values():
            self.by_t.setdefault(b.transport_id, []).append(b)
        self.legs = {a.transport_id: a for a in self.impact.affected_transports if a.reason != "AT_RISK"}


# ------------------------------------------------------------------ helpers
def _pax_order(ctx: RecoveryContext, b: BookingV):
    """Priority: disability/medical, minors, elderly, VIP, then families, then connecting passengers."""
    p = ctx.passengers[b.passenger_id]
    connecting = b.onward_booking_id is not None or b.id in ctx.inbound_of
    return (config.PRIORITY_RANK.get(p.priority, 9), 0 if b.group_id else 1, 0 if connecting else 1, b.id)


def _outcome(b: BookingV, status: str, to: str | None, delay: int, missed: bool, partner: bool = False) -> dict:
    return {"booking_id": b.id, "passenger_id": b.passenger_id, "from": b.transport_id, "to": to,
            "status": status, "delay_min": int(delay), "missed_connection": bool(missed), "seats": b.seat_count,
            "group_id": b.group_id, "partner": partner}


def _units(ctx: RecoveryContext, to_move: list[BookingV], aware: bool) -> list[list[BookingV]]:
    """Families move as one unit (aware mode). The naive baseline treats every booking alone."""
    if not aware:
        return [[b] for b in sorted(to_move, key=lambda b: b.id)]
    groups: dict[tuple, list[BookingV]] = {}
    units: list[list[BookingV]] = []
    for b in to_move:
        if b.group_id:
            groups.setdefault((b.group_id, b.transport_id), []).append(b)
        else:
            units.append([b])
    units += list(groups.values())

    def key(u):
        rank = min(config.PRIORITY_RANK.get(ctx.passengers[b.passenger_id].priority, 9) for b in u)
        connecting = any(b.onward_booking_id or b.id in ctx.inbound_of for b in u)
        return (rank, 0 if len(u) > 1 else 1, 0 if connecting else 1, u[0].id)
    return sorted(units, key=key)


def _onward_ok(ctx: RecoveryContext, b: BookingV, arr: datetime) -> bool:
    if not b.onward_booking_id or b.onward_booking_id not in ctx.bookings:
        return True
    onward = ctx.transports[ctx.bookings[b.onward_booking_id].transport_id]
    if onward.id in ctx.legs and ctx.legs[onward.id].reason in ("ASSET_UNAVAILABLE", "CANCELLED"):
        return True  # onward leg is itself being recovered
    return arr + timedelta(minutes=ctx.rules.MIN_CONNECTION_MIN) <= eff_dep(onward)


def _inbound_ok(ctx: RecoveryContext, b: BookingV, dep: datetime) -> bool:
    inb = ctx.inbound_of.get(b.id)
    if not inb:
        return True
    t = ctx.transports[inb.transport_id]
    return eff_arr(t) + timedelta(minutes=ctx.rules.MIN_CONNECTION_MIN) <= dep


def allocate(ctx: RecoveryContext, to_move: list[BookingV], disrupted: set[str], seat_pool: dict[str, int],
             aware: bool = True, must_beat: dict[str, datetime] | None = None,
             partner_ok: bool = False) -> tuple[list[dict], list[dict]]:
    """Return (outcomes, moves). aware=False is the naive baseline (no priority, no families, no connections)."""
    outcomes, moves = [], []

    def place(unit: list[BookingV]) -> bool:
        leg = ctx.transports[unit[0].transport_id]
        need = sum(b.seat_count for b in unit)
        cands = [t for t in ctx.transports.values()
                 if is_alternative(t, leg.origin, leg.destination, disrupted, ctx.unavailable, ctx.clock, partner_ok=partner_ok)]
        cands.sort(key=(lambda t: (eff_arr(t), t.operator != config.OWN_AIRLINE, t.id)) if aware else (lambda t: (t.dep_time, t.id)))
        for t in cands:
            if seat_pool.get(t.id, t.seats_available) < need:
                continue
            if aware and not all(_onward_ok(ctx, b, eff_arr(t)) and _inbound_ok(ctx, b, eff_dep(t)) for b in unit):
                continue
            if must_beat and any(b.id in must_beat and eff_arr(t) >= must_beat[b.id] for b in unit):
                continue
            seat_pool[t.id] = seat_pool.get(t.id, t.seats_available) - need
            delay = max(0, (eff_arr(t) - leg.arr_time).total_seconds() / 60)
            for b in unit:
                missed = not (_onward_ok(ctx, b, eff_arr(t)) and _inbound_ok(ctx, b, eff_dep(t)))
                outcomes.append(_outcome(b, "MOVE", t.id, delay, missed, partner=t.operator != config.OWN_AIRLINE))
                moves.append({"booking_id": b.id, "passenger_id": b.passenger_id, "to_transport_id": t.id})
            return True
        return False

    def unplaced(b: BookingV):
        leg = ctx.transports[b.transport_id]
        if must_beat and b.id in must_beat:
            outcomes.append(_outcome(b, "STAY", leg.id, leg.delay_minutes, not _onward_ok(ctx, b, eff_arr(leg))))
        else:
            outcomes.append(_outcome(b, "STRANDED", None, config.STRANDED_DELAY_PENALTY_MIN, bool(b.onward_booking_id)))

    for unit in _units(ctx, to_move, aware):
        if place(unit):
            continue
        if len(unit) > 1:          # family cannot travel together on any service: place members individually
            for b in unit:
                if not place([b]):
                    unplaced(b)
        else:
            unplaced(unit[0])
    return outcomes, moves


def _stay(ctx: RecoveryContext, b: BookingV, delay: int) -> dict:
    leg = ctx.transports[b.transport_id]
    arr = leg.arr_time + timedelta(minutes=delay)
    dep = leg.dep_time + timedelta(minutes=delay)
    return _outcome(b, "STAY", leg.id, delay, not (_onward_ok(ctx, b, arr) and _inbound_ok(ctx, b, dep)))


def metrics(ctx: RecoveryContext, outcomes: list[dict], extra_cost: float = 0.0) -> dict:
    m = ctx.mode
    stranded = [o for o in outcomes if o["status"] == "STRANDED"]
    moved = [o for o in outcomes if o["status"] == "MOVE"]
    bus = [o for o in outcomes if o["status"] == "BUS"]
    non_stranded = [o for o in outcomes if o["status"] != "STRANDED"]
    total_delay = sum(o["delay_min"] * o["seats"] for o in outcomes)
    partner = [o for o in moved if o.get("partner")]
    cost = ((len(moved) - len(partner)) * config.COST_REBOOK_PER_PAX[m] + len(partner) * config.COST_INTERLINE_PER_PAX
            + len(stranded) * config.COST_STRANDED_PER_PAX[m] + len(bus) * config.COST_BUS_PER_PAX
            + sum(o["delay_min"] / 60 * config.COST_COMPENSATION_PER_PAX_HOUR for o in non_stranded) + extra_cost)
    return {"impacted": len(outcomes), "stranded": len(stranded), "moved": len(moved), "bus": len(bus),
            "stayed": sum(1 for o in outcomes if o["status"] == "STAY"), "total_delay_min": int(total_delay),
            "missed_connections": sum(1 for o in outcomes if o["missed_connection"]), "cost": round(cost, 2),
            "recovered": len(outcomes) - len(stranded), "partner_moves": len(partner),
            "families_split": families_split(outcomes),
            "priority_protected": sum(1 for o in outcomes if o["status"] != "STRANDED"
                                      and ctx.passengers.get(o["passenger_id"]) and ctx.passengers[o["passenger_id"]].priority != "NONE"),
            "priority_total": sum(1 for o in outcomes if ctx.passengers.get(o["passenger_id"]) and ctx.passengers[o["passenger_id"]].priority != "NONE")}


def families_split(outcomes: list[dict]) -> int:
    """Number of families whose members do not end up travelling together."""
    groups: dict[str, set] = {}
    for o in outcomes:
        if o.get("group_id"):
            groups.setdefault(o["group_id"], set()).add(o["to"] if o["status"] != "STRANDED" else "STRANDED")
    return sum(1 for dests in groups.values() if len(dests) > 1)


def unrecovered_reference(ctx: RecoveryContext) -> dict:
    """'Do nothing' reference used for delay reduction."""
    outs = []
    for tid, leg in ctx.legs.items():
        for b in ctx.by_t.get(tid, []):
            if leg.reason in ("ASSET_UNAVAILABLE", "CANCELLED"):
                outs.append(_outcome(b, "STRANDED", None, config.STRANDED_DELAY_PENALTY_MIN, bool(b.onward_booking_id)))
            else:
                outs.append(_stay(ctx, b, leg.delay_min))
    return metrics(ctx, outs)


def _check(constraint: str, passed: bool, detail: str) -> Check:
    return Check(constraint=constraint, passed=bool(passed), detail=detail)


def _crew_check(ctx: RecoveryContext, legs: list[TransportV], delays: dict[str, int], qualification: str):
    """Validate duty limits with new delays; substitute standby crew where possible."""
    standby = [c for c in ctx.crew if c.assigned_transport_id is None and c.mode == ctx.mode]
    used: set[str] = set()
    subs, failures, margins = [], [], []
    for leg in legs:
        leg_h = crew_service.leg_hours(leg.dep_time, leg.arr_time)
        for c in [c for c in ctx.crew if c.assigned_transport_id == leg.id]:
            m = crew_service.duty_margin(c, leg_h, delays[leg.id])
            if m >= 0 and c.qualification == qualification:
                margins.append(m)
                continue
            sub = crew_service.find_standby(standby, c.role, qualification, leg.origin, leg_h, delays[leg.id], used)
            why = "duty limit" if m < 0 else "qualification"
            if sub:
                used.add(sub.id)
                margins.append(crew_service.duty_margin(sub, leg_h, delays[leg.id]))
                subs.append({"transport_id": leg.id, "out_crew": c.id, "in_crew": sub.id,
                             "reason": f"{c.role} {c.id} would exceed {why} (margin {m}h)"})
            else:
                failures.append(f"{c.role} {c.id} on {leg.id}: {why} breach (margin {m}h), no standby at {leg.origin}")
    min_margin = min(margins) if margins else 99.0
    if failures:
        return _check("crew_duty", False, "; ".join(failures)), subs, min_margin
    detail = f"all crew within {ctx.crew[0].max_duty_hours if ctx.crew else ''}h duty limit" if not subs else \
        f"{len(subs)} standby substitution(s): " + "; ".join(f"{s['in_crew']} replaces {s['out_crew']} on {s['transport_id']}" for s in subs)
    return _check("crew_duty", True, detail), subs, min_margin


def _schedule_conflict(ctx: RecoveryContext, asset_id: str, legs: list[TransportV], delay: int) -> str | None:
    for t in ctx.transports.values():
        if t.assigned_asset_id != asset_id or t.status == "CANCELLED":
            continue
        for leg in legs:
            s, e = leg.dep_time + timedelta(minutes=delay), leg.arr_time + timedelta(minutes=delay)
            if eff_dep(t) < e and s < eff_arr(t):
                return t.id
    return None


def _asset_checks(ctx: RecoveryContext, spare: AssetV, legs: list[TransportV], required_family: str,
                  delay: int, need_seats: int, partial: bool, ferry: int | None = 0) -> list[Check]:
    conflict = _schedule_conflict(ctx, spare.id, legs, delay)
    available = spare.status == "AVAILABLE" and spare.id not in ctx.excluded_assets
    checks = [
        _check("asset", available and not conflict,
               f"{spare.id} status {spare.status}" + (" (excluded: faulted)" if spare.id in ctx.excluded_assets else "")
               + (f"; already assigned to {conflict}" if conflict else "")),
        _check("maintenance", spare.maintenance_status == "OK", f"{spare.id} maintenance {spare.maintenance_status}"),
        _check("compatibility", ctx.rules.compatible(spare.compatibility, required_family),
               f"{spare.id} {spare.asset_type} ({spare.compatibility}) vs required {required_family}"),
        _check("route", spare.location == legs[0].origin or bool(ferry),
               f"{spare.id} positioned at {spare.location}, first leg departs {legs[0].origin}"
               + (f"; ferry {ferry} min included" if ferry else "" if spare.location == legs[0].origin else "; no positioning route")),
    ]
    if partial:
        checks.append(_check("seats", 0 < spare.capacity < need_seats or spare.capacity >= need_seats,
                             f"{spare.id} carries {min(spare.capacity, need_seats)} of {need_seats}; overflow rebooked"))
    else:
        checks.append(_check("seats", spare.capacity >= need_seats, f"{spare.id} capacity {spare.capacity} vs {need_seats} booked passengers"))
    return checks


# ------------------------------------------------------------------ strategies
def _down_groups(ctx: RecoveryContext) -> dict[str, list[TransportV]]:
    groups: dict[str, list[TransportV]] = {}
    for tid, leg in ctx.legs.items():
        if leg.reason == "ASSET_UNAVAILABLE":
            groups.setdefault(leg.asset_id, []).append(ctx.transports[tid])
    for g in groups.values():
        g.sort(key=lambda t: t.dep_time)
    return groups


def _rest_outcomes(ctx: RecoveryContext, handled: set[str], disrupted: set[str], seat_pool: dict[str, int]):
    """Outcomes for affected legs not handled by the strategy: cancelled/down legs rebooked, delayed legs stay."""
    outs, moves = [], []
    to_move = []
    for tid, leg in ctx.legs.items():
        if tid in handled:
            continue
        if leg.reason in ("ASSET_UNAVAILABLE", "CANCELLED"):
            to_move += ctx.by_t.get(tid, [])
        else:
            outs += [_stay(ctx, b, leg.delay_min) for b in ctx.by_t.get(tid, [])]
    o2, m2 = allocate(ctx, to_move, disrupted, seat_pool)
    return outs + o2, moves + m2


def propagate_delays(legs: list[TransportV], first_delay: int, mode: str) -> dict[str, int]:
    """Delay knocks on through a rotation; ground time above the minimum turnaround absorbs it."""
    out, prev_delay, prev_arr = {}, first_delay, None
    for leg in legs:
        if prev_arr is None:
            d = first_delay
        else:
            slack = (leg.dep_time - prev_arr).total_seconds() / 60 - config.MIN_TURNAROUND_MIN[mode]
            d = max(leg.delay_minutes, int(prev_delay - max(0, slack)))
        out[leg.id] = max(0, d)
        prev_delay, prev_arr = out[leg.id], leg.arr_time
    return out


def ferry_minutes(ctx: RecoveryContext, frm: str, to: str) -> int | None:
    """Positioning time for a spare (shortest scheduled block time on that route); 0/None when co-located."""
    if frm == to:
        return 0
    blocks = [int((t.arr_time - t.dep_time).total_seconds() // 60) for t in ctx.transports.values()
              if t.origin == frm and t.destination == to]
    return min(blocks) if blocks else None


def _retime_candidate(ctx: RecoveryContext) -> PlanCandidate | None:
    """Operate a cancelled service later instead of cancelling (e.g. once fog clears)."""
    legs = sorted([ctx.transports[t] for t, l in ctx.legs.items() if l.reason == "CANCELLED"], key=lambda t: t.dep_time)
    if not legs:
        return None
    delay = config.REINSTATE_DELAY_MIN[ctx.mode]
    turn = timedelta(minutes=config.MIN_TURNAROUND_MIN[ctx.mode])
    problems, maint = [], []
    for leg in legs:
        a = ctx.assets.get(leg.assigned_asset_id)
        if not a or a.status != "AVAILABLE" or a.id in ctx.excluded_assets:
            problems.append(f"{leg.assigned_asset_id} unavailable")
            continue
        if a.maintenance_status != "OK":
            maint.append(f"{a.id} {a.maintenance_status}")
        s, e = leg.dep_time + timedelta(minutes=delay), leg.arr_time + timedelta(minutes=delay)
        for t in ctx.transports.values():
            if t.id != leg.id and t.assigned_asset_id == a.id and t.status != "CANCELLED" and eff_dep(t) < e + turn and s < eff_arr(t) + turn:
                problems.append(f"{a.id} would conflict with {t.id} at {eff_dep(t):%H:%M}")
    family = ctx.assets[legs[0].assigned_asset_id].compatibility if legs[0].assigned_asset_id in ctx.assets else ""
    delays = {l.id: delay for l in legs}
    crew_chk, subs, margin = _crew_check(ctx, legs, delays, family)
    disrupted = set(ctx.legs)
    seat_pool: dict[str, int] = {}
    outs = [_stay(ctx, b, delay) for l in legs for b in ctx.by_t.get(l.id, [])]
    o2, moves = _rest_outcomes(ctx, {l.id for l in legs}, disrupted, seat_pool)
    outs += o2
    checks = [
        _check("asset", not problems, "; ".join(problems) or f"original {'aircraft' if ctx.mode == 'AIR' else 'rake'} available for a +{delay} min departure"),
        _check("maintenance", not maint, "; ".join(maint) or "maintenance status OK"),
        crew_chk,
        _check("connection", True, f"{sum(o['missed_connection'] for o in outs)} connection(s) at risk"),
        _check("route", True, "original route, later slot"),
        _check("cost", True, "cost estimable (simulated)"),
    ]
    actions = {"asset_swaps": [], "crew_swaps": subs, "cancel_transports": [], "moves": moves, "bus": [],
               "reinstate": [{"transport_id": l.id, "new_delay": delay} for l in legs], "outcomes": outs}
    cand = _finish(ctx, "RETIME", checks, legs, actions, outs, 0.0, margin,
                   {"assets": sorted({l.assigned_asset_id for l in legs}), "seats": _seat_use(moves, ctx),
                    "crew": sorted({s["in_crew"] for s in subs})})
    cand.label = f"{ctx.rules.STRATEGY_LABELS['RETIME']} (+{delay} min)"
    cand.asset_availability = f"original asset {legs[0].assigned_asset_id}"
    return cand


def _spares(ctx: RecoveryContext) -> list[AssetV]:
    return sorted([a for a in ctx.assets.values() if a.mode == ctx.mode and a.kind == ctx.rules.ASSET_KIND and a.is_spare],
                  key=lambda a: a.id)


def _swap_candidates(ctx: RecoveryContext, partial: bool) -> list[PlanCandidate]:
    out = []
    disrupted = set(ctx.legs)
    groups = _down_groups(ctx)
    if ctx.mode == "AIR" or groups:
        if not groups:
            return out
        orig, legs = max(groups.items(), key=lambda kv: len(kv[1]))
        family = ctx.assets[orig].compatibility if orig in ctx.assets else ""
        need = max(sum(b.seat_count for b in ctx.by_t.get(l.id, [])) for l in legs)
    else:  # RAIL: relief rake for the most-loaded delayed train
        delayed = sorted([ctx.transports[t] for t, l in ctx.legs.items() if l.reason == "DELAYED"],
                         key=lambda t: -sum(b.seat_count for b in ctx.by_t.get(t.id, [])))
        if not delayed:
            return out
        orig, family = None, "RAKE"
    for spare in _spares(ctx):
        if ctx.mode == "RAIL" and not groups:
            legs = [next((t for t in delayed if t.origin == spare.location), delayed[0])]
            need = sum(b.seat_count for b in ctx.by_t.get(legs[0].id, []))
            orig = legs[0].assigned_asset_id
            delays = {legs[0].id: min(legs[0].delay_minutes, ctx.rules.SWAP_DELAY_MIN)}
        else:
            first = max(legs[0].delay_minutes, ctx.rules.SWAP_DELAY_MIN)
            ferry = ferry_minutes(ctx, spare.location, legs[0].origin)
            if ferry:   # spare must be positioned from its base before the first departure
                ready = ctx.clock + timedelta(minutes=ferry + ctx.rules.SWAP_DELAY_MIN)
                first = max(first, int((ready - legs[0].dep_time).total_seconds() // 60))
            delays = propagate_delays(legs, first, ctx.mode)
        new_delay = delays[legs[0].id]
        if partial and spare.capacity >= need:
            continue  # full-capacity spares are strategy ASSET_SWAP
        ferry = ferry_minutes(ctx, spare.location, legs[0].origin)
        checks = _asset_checks(ctx, spare, legs, family, max(delays.values()), need, partial, ferry)
        crew_chk, subs, margin = _crew_check(ctx, legs, delays, family)
        checks.append(crew_chk)
        seat_pool: dict[str, int] = {}
        outs, moves = [], []
        for l in legs:
            keep, overflow, used = [], [], 0
            for unit in _units(ctx, ctx.by_t.get(l.id, []), True):     # priority first; families stay together
                need_u = sum(b.seat_count for b in unit)
                if used + need_u <= spare.capacity:
                    keep += unit
                    used += need_u
                else:
                    overflow += unit
            for b in keep:   # connection protection: move only if delay would break the onward connection
                o = _stay(ctx, b, delays[l.id])
                if o["missed_connection"]:
                    o2, m2 = allocate(ctx, [b], disrupted, seat_pool, must_beat={b.id: datetime.max})
                    if o2[0]["status"] == "MOVE" and not o2[0]["missed_connection"]:
                        o, moves = o2[0], moves + m2
                    else:
                        o = _stay(ctx, b, delays[l.id])
                outs.append(o)
            o2, m2 = allocate(ctx, overflow, disrupted, seat_pool)
            outs += o2
            moves += m2
        o3, m3 = _rest_outcomes(ctx, {l.id for l in legs}, disrupted, seat_pool)
        outs += o3
        moves += m3
        checks.append(_check("connection", True, f"{sum(o['missed_connection'] for o in outs)} connection(s) at risk after recovery"))
        checks.append(_check("cost", True, "cost estimable (simulated)"))
        strategy = "PARTIAL" if partial else "ASSET_SWAP"
        actions = {"asset_swaps": [{"transport_id": l.id, "from_asset": l.assigned_asset_id, "to_asset": spare.id,
                                    "new_delay": delays[l.id]} for l in legs],
                   "crew_swaps": subs, "cancel_transports": [], "moves": moves, "bus": [], "outcomes": outs}
        if ferry:
            actions["ferry"] = {"asset_id": spare.id, "from": spare.location, "to": legs[0].origin, "minutes": ferry}
        cand = _finish(ctx, strategy, checks, legs, actions, outs,
                       config.COST_ASSET_SWAP[ctx.mode] + (ferry or 0) * config.COST_FERRY_PER_MIN[ctx.mode], margin,
                       {"assets": sorted({spare.id, orig} - {None}), "seats": _seat_use(moves, ctx),
                        "crew": sorted({s["in_crew"] for s in subs})})
        cand.label = f"{ctx.rules.STRATEGY_LABELS[strategy]} - {spare.id} ({spare.asset_type})"
        cand.asset_availability = f"{spare.id} {spare.status}/{spare.maintenance_status}"
        out.append(cand)
    return out


def _seat_use(moves: list[dict], ctx: RecoveryContext) -> dict[str, int]:
    use: dict[str, int] = {}
    for mv in moves:
        use[mv["to_transport_id"]] = use.get(mv["to_transport_id"], 0) + ctx.bookings[mv["booking_id"]].seat_count
    return use


def _rebook_candidate(ctx: RecoveryContext, with_bus: bool, partner_ok: bool = False) -> PlanCandidate:
    disrupted = set(ctx.legs)
    seat_pool: dict[str, int] = {}
    cancel = [t for t, l in ctx.legs.items() if l.reason in ("ASSET_UNAVAILABLE", "CANCELLED")]
    to_move = [b for t in cancel for b in ctx.by_t.get(t, [])]
    outs, moves = allocate(ctx, to_move, disrupted, seat_pool, partner_ok=partner_ok)
    delayed = [t for t, l in ctx.legs.items() if l.reason == "DELAYED"]
    beat = {}
    dl = []
    for t in delayed:
        for b in ctx.by_t.get(t, []):
            beat[b.id] = eff_arr(ctx.transports[t])
            dl.append(b)
    o2, m2 = allocate(ctx, dl, disrupted, seat_pool, must_beat=beat, partner_ok=partner_ok)
    outs += o2
    moves += m2
    bus = []
    if with_bus and ctx.rules.BUS_ALLOWED:
        for o in outs:
            if o["status"] == "STRANDED" or (o["status"] == "STAY" and o["delay_min"] > config.BUS_DELAY_MIN):
                o.update(status="BUS", to="BUS (simulated)", delay_min=config.BUS_DELAY_MIN)
                o["missed_connection"] = bool(ctx.bookings[o["booking_id"]].onward_booking_id) and o["missed_connection"]
                bus.append({"booking_id": o["booking_id"], "passenger_id": o["passenger_id"], "simulated": True})
    n_buses = math.ceil(len(bus) / config.BUS_CAPACITY) if bus else 0
    total = len(to_move) + len(dl)
    checks = [
        _check("asset", True, "all target services on available assets"),
        (_check("seats", total == 0 or len(moves) > 0 or bool(bus),
                f"{len(moves)} passenger(s) moved within seat availability on {len(_seat_use(moves, ctx))} service(s)"
                if moves or bus else "no alternative seats available") if to_move or not dl else
         _check("route", len(moves) > 0 or bool(bus), f"{len(moves)} passenger(s) moved to earlier-arriving services"
                if moves or bus else "no alternative service arrives earlier than the delayed one")),
        _check("crew_duty", True, "no crew duty changes (cancelled legs release crew)"),
        _check("connection", True, f"{sum(o['missed_connection'] for o in outs)} connection(s) at risk"),
        _check("route", True, "same origin/destination alternatives only"),
        _check("cost", True, "cost estimable (simulated)"),
    ]
    strategy = "PARTIAL" if with_bus else "INTERLINE" if partner_ok else "REBOOK"
    actions = {"asset_swaps": [], "crew_swaps": [], "cancel_transports": cancel, "moves": moves, "bus": bus,
               "buses": n_buses, "outcomes": outs}
    cand = _finish(ctx, strategy, checks, [ctx.transports[t] for t in ctx.legs], actions, outs, 0.0, 99.0,
                   {"assets": [], "seats": _seat_use(moves, ctx), "crew": []})
    cand.label = ctx.rules.STRATEGY_LABELS[strategy] + (f" ({n_buses} bus(es), simulated)" if n_buses else "")
    cand.asset_availability = ("no replacement aircraft needed" + ("; bus options simulated" if bus else "")
                               + (f"; {cand.metrics['partner_moves']} seat(s) on {config.PARTNER_AIRLINE}" if partner_ok else ""))
    return cand


# ------------------------------------------------------------------ wow factor 1: plan stress test (Monte Carlo)
def stress_test(ctx: RecoveryContext, c: PlanCandidate, runs: int = 0) -> dict:
    """Replay the plan against random follow-on failures (spare aircraft fault, knock-on delays, a partner or
    alternative flight cancelling, crew running out of duty time). Resilience = share of runs the plan survives."""
    import random
    import zlib
    runs = runs or config.STRESS_RUNS
    rng = random.Random(zlib.crc32(c.label.encode()) ^ config.SIM_SEED)
    outs = c.actions.get("outcomes", [])
    spare = next((s["to_asset"] for s in c.actions.get("asset_swaps", [])), None)
    retimed = bool(c.actions.get("reinstate"))
    used = sorted({o["to"] for o in outs if o["status"] == "MOVE" and o["to"] in ctx.transports})
    margin = c.dependencies.get("min_margin", 99.0)
    modes = {"Replacement aircraft fails": 0, "Alternative flight cancelled": 0, "Connections break after delay": 0, "Crew duty limit exceeded": 0}
    survived, extra_pax = 0, 0
    for _ in range(runs):
        hit = None
        if (spare or retimed) and rng.random() < config.STRESS_P_ASSET_FAIL:
            hit = "Replacement aircraft fails"
        cancelled = [t for t in used if rng.random() < config.STRESS_P_ALT_CANCEL]
        if not hit and cancelled:
            hit = "Alternative flight cancelled"
            extra_pax += sum(1 for o in outs if o["to"] in cancelled)
        delays = {t: rng.expovariate(1 / config.STRESS_MEAN_DELAY_MIN) if rng.random() < config.STRESS_P_DELAY else 0.0 for t in used}
        if not hit:
            broken = 0
            for o in outs:
                if o["status"] == "MOVE" and delays.get(o["to"], 0) > 0 and not o["missed_connection"]:
                    b = ctx.bookings.get(o["booking_id"])
                    if b and b.onward_booking_id and not _onward_ok(ctx, b, eff_arr(ctx.transports[o["to"]]) + timedelta(minutes=delays[o["to"]])):
                        broken += 1
            if broken:
                hit = "Connections break after delay"
        if not hit and (spare or retimed):
            knock = rng.expovariate(1 / config.STRESS_MEAN_DELAY_MIN) if rng.random() < config.STRESS_P_DELAY else 0.0
            if knock / 60 > margin:
                hit = "Crew duty limit exceeded"
        if hit:
            modes[hit] += 1
        else:
            survived += 1
    weakest = max(modes.items(), key=lambda kv: kv[1])
    return {"runs": runs, "survived": survived, "resilience": round(100 * survived / runs, 1),
            "failure_modes": {k: v for k, v in modes.items() if v}, "weakest_point": weakest[0] if weakest[1] else "none found",
            "pax_reexposed": extra_pax}


# ------------------------------------------------------------------ scoring / explanation
def score(ctx: RecoveryContext, m: dict, ref: dict, subs: int, swaps: int, low_margin: bool, bus: bool) -> tuple[float, dict]:
    impacted = max(1, m["impacted"])
    pi = 100 * (1 - (m["stranded"] + 0.5 * m["missed_connections"] + 0.5 * m.get("families_split", 0)) / impacted)
    dr = 100 * (ref["total_delay_min"] - m["total_delay_min"]) / max(1, ref["total_delay_min"])
    ce = 100 * (1 - m["cost"] / config.COST_WORST[ctx.mode])
    of = 100 - 15 * subs - 10 * min(swaps, 1) - min(30, 5 * (m["moved"] // 10)) - (20 if low_margin else 0) - (10 if bus else 0)
    parts = {k: round(max(0.0, min(100.0, v)), 1) for k, v in
             {"passenger_impact": pi, "delay_reduction": dr, "cost_efficiency": ce, "operational_feasibility": of}.items()}
    total = sum(parts[k] * w for k, w in config.SCORE_WEIGHTS.items())
    return round(total, 1), {**parts, "weights": config.SCORE_WEIGHTS, "normalisation": config.SCORE_NORMALISATION}


def confidence(ctx: RecoveryContext, m: dict, min_margin: float) -> float:
    w = config.CONFIDENCE_WEIGHTS
    evidence = ctx.disruption_confidence
    completeness = 1.0 if all(b.passenger_id in ctx.passengers for b in ctx.bookings.values()) else 0.8
    crew_norm = max(0.0, min(1.0, min_margin / (2 * config.CREW_LOW_MARGIN_H)))
    seat_norm = 1.0 if m["stranded"] == 0 else 0.6
    margin = min(crew_norm, seat_norm)
    return round(w["evidence_quality"] * evidence + w["data_completeness"] * completeness + w["validation_margin"] * margin, 3)


def _pros_cons(c: PlanCandidate, ref: dict, base: dict) -> tuple[list[str], list[str]]:
    m = c.metrics
    pros, cons = [], []
    if m["stranded"] == 0:
        pros.append("No passenger left stranded")
    else:
        cons.append(f"{m['stranded']} passenger(s) still without a confirmed option")
    if c.actions.get("asset_swaps"):
        pros.append("Keeps the original schedule and passengers together")
        cons.append(f"Adds {c.actions['asset_swaps'][0]['new_delay']} min delay and uses a spare asset")
    if c.actions.get("ferry"):
        f = c.actions["ferry"]
        cons.append(f"Spare must be ferried {f['from']}→{f['to']} ({f['minutes']} min)")
    if c.actions.get("reinstate"):
        pros.append("Operates the service instead of cancelling it")
        cons.append(f"Departs {c.actions['reinstate'][0]['new_delay']} min late")
    if m["moved"]:
        cons.append(f"{m['moved']} passenger(s) must change service")
    if m["missed_connections"] < base.get("missed_connections", 0):
        pros.append(f"{base['missed_connections'] - m['missed_connections']} fewer missed connections than naive baseline")
    if m["missed_connections"]:
        cons.append(f"{m['missed_connections']} connection(s) still at risk")
    if c.crew_feasibility.startswith("1") or "substitution" in c.crew_feasibility:
        cons.append("Requires standby crew substitution")
    if c.actions.get("bus"):
        cons.append("Relies on simulated bus bridge")
    if m.get("partner_moves"):
        cons.append(f"{m['partner_moves']} passenger(s) on {config.PARTNER_AIRLINE} (higher cost)")
    if m.get("priority_total"):
        if m["priority_protected"] == m["priority_total"]:
            pros.append(f"All {m['priority_total']} priority passengers (disability, medical, seniors, VIP) accommodated first")
        else:
            cons.append(f"{m['priority_total'] - m['priority_protected']} priority passenger(s) still unplaced")
    if m.get("families_split", 0) < base.get("families_split", 0):
        pros.append(f"Keeps {base['families_split'] - m['families_split']} more families together than the naive baseline")
    elif m.get("families_split"):
        cons.append(f"{m['families_split']} family/families cannot travel together")
    if m["cost"] < base.get("cost", 1e12):
        pros.append(f"Cost {int(base['cost'] - m['cost'])} lower than naive baseline")
    return pros, cons


def _finish(ctx: RecoveryContext, strategy: str, checks: list[Check], legs: list[TransportV], actions: dict,
            outs: list[dict], extra_cost: float, min_margin: float, deps: dict) -> PlanCandidate:
    m = metrics(ctx, outs, extra_cost)
    failed = [c.constraint for c in checks if not c.passed]
    crew = next((c for c in checks if c.constraint == "crew_duty"), None)
    return PlanCandidate(
        strategy=strategy, label=ctx.rules.STRATEGY_LABELS[strategy], valid=not failed, checks=checks,
        failed_constraints=failed, affected_transport_ids=[l.id for l in legs], actions=actions, metrics=m,
        passengers_recovered=m["recovered"], cost=m["cost"], crew_feasibility=crew.detail if crew else "",
        dependencies={**deps, "transports": sorted(ctx.legs), "min_margin": min_margin})


def explain(c: PlanCandidate, ref: dict, base: dict) -> PlanCandidate:
    c.advantages, c.disadvantages = _pros_cons(c, ref, base)
    m = c.metrics
    res = c.score_breakdown.get("resilience", {})
    fallback = (f"{c.label} gets {m['recovered']} of {m['impacted']} passengers moving, with {m['total_delay_min']:,} passenger-minutes "
                f"of delay in total and {m['missed_connections']} connection(s) at risk, at a cost of about {m['cost']:,.0f}. "
                + (f"In the stress test it survived {res['survived']} of {res['runs']} follow-on failures (weakest point: {res['weakest_point'].lower()}). "
                   if res else "")
                + f"Crew: {c.crew_feasibility}.")
    facts = {"label": c.label, "metrics": m, "score": c.score, "confidence": c.confidence, "breakdown": c.score_breakdown,
             "crew": c.crew_feasibility, "advantages": c.advantages, "disadvantages": c.disadvantages, "baseline": base}
    c.explanation, src = llm_client.generate(facts, "Explain the trade-offs of this recovery plan for an ops controller.", fallback)
    c.score_breakdown["explanation_source"] = src
    return c


def generate_plans(ctx: RecoveryContext, explain_valid: bool = True) -> RecoveryOutput:
    ref = unrecovered_reference(ctx)
    base = naive_baseline(ctx)
    cands = _swap_candidates(ctx, partial=False)
    own = _rebook_candidate(ctx, with_bus=False)
    cands.append(own)
    inter = _rebook_candidate(ctx, with_bus=False, partner_ok=True)
    if inter.metrics.get("partner_moves"):      # only a distinct option when it actually uses partner seats
        cands.append(inter)
    if ctx.mode == "AIR":
        cands += _swap_candidates(ctx, partial=True)
    else:
        bus_plan = _rebook_candidate(ctx, with_bus=True)
        if bus_plan.actions.get("bus"):   # identical to plain rebooking when nobody needs the bus
            cands.append(bus_plan)
    retime = _retime_candidate(ctx)
    if retime:
        cands.append(retime)
    for c in cands:
        c.delay_reduction_min = int(ref["total_delay_min"] - c.metrics["total_delay_min"])
        if not c.valid:
            continue
        mm = c.dependencies.get("min_margin", 99.0)
        c.score, c.score_breakdown = score(ctx, c.metrics, ref, len(c.actions["crew_swaps"]), len(c.actions["asset_swaps"]),
                                           mm < config.CREW_LOW_MARGIN_H, bool(c.actions.get("bus")))
        c.confidence = confidence(ctx, c.metrics, mm)
        c.score_breakdown["resilience"] = stress_test(ctx, c)
        if explain_valid:
            explain(c, ref, base)
    valid = [c for c in cands if c.valid]
    note = ""
    if len(valid) < config.MIN_PLANS:
        reasons = "; ".join(f"{c.label}: failed {', '.join(c.failed_constraints)}" for c in cands if not c.valid)
        note = (f"Only {len(valid)} feasible plan(s) after validation" + (f" - {reasons}" if reasons else "")
                + ". You can still approve one of them or use an override.")
    cands.sort(key=lambda c: (not c.valid, -c.score))
    return RecoveryOutput(candidates=cands, baseline={**base, "unrecovered_reference": ref}, note=note)


def naive_baseline(ctx: RecoveryContext) -> dict:
    """First-available rebooking, no priority / connection / crew awareness; delayed legs untouched."""
    disrupted = set(ctx.legs)
    to_move, outs = [], []
    for tid, leg in ctx.legs.items():
        if leg.reason in ("ASSET_UNAVAILABLE", "CANCELLED"):
            to_move += ctx.by_t.get(tid, [])
        else:
            outs += [_stay(ctx, b, leg.delay_min) for b in ctx.by_t.get(tid, [])]
    o2, _ = allocate(ctx, to_move, disrupted, {}, aware=False)
    m = metrics(ctx, outs + o2)
    m["label"] = "Naive baseline (first-available rebooking)"
    return m
