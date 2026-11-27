"""Deterministic seed (SIM_SEED) + seed validation script.

Run:  python -m backend.database.seed      (reseeds and validates)
"""
import random
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import config
from . import mock_data as md
from .database import Base, SessionLocal, engine
from .models import (Asset, AuditLog, Booking, Crew, DailyRecord, Passenger, Transport, User)

NOW = config.SIM_NOW
T = lambda h, m=0: NOW.replace(hour=h, minute=m)  # noqa: E731

AIR_CAP = {"A321": 32, "A320": 26, "ATR72": 16}
AIR_FAMILY = {"A321": "A320FAM", "A320": "A320FAM", "ATR72": "ATRFAM"}
TURNAROUND = timedelta(minutes=60)
RAIL_TURNAROUND = timedelta(minutes=90)


def _aircraft() -> list[Asset]:
    spec = ([(f"AC{n}", "A321") for n in range(101, 107)] + [(f"AC{n}", "A320") for n in range(107, 117)] +
            [(f"AC{n}", "ATR72") for n in range(117, 121)] +
            [("AC121", "A320"), ("AC122", "A321"), ("AC123", "A321"), ("AC124", "ATR72")])
    out = []
    for aid, typ in spec:
        spare = aid in ("AC121", "AC122", "AC123", "AC124")
        out.append(Asset(id=aid, mode="AIR", kind="AIRCRAFT", asset_type=typ, compatibility=AIR_FAMILY[typ],
                         capacity=AIR_CAP[typ], location=config.HUB_AIR, status="AVAILABLE",
                         maintenance_status="INSPECTION_DUE" if aid == "AC122" else "OK",
                         available_from=NOW, is_spare=spare))
    return out


def _rail_assets() -> list[Asset]:
    out = []
    for i, n in enumerate(range(201, 215)):
        typ = "RAKE-A" if i % 2 == 0 else "RAKE-B"
        aid = f"RK{n}"
        out.append(Asset(id=aid, mode="RAIL", kind="RAKE", asset_type=typ, compatibility="RAKE",
                         capacity=30 if typ == "RAKE-A" else 24, location=config.HUB_RAIL, status="AVAILABLE",
                         maintenance_status="INSPECTION_DUE" if aid == "RK214" else "OK",
                         available_from=NOW, is_spare=n >= 212))
    for n, corr in [(301, "MAS-SBC"), (302, "MAS-CBE"), (303, "MAS-MDU")]:
        out.append(Asset(id=f"SG{n}", mode="RAIL", kind="SIGNAL", asset_type="SIGNAL", compatibility="SIGNAL",
                         capacity=0, location=corr, status="AVAILABLE", maintenance_status="OK",
                         available_from=NOW, is_spare=False))
    return out


class _Scheduler:
    """Greedy rotation builder: each pair = hub->spoke + spoke->hub on one asset."""

    def __init__(self, assets, mode, prefix, turnaround):
        self.free_at = {a.id: NOW for a in assets if not a.is_spare and a.kind != "SIGNAL"}
        self.assets = {a.id: a for a in assets}
        self.mode, self.prefix, self.turn = mode, prefix, turnaround
        self.transports: list[Transport] = []
        self.counter = 101

    def _next_id(self):
        tid = f"{self.prefix}{self.counter}"
        self.counter += 1
        return tid

    def add_pair(self, hub, spoke, minutes, dep, asset_id, corridor=None):
        a = self.assets[asset_id]
        out_arr = dep + timedelta(minutes=minutes)
        back_dep = out_arr + self.turn
        back_arr = back_dep + timedelta(minutes=minutes)
        for o, d, s, e in [(hub, spoke, dep, out_arr), (spoke, hub, back_dep, back_arr)]:
            tid = self._next_id()
            self.transports.append(Transport(id=tid, mode=self.mode, code=tid, origin=o, destination=d,
                                             dep_time=s, arr_time=e, capacity=a.capacity,
                                             seats_available=a.capacity, status="SCHEDULED", delay_minutes=0,
                                             assigned_asset_id=a.id, corridor=corridor, version=1))
        self.free_at[asset_id] = back_arr + self.turn

    def try_pair(self, rng, hub, spoke, minutes, dep, allowed, corridor=None, last_dep=None):
        for shift in range(0, 10):
            d = dep + timedelta(minutes=30 * shift)
            if last_dep and d > last_dep:
                return False
            cands = [aid for aid, f in self.free_at.items() if f <= d and allowed(self.assets[aid])]
            if cands:
                self.add_pair(hub, spoke, minutes, d, rng.choice(sorted(cands)), corridor)
                return True
        return False


