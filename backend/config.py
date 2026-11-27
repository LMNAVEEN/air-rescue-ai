"""Central configuration: env, thresholds, scoring weights, durations.
No magic numbers in agents - everything tunable lives here. All figures are SIMULATED."""
import os
from datetime import datetime

try:  # optional .env support
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # pragma: no cover
    pass

# ---- environment ----
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
DB_URL = os.getenv("DB_URL", "sqlite:///./air_rescue.db")
USE_LIVE_WEATHER = os.getenv("USE_LIVE_WEATHER", "false").lower() == "true"
SIM_SEED = int(os.getenv("SIM_SEED", "42"))

# ---- live ops feed (external data provider, API-key protected) ----
FEED_URL = os.getenv("FEED_URL", "http://127.0.0.1:8020")
FEED_API_KEY = os.getenv("FEED_API_KEY", "ars-live-7f3c9a2e5b")
FEED_ENABLED = os.getenv("FEED_ENABLED", "true").lower() == "true"
FEED_POLL_SECONDS = int(os.getenv("FEED_POLL_SECONDS", "10"))
FEED_AUTO_INCIDENTS = os.getenv("FEED_AUTO_INCIDENTS", "false").lower() == "true"   # admin can toggle at runtime

# ---- accounts ----
AUTH_SECRET = os.getenv("AUTH_SECRET", "air-rescue-designathon-secret")
TOKEN_HOURS = 12
STAFF_ACCOUNTS = [   # (username, display name, role, password) - demo credentials, shown on the login page
    ("admin", "Asha Raman (Admin)", "admin", "admin123"),
    ("controller", "Vikram Nair (Ops Controller)", "controller", "control123"),
    ("controller2", "Meena Iyer (Ops Controller)", "controller", "control123"),
]

# ---- airline ----
OWN_AIRLINE = "AIR-RESCUE"
PARTNER_AIRLINE = "SkyLink (partner)"
FAMILY_SHARE = 0.12                 # share of seat-fills that are families travelling together
COST_INTERLINE_PER_PAX = 260.0      # interline rebooking onto a partner airline
MIN_PLANS = 3                       # the recovery agent aims for at least 3 validated options

# ---- plan stress test (Monte Carlo resilience) ----
STRESS_RUNS = 60
STRESS_P_ASSET_FAIL = 0.06          # replacement / re-timed aircraft develops a fault
STRESS_P_ALT_CANCEL = 0.02          # each alternative flight used is cancelled
STRESS_P_DELAY = 0.35               # each flight picks up a knock-on delay ...
STRESS_MEAN_DELAY_MIN = 20          # ... exponentially distributed with this mean

# Fixed simulated "now" so demos are repeatable.
SIM_NOW = datetime(2026, 3, 15, 6, 0, 0)
HUB_AIR = "MAA"
HUB_RAIL = "MAS"

# ---- detection thresholds ----
WIND_GUST_KMH_ALERT = 50.0
RAINFALL_MM_H_ALERT = 15.0
VISIBILITY_KM_ALERT = 2.0
DELAY_CONFIRM_MINUTES = 30
SENSOR_PERSISTENCE_N = 3            # consecutive abnormal readings required
VIBRATION_THRESHOLD_MM_S = 7.0      # engine vibration abnormal above this
SIGNAL_FAILURE_CONFIRMS = True      # signal failure / track blockage confirm directly
CORRELATION_WINDOW_MIN = 180
SOURCE_RELIABILITY = {"weather": 0.8, "flight_feed": 0.9, "train_feed": 0.9, "sensor": 0.95}
SEVERITY_LEVELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]

# ---- operating rules (Assumptions, simulated) ----
MAX_DUTY_HOURS = {"AIR": 10.0, "RAIL": 11.0}
MIN_REST_HOURS = {"AIR": 10.0, "RAIL": 8.0}
CREW_REPORT_BUFFER_H = 0.75
MIN_CONNECTION_MIN = {"AIR": 45, "RAIL": 15}
MIN_ASSET_SWAP_DELAY_MIN = {"AIR": 35, "RAIL": 50}   # ground time / detour to put replacement asset into service
MIN_TURNAROUND_MIN = {"AIR": 45, "RAIL": 60}               # minimum ground time; slack above it absorbs delay
CREW_LOW_MARGIN_H = 1.0                              # duty margin below this lowers confidence
RAIL_SIGNAL_DELAY_MIN = 150
AIR_DELAY_STATUS_MIN = 15                            # delay >= this marks transport DELAYED

# ---- cost model (simulated) ----
COST_REBOOK_PER_PAX = {"AIR": 120.0, "RAIL": 40.0}
COST_ASSET_SWAP = {"AIR": 6500.0, "RAIL": 2500.0}
COST_FERRY_PER_MIN = {"AIR": 45.0, "RAIL": 10.0}      # positioning a spare from its base (simulated)
REINSTATE_DELAY_MIN = {"AIR": 90, "RAIL": 60}         # re-time a cancelled service once conditions clear
COST_COMPENSATION_PER_PAX_HOUR = 15.0
COST_CANCELLED_PER_PAX = {"AIR": 220.0, "RAIL": 70.0}
COST_BUS_PER_PAX = 25.0
BUS_CAPACITY = 40
BUS_DELAY_MIN = 120
STRANDED_DELAY_PENALTY_MIN = 720
COST_STRANDED_PER_PAX = {"AIR": 400.0, "RAIL": 120.0}

# ---- scoring (Python, 0-100). Normalisation: ABSOLUTE baselines below, consistent for every plan ----
SCORE_WEIGHTS = {"passenger_impact": 0.35, "delay_reduction": 0.25, "cost_efficiency": 0.20, "operational_feasibility": 0.20}
SCORE_NORMALISATION = "absolute"   # recorded in CLAUDE_PLAN.md assumptions
COST_WORST = {"AIR": 40000.0, "RAIL": 12000.0}   # cost at/above this scores 0

# ---- confidence blend ----
CONFIDENCE_WEIGHTS = {"evidence_quality": 0.35, "data_completeness": 0.25, "validation_margin": 0.40}

# ---- maintenance (simulated) ----
REPAIR_HOURS_RANGE = {
    "ENGINE_VIBRATION": (6, 14), "HYDRAULIC": (4, 9), "AVIONICS": (3, 8),
    "SIGNAL_FAILURE": (3, 8), "TRACK_BLOCKAGE": (2, 6), "GENERIC": (2, 6),
}
MAINT_TEAM = {"AIR": "Line Maintenance Team A (simulated)", "RAIL": "Signal & Telecom Team (simulated)"}
PRIORITY_BY_SEVERITY = {"LOW": "P4", "MEDIUM": "P3", "HIGH": "P2", "CRITICAL": "P1"}

# ---- misc ----
DEMO_ASSET_SIM = "AC101"
# Seat-allocation priority (lower = served first): disability / medical, unaccompanied minors, elderly, VIP,
# then families (kept together as one unit), then connecting passengers, then everyone else.
PRIORITY_RANK = {"MOBILITY": 0, "MEDICAL": 0, "UNACCOMPANIED_MINOR": 1, "ELDERLY": 2, "VIP": 3, "NONE": 9}
PRIORITY_LABEL = {"MOBILITY": "Disability / wheelchair", "MEDICAL": "Medical assistance", "UNACCOMPANIED_MINOR": "Unaccompanied minor",
                  "ELDERLY": "Senior citizen", "VIP": "VIP", "NONE": "Standard"}
ALT_HORIZON_HOURS = 14

