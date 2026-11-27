"""Infrastructure & Maintenance Agent (pure): validate reading -> persistence -> fault -> procedure -> priority
-> simulated repair window -> ground asset if rules require. Never clears an asset."""
from .. import config
from ..database import mock_data as md
from ..rules import rules_for
from .disruption_agent import persistent_abnormal
from .schemas import MaintenanceResult, SensorReading

METRIC_FAULT = {"engine_vibration": ("ENGINE_VIBRATION", config.VIBRATION_THRESHOLD_MM_S, "HIGH"),
                "hydraulic_temp": ("HYDRAULIC", 95.0, "MEDIUM"),
                "avionics_errors": ("AVIONICS", 3.0, "MEDIUM"),
                "signal_fault_code": ("SIGNAL_FAILURE", 0.5, "HIGH"),
                "track_obstruction": ("TRACK_BLOCKAGE", 0.5, "HIGH")}


def assess(r: SensorReading) -> MaintenanceResult:
    base = dict(asset_id=r.asset_id, transport_mode=r.mode, fault=None, component=None, procedure=None, priority=None,
                estimated_repair_hours=None, team=None, ground_asset=False)
    if r.metric not in METRIC_FAULT or not r.readings or any(x < 0 for x in r.readings):
        return MaintenanceResult(**base, valid_reading=False, persistent=False, reason="invalid or unknown reading")
    fault, threshold, sev = METRIC_FAULT[r.metric]
    if not persistent_abnormal(r.readings, threshold):
        return MaintenanceResult(**base, valid_reading=True, persistent=False,
                                 reason=f"no persistent anomaly over {config.SENSOR_PERSISTENCE_N} readings (spike suppressed)")
    component, procedure = md.FAULT_CATALOG[fault]
    sev = r.severity_hint or sev
    return MaintenanceResult(
        asset_id=r.asset_id, transport_mode=r.mode, valid_reading=True, persistent=True, fault=fault, component=component,
        procedure=procedure, priority=config.PRIORITY_BY_SEVERITY[sev],
        estimated_repair_hours=config.REPAIR_HOURS_RANGE.get(fault, config.REPAIR_HOURS_RANGE["GENERIC"]),
        team=config.MAINT_TEAM[r.mode], ground_asset=rules_for(r.mode).must_ground_asset(fault),
        reason=f"{fault} persisted over {config.SENSOR_PERSISTENCE_N} readings (repair estimate simulated)")