def _build_air(rng, aircraft) -> list[Transport]:
    s = _Scheduler(aircraft, "AIR", "FL", TURNAROUND)
    # Demo rotation for AC101: FL101 MAA-BLR 08:10, FL102 back; FL103/FL104 MAA-DEL.
    s.add_pair("MAA", "BLR", 70, T(8, 10), "AC101")
    s.add_pair("MAA", "DEL", 175, T(13, 0), "AC101")
    s.free_at["AC101"] = T(23, 59)
    a320 = lambda a: a.compatibility == "A320FAM"  # noqa: E731
    anyfam = lambda a: True  # noqa: E731
    # Extra MAA-BLR pairs so alternatives with seats exist.
    for h, m in [(7, 0), (9, 40), (11, 30), (13, 15), (15, 0), (17, 30)]:
        s.try_pair(rng, "MAA", "BLR", 70, T(h, m), anyfam)
    routes = list(md.AIR_ROUTE_WEIGHTS.keys())
    weights = list(md.AIR_ROUTE_WEIGHTS.values())
    guard = 0
    while len(s.transports) < 68 and guard < 500:
        guard += 1
        spoke = rng.choices(routes, weights)[0]
        minutes, short = md.AIR_ROUTES[spoke]
        dep = T(6, 30) + timedelta(minutes=15 * rng.randint(0, 50))
        s.try_pair(rng, "MAA", spoke, minutes, dep, anyfam if short else a320, last_dep=T(19, 30))
    # Two jets night-stopped at outstations fly in to the hub in the morning (gives outstation scenarios their own aircraft).
    for spoke, h, m in (("BOM", 9, 0), ("CCU", 9, 50)):
        _night_stop(s, spoke, T(h, m))
    return s.transports


def _night_stop(s: "_Scheduler", spoke: str, dep) -> None:
    minutes = md.AIR_ROUTES[spoke][0]
    arr = dep + timedelta(minutes=minutes)
    used = {t.assigned_asset_id for t in s.transports if t.origin == spoke and t.destination == "MAA" and t.dep_time == dep}
    for aid in sorted(s.assets):
        a = s.assets[aid]
        if a.is_spare or a.kind != "AIRCRAFT" or a.compatibility != "A320FAM" or aid == "AC101" or aid in used:
            continue
        legs = [t for t in s.transports if t.assigned_asset_id == aid]
        if legs and min(t.dep_time for t in legs) >= arr + TURNAROUND and not any(t.origin == spoke and t.destination == "MAA" for t in legs):
            tid = s._next_id()
            s.transports.append(Transport(id=tid, mode="AIR", code=tid, origin=spoke, destination="MAA", dep_time=dep, arr_time=arr,
                                          capacity=a.capacity, seats_available=a.capacity, status="SCHEDULED", delay_minutes=0,
                                          assigned_asset_id=aid, version=1))
            return


def _build_rail(rng, rail_assets) -> list[Transport]:
    s = _Scheduler(rail_assets, "RAIL", "TR", RAIL_TURNAROUND)
    rake = lambda a: a.kind == "RAKE"  # noqa: E731
    for h, m in [(7, 0), (8, 30), (10, 0), (14, 0)]:
        s.try_pair(rng, "MAS", "SBC", 240, T(h, m), rake, corridor="MAS-SBC")
    routes = list(md.RAIL_ROUTE_WEIGHTS.keys())
    weights = list(md.RAIL_ROUTE_WEIGHTS.values())
    guard = 0
    while len(s.transports) < 30 and guard < 500:
        guard += 1
        dest = rng.choices(routes, weights)[0]
        minutes, corr = md.RAIL_ROUTES[dest]
        dep = T(6, 0) + timedelta(minutes=30 * rng.randint(0, 32))
        s.try_pair(rng, "MAS", dest, minutes, dep, rake, corridor=corr, last_dep=T(22, 0))
    return s.transports


