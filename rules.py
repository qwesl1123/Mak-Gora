# games/duel/engine/rules.py
from typing import Dict

def clamp(x: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, x))

def hit_chance(acc: int, eva: int) -> int:
    """Ordinary champion and pet attacks use effective stats in percentage points."""
    return clamp(acc - eva, 15, 95)

def mitigate(raw: int, defense: int) -> int:
    # diminishing-returns mitigation curve
    effective_stat = max(defense, 0)
    return int(raw * (40 / (40 + effective_stat)))

def minimum_damage(raw: int, damage: int) -> int:
    """Universal minimum: a hit with any raw damage never rounds down to nothing.

    Use it wherever a hit is scaled or reduced. Misses, immunity and shields
    are decided elsewhere, so they still bring the damage to 0.
    """
    return max(1, damage) if raw > 0 else damage

def base_damage(atk: int, scaling: float, power: int) -> int:
    # power could be dice roll or derived from it
    return int((atk * scaling) + power)
