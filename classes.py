# games/duel/content/classes.py
from typing import Optional


# Registry order drives selection. The Codex and quick help have distinct legacy orders.
CLASSES = {
    "warrior": {
        "name": "Warrior",
        "color": "#C69B6D",
        "description": "Master of physical combat. Excels at melee attacks and tanking damage. High HP and physical damage output.",
        "doc_order": 10,
        "base_stats": {"atk": 12, "int": 2, "def": 8, "crit": 5, "acc": 90, "eva": 5, "spirit": 0},
        "resources": {"hp": 110, "mp": 0, "energy": 0, "rage": 0, "rage_max": 100},
        "resource_display": {"primary": {"id": "rage", "label": "Rage", "color": "var(--rage-red)"}},
    },
    "mage": {
        "name": "Mage",
        "color": "#3FC7EB",
        "description": "Master of magic. Weak physical attacks but devastating spells. Uses Mana for powerful abilities.",
        "doc_order": 20,
        "base_stats": {"atk": 4, "int": 14, "def": 4, "crit": 8, "acc": 95, "eva": 6, "spirit": 0},
        "resources": {"hp": 90, "mp": 80, "energy": 0, "rage": 0, "rage_max": 0},
        "resource_display": {"primary": {"id": "mp", "label": "Mana", "color": "var(--mana-blue)"}},
    },
    "rogue": {
        "name": "Rogue",
        "color": "#FFF468",
        "description": "Elusive striker with exceptional evasion. Uses Energy and excels at stealthy burst damage. Starts every duel in Stealth for 3 turns.",
        "doc_order": 30,
        "base_stats": {"atk": 10, "int": 1, "def": 4, "crit": 8, "acc": 97, "eva": 9, "spirit": 0},
        "resources": {"hp": 95, "mp": 0, "energy": 100, "rage": 0, "rage_max": 0},
        "resource_display": {"primary": {"id": "energy", "label": "Energy", "color": "var(--energy-yellow)"}},
    },
    "warlock": {
        "name": "Warlock",
        "color": "#8788EE",
        "description": "Master of curses and demons. Uses Mana only and specializes in magical afflictions.",
        "doc_order": 50,
        "base_stats": {"atk": 3, "int": 15, "def": 7, "crit": 4, "acc": 96, "eva": 2, "spirit": 0},
        "resources": {"hp": 100, "mp": 100, "energy": 0, "rage": 0, "rage_max": 0},
        "resource_display": {"primary": {"id": "mp", "label": "Mana", "color": "var(--mana-blue)"}},
    },
    "druid": {
        "name": "Druid",
        "color": "#FF7C0A",
        "description": "Adaptive shapeshifter. Switches forms to access different resources and roles.",
        "doc_order": 40,
        "base_stats": {"atk": 6, "int": 6, "def": 5, "crit": 8, "acc": 95, "eva": 5, "spirit": 0},
        "resources": {"hp": 100, "mp": 80, "energy": 100, "rage": 0, "rage_max": 100},
        "resource_display": {"primary": {"id": "mp", "label": "Mana", "color": "var(--mana-blue)"}},
        "resource_notes": {
            "base": "Uses Mana with no form applied.",
            "bear_form": "Uses Rage in Bear Form.",
            "cat_form": "Uses Energy in Cat Form.",
            "moonkin_form": "Uses Mana in Moonkin Form.",
            "tree_form": "Uses Mana in Tree Form.",
        },
    },
    "paladin": {
        "name": "Paladin",
        "color": "#F48CBA",
        "description": "Holy warrior of the Light. Mixes weapon strikes, shielding, and support magic for balanced offense and defense.",
        "doc_order": 60,
        "help_order": 35,
        "base_stats": {"atk": 10, "int": 7, "def": 6, "crit": 5, "acc": 90, "eva": 3, "spirit": 10},
        "resources": {"hp": 100, "mp": 70, "energy": 0, "rage": 0, "rage_max": 0},
        "resource_display": {"primary": {"id": "mp", "label": "Mana", "color": "var(--mana-blue)"}},
    },
    "priest": {
        "name": "Priest",
        "color": "#FFFFFF",
        "description": "Faith-driven spellcaster. Balances direct holy casts, shadow damage-over-time pressure, and powerful healing to outlast foes.",
        "doc_order": 70,
        "base_stats": {"atk": 3, "int": 12, "def": 5, "crit": 7, "acc": 95, "eva": 4, "spirit": 20},
        "resources": {"hp": 95, "mp": 110, "energy": 0, "rage": 0, "rage_max": 0},
        "resource_display": {"primary": {"id": "mp", "label": "Mana", "color": "var(--mana-blue)"}},
    },
    "hunter": {
        "name": "Hunter",
        "color": "#AAD372",
        "description": "Agile ranged predator. Uses mana-fueled shots, anti-stealth utility, and one persistent animal companion at a time.",
        "doc_order": 80,
        "base_stats": {"atk": 12, "int": 0, "def": 5, "crit": 7, "acc": 96, "eva": 10, "spirit": 0},
        "resources": {"hp": 95, "mp": 50, "energy": 0, "rage": 0, "rage_max": 0},
        "resource_display": {"primary": {"id": "mp", "label": "Mana", "color": "var(--mana-blue)"}},
    },
    "shaman": {
        "name": "Shaman",
        "color": "#0070DD",
        "description": "Elemental mystic who chains shocks, shields with ancestral power, and summons totems.",
        "doc_order": 90,
        "base_stats": {"atk": 3, "int": 7, "def": 5, "crit": 8, "acc": 95, "eva": 3, "spirit": 5},
        "resources": {"hp": 95, "mp": 100, "energy": 0, "rage": 0, "rage_max": 0},
        "resource_display": {"primary": {"id": "mp", "label": "Mana", "color": "var(--mana-blue)"}},
    },
    "death_knight": {
        "name": "Death Knight",
        "color": "#C41E3A",
        "description": "Fallen champion forced to rise again. Drags enemies to the grave with diseases, gathers Runic Power, heals back recent wounds, and raises the dead to carry out their twisted deeds.",
        "doc_order": 100,
        "base_stats": {"atk": 11, "int": 4, "def": 8, "crit": 5, "acc": 92, "eva": 3, "spirit": 0},
        "resources": {"hp": 110, "mp": 0, "energy": 0, "rage": 0, "rage_max": 0, "runic_power": 0, "runic_power_max": 100},
        "resource_display": {"primary": {"id": "runic_power", "label": "Runic Power", "color": "var(--runic-cyan)"}},
    },
}


def normalize_class_id(class_id: object) -> Optional[str]:
    """Return a canonical class id when the selection is valid."""
    if not isinstance(class_id, str):
        return None
    normalized = class_id.strip().lower()
    if normalized in CLASSES:
        return normalized
    return None


def is_valid_class_id(class_id: object) -> bool:
    return normalize_class_id(class_id) is not None


def class_display_name(class_id: object, default: str = "Unknown Class") -> str:
    normalized = normalize_class_id(class_id)
    if not normalized:
        return default
    return CLASSES[normalized].get("name", default)
