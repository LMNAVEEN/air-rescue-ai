"""Pydantic models for agent inputs/outputs (agents take structured input, return structured output)."""
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _V(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TransportV(_V):
    id: str
    mode: str
    origin: str
    destination: str
    dep_time: datetime
    arr_time: datetime
    capacity: int
    seats_available: int
    status: str
    delay_minutes: int
    assigned_asset_id: Optional[str] = None
    corridor: Optional[str] = None
    operator: str = "AIR-RESCUE"


class BookingV(_V):
    id: str
    passenger_id: str
    transport_id: str
    seat_count: int
    status: str
    onward_booking_id: Optional[str] = None
    group_id: Optional[str] = None


class PassengerV(_V):
    id: str
    name: str
    priority: str
    language: str = "EN"


class CrewV(_V):
    id: str
    name: str
    mode: str
    role: str
    qualification: str
    base: str
    assigned_transport_id: Optional[str] = None
    duty_hours_before: float
    max_duty_hours: float
    available: bool = True


class AssetV(_V):
    id: str
    mode: str
    kind: str
    asset_type: str
    compatibility: str
    capacity: int
    location: str
    status: str
    maintenance_status: str
    is_spare: bool


# ---- detection ----
class Event(BaseModel):
    source: Literal["weather", "flight_feed", "train_feed", "sensor"]
    mode: Literal["AIR", "RAIL"]
    location: str
    ts: datetime
    data: dict[str, Any] = Field(default_factory=dict)


class EvidenceItem(BaseModel):
    source: str
    kind: str
    summary: str
    abnormal: bool
    ts: datetime
    ref: Optional[str] = None


class DetectionResult(BaseModel):
    transport_mode: str
    type: str
    location: str
    severity: str
    status: Literal["POTENTIAL_DISRUPTION", "CONFIRMED_DISRUPTION"]
    confidence: float
    evidence: list[EvidenceItem]
    affected_window_start: datetime
    affected_window_end: datetime
    affected_asset_ids: list[str]
    affected_transport_ids: list[str]


class DetectionOutput(BaseModel):
    results: list[DetectionResult]
    suppressed: list[EvidenceItem]


# ---- impact ----
class AffectedTransport(BaseModel):
    transport_id: str
    reason: Literal["ASSET_UNAVAILABLE", "DELAYED", "CANCELLED", "AT_RISK"]
    delay_min: int
    asset_id: Optional[str]
    passengers: int
    origin: str
    destination: str
    dep_time: datetime


class ImpactedPassenger(BaseModel):
    booking_id: str
    passenger_id: str
    name: str
    priority: str
    transport_id: str
    reason: str
    expected_delay_min: Optional[int]
    onward_booking_id: Optional[str]
    connection_missed: bool
    needs_assistance: bool


class CrewViolation(BaseModel):
    crew_id: str
    name: str
    role: str
    transport_id: str
    projected_duty_h: float
    max_duty_h: float


class ImpactResult(BaseModel):
    mode: str
    affected_transports: list[AffectedTransport]
    unavailable_assets: list[str]
    impacted_passengers: int
    connecting_passengers: int
    missed_connections: int
    priority_passengers: int
    assistance_passengers: int
    affected_crew: int
    crew_violations: list[CrewViolation]
    alternatives_available: int
    passenger_list: list[ImpactedPassenger]


# ---- recovery ----
class Check(BaseModel):
    constraint: str        # asset | maintenance | compatibility | seats | crew_duty | connection | route | cost
    passed: bool
    detail: str


class PlanCandidate(BaseModel):
    strategy: str
    label: str
    valid: bool
    checks: list[Check]
    failed_constraints: list[str]
    affected_transport_ids: list[str]
    actions: dict
    metrics: dict
    delay_reduction_min: int = 0
    passengers_recovered: int = 0
    cost: float = 0.0
    crew_feasibility: str = ""
    asset_availability: str = ""
    score: float = 0.0
    confidence: float = 0.0
    score_breakdown: dict = Field(default_factory=dict)
    advantages: list[str] = Field(default_factory=list)
    disadvantages: list[str] = Field(default_factory=list)
    explanation: str = ""
    dependencies: dict = Field(default_factory=dict)


class RecoveryOutput(BaseModel):
    candidates: list[PlanCandidate]
    baseline: dict
    note: str = ""


# ---- maintenance ----
class SensorReading(BaseModel):
    asset_id: str
    mode: str
    metric: str
    readings: list[float]
    severity_hint: Optional[str] = None


class MaintenanceResult(BaseModel):
    asset_id: str
    transport_mode: str
    valid_reading: bool
    persistent: bool
    fault: Optional[str]
    component: Optional[str]
    procedure: Optional[str]
    priority: Optional[str]
    estimated_repair_hours: Optional[tuple[int, int]]
    team: Optional[str]
    ground_asset: bool
    reason: str
    simulated: bool = True