def _crew(rng, transports, assets) -> list[Crew]:
    crew, n = [], 1
    amap = {a.id: a for a in assets}

    def mk(mode, role, qual, base, tid, duty_before, start):
        nonlocal n
        c = Crew(id=f"CR{n:03d}", name=f"{rng.choice(md.FIRST)} {rng.choice(md.LAST)}", mode=mode, role=role,
                 qualification=qual, base=base, assigned_transport_id=tid, duty_hours_before=round(duty_before, 2),
                 duty_start=start, max_duty_hours=config.MAX_DUTY_HOURS[mode],
                 min_rest_hours=config.MIN_REST_HOURS[mode], available=True)
        n += 1
        crew.append(c)
        return c

    tight_ids = {t.id for t in rng.sample([t for t in transports if t.mode == "AIR" and t.id not in ("FL101", "FL102", "FL103", "FL104")], 5)}
    for t in transports:
        leg_h = (t.arr_time - t.dep_time).total_seconds() / 3600
        cap = config.MAX_DUTY_HOURS[t.mode] - config.CREW_REPORT_BUFFER_H - leg_h
        roles = ["CAPTAIN", "FIRST_OFFICER"] if t.mode == "AIR" else ["LOCO_PILOT", "ASST_LOCO_PILOT"]
        qual = amap[t.assigned_asset_id].compatibility
        for role in roles:
            if t.id == "FL101" and role == "CAPTAIN":
                before = cap - 0.3              # demo: tight duty -> any delay > 18 min violates
            elif t.id in tight_ids and role == "CAPTAIN":
                before = cap - rng.uniform(0.2, 0.6)
            else:
                before = rng.uniform(0, max(0.0, min(5.0, cap - 1.0)))
            mk(t.mode, role, qual, t.origin, t.id, max(0.0, before), t.dep_time - timedelta(hours=before))
    for qual, k in [("A320FAM", 6), ("ATRFAM", 2)]:
        for _ in range(k):
            for role in ["CAPTAIN", "FIRST_OFFICER"]:
                mk("AIR", role, qual, config.HUB_AIR, None, rng.uniform(0, 1.5), NOW)
    return crew


def _bookings(rng, transports, mode, hub, start_pid, start_bid):
    """Connection pairs first (inbound->hub->outbound), then single-leg passengers."""
    mct = config.MIN_CONNECTION_MIN[mode]
    seats = {t.id: t.capacity for t in transports}
    target = {}
    for t in transports:
        lf = 0.94 if t.id == "FL101" else rng.uniform(0.3, 0.64)
        if t.mode == "AIR" and "BLR" in (t.origin, t.destination) and t.id not in ("FL101", "FL102"):
            lf = rng.uniform(0.82, 0.95)     # busy trunk route: few spare seats, so rebooking competes for them
        target[t.id] = max(1, int(round(t.capacity * lf)))
    load = defaultdict(int)
    passengers, bookings = [], []
    pid, bid = start_pid, start_bid

    def new_pax(surname=None):
        nonlocal pid
        p = Passenger(id=f"P{pid:04d}", name=f"{rng.choice(md.FIRST)} {surname or rng.choice(md.LAST)}",
                      email=f"pax{pid:04d}@example.sim", phone=f"+91-90000{pid:05d}",
                      priority=rng.choice(md.PRIORITY_POOL), language=rng.choice(md.LANGS))
        pid += 1
        passengers.append(p)
        return p

    def new_bk(p, t, onward=None, group=None):
        nonlocal bid
        b = Booking(id=f"BK{bid:05d}", passenger_id=p.id, transport_id=t.id, seat_count=1, status="CONFIRMED",
                    onward_booking_id=onward, group_id=group, updated_at=NOW)
        bid += 1
        bookings.append(b)
        load[t.id] += 1
        return b

    inbound = [t for t in transports if t.destination == hub]
    outbound = [t for t in transports if t.origin == hub]
    for t in inbound:
        n_conn = int(target[t.id] * (0.3 if t.id == "FL102" else 0.2))
        for _ in range(n_conn):
            tight = rng.random() < 0.6
            lo = t.arr_time + timedelta(minutes=mct + (5 if tight else 60))
            hi = t.arr_time + timedelta(minutes=mct + (40 if tight else 180))
            cands = [o for o in outbound if lo <= o.dep_time <= hi and o.destination != t.origin
                     and load[o.id] < target[o.id]]
            if not cands or load[t.id] >= target[t.id]:
                break
            o = rng.choice(cands)
            p = new_pax()
            b2 = new_bk(p, o)
            new_bk(p, t, onward=b2.id)
    gid = 1
    for t in transports:
        while load[t.id] < target[t.id]:
            room = target[t.id] - load[t.id]
            if room >= 2 and rng.random() < config.FAMILY_SHARE:     # family travelling together
                size, surname = rng.randint(2, min(4, room)), rng.choice(md.LAST)
                g = f"G{gid:04d}"
                gid += 1
                for _ in range(size):
                    new_bk(new_pax(surname), t, group=g)
            else:
                new_bk(new_pax(), t)
    for t in transports:
        t.seats_available = seats[t.id] - load[t.id]
    return passengers, bookings, pid, bid


