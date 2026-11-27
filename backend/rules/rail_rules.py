"""RAIL-specific constraints and strategy labels (simulated values from config)."""
from .. import config

MODE = "RAIL"
ASSET_KIND = "RAKE"
MIN_CONNECTION_MIN = config.MIN_CONNECTION_MIN[MODE]
SWAP_DELAY_MIN = config.MIN_ASSET_SWAP_DELAY_MIN[MODE]
BUS_ALLOWED = True
STRATEGY_LABELS = {
    "REBOOK": "A) Alternative train service",
    "ASSET_SWAP": "B) Alternative route relief (spare rake)",
    "PARTIAL": "C) Passenger reallocation + bus bridge (simulated)",
    "RETIME": "D) Re-time cancelled train",
    "INTERLINE": "E) Rebook with partner operator",
}


def compatible(asset_family: str, required_family: str) -> bool:
    return asset_family == required_family


def must_ground_asset(fault: str) -> bool:
    return fault in {"SIGNAL_FAILURE", "TRACK_BLOCKAGE", "ENGINE_VIBRATION"}
