"""Disruption Detection Agent (pure): validate -> threshold -> flag -> correlate -> severity -> emit.
Keeps POTENTIAL_DISRUPTION (weather only) distinct from CONFIRMED_DISRUPTION (operational/asset evidence)."""
from collections import defaultdict
from datetime import timedelta

from .. import config
from .schemas import DetectionOutput, DetectionResult, Event, EvidenceItem

_SEVERITY_POINTS = {"WEATHER": 1, "DELAY": 1, "LONG_DELAY": 2, "CANCELLATION": 2, "DIVERSION": 2,
                    "ASSET_FAULT": 2, "SIGNAL_FAILURE": 2, "TRACK_BLOCKAGE": 2}
_OPERATIONAL = {"DELAY", "LONG_DELAY", "CANCELLATION", "DIVERSION", "ASSET_FAULT", "SIGNAL_FAILURE", "TRACK_BLOCKAGE"}
_REQUIRED = {"weather": ["rainfall_mm_h", "wind_gust_kmh", "visibility_km"],
             "flight_feed": ["transport_id", "status", "delay_minutes"],
             "train_feed": ["transport_id", "status", "delay_minutes"],
             "sensor": ["asset_id", "metric", "readings"]}


def validate(e: Event) -> tuple[bool, float]:
    """Return (valid, completeness 0..1)."""
    req = _REQUIRED[e.source]
    present = [k for k in req if e.data.get(k) is not None]
    if e.source == "sensor" and not isinstance(e.data.get("readings"), list):
        return False, 0.0
    return len(present) >= max(1, len(req) - 1), len(present) / len(req)


def persistent_abnormal(readings: list[float], threshold: float, n: int = config.SENSOR_PERSISTENCE_N) -> bool:
    """True only if the last n consecutive readings exceed threshold (single spikes are suppressed)."""
    return len(readings) >= n and all(r > threshold for r in readings[-n:])


def classify(e: Event) -> tuple[str | None, str, str | None]:
    """Return (kind or None if normal, summary, ref)."""
    d = e.data
    if e.source == "weather":
        hits = []
        if d.get("rainfall_mm_h", 0) >= config.RAINFALL_MM_H_ALERT:
            hits.append(f"rain {d['rainfall_mm_h']} mm/h")
        if d.get("wind_gust_kmh", 0) >= config.WIND_GUST_KMH_ALERT:
            hits.append(f"gusts {d['wind_gust_kmh']} km/h")
        if d.get("visibility_km", 99) <= config.VISIBILITY_KM_ALERT:
            hits.append(f"visibility {d['visibility_km']} km")
        return ("WEATHER" if hits else None), f"Weather at {e.location}: " + (", ".join(hits) or "normal"), e.location
    if e.source in ("flight_feed", "train_feed"):
        tid, st, delay = d.get("transport_id"), d.get("status"), int(d.get("delay_minutes") or 0)
        ev = d.get("event")
        if ev in ("SIGNAL_FAILURE", "TRACK_BLOCKAGE"):
            return ev, f"{ev.replace('_', ' ').title()} on {d.get('corridor', e.location)} ({d.get('asset_id', '')})", d.get("asset_id")
        if st == "CANCELLED":
            return "CANCELLATION", f"{tid} cancelled", tid
        if st == "DIVERTED":
            return "DIVERSION", f"{tid} diverted", tid
        if delay >= config.DELAY_CONFIRM_MINUTES:
            return ("LONG_DELAY" if delay >= 60 else "DELAY"), f"{tid} delayed {delay} min", tid
        return None, f"{tid} delay {delay} min (below threshold)", tid
    # sensor
    thr = float(d.get("threshold", config.VIBRATION_THRESHOLD_MM_S))
    readings = [float(x) for x in d.get("readings", [])]
    if persistent_abnormal(readings, thr):
        return "ASSET_FAULT", (f"{d['asset_id']} {d['metric']} {readings[-1]} > {thr} for "
                               f"{config.SENSOR_PERSISTENCE_N} consecutive readings"), d["asset_id"]
    return None, f"{d.get('asset_id')} {d.get('metric')} spike not persistent (suppressed)", d.get("asset_id")


def severity(kinds: list[str]) -> str:
    pts = sum(_SEVERITY_POINTS.get(k, 1) for k in kinds)
    return "LOW" if pts <= 1 else "MEDIUM" if pts <= 2 else "HIGH" if pts <= 4 else "CRITICAL"


def confidence(events: list[Event], completeness: list[float]) -> float:
    n = len(events)
    evidence = min(n / 3, 1.0)
    reliability = sum(config.SOURCE_RELIABILITY[e.source] for e in events) / n
    complete = sum(completeness) / n
    corroboration = min(len({e.source for e in events}) / 3, 1.0)
    return round(0.3 * evidence + 0.3 * reliability + 0.2 * complete + 0.2 * corroboration, 3)


def detect(events: list[Event]) -> DetectionOutput:
    groups: dict[tuple[str, str], list[tuple[Event, str, str, str | None, float]]] = defaultdict(list)
    suppressed: list[EvidenceItem] = []
    for e in events:
        ok, comp = validate(e)
        if not ok:
            suppressed.append(EvidenceItem(source=e.source, kind="INVALID", summary="invalid/incomplete event",
                                           abnormal=False, ts=e.ts))
            continue
        kind, summary, ref = classify(e)
        if kind is None:
            suppressed.append(EvidenceItem(source=e.source, kind="NORMAL", summary=summary, abnormal=False, ts=e.ts, ref=ref))
            continue
        groups[(e.mode, e.location)].append((e, kind, summary, ref, comp))
    results = []
    for (mode, loc), items in groups.items():
        # correlate: keep items within the window of the earliest event
        items.sort(key=lambda x: x[0].ts)
        start = items[0][0].ts
        items = [i for i in items if i[0].ts - start <= timedelta(minutes=config.CORRELATION_WINDOW_MIN)]
        kinds = [i[1] for i in items]
        confirmed = any(k in _OPERATIONAL for k in kinds)
        evidence = [EvidenceItem(source=i[0].source, kind=i[1], summary=i[2], abnormal=True, ts=i[0].ts, ref=i[3])
                    for i in items]
        assets = sorted({i[3] for i in items if i[1] in ("ASSET_FAULT", "SIGNAL_FAILURE", "TRACK_BLOCKAGE") and i[3]})
        transports = sorted({i[3] for i in items if i[1] in ("DELAY", "LONG_DELAY", "CANCELLATION", "DIVERSION")})
        results.append(DetectionResult(
            transport_mode=mode, type="+".join(sorted(set(kinds))), location=loc, severity=severity(kinds),
            status="CONFIRMED_DISRUPTION" if confirmed else "POTENTIAL_DISRUPTION",
            confidence=confidence([i[0] for i in items], [i[4] for i in items]), evidence=evidence,
            affected_window_start=start, affected_window_end=start + timedelta(minutes=config.CORRELATION_WINDOW_MIN),
            affected_asset_ids=assets, affected_transport_ids=transports))
    return DetectionOutput(results=results, suppressed=suppressed)
