"""Real-time ingestion from the AeroStream Live Ops Feed (API key in .env).

Every FEED_POLL_SECONDS: weather for all airports, telemetry for every aircraft, status for upcoming flights.
Readings are stored (daily records). Agents react immediately:
  * abnormal weather  -> Detection agent raises a weather alert + passengers on affected flights are notified
  * weather back to normal -> weather-only alert closed
  * persistent sensor anomaly (3 consecutive readings) -> Maintenance + Detection agents raise a confirmed
    disruption and the Recovery agent plans it (when auto-incidents is on; otherwise it is flagged for staff)
  * large flight delay -> disruption (when auto-incidents is on)"""
import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import timedelta

from sqlalchemy import select

from .. import config
from ..database import mock_data as md
from ..database.database import SessionLocal
from ..database.models import Asset, AssetEvent, Transport, WeatherReading
from ..services import audit_service, clock, transport_service, weather_service

state = {"running": False, "ok": False, "last_poll": None, "error": None, "polls": 0, "readings": 0, "alerts": [],
         "auto_incidents": config.FEED_AUTO_INCIDENTS, "anomalies": [], "incidents_raised": 0, "provider": None}
_flagged: set[str] = set()
_lock = threading.Lock()
busy = threading.Lock()          # held during a poll; demo reset takes it so the database is never rebuilt mid-poll
_stop = threading.Event()


def public_status() -> dict:
    return {k: state[k] for k in ("running", "ok", "last_poll", "error", "polls", "readings", "auto_incidents",
                                  "anomalies", "incidents_raised", "provider")} | {"url": config.FEED_URL, "poll_seconds": config.FEED_POLL_SECONDS}


def reset() -> None:
    with _lock:
        state.update(alerts=[], anomalies=[], incidents_raised=0)
        _flagged.clear()


def set_auto_incidents(on: bool) -> None:
    state["auto_incidents"] = bool(on)


def _get(path: str, params: dict) -> dict:
    url = f"{config.FEED_URL}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"X-API-Key": config.FEED_API_KEY, "User-Agent": "air-rescue-ai"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def poll_once(db) -> None:
    from . import workflow
    now = clock.now()
    # ---- weather
    w = _get("/v1/weather", {"airports": ",".join(md.AIRPORTS)})
    state["provider"] = w.get("provider")
    n = 0
    for r in w["data"]:
        vals = {k: float(r[k]) for k in ("rainfall_mm_h", "wind_gust_kmh", "visibility_km")}
        cond = workflow.weather_condition(vals)
        db.add(WeatherReading(location=r["airport"], ts=now, source="live feed", alert=bool(cond), **vals))
        weather_service.set_live(r["airport"], {**vals, "source": f"live feed ({r.get('baseline', '')})", "ts": r.get("ts")})
        n += 1
        if weather_service.overridden(r["airport"]):
            continue                                      # a running scenario controls this airport's weather
        if cond and r["airport"] not in state["alerts"]:
            state["alerts"].append(r["airport"])
            db.commit()
            workflow.inject_weather(db, r["airport"], values=vals, source="live_feed")
        elif not cond and r["airport"] in state["alerts"]:
            state["alerts"].remove(r["airport"])
            workflow.weather_cleared(db, r["airport"])
    # ---- aircraft telemetry
    aircraft = [a for a in db.scalars(select(Asset).where(Asset.kind == "AIRCRAFT"))]
    t = _get("/v1/telemetry", {"aircraft": ",".join(a.id for a in aircraft)})
    for r in t["data"]:
        db.add(AssetEvent(asset_id=r["aircraft"], metric="engine_vibration", value=r["engine_vibration"], recorded_at=now,
                          abnormal=r["engine_vibration"] > config.VIBRATION_THRESHOLD_MM_S))
        db.add(AssetEvent(asset_id=r["aircraft"], metric="hydraulic_temp", value=r["hydraulic_temp"], recorded_at=now, abnormal=r["hydraulic_temp"] > 95))
        n += 2
    db.commit()
    for a in aircraft:
        if a.status != "AVAILABLE":
            continue
        last = list(db.scalars(select(AssetEvent.value).where(AssetEvent.asset_id == a.id, AssetEvent.metric == "engine_vibration")
                               .order_by(AssetEvent.id.desc()).limit(config.SENSOR_PERSISTENCE_N)))
        persistent = len(last) == config.SENSOR_PERSISTENCE_N and all(v > config.VIBRATION_THRESHOLD_MM_S for v in last)
        if not persistent:
            _flagged.discard(a.id)
            continue
        if a.id in _flagged:
            continue
        _flagged.add(a.id)
        state["anomalies"] = (state["anomalies"] + [a.id])[-8:]
        if state["auto_incidents"]:
            state["incidents_raised"] += 1
            workflow.inject_asset_fault(db, a.id, "engine_vibration", list(reversed(last)))
        else:
            audit_service.log(db, "live_feed", "SENSOR_ANOMALY", "asset", a.id,
                              {"readings": list(reversed(last)), "note": "persistent anomaly; auto-incidents off"})
            db.commit()
    # ---- flight status
    upcoming = [f for f in db.scalars(select(Transport).where(Transport.operator == config.OWN_AIRLINE, Transport.status == "SCHEDULED"))
                if now <= f.dep_time <= now + timedelta(hours=8)]
    if upcoming:
        f = _get("/v1/flights", {"ids": ",".join(x.id for x in upcoming)})
        if state["auto_incidents"]:
            for r in f["data"]:
                tr = db.get(Transport, r["flight"])
                if r["delay_minutes"] >= config.DELAY_CONFIRM_MINUTES and tr and tr.delay_minutes < config.DELAY_CONFIRM_MINUTES:
                    state["incidents_raised"] += 1
                    workflow.inject_transport_status(db, tr.id, r["delay_minutes"], source="live_feed")
    workflow.update_daily(db)
    db.commit()
    state.update(ok=True, error=None, polls=state["polls"] + 1, readings=state["readings"] + n,
                 last_poll=time.strftime("%H:%M:%S"))


def _loop() -> None:
    while not _stop.is_set():
        with busy, SessionLocal() as db:
            try:
                poll_once(db)
            except Exception as e:      # feed offline or transient error: keep running, report status
                db.rollback()
                state.update(ok=False, error=f"{type(e).__name__}: {str(e)[:160]}")
        _stop.wait(config.FEED_POLL_SECONDS)


def start() -> None:
    if not config.FEED_ENABLED or state["running"]:
        return
    state["running"] = True
    threading.Thread(target=_loop, daemon=True, name="live-feed").start()


def stop() -> None:
    _stop.set()
