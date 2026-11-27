"""AIR-RESCUE AI - end-to-end behaviour of the final platform."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from backend import config
from backend.agents import disruption_agent, impact_agent, maintenance_agent
from backend.agents.schemas import Event, SensorReading
from backend.database.models import Asset, Booking, Notification, Passenger, PassengerOffer, Transport, WorkOrder
from backend.database.seed import reset_and_seed, summary, validate_seed
from backend.orchestrator import live
from backend.services import asset_service, booking_service

from .conftest import passenger_headers, start

T0 = datetime(2026, 3, 15, 7, 30)
KEYS = ["maa-storm", "hyd-fault", "bird-strike", "atr-avionics", "fog-del"]


# ---------------------------------------------------------------- data
def test_seed_valid_air_only_with_families(db):
    assert validate_seed(db) == []
    s = summary(db)
    assert s["flights"] == 70 and s["partner_flights"] > 0 and s["families"] > 20
    assert 1000 <= s["passengers"] <= 1500 and 1000 <= s["bookings"] <= 1500 and 150 <= s["crew"] <= 250
    assert db.scalars(select(Transport).where(Transport.mode == "RAIL")).first() is None


def test_seed_deterministic(db):
    a = [(b.id, b.passenger_id, b.transport_id, b.group_id) for b in db.scalars(select(Booking).order_by(Booking.id))]
    reset_and_seed(db)
    assert a == [(b.id, b.passenger_id, b.transport_id, b.group_id) for b in db.scalars(select(Booking).order_by(Booking.id))]


# ---------------------------------------------------------------- auth & roles
def test_auth_required_and_roles(raw, db, admin_headers):
    assert raw.get("/disruptions").status_code == 401
    assert raw.post("/auth/login", json={"username": "controller", "password": "nope"}).status_code == 401
    ctrl = raw.post("/auth/login", json={"username": "controller", "password": "control123"}).json()
    h = {"Authorization": f"Bearer {ctrl['token']}"}
    assert raw.get("/disruptions", headers=h).status_code == 200
    assert raw.get("/admin/users", headers=h).status_code == 403          # controller is not admin
    assert raw.get("/admin/users", headers=admin_headers).status_code == 200
    ph = passenger_headers(raw, db, "P0001")
    assert raw.get("/me/trips", headers=ph).status_code == 200
    assert raw.get("/disruptions", headers=ph).status_code == 403          # passengers can't see ops data
    assert raw.get("/passengers/P0002/bookings", headers=ph).status_code == 403   # nor other passengers
    assert raw.post("/auth/login", json={"passenger_id": "P0001", "surname": "wrong"}).status_code == 401


def test_admin_creates_staff_user(raw, admin_headers):
    r = raw.post("/admin/users", headers=admin_headers, json={"username": "ops3", "display_name": "Ops Three", "role": "controller", "password": "secret99"})
    assert r.status_code == 200
    assert raw.post("/auth/login", json={"username": "ops3", "password": "secret99"}).json()["role"] == "controller"


# ---------------------------------------------------------------- detection (pure)
def _w(rain=32.0):
    return Event(source="weather", mode="AIR", location="MAA", ts=T0, data={"rainfall_mm_h": rain, "wind_gust_kmh": 20, "visibility_km": 8})


def test_detection_potential_confirmed_and_spikes():
    assert disruption_agent.detect([_w()]).results[0].status == "POTENTIAL_DISRUPTION"
    assert disruption_agent.detect([_w(1.0)]).results == []
    spike = Event(source="sensor", mode="AIR", location="MAA", ts=T0,
                  data={"asset_id": "AC101", "metric": "engine_vibration", "readings": [3.0, 9.9, 3.1], "threshold": 7.0})
    assert disruption_agent.detect([spike]).results == []
    assert not maintenance_agent.assess(SensorReading(asset_id="AC101", mode="AIR", metric="engine_vibration", readings=[3.0, 9.9, 3.1])).persistent
    events = [_w(), Event(source="flight_feed", mode="AIR", location="MAA", ts=T0, data={"transport_id": "FL101", "status": "DELAYED", "delay_minutes": 45}),
              Event(source="sensor", mode="AIR", location="MAA", ts=T0, data={"asset_id": "AC101", "metric": "engine_vibration", "readings": [7.8, 8.4, 9.1], "threshold": 7.0})]
    r = disruption_agent.detect(events).results
    assert len(r) == 1 and r[0].status == "CONFIRMED_DISRUPTION" and len(r[0].evidence) == 3


def test_connection_math():
    arr = datetime(2026, 3, 15, 10, 0)
    assert impact_agent.connection_missed(arr, arr + timedelta(minutes=44), 45)
    assert not impact_agent.connection_missed(arr, arr + timedelta(minutes=45), 45)


# ---------------------------------------------------------------- scenarios & recovery agent
@pytest.mark.parametrize("key", KEYS)
def test_every_scenario_gives_three_plans_with_stress_test(client, key):
    did, view = start(client, key)
    valid = [p for p in view["plans"] if p["valid"]]
    assert len(valid) >= 3, [(p["label"], p["validation_report"]["failed"]) for p in view["plans"]]
    assert sum(p["recommended"] for p in valid) == 1
    for p in valid:
        assert 0 <= p["score"] <= 100 and 0 <= p["confidence"] <= 1 and p["explanation"] and p["advantages"] is not None
        res = p["score_breakdown"]["resilience"]
        assert 0 <= res["resilience"] <= 100 and res["runs"] == config.STRESS_RUNS
    assert view["comparison"] and view["disruption"]["title"]
    rip = client.get(f"/disruptions/{did}/ripple").json()
    assert rip["available"] and rip["rings"][1]["items"] and rip["containment"]["with_plan"] is not None
    listed = {s["key"]: s for s in client.get("/scenarios").json()}
    assert listed[key]["state"] == "active"


def test_maa_storm_rejections_and_priority(client):
    _, view = start(client, "maa-storm")
    failed = {c for p in view["plans"] if not p["valid"] for c in p["validation_report"]["failed"]}
    assert {"seats", "maintenance", "compatibility"} <= failed
    rec = next(p for p in view["plans"] if p["recommended"])
    m = rec["metrics"]
    assert m["priority_protected"] == m["priority_total"]
    cmp = view["comparison"]
    assert cmp["total_delay_min"]["ai"] < cmp["total_delay_min"]["baseline"]


def test_families_kept_together(client, db):
    _, view = start(client, "maa-storm")
    for p in view["plans"]:
        if p["valid"]:
            assert p["metrics"]["families_split"] <= view["baseline"]["families_split"]


def test_weights_sum_to_one():
    assert abs(sum(config.SCORE_WEIGHTS.values()) - 1.0) < 1e-9


# ---------------------------------------------------------------- approval = execution, offers, no replan
def test_approve_executes_and_creates_offers(client, db):
    did, view = start(client, "maa-storm")
    rec = next(p for p in view["plans"] if p["recommended"])
    r = client.post(f"/recovery/approve/{rec['id']}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["plan"]["status"] == "EXECUTED" and body["offers_created"] > 0 and body["notifications_sent"] > 0
    d = client.get(f"/disruptions/{did}").json()
    assert d["status"] == "RESOLVED" and d["workflow"]["offers"]["pending"] > 0
    # once approved: no replanning, no second approval
    assert client.post(f"/workflow/replan/{did}").json()["code"] == "ALREADY_RECOVERED"
    other = next(p for p in view["plans"] if p["valid"] and p["id"] != rec["id"])
    assert client.post(f"/recovery/approve/{other['id']}").status_code == 409
    acts = {a["action"] for a in client.get("/audit").json()}
    assert {"PLAN_APPROVED", "PLAN_EXECUTED", "PASSENGER_OFFERS_CREATED", "NOTIFICATIONS_SENT", "DISRUPTION_RESOLVED", "WORK_ORDER_CREATED"} <= acts


def test_cascading_issue_is_a_new_disruption(client):
    did, view = start(client, "maa-storm")
    swap = next(p for p in view["plans"] if p["valid"] and p["strategy"] == "ASSET_SWAP")
    spare = swap["actions_summary"]["asset_swaps"][0]["to_asset"]
    assert client.post(f"/recovery/approve/{swap['id']}").status_code == 200
    r = client.post("/assets/simulate", json={"asset_id": spare}).json()
    new = [d for d in r["disruptions"] if d["id"] != did]
    assert new and new[0]["parent_id"] == did and "Cascading" in new[0]["title"]
    old = client.get(f"/disruptions/{did}").json()
    assert old["status"] == "RESOLVED"                       # the approved decision stands
    plans = client.get(f"/recovery/{new[0]['id']}/plans").json()["plans"]
    assert any(p["valid"] for p in plans)                    # agents planned the new issue automatically
    assert all(spare not in [s["to_asset"] for s in p["actions_summary"]["asset_swaps"]] for p in plans if p["valid"])


def test_proposed_plans_refresh_automatically_when_assumptions_change(client):
    did, view = start(client, "maa-storm")
    swap = next(p for p in view["plans"] if p["valid"] and p["strategy"] == "ASSET_SWAP")
    spare = swap["actions_summary"]["asset_swaps"][0]["to_asset"]
    client.post("/assets/simulate", json={"asset_id": spare})       # before approval
    fresh = client.get(f"/recovery/{did}/plans").json()
    assert fresh["batch"] > view["batch"]
    assert client.post(f"/recovery/approve/{swap['id']}").json()["code"] == "PLAN_STALE"
    assert all(spare not in [s["to_asset"] for s in p["actions_summary"]["asset_swaps"]] for p in fresh["plans"] if p["valid"])


def test_reject_and_override(client):
    _, view = start(client, "maa-storm")
    rec = next(p for p in view["plans"] if p["recommended"])
    r = client.post(f"/recovery/reject/{rec['id']}", json={"reason": "test"}).json()
    assert r["next_recommended"]["id"] != rec["id"]
    p = r["next_recommended"]
    bad = client.post(f"/recovery/override/{p['id']}", json={"reason": "x", "asset_id": "AC122"})
    assert bad.status_code == 422
    inv = next(x for x in view["plans"] if not x["valid"])
    assert client.post(f"/recovery/approve/{inv['id']}").json()["code"] == "PLAN_INVALID"


# ---------------------------------------------------------------- passengers decide
def _offer_for(db, plan_id, kind):
    for o in db.scalars(select(PassengerOffer).where(PassengerOffer.plan_id == plan_id, PassengerOffer.kind == kind, PassengerOffer.status == "PENDING")):
        return o
    return None


def test_passenger_accept_reschedule_cancel(client, raw, db):
    did, view = start(client, "hyd-fault")
    rebook = next(p for p in view["plans"] if p["valid"] and p["strategy"] in ("REBOOK", "INTERLINE"))
    assert client.post(f"/recovery/approve/{rebook['id']}").status_code == 200
    db.expire_all()
    offers = list(db.scalars(select(PassengerOffer).where(PassengerOffer.plan_id == rebook["id"], PassengerOffer.kind == "MOVE")))
    singles = [o for o in offers if not db.get(Booking, o.booking_id).group_id]
    assert len(singles) >= 2
    # accept: booking moves into the held seat
    o1 = singles[0]
    h1 = passenger_headers(raw, db, o1.passenger_id)
    trips = raw.get("/me/trips", headers=h1).json()
    assert any(x["id"] == o1.id and x["status"] == "PENDING" for x in trips["offers"])
    assert raw.post(f"/offers/{o1.id}/accept", headers=h1, json={"confirm": False}).status_code == 400
    r = raw.post(f"/offers/{o1.id}/accept", headers=h1, json={"confirm": True})
    assert r.status_code == 200 and r.json()["itineraries"][0]["transport_id"] == o1.proposed_transport_id
    assert raw.post(f"/offers/{o1.id}/accept", headers=h1, json={"confirm": True}).json()["code"] == "ALREADY_ANSWERED"
    # cancel: full refund, seat released
    o2 = singles[1]
    h2 = passenger_headers(raw, db, o2.passenger_id)
    held = db.get(Transport, o2.proposed_transport_id).seats_available
    assert raw.post(f"/offers/{o2.id}/cancel", headers=h2, json={"confirm": True}).json()["status"] == "CANCELLED"
    db.expire_all()
    assert db.get(Booking, o2.booking_id).status == "CANCELLED"
    assert db.get(Transport, o2.proposed_transport_id).seats_available == held + 1
    # another passenger cannot answer someone else's offer
    if len(singles) > 2:
        assert raw.post(f"/offers/{singles[2].id}/accept", headers=h1, json={"confirm": True}).status_code == 403


def test_family_answers_as_one_party(client, raw, db):
    did, view = start(client, "maa-storm")
    for p in sorted([p for p in view["plans"] if p["valid"]], key=lambda p: -p["metrics"]["moved"]):
        if client.post(f"/recovery/approve/{p['id']}").status_code == 200:
            plan_id = p["id"]
            break
    db.expire_all()
    fam = None
    for o in db.scalars(select(PassengerOffer).where(PassengerOffer.plan_id == plan_id, PassengerOffer.status == "PENDING")):
        b = db.get(Booking, o.booking_id)
        if b.group_id and o.kind in ("MOVE", "DELAY"):
            fam = o
            break
    if fam is None:
        pytest.skip("no family offer in this plan")
    h = passenger_headers(raw, db, fam.passenger_id)
    r = raw.post(f"/offers/{fam.id}/accept", headers=h, json={"confirm": True}).json()
    assert r["party_size"] >= 2
    db.expire_all()
    group = db.get(Booking, fam.booking_id).group_id
    mates = [o for o in db.scalars(select(PassengerOffer).where(PassengerOffer.plan_id == plan_id)) if db.get(Booking, o.booking_id).group_id == group]
    assert all(o.status == "ACCEPTED" for o in mates)


def test_reschedule_to_another_flight(client, raw, db):
    did, view = start(client, "maa-storm")
    rebook = next(p for p in view["plans"] if p["valid"] and p["strategy"] in ("REBOOK", "INTERLINE"))
    client.post(f"/recovery/approve/{rebook['id']}")
    db.expire_all()
    for o in db.scalars(select(PassengerOffer).where(PassengerOffer.plan_id == rebook["id"], PassengerOffer.status == "PENDING")):
        b = db.get(Booking, o.booking_id)
        if b.group_id:
            continue
        h = passenger_headers(raw, db, o.passenger_id)
        alts = raw.get(f"/passengers/{o.passenger_id}/alternatives", params={"booking_id": b.id}, headers=h).json()["alternatives"]
        target = next((a for a in alts if a["feasible"] and a["transport_id"] != o.proposed_transport_id), None)
        if not target:
            continue
        r = raw.post(f"/offers/{o.id}/reschedule", headers=h, json={"target_transport_id": target["transport_id"], "confirm": True})
        assert r.status_code == 200 and r.json()["itineraries"][0]["transport_id"] == target["transport_id"]
        return
    pytest.skip("no alternative flight with seats for a single passenger")


# ---------------------------------------------------------------- booking service
def _booking_and_target(db):
    b = db.scalars(select(Booking).where(Booking.transport_id == "FL101", Booking.onward_booking_id.is_(None), Booking.group_id.is_(None),
                                         Booking.status == "CONFIRMED")).first()
    for t in db.scalars(select(Transport).where(Transport.origin == "MAA", Transport.destination == "BLR", Transport.id != "FL101").order_by(Transport.dep_time)):
        if booking_service.check_target(db, b, t) is None:
            return b, t
    raise AssertionError("no target")


def test_rebook_atomic_idempotent_full_owner(db):
    b, t = _booking_and_target(db)
    before = t.seats_available
    r1 = booking_service.rebook(db, b.id, b.passenger_id, t.id, "k1")
    assert booking_service.rebook(db, b.id, b.passenger_id, t.id, "k1")["booking_id"] == r1["booking_id"]
    db.refresh(t)
    assert t.seats_available == before - 1
    with pytest.raises(booking_service.BookingError):
        booking_service.rebook(db, b.id, b.passenger_id, t.id, "k2")
    b2, t2 = _booking_and_target(db)
    with pytest.raises(booking_service.BookingError) as e:
        booking_service.rebook(db, b2.id, "P9999", t2.id, "k3")
    assert e.value.code == "NOT_OWNER"
    t2.seats_available = 0
    db.commit()
    with pytest.raises(booking_service.BookingError):
        booking_service.rebook(db, b2.id, b2.passenger_id, t2.id, "k4")


# ---------------------------------------------------------------- maintenance rule
def test_ai_cannot_clear_admin_can(raw, client, db, admin_headers):
    start(client, "maa-storm")
    db.expire_all()
    assert db.get(Asset, "AC101").status == "UNAVAILABLE"
    wo = db.scalars(select(WorkOrder).where(WorkOrder.asset_id == "AC101")).first()
    with pytest.raises(asset_service.ClearanceError):
        asset_service.clear_asset(db, db.get(Asset, "AC101"), wo, "recovery_agent", "ai")
    assert raw.post("/admin/fleet/AC101/clear", headers=client.headers).status_code == 403   # controller is not admin
    r = raw.post("/admin/fleet/AC101/clear", headers=admin_headers)
    assert r.status_code == 200 and r.json()["status"] == "AVAILABLE"


# ---------------------------------------------------------------- real-time feed + multilingual alerts
def test_live_feed_weather_alert_and_sensor_fault(db, client, monkeypatch):
    live.reset()
    soon = [t.id for t in db.scalars(select(Transport).where(Transport.operator == config.OWN_AIRLINE))
            if "BOM" in (t.origin, t.destination) and T0 <= t.dep_time <= T0 + timedelta(hours=6)]
    assert soon
    p = db.scalars(select(Passenger).join(Booking, Booking.passenger_id == Passenger.id)
                   .where(Booking.transport_id.in_(soon), Booking.status == "CONFIRMED")).first()
    p.language = "TA"
    db.commit()
    storm = {"rainfall_mm_h": 31.0, "wind_gust_kmh": 40.0, "visibility_km": 2.4}
    calm = {"rainfall_mm_h": 0.5, "wind_gust_kmh": 15.0, "visibility_km": 9.0}
    vib = {"v": 3.0}

    def fake(path, params):
        if path == "/v1/weather":
            return {"provider": "test", "data": [{"airport": a, **(storm if a == "BOM" and vib.get("storm", True) else calm)} for a in params["airports"].split(",")]}
        if path == "/v1/telemetry":
            return {"data": [{"aircraft": a, "engine_vibration": vib["v"] if a == "AC110" else 3.2, "hydraulic_temp": 70} for a in params["aircraft"].split(",")]}
        return {"data": []}
    monkeypatch.setattr(live, "_get", fake)
    live.poll_once(db)
    assert "BOM" in live.state["alerts"]
    dis = client.get("/disruptions").json()
    assert any(d["location"] == "BOM" and d["status"] == "POTENTIAL_DISRUPTION" for d in dis)
    msgs = [n.message for n in db.scalars(select(Notification).where(Notification.passenger_id == p.id, Notification.kind == "WEATHER_ALERT"))]
    assert msgs and "வானிலை எச்சரிக்கை" in msgs[0]            # Tamil advisory
    # weather clears -> alert closed
    vib["storm"] = False
    live.poll_once(db)
    assert "BOM" not in live.state["alerts"]
    assert all(not (d["location"] == "BOM" and d["status"] == "POTENTIAL_DISRUPTION") for d in client.get("/disruptions").json())
    # persistent sensor anomaly with auto-incidents on -> confirmed disruption, planned automatically
    live.set_auto_incidents(True)
    vib["v"] = 9.0
    for _ in range(3):
        live.poll_once(db)
    live.set_auto_incidents(False)
    db.expire_all()
    assert db.get(Asset, "AC110").status == "UNAVAILABLE"
    conf = [d for d in client.get("/disruptions").json() if "AC110" in d["affected_asset_ids"]]
    assert conf and conf[0]["status"] == "CONFIRMED_DISRUPTION" and conf[0]["workflow"]["plans_total"] > 0


def test_offer_messages_in_passenger_language(client, db):
    tamil = db.scalars(select(Passenger).where(Passenger.language == "TA")).all()
    hindi = db.scalars(select(Passenger).where(Passenger.language == "HI")).all()
    assert tamil and hindi
    did, view = start(client, "maa-storm")
    rec = next(p for p in view["plans"] if p["recommended"])
    client.post(f"/recovery/approve/{rec['id']}")
    msgs = {n.passenger_id: n.message for n in db.scalars(select(Notification).where(Notification.plan_id == rec["id"]))}
    langs = {db.get(Passenger, pid).language: m for pid, m in msgs.items()}
    if "TA" in langs:
        assert "அன்புள்ள" in langs["TA"]
    if "HI" in langs:
        assert "प्रिय" in langs["HI"]
    assert "Dear" in langs.get("EN", "Dear")


# ---------------------------------------------------------------- degraded mode, daily records, assistant
def test_templates_without_llm_key_and_daily_records(client, raw, db):
    assert not config.GROQ_API_KEY and not config.GEMINI_API_KEY
    _, view = start(client, "fog-del")
    assert all(p["score_breakdown"]["explanation_source"] == "template" for p in view["plans"] if p["valid"])
    recs = client.get("/daily-records").json()
    assert len(recs) == 15 and recs[-1]["disruptions"] >= 1
    p = db.scalars(select(Passenger)).first()
    h = passenger_headers(raw, db, p.id)
    r = raw.post("/assistant/chat", headers=h, json={"message": "what is happening with my flight?"}).json()
    assert r["reply"] and r["source"] == "template"
