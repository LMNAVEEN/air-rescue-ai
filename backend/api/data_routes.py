from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..database.database import get_db
from ..database.models import Asset, AuditLog, DailyRecord, WeatherReading
from ..orchestrator import workflow as wf
from ..services import auth_service, clock, transport_service, weather_service

router = APIRouter(tags=["data"])


def asset_dict(a: Asset) -> dict:
    return {"id": a.id, "kind": a.kind, "asset_type": a.asset_type, "compatibility": a.compatibility, "capacity": a.capacity,
            "location": a.location, "status": a.status, "maintenance_status": a.maintenance_status, "is_spare": a.is_spare}


@router.get("/transports")
def transports(include_partner: bool = False, db: Session = Depends(get_db), _=Depends(auth_service.any_user)):
    return [wf.transport_dict(t) for t in transport_service.list_transports(db, "AIR")
            if include_partner or t.operator == config.OWN_AIRLINE]


@router.get("/flights")
def flights(db: Session = Depends(get_db), _=Depends(auth_service.any_user)):
    return [wf.transport_dict(t) for t in transport_service.list_transports(db, "AIR") if t.operator == config.OWN_AIRLINE]


@router.get("/assets")
def assets(db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return [asset_dict(a) for a in db.scalars(select(Asset).order_by(Asset.id))]


@router.get("/weather")
def weather_all(_=Depends(auth_service.any_user)):
    out = []
    for w in weather_service.all_current():
        out.append({**w, "alert": wf.weather_condition(w)})
    return out


@router.get("/weather/{location}")
def weather(location: str, _=Depends(auth_service.any_user)):
    w = weather_service.get_weather(location.upper())
    return {**w, "alert": wf.weather_condition(w)}


@router.get("/weather-history/{location}")
def weather_history(location: str, limit: int = 60, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    rows = list(db.scalars(select(WeatherReading).where(WeatherReading.location == location.upper())
                           .order_by(WeatherReading.id.desc()).limit(limit)))
    return [{"ts": r.ts.isoformat(), "rainfall_mm_h": r.rainfall_mm_h, "wind_gust_kmh": r.wind_gust_kmh,
             "visibility_km": r.visibility_km, "alert": r.alert, "n": i} for i, r in enumerate(reversed(rows))]


@router.get("/dashboard/summary")
def dashboard(db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    return wf.dashboard_summary(db)


@router.get("/daily-records")
def daily_records(db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    wf.update_daily(db)
    db.commit()
    return [{"day": r.day, "flights": r.flights, "on_time_pct": r.on_time_pct, "disruptions": r.disruptions,
             "passengers_affected": r.passengers_affected, "plans_approved": r.plans_approved, "weather_alerts": r.weather_alerts,
             "feed_readings": r.feed_readings, "avg_delay_min": r.avg_delay_min}
            for r in db.scalars(select(DailyRecord).order_by(DailyRecord.day))]


@router.get("/audit")
def audit(limit: int = 200, db: Session = Depends(get_db), _=Depends(auth_service.staff)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
    return [{"id": r.id, "ts": r.ts.isoformat(), "actor": r.actor, "action": r.action, "entity_type": r.entity_type,
             "entity_id": r.entity_id, "details": r.details} for r in rows]


@router.post("/demo/reset")
def demo_reset(db: Session = Depends(get_db), _=Depends(auth_service.admin_only)):
    return wf.demo_reset(db)