def _partner_flights(rng) -> list[Transport]:
    """Interline partner capacity (seats only; operated by another airline)."""
    out, n = [], 1
    for spoke, (minutes, _) in md.AIR_ROUTES.items():
        for o, d in (("MAA", spoke), (spoke, "MAA")):
            for _ in range(2):
                dep = T(7, 0) + timedelta(minutes=30 * rng.randint(0, 26))
                out.append(Transport(id=f"PX{n:03d}", mode="AIR", code=f"SL{400 + n}", origin=o, destination=d, dep_time=dep,
                                     arr_time=dep + timedelta(minutes=minutes + 10), capacity=40, seats_available=rng.randint(4, 12),
                                     status="SCHEDULED", delay_minutes=0, assigned_asset_id=None, operator=config.PARTNER_AIRLINE))
                n += 1
    return out


def _users(db: Session) -> None:
    from ..services.auth_service import hash_password
    for username, name, role, pw in config.STAFF_ACCOUNTS:
        db.add(User(username=username, display_name=name, role=role, password_hash=hash_password(pw), language="EN", created_at=NOW))


def _daily_history(db: Session, rng, flights) -> None:
    """Daily records store: 14 past operating days (history) + today (updated live)."""
    for back in range(14, 0, -1):
        day = (NOW - timedelta(days=back)).strftime("%Y-%m-%d")
        dis = rng.choice([0, 1, 1, 2, 2, 3, 4])
        db.add(DailyRecord(day=day, flights=len(flights), on_time_pct=round(rng.uniform(78, 95), 1), disruptions=dis,
                           passengers_affected=dis * rng.randint(18, 70), plans_approved=dis, weather_alerts=rng.choice([0, 0, 1, 2, 3]),
                           feed_readings=rng.randint(4500, 6500), avg_delay_min=round(rng.uniform(6, 24), 1)))
    db.add(DailyRecord(day=NOW.strftime("%Y-%m-%d"), flights=len(flights), on_time_pct=100.0))


