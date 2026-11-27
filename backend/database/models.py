"""SQLAlchemy 2 models. Single shared model keyed by transport_mode in {AIR, RAIL}."""
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    mode: Mapped[str] = mapped_column(String(4), index=True)
    kind: Mapped[str] = mapped_column(String(20))              # AIRCRAFT | RAKE | SIGNAL
    asset_type: Mapped[str] = mapped_column(String(20))        # A320 | A321 | ATR72 | RAKE-A ...
    compatibility: Mapped[str] = mapped_column(String(20))     # family
    capacity: Mapped[int] = mapped_column(Integer, default=0)
    location: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="AVAILABLE", index=True)  # AVAILABLE | UNAVAILABLE
    maintenance_status: Mapped[str] = mapped_column(String(20), default="OK")         # OK | INSPECTION_DUE
    available_from: Mapped[datetime] = mapped_column(DateTime)
    is_spare: Mapped[bool] = mapped_column(Boolean, default=False)


class AssetEvent(Base):
    __tablename__ = "asset_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), index=True)
    metric: Mapped[str] = mapped_column(String(30))
    value: Mapped[float] = mapped_column(Float)
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    abnormal: Mapped[bool] = mapped_column(Boolean, default=False)


class Transport(Base):
    __tablename__ = "transports"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    mode: Mapped[str] = mapped_column(String(4), index=True)
    code: Mapped[str] = mapped_column(String(20))
    origin: Mapped[str] = mapped_column(String(10), index=True)
    destination: Mapped[str] = mapped_column(String(10), index=True)
    dep_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    arr_time: Mapped[datetime] = mapped_column(DateTime)
    capacity: Mapped[int] = mapped_column(Integer)
    seats_available: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="SCHEDULED", index=True)  # SCHEDULED|DELAYED|CANCELLED|DIVERTED
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0)
    assigned_asset_id: Mapped[Optional[str]] = mapped_column(ForeignKey("assets.id"), index=True, nullable=True)
    corridor: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    operator: Mapped[str] = mapped_column(String(30), default="AIR-RESCUE", index=True)   # own airline or interline partner
    version: Mapped[int] = mapped_column(Integer, default=1)


class Passenger(Base):
    __tablename__ = "passengers"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(20))
    priority: Mapped[str] = mapped_column(String(24), default="NONE")
    language: Mapped[str] = mapped_column(String(4), default="EN")


class Booking(Base):
    __tablename__ = "bookings"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    passenger_id: Mapped[str] = mapped_column(ForeignKey("passengers.id"), index=True)
    transport_id: Mapped[str] = mapped_column(ForeignKey("transports.id"), index=True)
    seat_count: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(14), default="CONFIRMED", index=True)  # CONFIRMED|REBOOKED|CANCELLED
    onward_booking_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    previous_transport_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    group_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)   # family / party travelling together
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class Crew(Base):
    __tablename__ = "crew"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    mode: Mapped[str] = mapped_column(String(4), index=True)
    role: Mapped[str] = mapped_column(String(16))
    qualification: Mapped[str] = mapped_column(String(20))
    base: Mapped[str] = mapped_column(String(10))
    assigned_transport_id: Mapped[Optional[str]] = mapped_column(ForeignKey("transports.id"), index=True, nullable=True)
    duty_hours_before: Mapped[float] = mapped_column(Float, default=0.0)
    duty_start: Mapped[datetime] = mapped_column(DateTime)
    max_duty_hours: Mapped[float] = mapped_column(Float)
    min_rest_hours: Mapped[float] = mapped_column(Float)
    available: Mapped[bool] = mapped_column(Boolean, default=True)


class Disruption(Base):
    __tablename__ = "disruptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mode: Mapped[str] = mapped_column(String(4), index=True)
    type: Mapped[str] = mapped_column(String(30))
    location: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(24), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    affected_window_start: Mapped[datetime] = mapped_column(DateTime)
    affected_window_end: Mapped[datetime] = mapped_column(DateTime)
    detected_at: Mapped[datetime] = mapped_column(DateTime)
    source_events: Mapped[list] = mapped_column(JSON, default=list)
    affected_asset_ids: Mapped[list] = mapped_column(JSON, default=list)
    affected_transport_ids: Mapped[list] = mapped_column(JSON, default=list)
    recovery_meta: Mapped[dict] = mapped_column(JSON, default=dict)   # latest batch, baseline, note
    title: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sample_key: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    parent_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # cascading issue raised from this disruption


