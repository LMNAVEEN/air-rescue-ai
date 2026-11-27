"""Static simulated reference data (all SIMULATED)."""

AIRPORTS = ["MAA", "DEL", "BOM", "BLR", "HYD", "CCU", "COK", "AMD", "PNQ", "GOI"]
# route -> (block minutes, short_haul)
AIR_ROUTES = {
    "BLR": (70, True), "HYD": (85, True), "COK": (80, True), "GOI": (95, False),
    "PNQ": (115, False), "BOM": (130, False), "CCU": (140, False), "AMD": (150, False), "DEL": (175, False),
}
AIR_ROUTE_WEIGHTS = {"BLR": 5, "HYD": 3, "COK": 3, "GOI": 2, "PNQ": 2, "BOM": 4, "CCU": 3, "AMD": 2, "DEL": 5}

STATIONS = ["MAS", "SBC", "HYB", "CBE", "MDU", "TPJ", "ERS", "NDLS", "BZA", "VSKP"]
RAIL_ROUTES = {  # destination -> (run minutes, corridor)
    "SBC": (240, "MAS-SBC"), "CBE": (300, "MAS-CBE"), "MDU": (330, "MAS-MDU"),
    "BZA": (300, "MAS-BZA"), "TPJ": (270, "MAS-TPJ"),
}
RAIL_ROUTE_WEIGHTS = {"SBC": 4, "CBE": 3, "MDU": 3, "BZA": 3, "TPJ": 2}

FIRST = ["Aarav", "Priya", "Karthik", "Meena", "Rohan", "Divya", "Arjun", "Lakshmi", "Vikram", "Sneha",
         "Suresh", "Anita", "Rahul", "Kavya", "Manoj", "Nisha", "Sanjay", "Pooja", "Ravi", "Deepa",
         "Imran", "Fatima", "John", "Maria", "Gopal", "Harini", "Ishaan", "Jaya", "Kiran", "Latha"]
LAST = ["Kumar", "Sharma", "Iyer", "Nair", "Reddy", "Patel", "Singh", "Menon", "Das", "Rao",
        "Pillai", "Gupta", "Joshi", "Naidu", "Shah", "Mehta", "Bose", "Khan", "Fernandes", "Raman"]
PRIORITY_POOL = (["NONE"] * 90 + ["ELDERLY"] * 3 + ["MOBILITY"] * 2 + ["UNACCOMPANIED_MINOR"] * 2 +
                 ["MEDICAL"] * 1 + ["VIP"] * 2)
LANGS = ["EN"] * 7 + ["TA"] * 2 + ["HI"]

# Weather fixtures (cached fallback when offline). Simulated.
WEATHER_FIXTURES = {
    "MAA": {"normal": {"rainfall_mm_h": 1.0, "wind_gust_kmh": 18.0, "visibility_km": 9.0},
            "storm": {"rainfall_mm_h": 32.0, "wind_gust_kmh": 58.0, "visibility_km": 1.5}},
    "DEL": {"normal": {"rainfall_mm_h": 0.0, "wind_gust_kmh": 10.0, "visibility_km": 6.0},
            "fog": {"rainfall_mm_h": 0.5, "wind_gust_kmh": 8.0, "visibility_km": 0.6}},
    "MAS": {"normal": {"rainfall_mm_h": 0.5, "wind_gust_kmh": 12.0, "visibility_km": 9.0},
            "storm": {"rainfall_mm_h": 28.0, "wind_gust_kmh": 45.0, "visibility_km": 2.5}},
}
DEFAULT_WEATHER = {"rainfall_mm_h": 1.0, "wind_gust_kmh": 15.0, "visibility_km": 9.0}

FAULT_CATALOG = {  # fault -> (component, simulated procedure)
    "ENGINE_VIBRATION": ("Engine #1 fan assembly", "Borescope inspection + fan balance check (simulated)"),
    "HYDRAULIC": ("Hydraulic system B", "Pressure test + seal replacement (simulated)"),
    "AVIONICS": ("Flight management computer", "FMC reset + diagnostics (simulated)"),
    "SIGNAL_FAILURE": ("Colour-light signal controller", "Controller swap + interlocking test (simulated)"),
    "TRACK_BLOCKAGE": ("Track section", "Track clearance + inspection (simulated)"),
    "GENERIC": ("Unspecified component", "General inspection (simulated)"),
}