def reset_and_seed(db: Session) -> dict:
    """Drop everything and seed deterministically from SIM_SEED."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    rng = random.Random(config.SIM_SEED)
    assets = _aircraft()
    flights = _build_air(rng, assets)
    crew = _crew(rng, flights, assets)
    pa, ba, _, _ = _bookings(rng, flights, "AIR", config.HUB_AIR, 1, 1)
    partners = _partner_flights(random.Random(config.SIM_SEED + 1))
    db.add_all(assets)
    db.flush()
    db.add_all(flights + partners)
    db.flush()
    db.add_all(crew + pa)
    db.flush()
    db.add_all(ba)
    _users(db)
    _daily_history(db, random.Random(config.SIM_SEED + 7), flights)
    db.add(AuditLog(ts=NOW, actor="system", action="DEMO_RESET", entity_type="system", entity_id="seed",
                    details={"sim_seed": config.SIM_SEED}))
    db.commit()
    return summary(db)


def summary(db: Session) -> dict:
    count = lambda m, *w: len(db.scalars(select(m).where(*w)).all()) if w else len(db.scalars(select(m)).all())  # noqa: E731
    return {
        "flights": count(Transport, Transport.operator == config.OWN_AIRLINE),
        "partner_flights": count(Transport, Transport.operator != config.OWN_AIRLINE),
        "passengers": count(Passenger), "bookings": count(Booking), "crew": count(Crew),
        "families": len({b.group_id for b in db.scalars(select(Booking)) if b.group_id}),
        "aircraft": count(Asset, Asset.kind == "AIRCRAFT"), "airports": len(md.AIRPORTS),
    }


def validate_seed(db: Session) -> list[str]:
    """Return a list of integrity errors (empty == valid)."""
    errors: list[str] = []
    transports = {t.id: t for t in db.scalars(select(Transport)) if t.operator == config.OWN_AIRLINE}
    passengers = {p.id for p in db.scalars(select(Passenger))}
    assets = {a.id: a for a in db.scalars(select(Asset))}
    bookings = list(db.scalars(select(Booking)))
    bmap = {b.id: b for b in bookings}
    crew_by_t = defaultdict(list)
    for c in db.scalars(select(Crew)):
        if c.assigned_transport_id:
            crew_by_t[c.assigned_transport_id].append(c)
    active = [b for b in bookings if b.status in ("CONFIRMED", "REBOOKED")]
    load = defaultdict(int)
    by_pax = defaultdict(list)
    for b in bookings:
        if b.passenger_id not in passengers:
            errors.append(f"{b.id}: unknown passenger {b.passenger_id}")
        if b.transport_id not in transports:
            errors.append(f"{b.id}: unknown transport {b.transport_id}")
    for b in active:
        load[b.transport_id] += b.seat_count
        by_pax[b.passenger_id].append(transports[b.transport_id])
    for tid, t in transports.items():
        if not t.assigned_asset_id or t.assigned_asset_id not in assets:
            errors.append(f"{tid}: no valid asset")
        if not crew_by_t.get(tid):
            errors.append(f"{tid}: no crew")
        if load[tid] > t.capacity:
            errors.append(f"{tid}: overbooked {load[tid]}/{t.capacity}")
        if t.seats_available != t.capacity - load[tid]:
            errors.append(f"{tid}: seats_available mismatch")
    for pax, legs in by_pax.items():
        legs = sorted(legs, key=lambda x: x.dep_time)
        for a, b in zip(legs, legs[1:]):
            if b.dep_time < a.arr_time:
                errors.append(f"{pax}: overlapping bookings {a.id}/{b.id}")
    for b in active:
        if b.onward_booking_id:
            o = bmap.get(b.onward_booking_id)
            if not o:
                errors.append(f"{b.id}: onward booking missing")
                continue
            t1, t2 = transports[b.transport_id], transports[o.transport_id]
            if t1.destination != t2.origin or t2.dep_time < t1.arr_time:
                errors.append(f"{b.id}: invalid onward leg")
    # asset double-scheduling
    by_asset = defaultdict(list)
    for t in transports.values():
        by_asset[t.assigned_asset_id].append(t)
    for aid, legs in by_asset.items():
        legs = sorted(legs, key=lambda x: x.dep_time)
        for a, b in zip(legs, legs[1:]):
            if b.dep_time < a.arr_time:
                errors.append(f"{aid}: overlapping legs {a.id}/{b.id}")
    return errors


if __name__ == "__main__":
    with SessionLocal() as s:
        print(reset_and_seed(s))
        errs = validate_seed(s)
        print("SEED VALID" if not errs else f"SEED INVALID ({len(errs)}):\n" + "\n".join(errs[:30]))
        raise SystemExit(1 if errs else 0)