class ImpactReport(Base):
    __tablename__ = "impact_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    disruption_id: Mapped[int] = mapped_column(ForeignKey("disruptions.id"), index=True)
    mode: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    affected_transports: Mapped[list] = mapped_column(JSON)
    unavailable_assets: Mapped[list] = mapped_column(JSON)
    impacted_passengers: Mapped[int] = mapped_column(Integer)
    connecting_passengers: Mapped[int] = mapped_column(Integer)
    missed_connections: Mapped[int] = mapped_column(Integer)
    priority_passengers: Mapped[int] = mapped_column(Integer)
    assistance_passengers: Mapped[int] = mapped_column(Integer)
    affected_crew: Mapped[int] = mapped_column(Integer)
    crew_violations: Mapped[list] = mapped_column(JSON)
    alternatives_available: Mapped[int] = mapped_column(Integer)
    passenger_list: Mapped[list] = mapped_column(JSON)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class RecoveryPlan(Base):
    __tablename__ = "recovery_plans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    disruption_id: Mapped[int] = mapped_column(ForeignKey("disruptions.id"), index=True)
    batch: Mapped[int] = mapped_column(Integer, default=1)
    mode: Mapped[str] = mapped_column(String(4))
    strategy: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12), index=True)   # PROPOSED|APPROVED|REJECTED|OVERRIDDEN|STALE|EXECUTED|INVALID
    valid: Mapped[bool] = mapped_column(Boolean, default=True)
    recommended: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    affected_transport_ids: Mapped[list] = mapped_column(JSON)
    actions: Mapped[dict] = mapped_column(JSON)          # executable instructions
    metrics: Mapped[dict] = mapped_column(JSON)          # stranded, delay, missed, cost, recovered
    delay_reduction_min: Mapped[int] = mapped_column(Integer, default=0)
    passengers_recovered: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    crew_feasibility: Mapped[str] = mapped_column(String(200), default="")
    asset_availability: Mapped[str] = mapped_column(String(200), default="")
    score: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    validation_report: Mapped[dict] = mapped_column(JSON, default=dict)
    advantages: Mapped[list] = mapped_column(JSON, default=list)
    disadvantages: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    assumptions: Mapped[dict] = mapped_column(JSON, default=dict)
    assumptions_hash: Mapped[str] = mapped_column(String(64), default="")
    stale_reasons: Mapped[list] = mapped_column(JSON, default=list)
    rejected_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class WorkOrder(Base):
    __tablename__ = "work_orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), index=True)
    mode: Mapped[str] = mapped_column(String(4))
    fault: Mapped[str] = mapped_column(String(40))
    component: Mapped[str] = mapped_column(String(60))
    procedure: Mapped[str] = mapped_column(String(120))
    priority: Mapped[str] = mapped_column(String(4))
    repair_hours_min: Mapped[int] = mapped_column(Integer)
    repair_hours_max: Mapped[int] = mapped_column(Integer)
    team: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    passenger_id: Mapped[str] = mapped_column(ForeignKey("passengers.id"), index=True)
    booking_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    plan_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(10))
    kind: Mapped[str] = mapped_column(String(20), default="DISRUPTION")
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), index=True)   # QUEUED|SENT|DELIVERED|ACTED
    created_at: Mapped[datetime] = mapped_column(DateTime)


class SimEvent(Base):
    """Raw monitoring events (weather / feeds / sensors) consumed by the detection agent."""
    __tablename__ = "sim_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(4), index=True)
    location: Mapped[str] = mapped_column(String(20))
    ts: Mapped[datetime] = mapped_column(DateTime)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False, index=True)   # belongs to a resolved disruption


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)
    actor: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[str] = mapped_column(String(30))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class User(Base):
    """Staff accounts (admin / controller). Passengers sign in with passenger ID + surname."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(12))          # admin | controller
    password_hash: Mapped[str] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(4), default="EN")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class PassengerOffer(Base):
    """What a passenger is asked to confirm after the controller approves a plan."""
    __tablename__ = "passenger_offers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_id: Mapped[str] = mapped_column(ForeignKey("bookings.id"), index=True)
    passenger_id: Mapped[str] = mapped_column(ForeignKey("passengers.id"), index=True)
    plan_id: Mapped[int] = mapped_column(Integer, index=True)
    disruption_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(12))          # MOVE | DELAY | NO_SEAT
    proposed_transport_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    delay_min: Mapped[int] = mapped_column(Integer, default=0)
    seat_held: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(12), default="PENDING", index=True)   # PENDING|ACCEPTED|RESCHEDULED|CANCELLED
    result_booking_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class WeatherReading(Base):
    __tablename__ = "weather_readings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location: Mapped[str] = mapped_column(String(10), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)
    rainfall_mm_h: Mapped[float] = mapped_column(Float)
    wind_gust_kmh: Mapped[float] = mapped_column(Float)
    visibility_km: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(20))
    alert: Mapped[bool] = mapped_column(Boolean, default=False)


class DailyRecord(Base):
    """One row per operating day: the daily records store."""
    __tablename__ = "daily_records"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)    # YYYY-MM-DD
    flights: Mapped[int] = mapped_column(Integer, default=0)
    on_time_pct: Mapped[float] = mapped_column(Float, default=0.0)
    disruptions: Mapped[int] = mapped_column(Integer, default=0)
    passengers_affected: Mapped[int] = mapped_column(Integer, default=0)
    plans_approved: Mapped[int] = mapped_column(Integer, default=0)
    weather_alerts: Mapped[int] = mapped_column(Integer, default=0)
    feed_readings: Mapped[int] = mapped_column(Integer, default=0)
    avg_delay_min: Mapped[float] = mapped_column(Float, default=0.0)