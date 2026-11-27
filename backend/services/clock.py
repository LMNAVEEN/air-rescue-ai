"""Simulated operations clock. Demo time starts 90 min after SIM_NOW (07:30 local, simulated)."""
from datetime import datetime, timedelta

from .. import config

_offset_minutes = 90


def now() -> datetime:
    return config.SIM_NOW + timedelta(minutes=_offset_minutes)


def reset() -> None:
    global _offset_minutes
    _offset_minutes = 90
