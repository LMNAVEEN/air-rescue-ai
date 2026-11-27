from . import air_rules, rail_rules


def rules_for(mode: str):
    return air_rules if mode == "AIR" else rail_rules
