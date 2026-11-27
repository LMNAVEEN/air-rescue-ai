"""AIR-specific constraints and strategy labels (simulated values from config)."""
from .. import config

MODE = "AIR"
ASSET_KIND = "AIRCRAFT"
MIN_CONNECTION_MIN = config.MIN_CONNECTION_MIN[MODE]
SWAP_DELAY_MIN = config.MIN_ASSET_SWAP_DELAY_MIN[MODE]
BUS_ALLOWED = False
STRATEGY_LABELS = {
    "ASSET_SWAP": "A) Aircraft reassignment",
    "REBOOK": "B) Passenger rebooking",
    "PARTIAL": "C) Partial flight recovery",
    "RETIME": "D) Re-time cancelled flight",
    "INTERLINE": "E) Rebook with partner airline",
}


def compatible(asset_family: str, required_family: str) -> bool:
    return asset_family == required_family


def must_ground_asset(fault: str) -> bool:
    """Engine/hydraulic/avionics faults ground the aircraft until cleared."""
    return fault in {"ENGINE_VIBRATION", "HYDRAULIC", "AVIONICS"}
