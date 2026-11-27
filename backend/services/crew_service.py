"""Crew duty-time calculations (pure)."""
from .. import config


def leg_hours(dep, arr) -> float:
    return (arr - dep).total_seconds() / 3600


def projected_duty(duty_before: float, leg_h: float, delay_min: int) -> float:
    return duty_before + leg_h + delay_min / 60 + config.CREW_REPORT_BUFFER_H


def duty_margin(c, leg_h: float, delay_min: int) -> float:
    """Hours left before max duty (negative == violation). `c` needs duty_hours_before/max_duty_hours."""
    return round(c.max_duty_hours - projected_duty(c.duty_hours_before, leg_h, delay_min), 2)


def find_standby(standby: list, role: str, qualification: str, base: str, leg_h: float, delay_min: int,
                 used: set[str]):
    """First available standby crew at base, qualified, within duty limits."""
    for c in sorted(standby, key=lambda x: x.duty_hours_before):
        if (c.id not in used and c.available and c.role == role and c.qualification == qualification
                and c.base == base and duty_margin(c, leg_h, delay_min) >= 0):
            return c
    return None
