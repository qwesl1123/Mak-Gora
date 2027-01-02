# games/duel/engine/effects.py
from __future__ import annotations

import re
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple, TypedDict

from .combat_log import participant_ref, status_changes
from .models import PetState, PlayerState
from ..content.balance import CRITICAL_MULTIPLIER, DEFAULTS
from ..content.classes import CLASSES
from ..content.pets import PETS
from .damage_events import make_passive_damage_event
from .damage_types import (
    DAMAGE_SOURCE_DOT_TICK,
    DAMAGE_SOURCE_ON_HIT_PROC,
    DAMAGE_SOURCE_STRIKE_AGAIN,
    SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL,
    subschool_resistance_stat,
)
from .dice import roll
from .rules import base_damage as calc_base_damage, minimum_damage, mitigate


class PlayerProducedHealingEvent(TypedDict, total=False):
    """Queued end-of-turn HP healing explicitly produced by a player."""

    producer_sid: str
    recipient: PlayerState | PetState
    recipient_label: str
    requested_healing: int
    source_name: str
    source_id: str | None
    source_kind: str
    normal_log_source_name: str
    # Resources are already restored locally in effects.py. These values only
    # preserve the existing combined recovery-log wording after deferred HP
    # healing resolves; the player-healing resolver never applies resources.
    already_applied_resource_recoveries: Dict[str, int]


RESOLUTION_LAYERS: Dict[str, List[str]] = {
    "pre_action_state": [
        "form",
        "stealth",
        "pet_presence",
        "proc_available",
        "preexisting_buff",
        "preexisting_debuff",
    ],
    "action_selection_modifiers": [
        "cooldown_gate",
        "resource_gate",
        "proc_gate",
        "state_gate",
        "command_validation",
    ],
    "action_denial": [
        "stun",
        "freeze",
        "fear",
        "cannot_act",
        "silence",
    ],
    "pre_resolution_protection": [
        "immune_all",
        "magic_immunity",
        "single_target_protection",
        "stealth_protection",
    ],
    "target_resolution": [
        "redirect",
        "reveal",
        "retarget",
    ],
    "hit_resolution": [
        "accuracy_check",
        "evasion",
        "blink_like",
        "single_target_miss",
    ],
    "damage_modification": [
        "armor_mitigation",
        "magic_resist_mitigation",
        "damage_reduction",
        "damage_amplification",
        "ignore_armor",
        "ignore_magic_resist",
    ],
    "damage_application": [
        "direct_damage",
        "direct_heal",
        "absorb_application",
        "absorb_consumption",
        "resource_restore",
    ],
    "post_damage_reactions": [
        "break_on_damage",
        "lifesteal",
        "rage_on_damage",
        "on_hit_resource_gain",
        "on_damage_trigger",
    ],
    "effect_application": [
        "buff_application",
        "debuff_application",
        "dot_application",
        "hot_application",
        "proc_grant",
        "proc_consume",
        "summon_application",
        "pet_command_application",
        "dispel_application",
        "effect_refresh",
        "effect_removal",
    ],
    "end_of_turn": [
        "dot_tick",
        "hot_tick",
        "resource_tick",
        "pet_phase",
        "duration_decrement",
        "expiry_cleanup",
        "pet_cleanup",
        "winner_check",
    ],
}

ENGINE_RESOLUTION_ORDER: List[str] = [
    "pre_action_state",
    "action_selection_modifiers",
    "action_denial",
    "pre_resolution_protection",
    "target_resolution",
    "hit_resolution",
    "damage_modification",
    "damage_application",
    "post_damage_reactions",
    "effect_application",
    "end_of_turn",
]

# The ``tick_proc`` of Moonfire and Sunfire. Every tick that reaches the enemy
# champion rolls for it while the caster is in the form it requires.
_SHOOTING_STARS: Dict[str, Any] = {
    "effect_id": "shooting_stars",
    "chance": 0.15,
    "requires_form": "moonkin_form",
    "resets_cooldown": "starsurge",
    "log": "Has Shooting Stars!",
}

EFFECT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "hot_streak": {
        "type": "status",
        "name": "Hot Streak",
        "duration": 3,
        "flags": {"hot_streak": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "die_by_sword": {
        "type": "status",
        "name": "Die by the Sword",
        "duration": 2,
        "flags": {"immune_physical": True},
        "tags": ["immune_part"],
        "resolution_layer": "pre_resolution_protection",
    },
    "die_by_sword_mitigation": {
        "type": "mitigation",
        "name": "Die by the Sword",
        "duration": 2,
        "value": 0.3,
        "tags": ["damage_reduction"],
        "resolution_layer": "damage_modification",
    },
    "iceblock": {
        "type": "status",
        "name": "Ice Block",
        "duration": 3,
        "dispellable": True,
        "school": "magical",
        "subschool": "frost",
        "flags": {"immune_all": True, "stunned": True},
        "tags": ["immune_all"],
        "display": {
            "war_council": True,
            "label": "Immune",
            "color": "#3385cc",
            "priority": 90,
        },
        "regen": {"hp_pct": 11, "mp": 25},
        "resolution_layer": "pre_resolution_protection",
    },
    "cloak_of_shadows": {
        "type": "status",
        "name": "Cloak of Shadows",
        "duration": 2,
        "flags": {"immune_magic": True},
        "tags": ["immune_part"],
        "resolution_layer": "pre_resolution_protection",
    },
    "soul_harvest": {
        "type": "stat_mod",
        "name": "Soul Harvest",
        "category": "buff",
        "school": "physical",
        "dispellable": False,
        "persists_until_consumed": True,
        "stackable": True,
        "max_stacks": 5,
        "stat": "atk",
        "bonus_per_stack": 0.10,
        "tags": ["proc"],
        "resolution_layer": "pre_action_state",
    },
    "item_passive_template": {
        "type": "item_passive",
        "name": "Item Passive",
        "duration": 999,
        "school": "magical",
        "dispellable": False,
    },
    "burn": {
        "type": "burn",
        "name": "Burn",
        "duration": 3,
        "category": "dot",
        "school": "magical",
        "subschool": "fire",
        "dispellable": True,
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "agony": {
        "type": "dot",
        "name": "Agony",
        "duration": 10,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "dispellable": False,
        "tick_damage": 1,
        "tick_ramp": {"step": 1, "max": 10},
        "ignore_mitigation": True,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "corruption": {
        "type": "dot",
        "name": "Corruption",
        "duration": 7,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "dispellable": True,
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "unstable_affliction": {
        "type": "dot",
        "name": "Unstable Affliction",
        "dispel_damage": {"scaling": {"int": 0.7}, "dice": {"type": "d6", "power_on": "roll"}},
        "duration": 8,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "dispellable": True,
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "demonic_circle": {
        "type": "status",
        "name": "Demonic Circle",
        "duration": 999,
        "persists_until_consumed": True,
        "on_reapply": "refresh",
        "flags": {"demonic_circle": True},
        "resolution_layer": "pre_action_state",
    },
    "stunned": {
        "type": "status",
        "name": "Stunned",
        "duration": 1,
        "flags": {"stunned": True},
        "tags": ["incapacitating_cc"],
        "cant_act_reason": "stunned",
        "display": {
            "war_council": True,
            "label": "Stunned",
            "color": "#cc3333",
            "priority": 85,
        },
        "resolution_layer": "action_denial",
    },
    "feared": {
        "type": "status",
        "name": "Fear",
        "duration": 2,
        "category": "cc",
        "school": "magical",
        "subschool": "shadow",
        "harmful": True,
        "flags": {"break_on_damage": True},
        "tags": ["incapacitating_cc", "break_on_damage"],
        "cant_act_reason": "feared",
        "display": {
            "war_council": True,
            "label": "Feared",
            "color": "#9B59B6",
            "priority": 83,
        },
        "resolution_layer": "action_denial",
    },
    "ring_of_ice_freeze": {
        "type": "status",
        "name": "Ring of Ice",
        "duration": 2,
        "category": "cc",
        "school": "magical",
        "subschool": "frost",
        "harmful": True,
        "flags": {"stunned": True, "break_on_damage": True},
        "tags": ["incapacitating_cc", "break_on_damage"],
        "cant_act_reason": "frozen",
        "display": {
            "war_council": True,
            "label": "Frozen",
            "color": "#79C7FF",
            "priority": 84,
        },
        "resolution_layer": "action_denial",
    },
    "stealth": {
        "type": "stealth",
        "name": "Stealth",
        "duration": 3,
        "on_reapply": "refresh",
        "dispellable": False,
        "school": "magical",
        "flags": {"stealthed": True},
        "tags": ["stealth"],
        "break_on_damage_over": 5,
        "display": {
            "war_council": True,
            "label": "Stealthed",
            "color": "#FFF468",
            "priority": 80,
        },
        "resolution_layer": "pre_resolution_protection",
    },
    "blink": {
        "type": "status",
        "name": "Blink",
        "duration": 2,
        "flags": {"blinked": True, "untargetable": True},
        "tags": ["blink_like"],
        "display": {
            "war_council": True,
            "label": "Blinked",
            "priority": 78,
        },
        "resolution_layer": "hit_resolution",
    },
    "demonic_gateway": {
        "type": "status",
        "name": "Demonic Gateway",
        "duration": 2,
        "flags": {"blinked": True, "untargetable": True},
        "miss_log": "Target fled through the portal — Miss.",
        "tags": ["blink_like"],
        "display": {
            "war_council": True,
            "label": "Teleported",
            "priority": 78,
        },
        "resolution_layer": "hit_resolution",
    },
    "teleport": {
        "type": "status",
        "name": "Demonic Circle: Teleport",
        "duration": 2,
        "flags": {"blinked": True, "untargetable": True},
        "miss_log": "Target returned to their dark ward — Miss.",
        "tags": ["blink_like"],
        "display": {
            "war_council": True,
            "label": "Teleported",
            "priority": 78,
        },
        "resolution_layer": "hit_resolution",
    },
    "disengage": {
        "type": "status",
        "name": "Disengage",
        "duration": 2,
        "flags": {"blinked": True, "untargetable": True, "incoming_single_target_miss": True},
        "miss_log": "Target leaps away — Miss.",
        "tags": ["blink_like"],
        "display": {
            "war_council": True,
            "label": "Disengaged",
            "priority": 78,
        },
        "resolution_layer": "hit_resolution",
    },
    "evasion": {
        "type": "status",
        "name": "Evasion",
        "duration": 2,
        "flags": {"evade_all": True},
        "resolution_layer": "hit_resolution",
    },
    "ambush": {
        "type": "status",
        "name": "Ambush",
        "duration": 3,
        "on_reapply": "refresh",
        "flags": {"ambush_ready": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "shot_in_the_dark": {
        "type": "status",
        "name": "Shot in the Dark",
        "duration": 5,
        "school": "physical",
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "venom_flask": {
        "type": "dot",
        "name": "Venom Flask",
        "duration": 5,
        "category": "dot",
        "school": "magical",
        "subschool": "nature",
        "dispellable": True,
        "dispel_kind": "poison",
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "crimson_vial": {
        "type": "status",
        "name": "Crimson Vial",
        "duration": 4,
        "school": "physical",
        "dispellable": False,
        "regen": {"hp_pct": 30, "hp_pct_turns": 4},
        "healing_producer": "player",
        "healing_source_name": "Crimson Vial",
        "tags": ["hot"],
        "resolution_layer": "end_of_turn",
    },
    "thistle_tea": {
        "type": "status",
        "name": "Thistle Tea",
        "duration": 3,
        "regen": {"energy": 30},
    },
    "crusader_empower": {
        "type": "status",
        "name": "Crusader's Might",
        "duration": 5,
        "damage_mult": 1.2,
        "empower_log": "Empowered by Crusader's Might!",
        "flags": {"empower_next_offense": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "deaths_bargain": {
        "type": "status",
        "name": "Death's Bargain",
        "duration": 999,
        "category": "buff",
        "school": "magical",
        "harmful": False,
        "dispellable": False,
        "persists_until_consumed": True,
        "damage_mult": 1.15,
        "empower_log": "Death's Bargain empowers the attack!",
        "flags": {"empower_next_offense": True},
        "tags": ["proc"],
        "resolution_layer": "damage_modification",
    },
    "paladin_final_verdict_empowered": {
        "type": "status",
        "name": "Final Verdict Empowered",
        "duration": 5,
        "flags": {"paladin_final_verdict_empowered": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "dark_pact": {
        "type": "status",
        "name": "Dark Pact",
        "duration": 3,
        "category": "absorb",
        "dispellable": True,
        "dispel_kind": "magical",
        "school": "magical",
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "unending_resolve": {
        "type": "status",
        "name": "Unending Resolve",
        "duration": 1,
        "dispellable": True,
        "school": "magical",
        "flags": {"immune_all": True},
        "tags": ["immune_all"],
        "display": {
            "war_council": True,
            "label": "Immune",
            "color": "#7A5AF8",
            "priority": 90,
        },
        "resolution_layer": "pre_resolution_protection",
    },
    "divine_shield": {
        "type": "status",
        "name": "Divine Shield",
        "duration": 3,
        "dispellable": True,
        "school": "magical",
        "subschool": "holy",
        "flags": {"immune_all": True},
        "tags": ["immune_all"],
        "display": {
            "war_council": True,
            "label": "Immune",
            "color": "#F48CBA",
            "priority": 90,
        },
        "resolution_layer": "pre_resolution_protection",
    },
    "shield_of_vengeance": {
        "type": "status",
        "name": "Shield of Vengeance",
        "duration": 3,
        "category": "absorb",
        "dispellable": True,
        "school": "magical",
        "subschool": "holy",
        "flags": {"shield_of_vengeance": True},
        "absorbed": 0,
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "ignore_pain": {
        "type": "status",
        "name": "Ignore Pain",
        "duration": 8,
        "category": "absorb",
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "shielded": {
        "type": "status",
        "name": "Shielded",
        "duration": 2,
        "category": "absorb",
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "power_word_shield": {
        "type": "status",
        "name": "Power Word: Shield",
        "duration": 8,
        "category": "absorb",
        "dispellable": True,
        "school": "magical",
        "subschool": "holy",
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "clarity_of_mind": {
        "type": "status",
        "name": "Clarity of Mind",
        "duration": 4,
        "category": "buff",
        "dispellable": True,
        "school": "magical",
        "subschool": "holy",
        "stackable": True,
        "max_stacks": 2,
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "ice_barrier": {
        "type": "status",
        "name": "Ice Barrier",
        "duration": 8,
        "category": "absorb",
        "dispellable": True,
        "school": "magical",
        "subschool": "frost",
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "mind_blast_empowered": {
        "type": "status",
        "name": "Mind Blast Empowered",
        "duration": 5,
        "flags": {"mind_blast_empowered": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "shadowy_insight": {
        "type": "status",
        "name": "Shadowy Insight",
        "duration": 5,
        "flags": {"shadowy_insight": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "vampiric_touch": {
        "type": "dot",
        "name": "Vampiric Touch",
        "duration": 4,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "dispellable": True,
        "tick_damage": 1,
        "lifesteal_pct": 0.4,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "devouring_plague": {
        "type": "dot",
        "name": "Devouring Plague",
        "duration": 7,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "dispellable": True,
        "tick_damage": 1,
        "lifesteal_pct": 1.0,
        "refresh_only": True,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "pain_suppression": {
        "type": "mitigation",
        "name": "Pain Suppression",
        "duration": 3,
        "value": 0.4,
        "dispellable": True,
        "school": "magical",
        "subschool": "holy",
        "tags": ["damage_reduction"],
        "resolution_layer": "damage_modification",
    },
    "mindgames": {
        "type": "status",
        "name": "Mindgames",
        "duration": 1,
        "category": "debuff",
        "school": "magical",
        "subschool": "shadow",
        "harmful": True,
        "flags": {"mindgames": True},
        # Below crowd control, which matters more, and above stealth and forms.
        "display": {
            "war_council": True,
            "label": "Mindgamed",
            "color": "#A366FF",
            "priority": 82,
        },
        "resolution_layer": "damage_modification",
    },
    "shadowfiend": {
        "type": "status",
        "name": "Shadowfiend",
        "duration": 5,
        "school": "magical",
        "subschool": "shadow",
        "flags": {"shadowfiend": True},
        "resolution_layer": "effect_application",
    },
    "dragon_roar_bleed": {
        "type": "dot",
        "name": "Dragon Roar Bleed",
        "duration": 4,
        "category": "dot",
        "school": "physical",
        "dispellable": False,
        "tick_damage": 1,
        "tags": ["dot", "bleed"],
        "resolution_layer": "end_of_turn",
    },
    "avenging_wrath": {
        "type": "status",
        "name": "Avenging Wrath",
        "duration": 4,
        "dispellable": True,
        "school": "magical",
        "subschool": "holy",
        "outgoing_damage_mult": 1.2,
        "empower_log": "Empowered by Avenging Wrath!",
        "flags": {"avenging_wrath": True},
        "display": {
            "war_council": True,
            "label": "Empowered",
            "color": "#F48CBA",
            "priority": 70,
        },
        "resolution_layer": "damage_modification",
    },
    "bear_form": {
        "type": "form",
        "name": "Bear Form",
        "duration": 999,
        "flags": {"form": "bear", "bear_form": True},
        "tags": ["form"],
        "display": {
            "war_council": True,
            "label": "Bear Form",
            "color": "#FF7C0A",
            "priority": 75,
        },
        "resolution_layer": "pre_action_state",
    },
    "bear_form_stats": {
        "type": "stat_mods",
        "name": "Bear Form",
        "duration": 999,
        "mods": {"atk": 1, "def": 15, "eva": -2, "physical_reduction": 3},
    },
    "cat_form": {
        "type": "form",
        "name": "Cat Form",
        "duration": 999,
        "flags": {"form": "cat", "cat_form": True},
        "tags": ["form"],
        "display": {
            "war_council": True,
            "label": "Cat Form",
            "color": "#FF7C0A",
            "priority": 75,
        },
        "resolution_layer": "pre_action_state",
    },
    "cat_form_stats": {
        "type": "stat_mods",
        "name": "Cat Form",
        "duration": 999,
        "mods": {"atk": 3, "def": 1, "crit": 2, "acc": 2, "eva": 2},
    },
    "moonkin_form": {
        "type": "form",
        "name": "Moonkin Form",
        "duration": 999,
        "flags": {"form": "moonkin", "moonkin_form": True},
        "tags": ["form"],
        "display": {
            "war_council": True,
            "label": "Moonkin Form",
            "color": "#FF7C0A",
            "priority": 75,
        },
        "resolution_layer": "pre_action_state",
    },
    "moonkin_form_stats": {
        "type": "stat_mods",
        "name": "Moonkin Form",
        "duration": 999,
        "mods": {"int": 6, "crit": 1, "acc": 5},
    },
    "tree_form": {
        "type": "form",
        "name": "Tree Form",
        "duration": 999,
        "flags": {"form": "tree", "tree_form": True},
        "tags": ["form"],
        "display": {
            "war_council": True,
            "label": "Tree Form",
            "color": "#FF7C0A",
            "priority": 75,
        },
        "resolution_layer": "pre_action_state",
    },
    "tree_form_stats": {
        "type": "stat_mods",
        "name": "Tree Form",
        "duration": 999,
        "mods": {"int": 2, "def": 3, "magic_resist": 2},
    },
    "rip_ready": {
        "type": "status",
        "name": "Rip Ready",
        "duration": 3,
        "on_reapply": "refresh",
        "flags": {"rip_ready": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "starfire_ready": {
        "type": "status",
        "name": "Starfire Ready",
        "duration": 3,
        "on_reapply": "refresh",
        "flags": {"starfire_ready": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "shooting_stars": {
        "type": "status",
        "name": "Shooting Stars",
        "duration": 3,
        "on_reapply": "refresh",
        "free_cost": {"resource": "mp", "abilities": ["starsurge"], "consumed": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "moonfire": {
        "type": "dot",
        "name": "Moonfire",
        "duration": 5,
        "category": "dot",
        "school": "magical",
        "subschool": "arcane",
        "dispellable": True,
        "tick_damage": 1,
        "tick_proc": _SHOOTING_STARS,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "sunfire": {
        "type": "dot",
        "name": "Sunfire",
        "duration": 5,
        "category": "dot",
        "school": "magical",
        "subschool": "nature",
        "dispellable": True,
        "tick_damage": 1,
        "tick_proc": _SHOOTING_STARS,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "starfall": {
        "type": "status",
        "name": "Starfall",
        "duration": 3,
        "on_reapply": "refresh",
        "school": "magical",
        "subschool": "arcane",
        # It lies on the battlefield and not on its caster, so nothing dispels it.
        "dispellable": False,
        "resolution_layer": "end_of_turn",
    },
    "celestial_alignment": {
        "type": "status",
        "name": "Celestial Alignment",
        "duration": 3,
        "on_reapply": "refresh",
        "category": "buff",
        "dispellable": True,
        "school": "magical",
        "subschool": "arcane",
        "free_cost": {"resource": "mp", "spell_schools": ["nature", "arcane"]},
        "outgoing_damage_mult": 1.2,
        "outgoing_damage_schools": ["nature", "arcane"],
        "empower_log": "Empowered by Celestial Alignment!",
        "resolution_layer": "damage_modification",
    },
    "rip": {
        "type": "dot",
        "name": "Rip",
        "duration": 4,
        "category": "dot",
        "school": "physical",
        "dispellable": False,
        "tick_damage": 1,
        "tags": ["dot", "bleed"],
        "resolution_layer": "end_of_turn",
    },
    "rake": {
        "type": "dot",
        "name": "Rake",
        "duration": 5,
        "category": "dot",
        "school": "physical",
        "dispellable": False,
        "tick_damage": 1,
        "tags": ["dot", "bleed"],
        "resolution_layer": "end_of_turn",
    },
    "thrash": {
        "type": "dot",
        "name": "Thrash",
        "duration": 4,
        "category": "dot",
        "school": "physical",
        "dispellable": False,
        "tick_damage": 1,
        "tags": ["dot", "bleed"],
        "resolution_layer": "end_of_turn",
    },
    "primal_wrath": {
        "type": "dot",
        "name": "Primal Wrath",
        "duration": 4,
        "category": "dot",
        "school": "physical",
        "dispellable": False,
        "tick_damage": 1,
        "tags": ["dot", "bleed"],
        "resolution_layer": "end_of_turn",
    },
    "tigers_fury": {
        "type": "status",
        "name": "Tiger's Fury",
        "duration": 3,
        "on_reapply": "refresh",
        "category": "buff",
        "dispellable": False,
        "outgoing_damage_mult": 1.2,
        "outgoing_damage_schools": ["physical"],
        "empower_log": "Empowered by Tiger's Fury!",
        "resolution_layer": "damage_modification",
    },
    "natures_swiftness": {
        "type": "status",
        "name": "Nature's Swiftness",
        "duration": 4,
        "on_reapply": "refresh",
        "category": "buff",
        "dispellable": True,
        "school": "magical",
        "subschool": "nature",
        "free_cost": {"resource": "mp", "abilities": ["wild_growth", "regrowth", "rejuvenation"], "consumed": True},
        "resolution_layer": "action_selection_modifiers",
    },
    "barkskin": {
        "type": "mitigation",
        "name": "Barkskin",
        "duration": 3,
        "value": 0.35,
        "tags": ["damage_reduction"],
        "resolution_layer": "damage_modification",
    },
    "ironbark": {
        "type": "mitigation",
        "name": "Ironbark",
        "duration": 3,
        "on_reapply": "refresh",
        "value": 0.3,
        "dispellable": True,
        "school": "magical",
        "subschool": "nature",
        "tags": ["damage_reduction"],
        "resolution_layer": "damage_modification",
    },
    "icebound_fortitude": {
        "type": "mitigation",
        "name": "Icebound Fortitude",
        "duration": 3,
        "on_reapply": "refresh",
        "value": 0.2,
        "dispellable": False,
        "flags": {"immune_stun": True},
        "tags": ["damage_reduction"],
        "resolution_layer": "damage_modification",
    },
    "dark_simulacrum": {
        "type": "status",
        "name": "Dark Simulacrum",
        # The stolen ability is ready on the four turns after this one.
        "duration": 5,
        "stolen_name": "ability",
        "dispellable": False,
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "lichborne": {
        "type": "status",
        "name": "Lichborne",
        "duration": 2,
        "on_reapply": "refresh",
        "entity_type": "undead",
        "heal_damage_dealt_pct": 50,
        "dispellable": False,
        "flags": {"immune_fear": True},
        "tags": ["immune_part"],
        "display": {
            "war_council": True,
            "label": "Undead",
            "color": "#C41E3A",
            "priority": 75,
        },
        "resolution_layer": "pre_resolution_protection",
    },
    "ironfur": {
        "type": "stat_mods",
        "name": "Ironfur",
        "duration": 3,
        "on_reapply": "refresh",
        "mods": {"physical_reduction": 5},
        "resolution_layer": "damage_modification",
    },
    "typhoon_disoriented": {
        "type": "status",
        "name": "Typhoon",
        "duration": 2,
        "school": "magical",
        "subschool": "nature",
        "harmful": True,
        "flags": {"forced_miss": True},
        "category": "debuff",
        # Like Mindgames, it is shown below crowd control and above stealth and forms.
        "display": {
            "war_council": True,
            "label": "Knocked Back",
            "color": "#FF7C0A",
            "priority": 81,
        },
        "resolution_layer": "action_selection_modifiers",
    },
    "cyclone": {
        "type": "status",
        "name": "Cyclone",
        "duration": 3,
        "school": "magical",
        "subschool": "nature",
        "flags": {"cycloned": True, "stunned": True, "immune_all": True},
        "tags": ["incapacitating_cc"],
        "display": {
            "war_council": True,
            "label": "CYCLONED",
            "color": "#FFB347",
            "priority": 95,
        },
        "resolution_layer": "action_denial",
    },
    "frenzied_regeneration": {
        "type": "status",
        "name": "Frenzied Regeneration",
        "duration": 4,
        "dispellable": False,
        "regen": {"hp_pct": 0},
        "tags": ["hot"],
        "resolution_layer": "end_of_turn",
    },
    "regrowth": {
        "type": "status",
        "name": "Regrowth",
        "duration": 5,
        "category": "hot",
        "dispellable": True,
        "school": "magical",
        "subschool": "nature",
        "regen": {"hp": 0},
        "tags": ["hot"],
        "resolution_layer": "end_of_turn",
    },
    "rejuvenation": {
        "type": "status",
        "name": "Rejuvenation",
        "duration": 5,
        "on_reapply": "refresh",
        "category": "hot",
        "dispellable": True,
        "school": "magical",
        "subschool": "nature",
        "regen": {"hp": 0},
        "tags": ["hot"],
        "resolution_layer": "end_of_turn",
    },
    "wildfire_burn": {
        "type": "dot",
        "name": "Wildfire Burn",
        "duration": 2,
        "category": "dot",
        "school": "magical",
        "subschool": "fire",
        "dispellable": True,
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "frost_fever": {
        "type": "dot",
        "name": "Frost Fever",
        "duration": 6,
        "category": "dot",
        "school": "magical",
        "subschool": "frost",
        "dispellable": True,
        "dispel_kind": "disease",
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "blood_plague": {
        "type": "dot",
        "name": "Blood Plague",
        "duration": 6,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "dispellable": True,
        "dispel_kind": "disease",
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "virulent_plague": {
        "type": "dot",
        "name": "Virulent Plague",
        "duration": 4,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "dispellable": True,
        "dispel_kind": "disease",
        "tick_damage": 1,
        "tags": ["dot"],
        "resolution_layer": "end_of_turn",
    },
    "arcane_surge": {
        "type": "status",
        "name": "Arcane Surge",
        "duration": 3,
        "flags": {"arcane_shot_empowered": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "earth_shock": {
        "type": "status",
        "name": "Earth Shock",
        "duration": 2,
        "school": "magical",
        "subschool": "nature",
        "harmful": True,
        "flags": {"forced_miss_single_target": True},
        "category": "debuff",
        "resolution_layer": "action_selection_modifiers",
    },
    "thunderstorm": {
        "type": "status",
        "name": "Thunderstorm",
        "duration": 2,
        "school": "magical",
        "subschool": "nature",
        "harmful": True,
        "flags": {"forced_miss": True},
        "category": "debuff",
        "display": {
            "war_council": True,
            "label": "Knocked Back",
            "color": "#0070DD",
            "priority": 81,
        },
        "resolution_layer": "action_selection_modifiers",
    },
    "flame_dance": {
        "type": "status",
        "name": "Flame Dance",
        "duration": 5,
        "stackable": True,
        "max_stacks": 3,
        "school": "magical",
        "subschool": "fire",
        "flags": {"flame_dance": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "lava_surge": {
        "type": "status",
        "name": "Lava Surge",
        "duration": 3,
        "stackable": True,
        "max_stacks": 3,
        "flags": {"lava_lash_empowered": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "onslaught": {
        "type": "status",
        "name": "Onslaught",
        "duration": 3,
        "stackable": True,
        "max_stacks": 3,
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "healing_stream": {
        "type": "status",
        "name": "Healing Stream",
        "duration": 6,
        "category": "hot",
        "dispellable": True,
        "school": "magical",
        "subschool": "nature",
        "regen": {"hp": 0},
        "tags": ["hot"],
        "resolution_layer": "end_of_turn",
    },
    "ancestral_guidance": {
        "type": "status",
        "name": "Ancestral Guidance",
        "duration": 3,
        "dispellable": True,
        "school": "magical",
        "subschool": "nature",
        "resolution_layer": "end_of_turn",
    },
    "ancestral_guidance_shield": {
        "type": "status",
        "name": "Ancestral Guidance Shield",
        "duration": 2,
        "category": "absorb",
        "dispellable": True,
        "school": "magical",
        "subschool": "nature",
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "astral_shield": {
        "type": "status",
        "name": "Astral Shield",
        "duration": 50,
        "category": "absorb",
        "dispellable": True,
        "school": "magical",
        "subschool": "arcane",
        "tags": ["absorb"],
        "resolution_layer": "damage_application",
    },
    "capacitor_totem_stun": {
        "type": "status",
        "name": "Capacitor Totem Discharge",
        "duration": 2,
        "category": "cc",
        "school": "magical",
        "subschool": "nature",
        "harmful": True,
        "flags": {"stunned": True},
        "tags": ["incapacitating_cc"],
        "cant_act_reason": "stunned",
        "display": {
            "war_council": True,
            "label": "Stunned",
            "color": "#0070DD",
            "priority": 85,
        },
        "resolution_layer": "action_denial",
    },
    "raptor_strike_proc": {
        "type": "status",
        "name": "Raptor Strike",
        "duration": 2,
        "flags": {"raptor_strike_ready": True},
        "tags": ["proc"],
        "resolution_layer": "action_selection_modifiers",
    },
    "freezing_trap_freeze": {
        "type": "status",
        "name": "Freezing Trap",
        "duration": 2,
        "category": "cc",
        "school": "magical",
        "subschool": "frost",
        "harmful": True,
        "flags": {"stunned": True, "break_on_damage": True},
        "tags": ["incapacitating_cc", "break_on_damage"],
        "cant_act_reason": "frozen",
        "display": {
            "war_council": True,
            "label": "Frozen",
            "color": "#79C7FF",
            "priority": 84,
        },
        "resolution_layer": "action_denial",
    },
    "frost_shock_freeze": {
        "type": "status",
        "name": "Frost Shock",
        "duration": 2,
        "category": "cc",
        "school": "magical",
        "subschool": "frost",
        "harmful": True,
        "flags": {"stunned": True, "break_on_damage": True},
        "tags": ["incapacitating_cc", "break_on_damage"],
        "cant_act_reason": "frozen",
        "break_on_damage_ignore_source_hit": True,
        "display": {
            "war_council": True,
            "label": "Frozen",
            "color": "#79C7FF",
            "priority": 84,
        },
        "resolution_layer": "action_denial",
    },
    "aspect_of_turtle": {
        "type": "mitigation",
        "name": "Aspect of the Turtle",
        "duration": 2,
        "value": 0.3,
        "school": "magical",
        "flags": {"incoming_single_target_miss": True, "incoming_cc_miss": True, "disable_attacks": True},
        "regen": {"mp": 10},
        "tags": ["damage_reduction"],
        "resolution_layer": "pre_resolution_protection",
    },
    "blocking_defence": {
        "type": "status",
        "name": "Blocking Defence",
        "duration": 1,
        "flags": {"redirect_single_target_to_pet": True},
        "tags": ["redirect"],
        "display": {
            "war_council": True,
            "label": "Guarded",
            "color": "#B57A42",
            "priority": 72,
        },
        "resolution_layer": "target_resolution",
    },
}

FORM_EFFECT_IDS = ("bear_form", "cat_form", "moonkin_form", "tree_form")
FORM_STAT_EFFECT_IDS = (
    "bear_form_stats",
    "cat_form_stats",
    "moonkin_form_stats",
    "tree_form_stats",
)
FORM_STAT_MAP = {
    "bear_form": "bear_form_stats",
    "cat_form": "cat_form_stats",
    "moonkin_form": "moonkin_form_stats",
    "tree_form": "tree_form_stats",
}
# What belongs to a form and ends with every form cast, a recast of the same form
# included. Everything else a Druid started keeps running with its own duration.
FORM_CLEAR_EFFECT_IDS = (
    "stealth",
    "rip_ready",
    "starfire_ready",
    "shooting_stars",
    "celestial_alignment",
    "ironfur",
    "tigers_fury",
    "natures_swiftness",
)

EFFECT_PANEL_BUCKET_ORDER: tuple[str, ...] = (
    "buffs_physical",
    "buffs_magical",
    "debuffs_physical",
    "debuffs_magical",
    "debuffs_disease",
    "debuffs_poison",
)

_EFFECT_PANEL_PHYSICAL_BUFF_NAMES = {
    "Soul Harvest",
    "Die by the Sword",
    "Ignore Pain",
    "Onslaught",
    "Stealth",
    "Evasion",
    "Frenzied Regeneration",
    "Barkskin",
    "Icebound Fortitude",
    "Lichborne",
    "Aspect of the Turtle",
    "Raptor Strike proc",
    "Rip proc",
    "Ambush",
    "Shot in the Dark",
    "Crimson Vial",
    "Ironfur",
    "Tiger's Fury",
}
_EFFECT_PANEL_MAGICAL_BUFF_NAMES = {
    "Hot Streak",
    "Ice Block",
    "Ice Barrier",
    "Cloak of Shadows",
    "Thistle Tea",
    "Wild Growth",
    "Regrowth",
    "Dark Pact",
    "Unending Resolve",
    "Divine Shield",
    "Shield of Vengeance",
    "Avenging Wrath",
    "Power Word: Shield",
    "Clarity of Mind",
    "Mind Blast empowerment",
    "Final Verdict empowerment",
    "Shadowy Insight",
    "Pain Suppression",
    "Arcane Surge",
    "Starfire proc",
    "Crusader's Might",
    "Death's Bargain",
    "Flame Dance",
    "Lava Surge",
    "Healing Stream",
    "Ancestral Guidance",
    "Ancestral Guidance Shield",
    "Astral Shield",
    "Dark Simulacrum",
    "Shooting Stars",
    "Starfall",
    "Celestial Alignment",
    "Rejuvenation",
    "Ironbark",
    "Nature's Swiftness",
}
_EFFECT_PANEL_PHYSICAL_DEBUFF_NAMES = {
    "Dragon Roar",
    "Storm Bolt",
    "Cheap Shot",
    "Kidney Shot",
    "Maim",
    "Rip",
    "Rake",
    "Thrash",
    "Primal Wrath",
}
_EFFECT_PANEL_MAGICAL_DEBUFF_NAMES = {
    "Ring of Ice",
    "Cyclone",
    "Typhoon",
    "Agony",
    "Corruption",
    "Unstable Affliction",
    "Fear",
    "Hammer of Justice",
    "Asphyxiate",
    "Vampiric Touch",
    "Devouring Plague",
    "Mindgames",
    "Psychic Scream",
    "Wildfire Burn",
    "Burn",
    "Freezing Trap",
    "Earth Shock",
    "Thunderstorm",
    "Frost Shock",
    "Capacitor Totem Discharge",
    "Moonfire",
    "Sunfire",
}


def _effect_panel_name_key(name: Any) -> str:
    return str(name or "").strip().lower().replace("_", " ")


_EFFECT_PANEL_BUCKET_BY_NAME_KEY: Dict[str, str] = {}
for _name in _EFFECT_PANEL_PHYSICAL_BUFF_NAMES:
    _EFFECT_PANEL_BUCKET_BY_NAME_KEY[_effect_panel_name_key(_name)] = "buffs_physical"
for _name in _EFFECT_PANEL_MAGICAL_BUFF_NAMES:
    _EFFECT_PANEL_BUCKET_BY_NAME_KEY[_effect_panel_name_key(_name)] = "buffs_magical"
for _name in _EFFECT_PANEL_PHYSICAL_DEBUFF_NAMES:
    _EFFECT_PANEL_BUCKET_BY_NAME_KEY[_effect_panel_name_key(_name)] = "debuffs_physical"
for _name in _EFFECT_PANEL_MAGICAL_DEBUFF_NAMES:
    _EFFECT_PANEL_BUCKET_BY_NAME_KEY[_effect_panel_name_key(_name)] = "debuffs_magical"
_EFFECT_PANEL_BUCKET_BY_NAME_KEY[_effect_panel_name_key("Dragon Roar Bleed")] = "debuffs_physical"

_EFFECT_PANEL_RAW_NAME_BY_ID: Dict[str, str] = {
    "dragon_roar_bleed": "dragon roar bleed",
    "arcane_surge": "Arcane Surge",
    "raptor_strike_proc": "Raptor Strike proc",
    "starfire_ready": "Starfire proc",
    "rip_ready": "Rip proc",
    "mind_blast_empowered": "Mind Blast empowerment",
    "paladin_final_verdict_empowered": "Final Verdict empowerment",
    "clarity_of_mind": "Clarity of Mind",
}

_EFFECT_PANEL_DISPLAY_NAMES: Dict[str, str] = {
    _effect_panel_name_key("dragon roar bleed"): "Rending Roar",
    _effect_panel_name_key("Starfire proc"): "Astral Surge",
    _effect_panel_name_key("Rip proc"): "Sharpened Claws",
    _effect_panel_name_key("Final Verdict empowerment"): "Divine Reckoning",
    _effect_panel_name_key("Mind Blast empowerment"): "Mind Assault",
    _effect_panel_name_key("Burn"): "Fire Burn",
    _effect_panel_name_key("Raptor Strike proc"): "Killing Frenzy",
}

_EFFECT_PANEL_DESCRIPTION_BY_NAME: Dict[str, str] = {
    "Soul Harvest": (
        "Attack increased by {mult}%. Chaos Bane: At 5 stacks, unleash Shadow damage equal to "
        "60% of your Attack against the enemy champion and all their pets and summons at the end "
        "of the turn. Consumes all Soul Harvest stacks."
    ),
    "Rending Roar": "Dragon Roar bleed deals Physical damage each turn.",
    "Astral Surge": "Able to cast Starfire (if not on cooldown).",
    "Divine Reckoning": "Final Verdict empowered.",
    "Mind Assault": "Mind Blast empowered.",
    "Arcane Surge": "Arcane Shot empowered.",
    "Killing Frenzy": "Able to cast Raptor Strike (if not on cooldown).",
    "Fire Burn": "Deals Fire damage each turn (can be dispelled).",
    "Wildfire Burn": "Deals Fire damage each turn (can be dispelled).",
    "Frost Fever": "Deals Frost damage each turn. Can't be removed by Mass Dispel.",
    "Blood Plague": "Deals Shadow damage each turn. Can't be removed by Mass Dispel.",
    "Virulent Plague": "Deals Shadow damage each turn. Can't be removed by Mass Dispel.",
    "Ring of Ice": "Frozen and cannot act. Breaks on damage.",
    "Crusader's Might": "Next offensive ability deals {damage_mult}% more damage.",
    "Hot Streak": "Able to cast Pyroblast (if not on cooldown).",
    "Die by the Sword": "Immune to physical damage and reduces all damage taken by 30%.",
    "Ignore Pain": "Absorb shield that helps the Warrior fight through pain.",
    "Ice Block": "Immune to all damage (can be dispelled).",
    "Ice Barrier": "Absorb shield (can be dispelled).",
    "Storm Bolt": "Stunned and cannot act.",
    "Cheap Shot": "Stunned and cannot act.",
    "Venom Flask": "Deals Nature damage each turn. Can't be removed by Mass Dispel.",
    "Crimson Vial": "Healing over time every turn.",
    "Shot in the Dark": "Your next Cheap Shot stuns for 2 turns.",
    "Kidney Shot": "Stunned and cannot act.",
    "Stealth": "Stealthed and cannot be targeted.",
    "Cloak of Shadows": "Immune to all hostile magic effects.",
    "Evasion": "Evades all single-target physical damage abilities.",
    "Thistle Tea": "Restores Energy at the end of every turn.",
    "Ambush": "Able to cast Ambush (if not on cooldown).",
    "Barkskin": "Reduces all damage taken by 35%.",
    "Icebound Fortitude": "Reduces all damage taken by 20%. Immune to stuns.",
    "Lichborne": "Undead. Immune to fear. Heals for half of the damage dealt to HP each turn.",
    "Dark Simulacrum": "Able to cast the stolen {stolen_name} once for free.",
    "Frenzied Regeneration": "Healing over time every turn.",
    "Maim": "Stunned and cannot act.",
    "Sharpened Claws": "Able to cast Rip (if not on cooldown).",
    "Cyclone": "Cycloned, cannot act, and cannot take damage or healing.",
    "Typhoon": "Blasted away by Typhoon. Hostile casts will miss.",
    "Regrowth": "Healing over time (can be dispelled).",
    "Moonfire": "Deals Arcane damage each turn (can be dispelled).",
    "Sunfire": "Deals Nature damage each turn (can be dispelled).",
    "Starfall": "Stars strike every enemy for Arcane damage each turn.",
    "Shooting Stars": "Your next Starsurge costs no Mana.",
    "Celestial Alignment": (
        "Nature and Arcane spells cost no Mana and deal {outgoing_damage_mult}% more damage (can be dispelled)."
    ),
    "Ironfur": "Armor increased by 5.",
    "Rip": "Bleeds for Physical damage each turn.",
    "Rake": "Bleeds for Physical damage each turn.",
    "Thrash": "Bleeds for Physical damage each turn.",
    "Primal Wrath": "Bleeds for Physical damage each turn.",
    "Tiger's Fury": "Deals {outgoing_damage_mult}% more Physical damage.",
    "Rejuvenation": "Healing over time (can be dispelled).",
    "Ironbark": "Reduces all damage taken by {value:percent} (can be dispelled).",
    "Nature's Swiftness": "Your next Wild Growth, Regrowth or Rejuvenation costs no Mana (can be dispelled).",
    "Agony": "Deals Shadow damage each turn.",
    "Corruption": "Deals Shadow damage each turn (can be dispelled).",
    "Unstable Affliction": (
        "Deals Shadow damage each turn. When dispelled, it hits the carrier for "
        "{dispel_damage.scaling.int:percent} of the caster's Intellect + {dispel_damage.dice.type} Shadow damage."
    ),
    "Dark Pact": "Absorb shield (can be dispelled).",
    "Unending Resolve": "Immune to all damage (can be dispelled).",
    "Fear": "Feared and cannot act. Breaks on damage.",
    "Hammer of Justice": "Stunned and cannot act.",
    "Asphyxiate": "Stunned and cannot act.",
    "Divine Shield": "Immune to all damage (can be dispelled).",
    "Shield of Vengeance": "Absorb shield that deals Holy damage when it explodes.",
    "Avenging Wrath": "Increases outgoing damage by 20%. Also empowers Crusader Strike and Judgment (can be dispelled).",
    "Power Word: Shield": "Absorb shield (can be dispelled).",
    "Clarity of Mind": "Next Flash Heal or Penance increased by 40% (can be dispelled).",
    "Earth Shock": "Single-target attacks, spells and crowd control will miss.",
    "Thunderstorm": "Blasted by Thunderstorm. Hostile casts will miss.",
    "Flame Dance": "Next Fire spell’s damage increased by 50%. Each spell uses 1 stack.",
    "Frost Shock": "Frozen and cannot act. Breaks on damage.",
    "Lava Surge": "Lava Lash empowered.",
    "Onslaught": "Next rage-spending damaging ability deals 4% more damage per stack.",
    "Healing Stream": "Healing over time every turn (can be dispelled).",
    "Ancestral Guidance": "Grants an absorb shield at the end of every turn (can be dispelled).",
    "Ancestral Guidance Shield": "Absorb shield (can be dispelled).",
    "Astral Shield": "Absorb shield (can be dispelled).",
    "Capacitor Totem Discharge": "Stunned and cannot act.",
    "Vampiric Touch": "Deals Shadow damage each turn and heals the caster for {lifesteal_pct:percent} of damage dealt (can be dispelled).",
    "Devouring Plague": "Deals Shadow damage each turn (can be dispelled).",
    "Shadowy Insight": "Able to cast Devouring Plague (if not on cooldown).",
    "Pain Suppression": "Reduces all incoming damage by 40% (can be dispelled).",
    "Mindgames": "Flips damage into healing and healing into Shadow damage.",
    "Psychic Scream": "Feared and cannot act. Breaks on damage.",
    "Aspect of the Turtle": "Incoming crowd control, single-target attacks, and spells will miss. Incoming damage is reduced by 30%. The Hunter cannot attack for the duration.",
    "Freezing Trap": "Frozen and cannot act. Breaks on damage.",
    "Death's Bargain": "Next offensive attack deals {damage_mult}% more damage.",
}

# Rows for equipped item passives, by passive type. A row is named after the
# item unless the row or the passive has its own name.
_ITEM_PASSIVE_PANEL_ROWS: Dict[str, tuple[Dict[str, str], ...]] = {
    "damage_bonus_above_hp": (
        {"description": "Deal {multiplier}% more damage.", "bucket": "buffs_magical"},
    ),
    "damage_bonus_below_hp": (
        {"description": "Deal {multiplier}% more damage.", "bucket": "buffs_magical"},
    ),
    "resource_gain_multiplier": (
        {"description": "Gain {multiplier}% more {resource} from all sources.", "bucket": "buffs_magical"},
    ),
    "challenger_resource_stance": (
        {
            "name": "Challenger's Might",
            "mode": "might",
            "description": (
                "Deal {high_damage_multiplier}% more damage and take {high_incoming_damage_multiplier}% less damage, "
                "but active resource costs {high_resource_cost_multiplier}% more."
            ),
            "bucket": "buffs_magical",
        },
        {
            "name": "Challenger's Wrath",
            "mode": "wrath",
            "description": (
                "Deal {low_damage_multiplier}% less damage and take {low_incoming_damage_multiplier}% more damage, "
                "but active resource generation is {low_resource_gain_multiplier}% faster."
            ),
            "bucket": "debuffs_magical",
        },
    ),
}


def _fill_panel_text(text: str, data: Mapping[str, Any]) -> str:
    """Fill each ``{field}`` from the item or effect data that combat reads.

    A multiplier shows its distance from 1. Use :percent for a direct share.
    """
    def shown(field: re.Match) -> str:
        value = data
        for key in field[1].split("."):
            value = value[key]
        if field[2]:
            return f"{round(value * 100, 1):g}%"
        if isinstance(value, str):
            return {"mp": "mana", "runic_power": "runic power"}.get(value, value)
        return f"{round(abs(value - 1) * 100, 1):g}"

    return re.sub(r"\{([\w.]+)(:percent)?\}", shown, text)


def _item_passive_panel_rows(effect: Dict[str, Any], owner: PlayerState) -> list[Dict[str, Any]]:
    """Return the panel rows of one equipped item passive that apply right now."""
    passive = effect.get("passive") or {}
    passive_type = passive.get("type")
    rows = _ITEM_PASSIVE_PANEL_ROWS.get(passive_type, ())
    if not rows:
        return []
    hp_pct = owner.res.hp / max(1, owner.res.hp_max) if getattr(owner, "res", None) else 0.0
    threshold = float(passive.get("threshold", 0) or 0)
    if passive_type == "damage_bonus_above_hp" and hp_pct <= threshold:
        return []
    if passive_type == "damage_bonus_below_hp" and hp_pct >= threshold:
        return []
    challenger_mode = challenger_resource_stance_mode(owner)
    return [
        {
            "name": row.get("name") or passive.get("name") or effect.get("source_item"),
            "bucket": row["bucket"],
            "description": _fill_panel_text(row["description"], passive),
        }
        for row in rows
        if row.get("mode") in (None, challenger_mode)
    ]


_EFFECT_PANEL_INTERNAL_EFFECT_IDS = {
    "die_by_sword_mitigation",
    "bear_form_stats",
    "cat_form_stats",
    "moonkin_form_stats",
    "tree_form_stats",
}


def _is_internal_panel_effect(effect: Dict[str, Any]) -> bool:
    effect_id = str(effect.get("id") or "")
    if effect_id in _EFFECT_PANEL_INTERNAL_EFFECT_IDS:
        return True
    return False


def _effect_panel_visible_name(effect: Dict[str, Any]) -> str:
    effect_id = str(effect.get("id") or "")
    if effect_id in _EFFECT_PANEL_RAW_NAME_BY_ID:
        return _EFFECT_PANEL_RAW_NAME_BY_ID[effect_id]
    if effect_id == "stunned":
        return str(effect.get("source_ability_name") or "").strip()
    if effect_id == "feared":
        return str(effect.get("source_ability_name") or effect.get("name") or "Fear").strip()
    return str(effect.get("name") or "").strip()


def _effect_panel_bucket(effect: Dict[str, Any], visible_name: str) -> Optional[str]:
    if not visible_name:
        return None
    if effect.get("dispel_kind") in ("disease", "poison"):
        return "debuffs_" + effect["dispel_kind"]
    named = _EFFECT_PANEL_BUCKET_BY_NAME_KEY.get(_effect_panel_name_key(visible_name))
    if named:
        return named
    if not str(effect.get("source_ability_name") or "").strip():
        return None
    if not is_harmful_effect(effect):
        return None
    school = normalize_school(effect.get("school"))
    if school == "physical":
        return "debuffs_physical"
    if school == "magical":
        return "debuffs_magical"
    category = str(effect.get("category") or "").lower()
    flags = effect.get("flags") or {}
    if flags.get("stunned") or flags.get("break_on_damage") or category in {"cc", "dot", "debuff"}:
        return "debuffs_magical"
    return None


def _effect_panel_description(display_name: str, effect: Dict[str, Any]) -> str:
    if "bonus_per_stack" in effect:
        effect = {**effect, "mult": _stat_multiplier(effect)}
    return _fill_panel_text(_EFFECT_PANEL_DESCRIPTION_BY_NAME.get(display_name, effect.get("description", "")), effect)


def build_effect_panel_payload(ps: PlayerState) -> Dict[str, List[Dict[str, Any]]]:
    panel: Dict[str, List[Dict[str, Any]]] = {bucket: [] for bucket in EFFECT_PANEL_BUCKET_ORDER}
    merged: Dict[str, Dict[str, Dict[str, Any]]] = {
        bucket: {} for bucket in EFFECT_PANEL_BUCKET_ORDER
    }
    for effect in list(getattr(ps, "effects", []) or []):
        if effect.get("type") == "item_passive":
            for row in _item_passive_panel_rows(effect, ps):
                merged[row["bucket"]].setdefault(row["name"], {
                    "name": row["name"],
                    "duration": None,
                    "description": row["description"],
                })
            continue
        if _is_internal_panel_effect(effect):
            continue
        if effect_has_tag(effect, "blink_like"):
            continue
        if str(effect.get("category") or "").lower() == "absorb":
            effect_id = str(effect.get("id") or "")
            absorb_layer = (getattr(ps.res, "absorbs", {}) or {}).get(effect_id)
            absorb_remaining = int((absorb_layer or {}).get("remaining", 0) or 0)
            if absorb_remaining <= 0:
                continue
        visible_name = _effect_panel_visible_name(effect)
        if not visible_name:
            continue
        bucket = _effect_panel_bucket(effect, visible_name)
        if not bucket:
            continue
        display_name = _EFFECT_PANEL_DISPLAY_NAMES.get(
            _effect_panel_name_key(visible_name),
            visible_name,
        )
        duration_raw = effect.get("duration")
        duration = int(duration_raw) if duration_raw is not None else None
        stackable = is_effect_stackable(effect)
        stack_count = effect_stack_count(effect) if stackable else 0
        max_stacks = effect_max_stacks(effect)
        existing = merged[bucket].get(display_name)
        if not existing:
            entry = {
                "name": display_name,
                "duration": duration,
                "description": _effect_panel_description(display_name, effect),
            }
            if stackable:
                entry["stackable"] = True
                entry["stacks"] = stack_count
                if effect.get("bonus_per_stack"):
                    entry["show_single_stack"] = True
            merged[bucket][display_name] = entry
            continue
        if stackable:
            existing["stackable"] = True
            existing["stacks"] = min(max_stacks, int(existing.get("stacks", 1) or 1) + stack_count)
        if duration is None:
            continue
        prior_duration = existing.get("duration")
        if prior_duration is None or duration > int(prior_duration):
            existing["duration"] = duration

    for bucket in EFFECT_PANEL_BUCKET_ORDER:
        panel[bucket] = [
            merged[bucket][name_key]
            for name_key in sorted(merged[bucket].keys())
        ]
    return panel


def champion_effects(ps: PlayerState, class_id_for):
    packed_effects = []
    for effect in ps.effects:
        effect_id = effect.get("id")
        if not effect_id:
            continue
        template = effect_template(effect_id)
        display = template.get("display")
        if not isinstance(display, dict) or not display.get("war_council"):
            continue
        # Self effects (including an owner's pet guard) have no external source.
        packed_effects.append({
            "id": effect_id,
            "source_class_id": class_id_for(effect.get("source_sid") or ps.sid),
            **({"blink_like": True} if effect_has_tag(template, "blink_like") else {}),
            "display": {
                "label": display.get("label"),
                "color": display.get("color"),
                "priority": int(display.get("priority", 0) or 0),
            },
        })
    return packed_effects


def _pet_statuses(pet: PetState) -> List[Dict[str, Any]]:
    displays = [(PETS.get(pet.template_id) or {}).get("display") or {}]
    displays += [(effect_template(effect["id"]) or {}).get("display") or {} for effect in pet.effects if effect.get("id")]
    return [
        {"label": display["label"], "color": display.get("color"), "priority": int(display.get("priority", 0) or 0)}
        for display in displays
        if display.get("war_council") and display.get("label")
    ]


_PET_RESOURCE_BARS = (
    ("mp", "Mana", "var(--mana-blue)"),
    ("energy", "Energy", "var(--energy-yellow)"),
    ("rage", "Rage", "var(--rage-red)"),
)


def pet_row(pet: PetState) -> Dict[str, Any]:
    """Return everything a player may see of a pet, for snapshots and playback alike."""
    primary = next(
        ({"id": key, "label": label, "color": color, "value": int(getattr(pet, key)), "max": int(getattr(pet, f"{key}_max"))}
         for key, label, color in _PET_RESOURCE_BARS if getattr(pet, f"{key}_max") > 0),
        None,
    )
    return {
        "id": pet.id,
        "name": pet.name,
        "hp": int(pet.hp),
        "hp_max": int(pet.hp_max),
        **{key: int(getattr(pet, key)) for resource, *_ in _PET_RESOURCE_BARS for key in (resource, f"{resource}_max")},
        "stats": {key: int(value or 0) for key, value in sorted((pet.stats or {}).items())},
        "entity_type": pet.entity_type,
        "statuses": _pet_statuses(pet),
        "primary_resource": primary,
    }


# What an action can move by an amount, and what only a new form or a refresh replaces.
_PET_VALUES = ("hp", "mp", "energy", "rage")
_PET_SHAPE = ("template_id", "name", "entity_type", "stats", *(f"{key}_max" for key in _PET_VALUES))


class _PetPlayback:
    """The part of one pet that the log has shown so far.

    It belongs to the pet object and not to its ID, because an ID is free again
    once its pet is gone. A late cue can then never reach the next one.
    """

    def __init__(self, pet: PetState, *, shown: bool) -> None:
        self.pet = pet
        self.shown = shown
        self.view = copy(pet)
        self.view.stats = dict(pet.stats)
        self.view.effects = [dict(effect) for effect in pet.effects]
        # Exact running values. Only the view is kept between 0 and the maximum.
        self.values = {key: getattr(pet, key) for key in _PET_VALUES}
        self.row = pet_row(self.view)

    def project(self) -> Dict[str, Any]:
        """Bring the row up to date and return only the fields that differ."""
        for key, value in self.values.items():
            setattr(self.view, key, max(0, min(value, getattr(self.view, f"{key}_max"))))
        before, self.row = self.row, pet_row(self.view)
        return {key: value for key, value in self.row.items() if value != before[key]}


@dataclass
class _PetChange:
    """One logged change of a pet, waiting for its place in the log."""

    playback: _PetPlayback
    op: str  # "create", "update" or "remove"
    changes: Dict[str, int]
    ids: Tuple[str, ...] = ()
    effects: Sequence[Dict[str, Any]] = ()
    shape: Mapping[str, Any] | None = None
    event: Dict[str, Any] | None = None


class _StatusPlayback:
    """Project only logged changes, in presentation order, onto turn-start state."""

    def __init__(self, players):
        self.players = players
        self.pending = []
        self.views = {}
        # Engine-order shield values. Each cue takes only its own layers' change.
        self.layers = {sid: {key: self.remaining(player, key) for key in player.res.absorbs}
                       for sid, player in players.items()}
        self.values = {
            sid: {"hp": player.res.hp, "mp": player.res.mp, "energy": player.res.energy,
                  "rage": player.res.rage, "runic_power": player.res.runic_power, "absorb": absorb_total(player)}
            for sid, player in players.items()
        }
        self.class_ids = {sid: player.build.class_id for sid, player in players.items()}
        self.last = {}
        for sid, player in players.items():
            view = self.views[sid] = copy(player)
            view.effects = [dict(fx) for fx in player.effects]
            view.res = copy(player.res)
            view.res.absorbs = {key: dict(layer) for key, layer in player.res.absorbs.items()}
        self.last_resources = {sid: self.resources(sid) for sid in players}
        self.pets = {id(pet): _PetPlayback(pet, shown=True) for player in players.values() for pet in player.pets.values()}

    @staticmethod
    def remaining(player, layer_id):
        return max(0, int(player.res.absorbs.get(layer_id, {}).get("remaining", 0) or 0))

    def absorb_change(self, target, layer_ids):
        layers = self.layers[target.sid]
        change = 0
        for layer_id in layer_ids:
            remaining = self.remaining(target, layer_id)
            change += remaining - layers.get(layer_id, 0)
            layers[layer_id] = remaining
        return change

    def mark(self, *entry):
        self.pending.append(entry)
        return f"\ue004{len(self.pending) - 1}\ue005"

    def capture(self, target, ids):
        effects = [dict(fx) for fx in target.effects if fx.get("id") in ids]
        absorbs = {key: dict(layer) for key, layer in target.res.absorbs.items() if key in ids}
        return self.mark(target.sid, ids, effects, absorbs, {"absorb": self.absorb_change(target, ids)}, None)

    def capture_resources(self, target, layer_ids, changes, event=None):
        changes = {**changes, "absorb": self.absorb_change(target, layer_ids)}
        return self.mark(target.sid, (), [], {}, changes, event) if any(changes.values()) else ""

    def capture_pet(self, pet, op="update", **change):
        """Mark a pet's change. One that this turn's log has never shown has no row to change."""
        if op == "create":
            self.pets[id(pet)] = _PetPlayback(pet, shown=False)
        playback = self.pets.get(id(pet))
        return self.mark(_PetChange(playback, op, **{"changes": {}, **change})) if playback else ""

    def resources(self, sid):
        # Logs can present a gain before the loss that made room for it. Keep
        # the running value exact and bound only what the viewer sees. HP may
        # be negative until the end-of-turn winner check.
        values, res = self.values[sid], self.players[sid].res
        payload = {"hp": min(values["hp"], res.hp_max), "hp_max": res.hp_max,
                   "absorb": max(0, values["absorb"])}
        for key in ("mp", "energy", "rage", "runic_power"):
            cap = getattr(res, f"{key}_max")
            payload.update({key: max(0, min(values[key], cap)), f"{key}_max": cap})
        return {"form": current_form_id(self.views[sid]), "res": payload}

    def payload(self, view):
        return {
            "effects": champion_effects(view, self.class_ids.get),
            "stealthed": is_stealthed(view),
            "panel": build_effect_panel_payload(view),
        }

    def reveal(self, index):
        entry = self.pending[index]
        if isinstance(entry[0], _PetChange):
            return self.reveal_pet(entry[0])
        sid, ids, effects, absorbs, changes, event = entry
        cues = []
        if ids and (status := self.reveal_status(sid, ids, effects, absorbs)) is not None:
            cues.append((sid, "log_status", status))
        # Deltas follow presentation order and can be spent only once.
        for key, change in changes.items():
            self.values[sid][key] += change
        changes.clear()
        after = self.resources(sid)
        if self.last_resources[sid] != after:
            self.last_resources[sid] = after
            if event and "link" in event:
                event = {**event, "link": self.reveal_link(sid, event["link"])}
            cues.append((sid, "log_resources", {**after, "event": event} if event else after))
        return cues

    def shown_pet(self, sid, pet_id):
        return next((each for each in self.pets.values()
                     if each.shown and each.pet.owner_sid == sid and each.pet.id == pet_id), None)

    def reveal_pet(self, change):
        playback, sid = change.playback, change.playback.pet.owner_sid
        # Amounts count even while the pet is hidden, and each only once.
        for key, amount in change.changes.items():
            playback.values[key] += amount
        change.changes = {}
        for key, value in (change.shape or {}).items():
            setattr(playback.view, key, value)
        if change.ids:
            playback.view.effects = [fx for fx in playback.view.effects if fx.get("id") not in change.ids] + list(change.effects)
        updates = playback.project()
        pet_id = playback.pet.id

        if change.op == "create":
            if (former := self.shown_pet(sid, pet_id)):
                former.shown = False
            playback.shown = True
            return [(sid, "log_pets", {"id": pet_id, "op": "create", "pet": playback.row})]
        if not playback.shown:
            return []
        if change.op == "remove":
            playback.shown = False
            # A guard ends with the pet that kept it, though the engine only lets its effect run out.
            guards = tuple(fx["id"] for fx in self.views[sid].effects if fx.get("redirect_to_pet_id") == pet_id)
            status = self.reveal_status(sid, guards, [], {}) if guards else None
            return [(sid, "log_pets", {"id": pet_id, "op": "remove"})] + ([(sid, "log_status", status)] if status else [])
        if not updates:
            return []
        return [(sid, "log_pets", {"id": pet_id, "op": "update", "changes": updates,
                                   **({"event": change.event} if change.event else {})})]

    def reveal_link(self, sid, link):
        """Move the pet's side of a shared HP cue, so that no second cue repeats it."""
        playback = self.shown_pet(sid, link["id"])
        if not playback:
            return link
        before = playback.row["hp"]
        playback.values["hp"] += link["hp"][1] - link["hp"][0]
        playback.project()
        return {**link, "hp": [before, playback.row["hp"]]}

    def reveal_status(self, sid, ids, effects, absorbs):
        view = self.views[sid]
        if sid not in self.last:
            self.last[sid] = self.payload(view)
        view.effects = [fx for fx in view.effects if fx.get("id") not in ids] + effects
        for key in ids:
            view.res.absorbs.pop(key, None)
        view.res.absorbs.update(absorbs)
        after = self.payload(view)
        if self.last[sid] == after:
            return None
        self.last[sid] = after
        return after


@contextmanager
def status_playback(match):
    match.log.status_cues.clear()
    token = status_changes.set(_StatusPlayback(match.state))
    try:
        yield
    finally:
        status_changes.reset(token)


def status_cue(target, *effect_ids):
    """Attach the actual effect changes of a champion or a pet to a log fragment."""
    changes = status_changes.get()
    if changes is None or not effect_ids:
        return ""
    if isinstance(target, PetState):
        effects = [dict(fx) for fx in target.effects if fx.get("id") in effect_ids]
        return changes.capture_pet(target, ids=effect_ids, effects=effects)
    return changes.capture(target, effect_ids) if isinstance(target, PlayerState) else ""


def resource_cue(target, *layer_ids, event=None, **changes):
    """Attach actual HP/resource deltas of a champion or a pet, or a champion's changed shield layers, to a log fragment.

    ``event`` says what moved the HP: ``damage_event()`` or ``healing_event()``.
    Costs and resource changes have none.
    """
    playback = status_changes.get()
    if playback is None:
        return ""
    if isinstance(target, PetState):
        return playback.capture_pet(target, changes=changes, event=event) if any(changes.values()) else ""
    return playback.capture_resources(target, layer_ids, changes, event) if isinstance(target, PlayerState) else ""


def pet_called_cue(pet: PetState) -> str:
    """Show a new pet. Call this before anything else can happen to it, such as the cost of its first special."""
    playback = status_changes.get()
    return playback.capture_pet(pet, "create") if playback else ""


def pet_changed_cue(pet: PetState, **changes: int) -> str:
    """Show a pet's new form or refreshed state, with the actual HP and resource deltas that came with it."""
    playback = status_changes.get()
    shape = {key: dict(value) if isinstance(value := getattr(pet, key), dict) else value for key in _PET_SHAPE}
    return playback.capture_pet(pet, changes=changes, shape=shape) if playback else ""


def pet_gone_cue(pet: PetState) -> str:
    """Take a pet off the page, whether it died, expired, was sent away or was used up."""
    playback = status_changes.get()
    return playback.capture_pet(pet, "remove") if playback else ""


# The damage of each landed hit and the bar changes that its cue will show.
GainCues = List[Tuple[int, Dict[str, int]]]


def reserve_gain_cues(player: PlayerState, instances: Sequence[Dict[str, Any]], *, include_absorbed=False) -> GainCues:
    """Reserve a cue for ``player`` beside each landed hit, for a resource gain from its damage.

    Such a gain is one grant, often made when the text of the hits is already
    written. ``fill_gain_cues()`` then gives each hit its part. Log the text only
    after that. A cue that stays empty shows nothing.
    """
    playback = status_changes.get()
    gain_cues: GainCues = []
    for instance in instances if playback is not None else ():
        weight = instance["hp_damage"] + (instance["absorbed"] if include_absorbed else 0)
        if weight > 0:
            changes: Dict[str, int] = {}
            instance["resource_cue"] += playback.mark(player.sid, (), [], {}, changes, None)
            gain_cues.append((weight, changes))
    return gain_cues


def fill_gain_cues(gain_cues: GainCues, resource: str, gained: int, adjusted: int) -> None:
    """Split the rounded, uncapped grant by cumulative damage.

    Limit each running total to what the player actually gained, so the hit
    that fills the bar gets the remainder and later hits add nothing.
    """
    total = sum(damage for damage, _ in gain_cues)
    landed = shown = 0
    for damage, changes in gain_cues:
        landed += damage
        reached = min(gained, adjusted * landed // total)
        changes[resource] = changes.get(resource, 0) + reached - shown
        shown = reached


def _bar_event(kind: str, by: str | None, source_id: str | None, critical: bool, **details: Any) -> Dict[str, Any]:
    return {"kind": kind, "by": by, **({"source": source_id} if source_id else {}), **({"critical": True} if critical else {}),
            **details}


def damage_event(school: str, *, source_id: str | None = None, critical: bool = False) -> Dict[str, Any]:
    """Tell the HP bar which school hit and whether it was critical. The page picks the effect."""
    return _bar_event("damage", school, source_id, critical)


def healing_event(
    healer: PlayerState, *, source_id: str | None = None, from_item: bool = False, critical: bool = False,
    self_hit: bool = False,
) -> Dict[str, Any]:
    """Tell the HP bar which class healed, or that an item did, and whether it was critical.

    ``critical`` is the heal's own flag. A class whose heals cannot crit today
    needs nothing here when one of them can. ``self_hit`` says that Mindgames
    turned damage into this healing that the healed champion had dealt to
    themselves. Otherwise it came from the other champion.
    """
    details = {"self_hit": True} if self_hit else {}
    return _bar_event("healing", "item" if from_item else healer.build.class_id, source_id, critical, **details)


def build_champion_mouseover_payload(ps: PlayerState) -> Dict[str, Any]:
    """Build a live runtime champion mouseover payload from current PlayerState."""
    stat_fields = ("atk", "int", "def", "crit", "acc", "eva", "spirit")
    mitigation_fields = ("physical_reduction", "magic_resist")
    subschools = tuple(SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL)
    class_base_stats = dict((CLASSES.get((ps.build.class_id if ps.build else "") or "", {}) or {}).get("base_stats", {}) or {})
    normalized_base = {stat: int(class_base_stats.get(stat, 0) or 0) for stat in stat_fields}
    normalized_base.update({stat: int(class_base_stats.get(stat, 0) or 0) for stat in mitigation_fields})
    normalized_base.update({f"{subschool}_resist": int(class_base_stats.get(f"{subschool}_resist", 0) or 0) for subschool in subschools})

    def payload_entry(stat_name: str) -> Dict[str, Any]:
        live_value = int(modify_stat(ps, stat_name, ps.stats.get(stat_name, 0)))
        base_value = normalized_base[stat_name]
        return {
            "value": live_value,
            "base": base_value,
            "is_increased": live_value > base_value,
        }

    payload: Dict[str, Any] = {
        "entity_type": current_entity_type(ps),
        "stats": {stat: payload_entry(stat) for stat in stat_fields},
        "mitigations": {stat: payload_entry(stat) for stat in mitigation_fields},
        "subschool_resist": {subschool: payload_entry(f"{subschool}_resist") for subschool in subschools},
    }
    return payload


def is_permanent(effect: Dict[str, Any]) -> bool:
    """Effects we do not tick down with durations (until you add cleanse/removal)."""
    return (
        effect.get("type") == "item_passive"
        or bool(effect.get("persists_until_consumed"))
    )


def tick_durations(effects: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Decrement duration for non-permanent effects; drop expired ones."""
    new_list: List[Dict[str, Any]] = []
    for e in effects:
        if is_permanent(e):
            new_list.append(e)
            continue
        d = int(e.get("duration", 0) or 0) - 1
        if d > 0:
            e2 = dict(e)
            e2["duration"] = d
            new_list.append(e2)
    return new_list


def tick_player_effects(ps: PlayerState) -> None:
    """Tick effect durations. Each copy of an effect expires on its own."""
    expired: List[Dict[str, Any]] = []
    for effect in list(ps.effects):
        if is_permanent(effect):
            continue
        next_duration = int(effect.get("duration", 0) or 0) - 1
        if next_duration > 0:
            effect["duration"] = next_duration
        elif effect.get("id"):
            expired.append(effect)
    _remove_instances(ps, expired)


def build_effect(effect_id: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if effect_id not in EFFECT_TEMPLATES:
        return {}
    base = EFFECT_TEMPLATES.get(effect_id, {})
    effect = dict(base)
    effect["id"] = effect_id
    if overrides:
        effect.update(overrides)
    return effect


def effect_template(effect_id: str) -> Dict[str, Any]:
    return EFFECT_TEMPLATES.get(effect_id, {})


def normalize_school(school: Any) -> str:
    normalized = str(school or "").lower()
    if normalized == "magic":
        return "magical"
    return normalized


def is_harmful_effect(effect: Dict[str, Any]) -> bool:
    """Classify whether an effect negatively impacts its target."""
    if "harmful" in effect:
        return bool(effect.get("harmful"))

    category = str(effect.get("category") or "").lower()
    if category in {"dot", "debuff", "cc"}:
        return True
    if category in {"hot", "buff", "absorb"}:
        return False

    flags = effect.get("flags", {}) or {}
    if flags.get("stunned"):
        return True
    return False


def is_magical_harmful_effect(effect: Dict[str, Any]) -> bool:
    school = normalize_school(effect.get("school"))
    return school == "magical" and is_harmful_effect(effect)


def is_crowd_control_effect(effect: Dict[str, Any]) -> bool:
    """Whether an effect stops its target from acting."""
    flags = effect.get("flags", {}) or {}
    return bool(flags.get("stunned") or effect.get("cant_act_reason"))


def current_entity_type(target: PlayerState | PetState) -> Optional[str]:
    """What ``target`` is right now. An effect such as Lichborne can change it for a while."""
    return next((fx["entity_type"] for fx in reversed(target.effects) if fx.get("entity_type")), target.entity_type)


def ignores_crowd_control(target, effect: Dict[str, Any]) -> bool:
    """Whether ``target`` is a totem and the effect is crowd control, which totems never suffer.

    This is how totems work rather than a defense, so the log never mentions it.
    """
    return getattr(target, "entity_type", None) == "totem" and is_crowd_control_effect(effect)


def is_dispellable_by(
    effect_or_id: str | Dict[str, Any],
    dispel_type: str = "mass_dispel",
    kind: str = "magical",
) -> bool:
    effect: Dict[str, Any] = (
        build_effect(effect_or_id) if isinstance(effect_or_id, str) else dict(effect_or_id)
    )
    if not effect:
        return False

    if not bool(effect.get("dispellable", False)):
        return False

    normalized_kind = str(kind).lower()
    if normalized_kind == "magic":
        normalized_kind = "magical"

    dispel_kind_raw = effect.get("dispel_kind") or effect.get("school")
    if dispel_kind_raw is None:
        return False
    dispel_kind = str(dispel_kind_raw).lower()
    if dispel_kind == "magic":
        dispel_kind = "magical"
    if dispel_kind != normalized_kind:
        return False

    allowed_dispellers = effect.get("dispel_by")
    if allowed_dispellers is None:
        return True
    if isinstance(allowed_dispellers, (list, tuple, set)):
        return dispel_type in allowed_dispellers
    return dispel_type == str(allowed_dispellers)


def apply_effect_by_id(
    target,
    effect_id: str,
    log: Optional[List[str]] = None,
    label: str = "",
    log_message: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> bool:
    effect = build_effect(effect_id, overrides=overrides)
    if not effect:
        return False
    granted_new_stack = False
    if is_effect_stackable(effect):
        max_stacks = effect_max_stacks(effect)
        existing = get_effect(target, effect_id)
        grant_stacks = max(1, int(effect.get("stacks", 1) or 1))
        if existing:
            existing_stacks = effect_stack_count(existing)
            existing["stacks"] = min(max_stacks, existing_stacks + grant_stacks)
            granted_new_stack = effect_stack_count(existing) > existing_stacks
            if "duration" in effect:
                existing["duration"] = effect.get("duration")
            for key, value in effect.items():
                if key in {"id", "stacks", "duration"}:
                    continue
                existing[key] = value
        else:
            effect["stacks"] = max(1, min(max_stacks, int(effect.get("stacks", 1) or 1)))
            target.effects.append(effect)
            granted_new_stack = effect_stack_count(effect) > 0
    else:
        if effect.get("category") == "absorb" or effect.get("on_reapply") == "refresh":
            remove_effect(target, effect_id)
        target.effects.append(effect)
        granted_new_stack = True
    if granted_new_stack and log is not None and log_message:
        prefix = f"{label} " if label else ""
        log.append(f"{prefix}{log_message}" + status_cue(target, effect_id))
    return granted_new_stack


def has_effect(target, effect_id: str) -> bool:
    return any(effect.get("id") == effect_id for effect in target.effects)


def effect_tags(effect: Any) -> set[str]:
    if not isinstance(effect, dict):
        return set()
    raw_tags = effect.get("tags")
    if raw_tags is None:
        effect_id = effect.get("id")
        template = EFFECT_TEMPLATES.get(effect_id) if effect_id else None
        raw_tags = (template or {}).get("tags")
    if not raw_tags:
        return set()
    if isinstance(raw_tags, str):
        return {raw_tags}
    if isinstance(raw_tags, (list, tuple, set, frozenset)):
        return {str(tag) for tag in raw_tags if tag}
    return set()


def effect_has_tag(effect: Any, tag: str) -> bool:
    return tag in effect_tags(effect)


def is_valid_resolution_layer(layer: str) -> bool:
    return layer in RESOLUTION_LAYERS


def effect_resolution_layer(effect: Any) -> Optional[str]:
    if not isinstance(effect, dict):
        return None

    layer = effect.get("resolution_layer")
    if isinstance(layer, str) and is_valid_resolution_layer(layer):
        return layer

    effect_id = effect.get("id")
    if not effect_id:
        return None
    template = EFFECT_TEMPLATES.get(effect_id) or {}
    template_layer = template.get("resolution_layer")
    if isinstance(template_layer, str) and is_valid_resolution_layer(template_layer):
        return template_layer
    return None


def target_effects_in_resolution_layer(target: Any, layer: str) -> list[dict]:
    if not is_valid_resolution_layer(layer):
        return []
    return [
        effect
        for effect in list(getattr(target, "effects", []) or [])
        if effect_resolution_layer(effect) == layer
    ]


def target_has_resolution_layer(target: Any, layer: str) -> bool:
    return any(effect_resolution_layer(effect) == layer for effect in list(getattr(target, "effects", []) or []))


def target_effects_with_tag(target: Any, tag: str) -> list[dict]:
    return [effect for effect in list(getattr(target, "effects", []) or []) if effect_has_tag(effect, tag)]


def target_has_effect_tag(target: Any, tag: str) -> bool:
    return any(effect_has_tag(effect, tag) for effect in list(getattr(target, "effects", []) or []))


def target_has_any_effect_tag(target: Any, tags: list[str] | tuple[str, ...] | set[str]) -> bool:
    return any(target_has_effect_tag(target, tag) for tag in tags)


def target_has_incapacitating_cc(target: Any) -> bool:
    return target_has_effect_tag(target, "incapacitating_cc")


def target_has_break_on_damage_cc(target: Any) -> bool:
    return any(
        effect_has_tag(effect, "incapacitating_cc") and effect_has_tag(effect, "break_on_damage")
        for effect in list(getattr(target, "effects", []) or [])
    )


def target_has_blink_like_state(target: Any) -> bool:
    return target_has_effect_tag(target, "blink_like")


def target_has_redirect_state(target: Any) -> bool:
    return target_has_effect_tag(target, "redirect")


def is_in_form(target, form_id: str) -> bool:
    return has_effect(target, form_id)


def current_form_id(target) -> Optional[str]:
    for form_id in FORM_EFFECT_IDS:
        if has_effect(target, form_id):
            return form_id
    return None


def clear_forms(target) -> None:
    remove_ids: List[str] = []
    for effect in target.effects:
        effect_id = effect.get("id")
        if effect_id in FORM_EFFECT_IDS or effect_id in FORM_STAT_EFFECT_IDS or effect_id in FORM_CLEAR_EFFECT_IDS:
            remove_ids.append(effect_id)
    for effect_id in remove_ids:
        remove_effect(target, effect_id)


def apply_form(
    target,
    form_id: str,
    overrides: Optional[Dict[str, Any]] = None,
) -> None:
    clear_forms(target)
    apply_effect_by_id(target, form_id, overrides=overrides)
    stat_effect_id = FORM_STAT_MAP.get(form_id)
    if stat_effect_id:
        apply_effect_by_id(target, stat_effect_id)


def remove_effect(target, effect_id: str) -> None:
    target.effects = [effect for effect in target.effects if effect.get("id") != effect_id]
    target_res = getattr(target, "res", None)
    if target_res and effect_id in target_res.absorbs:
        del target.res.absorbs[effect_id]


def _remove_instances(target, instances: list[Dict[str, Any]]) -> None:
    """Only the last copy takes its absorb layer with it."""
    for effect in instances:
        target.effects = [other for other in target.effects if other is not effect]
        if not has_effect(target, effect["id"]):
            remove_effect(target, effect["id"])


def remove_stealth(target) -> None:
    remove_effect(target, "stealth")


def break_stealth_on_damage(target, damage: int) -> None:
    if damage <= 0:
        return
    for effect in target.effects:
        if effect.get("id") != "stealth":
            continue
        threshold = effect.get("break_on_damage_over")
        if threshold is None or damage > int(threshold):
            remove_stealth(target)
        return


def break_effects_on_damage(target) -> list[str]:
    removed: list[str] = []
    for effect in list(getattr(target, "effects", []) or []):
        has_legacy_flag = (effect.get("flags", {}) or {}).get("break_on_damage")
        if not (effect_has_tag(effect, "break_on_damage") or has_legacy_flag):
            continue
        effect_id = effect.get("id")
        if not effect_id:
            continue
        remove_effect(target, effect_id)
        removed.append(effect_id)
    return removed


def has_flag(target, flag: str) -> bool:
    return any(effect.get("flags", {}).get(flag) for effect in target.effects)


def flag_source(target: PlayerState | PetState, flag: str) -> Dict[str, Any] | None:
    """Use the newest effect supplying a flag when explaining it in the log."""
    return next((fx for fx in reversed(target.effects) if (fx.get("flags") or {}).get(flag)), None)


def is_stunned(target) -> bool:
    return has_flag(target, "stunned")


def cannot_act(target) -> bool:
    return get_cant_act_reason(target) is not None


def get_cant_act_reason(target, *, ignore_reason: Optional[str] = None) -> Optional[str]:
    priority = {"stunned": 0, "frozen": 1, "feared": 2, "terrified": 3}
    best_reason: Optional[str] = None
    best_rank = len(priority)

    for effect in target.effects:
        reason = effect.get("cant_act_reason")
        if reason and reason == ignore_reason:
            continue
        if not reason and effect.get("flags", {}).get("stunned"):
            reason = "stunned"
        if reason not in priority:
            continue
        rank = priority[reason]
        if rank < best_rank:
            best_rank = rank
            best_reason = reason

    return best_reason


def is_stealthed(target) -> bool:
    return has_flag(target, "stealthed")


def can_receive_healing(target: PlayerState | PetState) -> bool:
    """Cyclone suppresses healing before conversion, cap loss or combat credit."""
    return not has_flag(target, "cycloned")


def is_immune_all(target) -> bool:
    return has_flag(target, "immune_all")


def damage_immunity_source(target: PlayerState | PetState, damage_type: str) -> Dict[str, Any] | None:
    """Full immunity takes precedence over protection against one damage type."""
    source = flag_source(target, "immune_all")
    if source is not None:
        return source
    if damage_type == "physical":
        return flag_source(target, "immune_physical")
    if damage_type == "magic":
        return flag_source(target, "immune_magic")
    return None


def is_damage_immune(target: PlayerState | PetState, damage_type: str) -> bool:
    return damage_immunity_source(target, damage_type) is not None


def immunity_log(source: Mapping[str, Any]) -> str:
    name = source.get("source_ability_name") or source.get("name")
    return f"Immune due to {name}!" if name else "Immune!"


EVADED_MISS_LOG = "Target evades the attack — Miss!"


def untargetable_miss_log(target, *, label: str = "Target") -> str:
    """Return the miss text of the newest dodge that supplies its own."""
    for effect in reversed(target.effects):
        flags = effect.get("flags", {}) or {}
        if not flags.get("untargetable"):
            continue
        custom = effect.get("miss_log") or effect.get("overrides", {}).get("miss_log")
        if custom:
            message = str(custom)
            return label + message[len("Target"):] if message.startswith("Target ") else message
    return f"{label} blinks away — Miss."


def single_target_redirect_pet(target) -> Optional[PetState]:
    """Return the living pet that takes single-target hits for this champion, if any."""
    for effect in reversed(target.effects):
        if (effect.get("flags", {}) or {}).get("redirect_single_target_to_pet"):
            pet = (getattr(target, "pets", None) or {}).get(effect.get("redirect_to_pet_id"))
            if pet and pet.hp > 0:
                return pet
    return None


# The flag that makes its bearer immune to one kind of crowd control.
_CROWD_CONTROL_IMMUNITIES = {"stunned": "immune_stun", "feared": "immune_fear"}


@dataclass(frozen=True)
class EffectBlock:
    """Keep the actual protection with its message, even if it expires this turn."""
    log: str
    champion_sid: str | None = None
    effect_id: str | None = None
    missed: bool = False


def block_from_flag(target: PlayerState | PetState, flag: str, miss_log: str | None = None) -> EffectBlock:
    """Describe a resolved block. A snapshot dodge may no longer have a live source."""
    source = flag_source(target, flag) or {}
    return EffectBlock(
        log=miss_log or immunity_log(source),
        champion_sid=target.sid if isinstance(target, PlayerState) else None,
        effect_id=source.get("id"),
        missed=miss_log is not None,
    )


def harmful_effect_block(
    target,
    effect: Dict[str, Any],
    *,
    recipient=None,
    needs_visible_target: bool = False,
) -> EffectBlock | None:
    """Return what stopped a hostile effect, or ``None`` if it can land.

    Every source of hostile effects asks here (abilities, item procs, pets and
    totems), and only flags on the entities decide, so a new protection is data.
    ``target`` is who the source aimed at and owns the dodges. ``recipient`` is
    who would receive the effect after a redirect and owns the immunities.
    """
    recipient = target if recipient is None else recipient
    immunity = _CROWD_CONTROL_IMMUNITIES.get(effect.get("cant_act_reason"))
    if immunity and has_flag(recipient, immunity):
        return block_from_flag(recipient, immunity)
    if ignores_crowd_control(recipient, effect):
        return EffectBlock("Immune!")
    if has_flag(target, "incoming_cc_miss") and is_crowd_control_effect(effect):
        return block_from_flag(target, "incoming_cc_miss", EVADED_MISS_LOG)
    if has_flag(target, "untargetable"):
        return block_from_flag(target, "untargetable", untargetable_miss_log(target))
    if is_immune_all(recipient):
        return block_from_flag(recipient, "immune_all")
    if needs_visible_target and is_stealthed(recipient):
        return block_from_flag(recipient, "stealthed", "Target is stealthed — no valid target. Miss!")
    if has_flag(recipient, "immune_magic") and is_magical_harmful_effect(effect):
        return block_from_flag(recipient, "immune_magic")
    return None


def forced_miss_reason(attacker, *, single_target: bool, ignored_ids: Iterable[str] = ()) -> Optional[str]:
    """Name the effect on ``attacker`` that makes this hostile cast or attack miss, or return ``None``.

    ``forced_miss_single_target`` lets area attacks through. ``ignored_ids`` are effects that
    came too late to spoil an action that was already committed.
    """
    for flag in ("forced_miss_single_target", "forced_miss") if single_target else ("forced_miss",):
        for effect in attacker.effects:
            if (effect.get("flags") or {}).get(flag) and effect.get("id") not in ignored_ids:
                return f"Miss because of {effect['name']}!"
    return None


def _stat_multiplier(effect: Mapping[str, Any]) -> float:
    if "bonus_per_stack" in effect:
        return 1 + effect["bonus_per_stack"] * effect_stack_count(effect)
    return float(effect.get("mult", 1.0) or 1.0)


def modify_stat(target: PlayerState, stat: str, base_value: int) -> int:
    """Apply stat modifiers from effects; supports flat + mult."""
    value = base_value
    multiplier = 1.0
    for effect in target.effects:
        effect_type = effect.get("type")
        if effect_type == "stat_mod":
            if effect.get("stat") != stat:
                continue
            value += int(effect.get("flat", 0) or 0)
            multiplier *= _stat_multiplier(effect)
        elif effect_type == "stat_mods":
            mods = effect.get("mods", {}) or {}
            if stat in mods:
                value += int(mods.get(stat, 0) or 0)
    return int(value * multiplier)


def mitigation_effective_stat(
    target: PlayerState,
    school: str,
    *,
    subschool: Optional[str] = None,
    ignore_armor: bool = False,
    ignore_magic_resist: bool = False,
) -> int:
    normalized = normalize_school(school)
    defense = modify_stat(target, "def", target.stats.get("def", 0))
    if normalized == "physical":
        armor = 0 if ignore_armor else modify_stat(target, "physical_reduction", target.stats.get("physical_reduction", 0))
        return max(0, defense + armor)
    if ignore_magic_resist:
        return max(0, defense)
    magic_resist = modify_stat(target, "magic_resist", target.stats.get("magic_resist", 0))
    resistance_stat = subschool_resistance_stat(subschool)
    subschool_resist = (
        modify_stat(target, resistance_stat, target.stats.get(resistance_stat, 0))
        if resistance_stat
        else 0
    )
    return max(0, defense + magic_resist + subschool_resist)


_LIVE_CHALLENGER_MODE = object()


def mitigate_damage(
    raw: int,
    target: PlayerState,
    school: str,
    *,
    subschool: Optional[str] = None,
    ignore_armor: bool = False,
    ignore_magic_resist: bool = False,
    challenger_mode: Optional[str] | object = _LIVE_CHALLENGER_MODE,
) -> int:
    effective_stat = mitigation_effective_stat(
        target,
        school,
        subschool=subschool,
        ignore_armor=ignore_armor,
        ignore_magic_resist=ignore_magic_resist,
    )
    reduced = mitigate(raw, effective_stat)
    incoming_multiplier = 1.0
    current_challenger_mode = (
        challenger_resource_stance_mode(target)
        if challenger_mode is _LIVE_CHALLENGER_MODE
        else challenger_mode
    )
    if current_challenger_mode in ("might", "wrath"):
        for passive in challenger_resource_stance_passives(target):
            incoming_multiplier *= float(passive.get("high_incoming_damage_multiplier" if current_challenger_mode == "might" else "low_incoming_damage_multiplier", 1.0) or 1.0)
    # Every hit, tick, pet attack and item packet is reduced here, before shields.
    return minimum_damage(raw, int(reduced * mitigation_multiplier(target) * incoming_multiplier))


def resolve_incoming_damage(
    raw: int,
    target: PlayerState,
    school: str,
    *,
    subschool: Optional[str] = None,
    ignore_armor: bool = False,
    ignore_magic_resist: bool = False,
    challenger_mode: Optional[str] | object = _LIVE_CHALLENGER_MODE,
) -> int:
    normalized = normalize_school(school) or "physical"
    if is_damage_immune(target, "physical" if normalized == "physical" else "magic"):
        return 0
    return mitigate_damage(
        raw,
        target,
        normalized,
        subschool=subschool,
        ignore_armor=ignore_armor,
        ignore_magic_resist=ignore_magic_resist,
        challenger_mode=challenger_mode,
    )


def mitigation_multiplier(target: PlayerState) -> float:
    """Sum mitigation effects and cap at 80%. Returns multiplier for damage."""
    total = 0.0
    for effect in target.effects:
        is_tagged_mitigation = effect_has_tag(effect, "damage_reduction")
        is_legacy_mitigation = effect.get("type") == "mitigation"
        if is_tagged_mitigation or is_legacy_mitigation:
            total += float(effect.get("value", 0) or 0.0)
    total = max(0.0, min(total, 0.8))
    return 1.0 - total


def apply_burn(
    target: PlayerState,
    value: int,
    source_item: str = "Unknown",
    duration: int = 999,
    source_sid: Optional[str] = None,
) -> None:
    """Attach a burn DoT to the target (matches your existing burn shape)."""
    for effect in target.effects:
        if effect.get("id") == "burn" or effect.get("type") == "burn":
            effect["category"] = "dot"
            effect["school"] = "magical"
            effect["subschool"] = EFFECT_TEMPLATES["burn"]["subschool"]
            effect["dispellable"] = True
            effect["tick_damage"] = max(int(effect.get("tick_damage", effect.get("value", 0)) or 0), int(value))
            effect["duration"] = max(int(effect.get("duration", 0) or 0), int(duration))
            effect["source"] = str(source_item)
            if source_sid is not None:
                effect["source_sid"] = source_sid
            return
    apply_effect_by_id(
        target,
        "burn",
        overrides={
            "tick_damage": int(value),
            "duration": int(duration),
            "source": str(source_item),
            "source_sid": source_sid,
            # Only weapons apply this burn, so its ticks on a pet follow Mindgames as well.
            "mindgames_player_produced": True,
        },
    )


def dispel_matching(target, matches: Callable[[Dict[str, Any]], bool]) -> list[Dict[str, Any]]:
    """Return the actual removed instances, including their original casters."""
    removed = [fx for fx in target.effects if fx.get("id") and matches(fx)]
    _remove_instances(target, removed)
    return removed


def dispel_effects(ps: PlayerState, *, category: Optional[str] = None, school: Optional[str] = None,
                  also_dispel_kind: Optional[str] = None, removed: list | None = None) -> int:
    def matches(effect):
        matches_category = category is None or effect.get("category") == category
        matches_school = school is None or effect.get("school") == school
        matches_kind = also_dispel_kind is not None and effect.get("dispel_kind") == also_dispel_kind
        return (matches_category or matches_kind) and matches_school and effect.get("dispellable", False)

    cleared = dispel_matching(ps, matches)
    if removed is not None:
        removed.extend(cleared)
    return len(cleared)


def dispel_random(target, limits: Mapping[str, int], rng) -> list[Dict[str, Any]]:
    """Remove up to the given number of random harmful effects per kind, such as ``{"disease": 2}``.

    ``magical`` leaves diseases and poisons alone, because they have a ``dispel_kind`` of their own.
    The RNG is only used when there are more to choose from than the limit allows.
    """
    picked: list[Dict[str, Any]] = []
    for kind, limit in limits.items():
        found = [
            fx for fx in target.effects
            if fx.get("id") and is_harmful_effect(fx) and is_dispellable_by(fx, dispel_type="cure", kind=kind)
        ]
        picked += found if len(found) <= limit else rng.sample(found, limit)
    return dispel_matching(target, lambda fx: any(fx is each for each in picked))


def start_battlefield_effect(caster, effect_id: str, *, duration: int, base: int, dice: str, multiplier: float) -> None:
    """Start an effect that lies on the battlefield for a few turns, such as Starfall.

    It is kept with its caster, never on an enemy, because it hits whoever is
    there at the end of each turn. ``base`` and ``multiplier`` are the caster's
    offense at the cast, as for a DoT. Only the die is rolled on every tick.
    """
    apply_effect_by_id(caster, effect_id, overrides={
        "duration": duration,
        "battlefield_tick": {"base": base, "dice": dice, "multiplier": multiplier},
    })


def extend_effect(target, effect_id: str, turns: int) -> bool:
    """Make a running effect last longer. Returns False when there is none to extend."""
    running = [fx for fx in target.effects if fx.get("id") == effect_id and fx.get("duration") is not None]
    for effect in running:
        effect["duration"] = int(effect["duration"]) + turns
    return bool(running)


def remove_crowd_control(target, reason: Optional[str] = None) -> List[Dict[str, Any]]:
    """Remove and return matching crowd control on ``target``. Ice Block's own lock is not crowd control."""
    removed = target_effects_with_tag(target, "incapacitating_cc")
    if reason is not None:
        removed = [effect for effect in removed if effect.get("cant_act_reason") == reason]
    for effect in removed:
        remove_effect(target, effect["id"])
    return removed


def absorb_total(ps: PlayerState) -> int:
    if not ps.res:
        return 0
    return sum(max(0, int(layer.get("remaining", 0) or 0)) for layer in ps.res.absorbs.values())


def refresh_dot_effect(
    target: PlayerState,
    effect_id: str,
    *,
    duration: int,
    tick_damage: int,
    source_sid: Optional[str] = None,
    school: Optional[str] = None,
    subschool: Optional[str] = None,
) -> bool:
    for effect in target.effects:
        if effect.get("id") != effect_id:
            continue
        effect["duration"] = int(duration)
        effect["tick_damage"] = int(tick_damage)
        if source_sid is not None:
            effect["source_sid"] = source_sid
        if school is not None:
            effect["school"] = normalize_school(school)
            if effect["school"] != "magical":
                effect["subschool"] = None
        if subschool is not None and effect.get("school") == "magical":
            effect["subschool"] = subschool
        return True
    return False


def apply_ability_dot(target: Any, ability: Mapping[str, Any], *, tick_damage: int, source_sid: str) -> bool:
    """Put the DoT described by ``ability["dot"]`` on a champion or pet.

    Returns True when it refreshed a copy that was already running.
    """
    dot = ability["dot"]
    dot_id = dot["id"]
    template = effect_template(dot_id)
    school = normalize_school(dot.get("school") or ability.get("school") or template.get("school") or "magical")
    subschool = dot.get("subschool") or ability.get("subschool") or template.get("subschool")
    fields = {
        "duration": int(dot["duration"]),
        "tick_damage": int(tick_damage),
        "source_sid": source_sid,
        "school": school,
        "subschool": subschool if school == "magical" else None,
    }
    refreshed = refresh_dot_effect(target, dot_id, **fields)
    if not refreshed:
        if dot.get("skip_first_tick"):
            # The skipped cast turn uses up a turn of duration, not one of the ticks.
            fields.update(skip_first_tick=True, duration=fields["duration"] + 1)
        apply_effect_by_id(target, dot_id, overrides=fields)
    # Ability DoTs are player-produced. Pet upkeep uses this marker to avoid
    # inferring eligibility from a pet owner's state.
    get_effect(target, dot_id)["mindgames_player_produced"] = True
    return refreshed


def add_absorb(
    ps: PlayerState,
    amount: int,
    source_item: Optional[str] = None,
    cap: Optional[int] = None,
    source_name: Optional[str] = None,
    effect_id: Optional[str] = None,
) -> int:
    if not ps.res:
        return 0
    value = int(amount)
    if value == 0:
        return absorb_total(ps)

    layer_id = effect_id or (source_name or source_item or "shield").lower().replace(" ", "_")
    next_value = value
    if cap is not None:
        next_value = max(0, min(next_value, int(cap)))
    else:
        next_value = max(0, next_value)

    ps.res.absorbs[layer_id] = {
        "name": source_name or source_item or "Shield",
        "remaining": int(next_value),
        "max": int(next_value),
    }
    return absorb_total(ps)


def get_effect(target: PlayerState, effect_id: str) -> Optional[Dict[str, Any]]:
    for effect in target.effects:
        if effect.get("id") == effect_id:
            return effect
    return None


def is_effect_stackable(effect_or_id: Dict[str, Any] | str) -> bool:
    if isinstance(effect_or_id, str):
        effect = effect_template(effect_or_id)
    else:
        effect = effect_or_id
    if not isinstance(effect, dict):
        return False
    if "stackable" in effect:
        return bool(effect.get("stackable"))
    effect_id = str(effect.get("id") or "")
    if not effect_id:
        return False
    return bool(effect_template(effect_id).get("stackable"))


def effect_max_stacks(effect_or_id: Dict[str, Any] | str) -> int:
    if isinstance(effect_or_id, str):
        effect = effect_template(effect_or_id)
    else:
        effect = effect_or_id
    if not is_effect_stackable(effect):
        return 1
    max_stacks_raw = effect.get("max_stacks")
    if max_stacks_raw is None:
        effect_id = str(effect.get("id") or "")
        max_stacks_raw = effect_template(effect_id).get("max_stacks") if effect_id else 1
    return max(1, int(max_stacks_raw or 1))


def effect_stack_count(effect_or_id: Dict[str, Any] | str) -> int:
    if isinstance(effect_or_id, str):
        return 1
    if not isinstance(effect_or_id, dict):
        return 1
    if not is_effect_stackable(effect_or_id):
        return 1
    return max(1, min(effect_max_stacks(effect_or_id), int(effect_or_id.get("stacks", 1) or 1)))


def consume_effect_stack(target: PlayerState, effect_id: str, amount: int = 1) -> bool:
    if amount <= 0:
        return has_effect(target, effect_id)
    effect = get_effect(target, effect_id)
    if not effect:
        return False
    if not is_effect_stackable(effect):
        remove_effect(target, effect_id)
        return False
    next_stacks = effect_stack_count(effect) - int(amount)
    if next_stacks > 0:
        effect["stacks"] = next_stacks
        return True
    remove_effect(target, effect_id)
    return False


def ability_damage_school(ability: Mapping[str, Any]) -> Optional[str]:
    """``physical``, or the subschool of a magical ability."""
    school = normalize_school(ability.get("school") or ability.get("damage_type") or "physical")
    return ability.get("subschool") if school == "magical" else school


def _outgoing_damage_effects(caster, school: Optional[str], *, periodic: bool) -> Iterator[Dict[str, Any]]:
    """Yield the active damage buffs that count for a packet of ``school``.

    A buff with ``outgoing_damage_schools``, such as Tiger's Fury, counts for
    those schools alone, and also for the ticks of a DoT or battlefield effect
    that is cast under it. Other buffs, such as Avenging Wrath, count for every
    direct hit and never for ticks. Without a ``school``, as for equipment,
    only those other buffs count.
    """
    for effect in caster.effects:
        if "outgoing_damage_mult" not in effect:
            continue
        schools = effect.get("outgoing_damage_schools")
        if school in schools if schools is not None else not periodic:
            yield effect


def outgoing_damage_multiplier(target: PlayerState, school: Optional[str] = None, *, periodic: bool = False) -> float:
    mult = 1.0
    for effect in _outgoing_damage_effects(target, school, periodic=periodic):
        mult *= float(effect["outgoing_damage_mult"] or 1.0)
    return mult


def outgoing_damage_empowerment_logs(
    target: PlayerState, school: Optional[str] = None, *, periodic: bool = False
) -> List[str]:
    """Return the combat-log lines of active outgoing-damage empowerments.

    Presentation-only companion to outgoing_damage_multiplier(): an effect that
    declares both ``outgoing_damage_mult`` and ``empower_log`` identifies itself
    in the combat log of every damaging cast it modifies. Duplicate and empty
    log strings are dropped so one cast never repeats a source.
    """
    logs: List[str] = []
    for effect in _outgoing_damage_effects(target, school, periodic=periodic):
        log = str(effect.get("empower_log") or "").strip()
        if log and log not in logs:
            logs.append(log)
    return logs


def conditional_damage_bonus(
    ability: Mapping[str, Any], *, recipient, from_stealth: bool, target_hp_share: float
) -> int:
    """Add up the percent that ``ability["conditional_damage"]`` gives one cast.

    Each entry has a ``bonus_pct`` and one condition. ``target_effect_tag`` and
    ``target_effects`` count the distinct effects with that tag or ID on
    ``recipient``, who really takes the hit, up to ``max_count``.
    ``from_stealth`` and ``target_hp_below`` count once. HP belongs to the
    champion who was aimed at, like every other HP condition.
    """
    bonus = 0
    for entry in ability.get("conditional_damage") or ():
        if "target_effect_tag" in entry:
            count = len({effect.get("id") for effect in target_effects_with_tag(recipient, entry["target_effect_tag"])})
        elif "target_effects" in entry:
            count = sum(recipient is not None and has_effect(recipient, effect_id) for effect_id in entry["target_effects"])
        elif "from_stealth" in entry:
            count = int(from_stealth)
        else:
            count = int(target_hp_share < entry["target_hp_below"])
        bonus += entry["bonus_pct"] * min(count, entry.get("max_count", count))
    return bonus


def free_cost_effects(caster, ability_id: str, ability: Mapping[str, Any]) -> list[Dict[str, Any]]:
    """Return the effects on the caster that waive a cost of this ability.

    ``free_cost`` names one ``resource`` and what it covers: ``abilities`` by ID,
    or every spell of its ``spell_schools``. With ``consumed`` the cast uses the
    effect up, even when another one would have made it free as well.
    """
    def covers(free: Mapping[str, Any]) -> bool:
        if "abilities" in free:
            return ability_id in free["abilities"]
        return "spell" in (ability.get("tags") or ()) and ability_damage_school(ability) in free["spell_schools"]

    return [effect for effect in caster.effects if effect.get("free_cost") and covers(effect["free_cost"])]


def consume_absorbs(ps: PlayerState, incoming: int) -> tuple[int, int, List[Dict[str, Any]]]:
    if not ps.res:
        return incoming, 0, []
    incoming_value = max(0, int(incoming))
    if incoming_value <= 0 or not ps.res.absorbs:
        return incoming_value, 0, []

    remaining = incoming_value
    absorbed_total = 0
    breakdown: List[Dict[str, Any]] = []

    for effect_id in reversed(list(ps.res.absorbs.keys())):
        if remaining <= 0:
            break
        layer = ps.res.absorbs.get(effect_id)
        if not layer:
            continue
        current = max(0, int(layer.get("remaining", 0) or 0))
        if current <= 0:
            del ps.res.absorbs[effect_id]
            continue
        absorbed = min(current, remaining)
        layer["remaining"] = current - absorbed
        remaining -= absorbed
        absorbed_total += absorbed
        if absorbed > 0:
            breakdown.append({"effect_id": effect_id, "name": layer.get("name", "Shield"), "amount": absorbed})
            if effect_id == "shield_of_vengeance":
                shield_fx = get_effect(ps, "shield_of_vengeance")
                if shield_fx:
                    shield_fx["absorbed"] = int(shield_fx.get("absorbed", 0) or 0) + int(absorbed)
        depleted = int(layer.get("remaining", 0) or 0) <= 0
        if depleted:
            del ps.res.absorbs[effect_id]
        # The hit spends the shield. Its later absorb note only updates status.
        if absorbed > 0 and (cue := resource_cue(ps, effect_id)):
            breakdown[-1]["resource_cue"] = cue
        if depleted:
            if effect_id != "shield_of_vengeance":
                remove_effect(ps, effect_id)
            if absorbed > 0 and status_changes.get() is not None:
                breakdown[-1]["status_cue"] = status_cue(ps, effect_id)

    return remaining, absorbed_total, breakdown


def ability_target_mode(ability: Dict[str, Any]) -> str:
    return str(ability.get("target_mode") or "enemy")


def is_aoe_ability(ability: Dict[str, Any]) -> bool:
    if ability_target_mode(ability) == "aoe_enemy":
        return True
    if "is_aoe" in ability:
        return bool(ability.get("is_aoe"))
    return "aoe" in (ability.get("tags") or []) or not ability.get("requires_target", True)


def is_single_target_ability(ability: Dict[str, Any]) -> bool:
    if "is_single_target" in ability:
        return bool(ability.get("is_single_target"))
    return not is_aoe_ability(ability)


def trigger_on_hit_passives(
    attacker: PlayerState,
    target: PlayerState,
    base_damage: int,
    damage_type: str,
    rng,
    ability: Optional[Dict[str, Any]] = None,
    include_strike_again: bool = True,
    only_strike_again: bool = False,
    target_challenger_mode: Optional[str] | object = _LIVE_CHALLENGER_MODE,
    attacker_challenger_mode: Optional[str] | object = _LIVE_CHALLENGER_MODE,
    attacker_outgoing_multiplier: Optional[float] = None,
    resolve_player_produced_healing: Callable[..., Mapping[str, Any]] | None = None,
    secondary_proc_base_damage: Optional[int] = None,
) -> tuple[int, List[str], int, int, List[Dict[str, Any]]]:
    """Run attacker item passives that trigger on_hit.

    Returns ``(bonus_damage, log_lines, bonus_healing, bonus_overhealing,
    damage_events)``. ``bonus_healing`` is actual HP gained by heal_on_hit
    passives; ``bonus_overhealing`` is the requested portion lost only to the
    attacker's ``hp_max`` cap.

    ``attacker_outgoing_multiplier`` is the action-time outgoing snapshot from
    the resolver. When provided, freshly computed proc formulas use that scalar
    directly rather than re-reading attacker state after the primary hit may have
    changed HP/resources. ``secondary_proc_base_damage`` is the same resolved
    parent-hit basis with generic next-offense multipliers removed. Only
    strike-again consumes that alternate basis; the original ``base_damage``
    remains authoritative for parent-hit eligibility and every other passive.

    The returned ``bonus_damage`` only accounts for passive damage that is already
    final and will not be re-mitigated later (e.g. strike-again). Passives that
    queue a raw ``damage_event`` (``raw_incoming`` set) — void_blade,
    lightning_blast, duplicate_offensive_spell — deliberately do NOT contribute
    their speculative pre-mitigation value to ``bonus_damage``. Those events are
    re-resolved against the final target when applied, and damage-based resource
    gains are credited from the actual dealt amount at that point. This avoids
    counting speculative proc damage that may later redirect, be absorbed, or hit
    a different target than the one it was computed against.
    """
    bonus_damage = 0
    bonus_healing = 0
    bonus_overhealing = 0
    log_lines: List[str] = []
    damage_events: List[Dict[str, Any]] = []
    # Attacker-side outgoing damage stance (e.g. Challenger's Might/Wrath) applies
    # to freshly computed proc damage, mirroring the primary hit's damage step. It
    # is applied before target mitigation, which keeps target_challenger_mode as
    # the only incoming modifier. Prefer the resolver's action-time scalar so
    # same-action procs cannot observe later HP/resource mutations.
    if attacker_outgoing_multiplier is None:
        attacker_outgoing_multiplier = damage_multiplier_from_passives(
            attacker, challenger_mode=attacker_challenger_mode
        )
    for effect in attacker.effects:
        if effect.get("type") != "item_passive":
            continue
        passive = effect.get("passive", {}) or {}
        if passive.get("trigger") != "on_hit":
            continue

        passive_type = passive.get("type")
        if only_strike_again and passive_type != "strike_again":
            continue
        if passive.get("requires_hit_school") and passive["requires_hit_school"] != normalize_school(damage_type):
            continue
        if passive.get("requires_single_target") and (not ability or not is_single_target_ability(ability)):
            continue

        if passive_type == "burn":
            burn_value = int(passive.get("value", 0) or 0)
            # The hit may land on an immune target for zero damage. The burn is
            # its own magical effect, so it needs its own protection check.
            if burn_value > 0 and not harmful_effect_block(target, build_effect("burn")):
                apply_burn(
                    target,
                    value=burn_value,
                    source_item=str(effect.get("source_item", "Unknown")),
                    duration=3,
                    source_sid=attacker.sid,
                )
                log_lines.append(
                    f"{participant_ref(attacker.sid)} scorches the target with {effect.get('source_item', 'item')}."
                    + status_cue(target, "burn")
                )
        elif passive_type == "strike_again":
            if not include_strike_again:
                continue
            chance = float(passive.get("chance", 0) or 0)
            multiplier = float(passive.get("multiplier", 0) or 0)
            if base_damage > 0 and chance > 0 and multiplier > 0 and rng.random() <= chance:
                strike_again_base = (
                    base_damage
                    if secondary_proc_base_damage is None
                    else int(secondary_proc_base_damage)
                )
                extra = minimum_damage(strike_again_base, int(strike_again_base * multiplier))
                if extra > 0:
                    bonus_damage += extra
                    damage_events.append(
                        make_passive_damage_event(
                            incoming=extra,
                            source_kind=DAMAGE_SOURCE_STRIKE_AGAIN,
                            school="physical",
                            subschool=None,
                            log_template=(
                                f"{participant_ref(attacker.sid)} strikes again with {effect.get('source_item', 'item')} "
                                "for a bonus __DMG_0__ damage."
                            ),
                        )
                    )
        elif passive_type == "void_blade":
            if base_damage <= 0:
                continue
            int_multiplier = float(passive.get("int_multiplier", 0.4) or 0.4)
            dice = passive.get("dice", "d4")
            roll_power = roll(dice, rng) if dice else 0
            intellect = modify_stat(attacker, "int", attacker.stats.get("int", 0))
            raw = int(intellect * int_multiplier) + int(roll_power)
            if attacker_outgoing_multiplier != 1.0:
                raw = minimum_damage(raw, int(raw * attacker_outgoing_multiplier))
            if raw <= 0:
                continue
            reduced = mitigate_damage(
                raw,
                target,
                "magic",
                subschool=passive.get("subschool"),
                challenger_mode=target_challenger_mode,
            )
            if is_damage_immune(target, "magic"):
                reduced = 0
            if reduced > 0:
                # Queued raw event: its speculative ``reduced`` is intentionally NOT
                # added to bonus_damage. The event carries ``raw_incoming`` and is
                # re-mitigated against the final target when it lands, so resource
                # gains are credited from the actual dealt amount at apply time.
                damage_events.append(
                    make_passive_damage_event(
                        incoming=reduced,
                        raw_incoming=raw,
                        source_kind=DAMAGE_SOURCE_ON_HIT_PROC,
                        school=normalize_school(passive.get("school") or "magical"),
                        subschool=passive.get("subschool"),
                        log_template=(
                            f"{participant_ref(attacker.sid)} calls upon the void with {effect.get('source_item', 'item')}. "
                            f"Roll {dice} = {roll_power}. Deals __DMG_0__ damage."
                        ),
                    )
                )
        elif passive_type == "lightning_blast":
            chance = float(passive.get("chance", 0) or 0)
            scaling = passive.get("scaling", {}) or {}
            dice = passive.get("dice", "d3")
            if chance <= 0 or rng.random() > chance:
                continue
            roll_power = roll(dice, rng) if dice else 0
            raw = 0
            if "atk" in scaling:
                raw = calc_base_damage(
                    modify_stat(attacker, "atk", attacker.stats.get("atk", 0)),
                    scaling["atk"],
                    roll_power,
                )
            elif "int" in scaling:
                raw = calc_base_damage(
                    modify_stat(attacker, "int", attacker.stats.get("int", 0)),
                    scaling["int"],
                    roll_power,
                )
            if attacker_outgoing_multiplier != 1.0:
                raw = minimum_damage(raw, int(raw * attacker_outgoing_multiplier))
            if raw <= 0:
                continue
            reduced = mitigate_damage(
                raw,
                target,
                "magic",
                subschool=passive.get("subschool"),
                challenger_mode=target_challenger_mode,
            )
            if is_damage_immune(target, "magic"):
                reduced = 0
            if reduced > 0:
                # Queued raw event: speculative ``reduced`` is not credited to
                # bonus_damage; resource gains are taken from the actual dealt
                # amount when the re-mitigated event lands on the final target.
                damage_events.append(
                    make_passive_damage_event(
                        incoming=reduced,
                        raw_incoming=raw,
                        source_kind=DAMAGE_SOURCE_ON_HIT_PROC,
                        school=normalize_school(passive.get("school") or "magical"),
                        subschool=passive.get("subschool"),
                        log_template=(
                            f"{participant_ref(attacker.sid)} blasts the target with lightning from {effect.get('source_item', 'item')}. "
                            f"Roll {dice} = {roll_power}. Deals __DMG_0__ damage."
                        ),
                    )
                )
        elif passive_type == "heal_on_hit":
            chance = float(passive.get("chance", 0) or 0)
            scaling = passive.get("scaling", {}) or {}
            dice = passive.get("dice", "d3")
            if chance <= 0 or rng.random() > chance:
                continue
            roll_power = roll(dice, rng) if dice else 0
            heal_value = 0
            if "atk" in scaling:
                heal_value = calc_base_damage(
                    modify_stat(attacker, "atk", attacker.stats.get("atk", 0)),
                    scaling["atk"],
                    roll_power,
                )
            elif "int" in scaling:
                heal_value = calc_base_damage(
                    modify_stat(attacker, "int", attacker.stats.get("int", 0)),
                    scaling["int"],
                    roll_power,
                )
            if heal_value > 0 and attacker.res:
                if resolve_player_produced_healing is None:
                    raise RuntimeError(
                        "player-produced healing requires "
                        "resolve_player_produced_healing"
                    )
                heal_value, critical = roll_critical_heal(attacker, heal_value, passive, rng)
                healing_result = resolve_player_produced_healing(
                    attacker,
                    attacker,
                    heal_value,
                    source_name=str(effect.get("source_item") or "item"),
                    source_id=effect.get("source_item_id"),
                    from_item=True,
                    critical=critical,
                )
                crit_text = "Critical heal! " if critical else ""
                gained = int(healing_result.get("healing_gained", 0) or 0)
                bonus_healing += gained
                bonus_overhealing += int(
                    healing_result.get(
                        "overhealing",
                        max(0, heal_value - gained),
                    )
                    or 0
                )
                if healing_result.get("twisted_by_mindgames"):
                    log_lines.append(f"{crit_text}{healing_result.get('log') or ''}")
                else:
                    log_lines.append(
                        f"{crit_text}{participant_ref(attacker.sid)} draws strength from {effect.get('source_item', 'item')}, "
                        f"healing {gained} HP{healing_result.get('resource_cue', '')}."
                    )
        elif passive_type == "empower_next_offense":
            chance = float(passive.get("chance", 0) or 0)
            effect_id = passive.get("effect_id", "crusader_empower")
            if chance > 0 and rng.random() <= chance and not has_effect(attacker, effect_id):
                overrides = {}
                if passive.get("multiplier") is not None:
                    overrides["damage_mult"] = float(passive.get("multiplier", 1.0) or 1.0)
                apply_effect_by_id(attacker, effect_id, overrides=overrides or None)
                log_lines.append(
                    f"{participant_ref(attacker.sid)} feels empowered by {effect.get('source_item', 'item')}."
                    + status_cue(attacker, effect_id)
                )
        elif passive_type == "duplicate_offensive_spell":
            if base_damage <= 0 or not ability:
                continue
            tags = ability.get("tags") or []
            if "spell" not in tags or "attack" not in tags:
                continue
            chance = float(passive.get("chance", 0) or 0)
            if chance <= 0 or rng.random() > chance:
                continue

            dice_data = ability.get("dice")
            scaling = ability.get("scaling", {}) or {}
            flat_damage = ability.get("flat_damage")
            spell_school = normalize_school(
                ability.get("school") or ability.get("damage_type") or damage_type or "physical"
            )
            spell_subschool = ability.get("subschool") if spell_school == "magical" else None
            hits = max(1, int(ability.get("hits", 1) or 1))

            item_name = effect.get("source_item", "item")
            ability_name = ability.get("name", "spell")
            duplicate_prefix = f"{participant_ref(attacker.sid)}'s {item_name}"
            duplicate_damage = 0
            duplicate_raw_damage = 0
            per_hit_reduced: list[int] = []
            per_hit_raw: list[int] = []
            hit_segments: list[str] = []
            for hit_index in range(1, hits + 1):
                roll_power = 0
                dice_type = None
                if dice_data:
                    dice_type = dice_data.get("type")
                    if dice_type:
                        roll_power = roll(dice_type, rng)

                duplicate_raw = 0
                if flat_damage is not None:
                    duplicate_raw = int(flat_damage)
                elif "atk" in scaling:
                    duplicate_raw = calc_base_damage(
                        modify_stat(attacker, "atk", attacker.stats.get("atk", 0)),
                        scaling["atk"],
                        roll_power,
                    )
                elif "int" in scaling:
                    duplicate_raw = calc_base_damage(
                        modify_stat(attacker, "int", attacker.stats.get("int", 0)),
                        scaling["int"],
                        roll_power,
                    )
                if attacker_outgoing_multiplier != 1.0:
                    duplicate_raw = minimum_damage(
                        duplicate_raw, int(duplicate_raw * attacker_outgoing_multiplier))
                if duplicate_raw <= 0:
                    continue

                duplicate_reduced = mitigate_damage(
                    duplicate_raw,
                    target,
                    spell_school,
                    subschool=spell_subschool,
                    challenger_mode=target_challenger_mode,
                )
                if spell_school == "physical" and is_damage_immune(target, "physical"):
                    duplicate_reduced = 0
                if spell_school == "magical" and is_damage_immune(target, "magic"):
                    duplicate_reduced = 0
                if duplicate_reduced <= 0:
                    continue

                duplicate_damage += duplicate_reduced
                duplicate_raw_damage += duplicate_raw
                per_hit_reduced.append(duplicate_reduced)
                per_hit_raw.append(duplicate_raw)
                if hits > 1:
                    if dice_type:
                        hit_segments.append(f"Hit {hit_index}: Roll {dice_type} = {roll_power}. Deals __DMG_{len(per_hit_reduced) - 1}__ damage.")
                    else:
                        hit_segments.append(f"Hit {hit_index}: Deals __DMG_{len(per_hit_reduced) - 1}__ damage.")
                elif dice_type:
                    hit_segments.append(f"Roll {dice_type} = {roll_power}. Deals __DMG_{len(per_hit_reduced) - 1}__ damage.")
                else:
                    hit_segments.append(f"Deals __DMG_{len(per_hit_reduced) - 1}__ damage.")

            if duplicate_damage <= 0:
                continue

            # Queued raw multi-hit event: speculative ``duplicate_damage`` is not
            # credited to bonus_damage. The per-hit ``raw_damage_instances`` are
            # re-mitigated against the final target on landing (keeping multihit
            # logs rendering real numbers), and resource gains use the dealt amount.
            damage_events.append(
                make_passive_damage_event(
                    incoming=duplicate_damage,
                    raw_incoming=duplicate_raw_damage,
                    source_kind=DAMAGE_SOURCE_ON_HIT_PROC,
                    damage_instances=per_hit_reduced,
                    raw_damage_instances=per_hit_raw,
                    school=spell_school,
                    subschool=spell_subschool,
                    log_template=f"{duplicate_prefix} duplicates {ability_name}! {' '.join(hit_segments)}",
                )
            )


    return bonus_damage, log_lines, bonus_healing, bonus_overhealing, damage_events


def active_resource_id(player: PlayerState) -> Optional[str]:
    """Return the player's class/form active non-HP combat resource: mp, rage, energy, or runic_power."""
    if not player or not getattr(player, "res", None):
        return None
    class_id = str(getattr(getattr(player, "build", None), "class_id", "") or "").strip().lower()
    if class_id == "druid":
        form_id = current_form_id(player)
        if form_id == "bear_form" and getattr(player.res, "rage_max", 0) > 0:
            return "rage"
        if form_id == "cat_form" and getattr(player.res, "energy_max", 0) > 0:
            return "energy"
        return "mp" if getattr(player.res, "mp_max", 0) > 0 else None

    class_resource = ((CLASSES.get(class_id, {}) or {}).get("resource_display", {}) or {}).get("primary", {})
    resource = str(class_resource.get("id") or "").strip().lower()
    if resource in ("mp", "rage", "energy", "runic_power") and getattr(player.res, f"{resource}_max", 0) > 0:
        return resource
    return None


def active_resource_pct(player: PlayerState) -> Optional[float]:
    resource = active_resource_id(player)
    if not resource or not getattr(player, "res", None):
        return None
    max_value = max(1, int(getattr(player.res, f"{resource}_max", 0) or 0))
    return float(getattr(player.res, resource, 0) or 0) / max_value


def challenger_resource_stance_passives(player: PlayerState) -> list[Dict[str, Any]]:
    if not player or not getattr(player, "effects", None):
        return []
    passives: list[Dict[str, Any]] = []
    for effect in player.effects:
        if effect.get("type") != "item_passive":
            continue
        passive = effect.get("passive", {}) or {}
        if passive.get("type") == "challenger_resource_stance":
            passives.append(passive)
    return passives


def has_challenger_resource_stance(player: PlayerState) -> bool:
    return bool(challenger_resource_stance_passives(player))


def challenger_resource_stance_mode(player: PlayerState) -> Optional[str]:
    """Return Challenger's current backend stance mode: might, wrath, or None."""
    pct = active_resource_pct(player)
    if pct is None:
        return None
    for passive in challenger_resource_stance_passives(player):
        threshold = float(passive.get("threshold", 0.5) or 0.5)
        # Strictly greater than the threshold is Might; exactly 50% is Wrath.
        return "might" if pct > threshold else "wrath"
    return None

def challenger_high_resource(player: PlayerState, passive: Dict[str, Any]) -> bool:
    return challenger_resource_stance_mode(player) == "might"


def challenger_resource_cost_multiplier(player: PlayerState, resource: str, mode: Optional[str] | object = _LIVE_CHALLENGER_MODE) -> float:
    if active_resource_id(player) != str(resource or "").strip().lower():
        return 1.0
    current_mode = challenger_resource_stance_mode(player) if mode is _LIVE_CHALLENGER_MODE else mode
    multiplier = 1.0
    for passive in challenger_resource_stance_passives(player):
        if current_mode == "might":
            multiplier *= float(passive.get("high_resource_cost_multiplier", 1.0) or 1.0)
    return multiplier

def damage_multiplier_from_passives(
    attacker: PlayerState,
    challenger_mode: Optional[str] | object = _LIVE_CHALLENGER_MODE,
    hp_pct: Optional[float] = None,
) -> float:
    """Apply conditional damage multipliers from item passives.

    A cast passes the attacker's turn-start HP share as ``hp_pct``. Without it,
    live HP is read.
    """
    if not attacker.res:
        return 1.0
    if hp_pct is None:
        hp_pct = attacker.res.hp / max(1, attacker.res.hp_max)
    multiplier = 1.0
    for effect in attacker.effects:
        if effect.get("type") != "item_passive":
            continue
        passive = effect.get("passive", {}) or {}
        if passive.get("type") == "challenger_resource_stance":
            current_mode = challenger_resource_stance_mode(attacker) if challenger_mode is _LIVE_CHALLENGER_MODE else challenger_mode
            if current_mode in ("might", "wrath"):
                multiplier *= float(passive.get("high_damage_multiplier" if current_mode == "might" else "low_damage_multiplier", 1.0) or 1.0)
            continue
        if passive.get("trigger") != "on_damage":
            continue
        if passive.get("type") == "damage_bonus_above_hp":
            threshold = float(passive.get("threshold", 0) or 0)
            if hp_pct > threshold:
                multiplier *= float(passive.get("multiplier", 1.0) or 1.0)
        elif passive.get("type") == "damage_bonus_below_hp":
            threshold = float(passive.get("threshold", 0) or 0)
            if hp_pct < threshold:
                multiplier *= float(passive.get("multiplier", 1.0) or 1.0)
    return multiplier


def resource_gain_multiplier_from_passives(
    player: PlayerState,
    resource: str,
    challenger_mode: Optional[str] | object = _LIVE_CHALLENGER_MODE,
) -> float:
    """Apply item passives that modify resource gains from any source.

    ``challenger_mode`` lets callers pin the Challenger stance to a start-of-turn
    snapshot; by default the live stance is read.
    """
    if not player.res:
        return 1.0
    multiplier = 1.0
    normalized_resource = str(resource or "").strip().lower()
    for effect in player.effects:
        if effect.get("type") != "item_passive":
            continue
        passive = effect.get("passive", {}) or {}
        if passive.get("type") == "challenger_resource_stance":
            current_mode = (
                challenger_resource_stance_mode(player)
                if challenger_mode is _LIVE_CHALLENGER_MODE
                else challenger_mode
            )
            if normalized_resource == active_resource_id(player) and current_mode == "wrath":
                multiplier *= float(passive.get("low_resource_gain_multiplier", 1.0) or 1.0)
            continue
        if passive.get("type") != "resource_gain_multiplier":
            continue
        passive_resource = str(passive.get("resource", "") or "").strip().lower()
        if passive_resource and passive_resource != normalized_resource:
            continue
        multiplier *= float(passive.get("multiplier", 1.0) or 1.0)
    return multiplier


def grant_player_resource(
    player: PlayerState,
    resource: str,
    amount: int,
    *,
    challenger_mode: Optional[str] | object = _LIVE_CHALLENGER_MODE,
    gain_cues: GainCues | None = None,
) -> int:
    """Grant a PLAYER a gameplay resource (Mana, Energy, Rage or Runic Power) — the single entry point
    for player resource gains.

    Any mechanic that grants a player a combat resource MUST route through this
    helper. It guarantees that:

    * ``resource_gain_multiplier_from_passives`` is applied (so Challenger Wrath's
      low-resource bonus and item passives such as Rage Crystal are honoured),
    * the result is capped at the player's resource max, and
    * the actual amount restored after the cap is returned.

    ``challenger_mode`` mirrors ``resource_gain_multiplier_from_passives``: the
    default reads the live Challenger stance, ``None`` means "no Challenger
    modifier" (not Wrath), and an explicit "might"/"wrath" pins a snapshot.

    When hits have reserved ``gain_cues``, split the adjusted amount before
    capping each cumulative share at the actual gain.

    Pet-owned resources are deliberately out of scope: pet mp/energy/rage are
    handled by pet resource logic in ``pet_ai`` and must NOT be passed here. Only
    mp/energy/rage/runic_power are supported; HP and any other attribute are ignored.
    """
    if not player.res:
        return 0
    normalized_resource = str(resource or "").strip().lower()
    if normalized_resource not in ("mp", "energy", "rage", "runic_power"):
        return 0
    if not hasattr(player.res, normalized_resource):
        return 0
    base_amount = max(0, int(amount or 0))
    if base_amount <= 0:
        return 0
    if challenger_mode is _LIVE_CHALLENGER_MODE:
        multiplier = resource_gain_multiplier_from_passives(player, normalized_resource)
    else:
        multiplier = resource_gain_multiplier_from_passives(
            player, normalized_resource, challenger_mode=challenger_mode
        )
    adjusted = int(base_amount * multiplier)
    if adjusted <= 0:
        return 0
    current = getattr(player.res, normalized_resource)
    cap = getattr(player.res, f"{normalized_resource}_max", current)
    new_value = max(0, min(current + adjusted, cap))
    gained = new_value - current
    setattr(player.res, normalized_resource, new_value)
    if gain_cues:
        fill_gain_cues(gain_cues, normalized_resource, gained, adjusted)
    return gained


def apply_player_healing(target: PlayerState, amount: int) -> int:
    """Apply player HP restoration up to hp_max and return actual HP gained.

    This is the canonical final-application primitive for PLAYER HP healing.
    It owns only amount normalization (nonpositive requests and a missing
    ``res`` are no-ops), the upper ``hp_max`` cap, the ``res.hp`` write, and
    the actual-gained return value.

    Healing applies to the current HP value as-is: transient negative HP must
    NOT be lower-clamped to zero first. Healing a player at ``-6`` by 12
    leaves them at ``6`` and returns 12; healing by less than the deficit
    leaves them negative until the end-of-turn winner check.

    Everything else stays caller-owned: Mindgames conversion, Cyclone/immunity
    eligibility, formulas/dice/Clarity of Mind, HoT scheduling, lifesteal
    calculation, log wording, ``combat_totals`` attribution, and
    ``ActionResult`` construction. Pet HP (``pet.hp``) is out of scope — pet
    healing keeps its explicit local clamps.
    """
    amount = max(0, int(amount or 0))
    res = getattr(target, "res", None)
    if amount <= 0 or res is None:
        return 0

    before_hp = int(res.hp)
    res.hp = min(int(res.hp_max), before_hp + amount)
    return max(0, int(res.hp) - before_hp)


def percent_of_max_hp(target: PlayerState, percent: int) -> int:
    """Whole-number percent of max HP, rounded to the nearest HP."""
    return (int(target.res.hp_max) * int(percent) + 50) // 100


def spread_percent_heal_tick(
    target: PlayerState, effect: Dict[str, Any], percent: int, turns: int
) -> int:
    """One tick of a heal for ``percent`` percent of max HP in total, spread over ``turns``.

    The fraction of an HP left by each tick is kept on the effect as a whole
    number of 1/(100 * turns) HP, so it stays exact when max HP
    changes. It starts at half an HP, which rounds the running total to the
    nearest HP like ``percent_of_max_hp()``.
    """
    one_hp = 100 * int(turns)
    progress = effect.get("hp_pct_carry", one_hp // 2) + int(target.res.hp_max) * int(percent)
    healed, effect["hp_pct_carry"] = divmod(progress, one_hp)
    return healed


def roll_critical_heal(healer: PlayerState, amount: int, source: Mapping[str, Any], rng) -> tuple[int, bool]:
    """Roll one heal's crit from the healer's crit chance. Only flagged heals use RNG."""
    if amount <= 0 or not source.get("heal_can_crit"):
        return amount, False
    if rng.randint(1, 100) > modify_stat(healer, "crit", healer.stats.get("crit", 0)):
        return amount, False
    return int(amount * CRITICAL_MULTIPLIER), True


def apply_player_hp_sacrifice(
    target: PlayerState,
    requested_cost: int,
    *,
    minimum_hp_remaining: int = 0,
) -> int:
    """Spend player HP as a non-damage cost and return the actual amount paid."""

    requested = max(0, int(requested_cost))
    minimum_remaining = max(0, int(minimum_hp_remaining))
    current_hp = int(target.res.hp)
    available = max(0, current_hp - minimum_remaining)
    actual_cost = min(requested, available)
    if actual_cost <= 0:
        return 0
    target.res.hp = current_hp - actual_cost
    return actual_cost


def advance_dot_tick(effect: Dict[str, Any]) -> int:
    """Advance one DoT on a champion or pet by one end of turn and return its raw damage.

    Call it even when the target is immune: the skipped first tick and the
    ramp keep moving, only the damage is lost.
    """
    if effect.get("skip_first_tick"):
        effect["skip_first_tick"] = False
        return 0
    raw_damage = max(0, int(effect.get("tick_damage", effect.get("value", 0)) or 0))
    ramp = effect.get("tick_ramp")
    if ramp:
        effect["tick_damage"] = min(int(ramp["max"]), raw_damage + int(ramp["step"]))
    return raw_damage


def mitigate_dot_tick(raw_damage: int, target: PlayerState | PetState, effect: Mapping[str, Any]) -> int:
    """Reduce one tick for whoever carries the DoT.

    Immunity is the caller's check, because it does stop a tick completely.
    """
    if effect.get("ignore_mitigation"):
        return raw_damage
    school = normalize_school(effect.get("school") or "physical") or "physical"
    return mitigate_damage(raw_damage, target, school, subschool=effect.get("subschool"))


def remaining_dot_damage(target, effect):
    """Price each remaining tick at the recipient's current mitigation before combining them."""
    schedule = dict(effect)
    damage = 0
    for _ in range(effect["duration"]):
        raw = advance_dot_tick(schedule)
        if raw:
            damage += mitigate_dot_tick(raw, target, effect)
    return damage


def tick_dots(ps: PlayerState, log: List[str], label: str) -> list[dict[str, Any]]:
    """Advance scheduled DoTs and queue only eligible damage for the resolver."""
    immune_all = is_immune_all(ps)
    damage_sources: list[dict[str, Any]] = []
    for effect in ps.effects:
        effect_type = effect.get("type")
        category = effect.get("category")
        if effect_type != "burn" and category != "dot":
            continue

        raw_damage = advance_dot_tick(effect)
        # Immunity suppresses the packet after the scheduled skip or ramp advances.
        if immune_all or raw_damage <= 0:
            continue

        school = normalize_school(effect.get("school") or "physical") or "physical"
        reduced = mitigate_dot_tick(raw_damage, ps, effect)
        if school == "physical" and is_damage_immune(ps, "physical"):
            reduced = 0
        if school == "magical" and is_damage_immune(ps, "magic"):
            reduced = 0

        source_sid = effect.get("source_sid")
        damage_source = {
            "source_sid": source_sid,
            "incoming": reduced,
            "source_kind": effect.get("source_kind") or DAMAGE_SOURCE_DOT_TICK,
            "effect_id": effect.get("id"),
            "effect_name": effect.get("name", "DoT"),
            "school": school,
            "subschool": effect.get("subschool"),
            "lifesteal_pct": float(effect.get("lifesteal_pct", 0) or 0),
        }
        if "mindgames_flip_damage" in effect:
            damage_source["mindgames_flip_damage"] = bool(
                effect.get("mindgames_flip_damage")
            )
        damage_sources.append(damage_source)
    return damage_sources


def trigger_end_of_turn_effects(
    ps: PlayerState,
    log: List[str],
    label: str,
    *,
    resolve_player_produced_healing: Callable[..., Mapping[str, Any]] | None = None,
) -> tuple[int, int, List[PlayerProducedHealingEvent]]:
    """Run end-of-turn status effects such as regeneration from buffs.

    Explicitly player-produced HP regen is collected as a typed event for the
    resolver to apply after queued champion DoT packets. Autonomous/unclassified
    regen remains ordinary local healing, and resource restoration stays local.
    """
    total_healing = 0
    total_overhealing = 0
    player_healing_events: List[PlayerProducedHealingEvent] = []
    for effect in ps.effects:
        regen = effect.get("regen", {}) or {}
        if not regen:
            continue
        if is_immune_all(ps) and not (effect.get("flags", {}) or {}).get("immune_all"):
            # While immune-all is active (e.g. Ice Block), suppress normal periodic
            # ticks (HoTs/regen) but still allow immunity effect self-regen.
            continue
        # Max HP is read on every tick, so an active effect grows with it.
        hp_gain = int(regen.get("hp", 0) or 0)
        hp_pct = regen.get("hp_pct", 0) or 0
        if regen.get("hp_pct_turns"):
            hp_gain += spread_percent_heal_tick(
                ps, effect, hp_pct, regen["hp_pct_turns"]
            )
        else:
            hp_gain += percent_of_max_hp(ps, hp_pct)
        mp_gain = int(regen.get("mp", 0) or 0)
        energy_gain = int(regen.get("energy", 0) or 0)
        effect_name = effect.get("name", "an effect")
        player_produced_hp = (
            hp_gain > 0 and effect.get("healing_producer") == "player"
        )
        producer_sid = str(effect.get("healing_producer_sid") or ps.sid)
        if player_produced_hp:
            if resolve_player_produced_healing is None:
                raise RuntimeError(
                    "player-produced healing requires "
                    "resolve_player_produced_healing"
                )
            if producer_sid != ps.sid:
                raise ValueError(
                    "player-produced regen currently requires the producer "
                    "to be the affected player"
                )

        hp_recovered = 0
        if hp_gain > 0 and not player_produced_hp:
            hp_recovered = apply_player_healing(ps, hp_gain)
            total_healing += hp_recovered
            total_overhealing += max(0, hp_gain - hp_recovered)

        # Route mp/energy regen through grant_player_resource so the Challenger/
        # passive gain multiplier and cap are applied in one place, and report the
        # amount actually gained after the cap. HP recovery logs likewise report
        # the actual gained amount, not the requested regen value.
        mp_recovered = grant_player_resource(ps, "mp", mp_gain) if mp_gain > 0 else 0
        energy_recovered = grant_player_resource(ps, "energy", energy_gain) if energy_gain > 0 else 0

        if player_produced_hp:
            player_healing_events.append(
                {
                    "producer_sid": producer_sid,
                    "recipient": ps,
                    "recipient_label": label,
                    "requested_healing": hp_gain,
                    "source_name": str(
                        effect.get("healing_source_name") or effect_name
                    ),
                    "source_id": effect.get("id"),
                    "normal_log_source_name": str(effect_name),
                    "already_applied_resource_recoveries": {
                        "mp": mp_recovered,
                        "energy": energy_recovered,
                    },
                }
            )
            continue

        should_log_recovery = (
            hp_gain > 0 or mp_recovered > 0 or energy_recovered > 0
        )
        if should_log_recovery and log is not None:
            recovered_parts: list[str] = []
            if hp_gain > 0:
                event = healing_event(ps, source_id=effect.get("id"))
                recovered_parts.append(f"{hp_recovered} HP" + resource_cue(ps, hp=hp_recovered, event=event))
            if mp_recovered > 0:
                recovered_parts.append(f"{mp_recovered} Mana" + resource_cue(ps, mp=mp_recovered))
            if energy_recovered > 0:
                recovered_parts.append(f"{energy_recovered} Energy" + resource_cue(ps, energy=energy_recovered))
            if recovered_parts:
                if len(recovered_parts) == 1:
                    recovered_text = recovered_parts[0]
                elif len(recovered_parts) == 2:
                    recovered_text = " and ".join(recovered_parts)
                else:
                    recovered_text = f"{', '.join(recovered_parts[:-1])}, and {recovered_parts[-1]}"
                log.append(f"{label} recovers {recovered_text} from {effect_name}.")
    return total_healing, total_overhealing, player_healing_events


def mana_regen_from_spirit(ps: PlayerState) -> int:
    spirit = int((ps.stats or {}).get("spirit", 0) or 0)
    return max(0, (spirit + 3) // 5)


def end_of_turn(
    ps: PlayerState,
    log: List[str],
    label: str,
    *,
    resolve_player_produced_healing: Callable[..., Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """End-of-turn pipeline for queued DoTs and temporary effect regeneration."""
    if not ps.res:
        return {
            "damage_sources": [],
            "player_healing_events": [],
            "healing_done": 0,
            "overhealing_done": 0,
            "self_damage_sources": [],
        }

    # Cyclone blocks damage and regeneration, but effect durations still elapse.
    damage_sources = tick_dots(ps, log, label)
    if has_flag(ps, "cycloned"):
        return {
            "damage_sources": [],
            "player_healing_events": [],
            "healing_done": 0,
            "overhealing_done": 0,
            "self_damage_sources": [],
        }

    total_healing, total_overhealing, player_healing_events = trigger_end_of_turn_effects(
        ps,
        log,
        label,
        resolve_player_produced_healing=resolve_player_produced_healing,
    )

    if ps.res.hp > 0:
        # Baseline mp/energy regen routes through grant_player_resource so the
        # Challenger/passive gain multiplier and cap are applied consistently. HP
        # regen is intentionally not routed through the helper.
        passive_mp_regen = DEFAULTS["mp_regen_per_turn"] + mana_regen_from_spirit(ps)
        grant_player_resource(ps, "mp", passive_mp_regen)
        grant_player_resource(ps, "energy", DEFAULTS["energy_regen_per_turn"])
    return {
        "damage_sources": damage_sources,
        "player_healing_events": player_healing_events,
        "healing_done": total_healing,
        "overhealing_done": total_overhealing,
        "self_damage_sources": [],
    }


def end_of_turn_pet(pet, log: List[str], label: str) -> dict[str, Any]:
    """Pet end-of-turn DoT/HoT tick. ``healing_done`` is actual pet HP gained;
    ``overhealing_done`` is requested regen lost only to the pet's hp_max cap."""
    damage_sources: list[dict[str, Any]] = []
    healing_done = 0
    overhealing_done = 0
    for effect in pet.effects:
        if effect.get("category") == "dot":
            raw_damage = advance_dot_tick(effect)
            if raw_damage > 0:
                damage_source = {
                    "source_sid": effect.get("source_sid"),
                    "incoming": mitigate_dot_tick(raw_damage, pet, effect),
                    "source_kind": (
                        effect.get("source_kind") or DAMAGE_SOURCE_DOT_TICK
                    ),
                    "effect_id": effect.get("id"),
                    "effect_name": effect.get("name", "DoT"),
                    "school": effect.get("school", "magical"),
                    "subschool": effect.get("subschool"),
                    "lifesteal_pct": float(effect.get("lifesteal_pct", 0) or 0),
                }
                if effect.get("mindgames_player_produced"):
                    damage_source["mindgames_player_produced"] = True
                if "mindgames_flip_damage" in effect:
                    damage_source["mindgames_flip_damage"] = bool(
                        effect.get("mindgames_flip_damage")
                    )
                damage_sources.append(damage_source)
        regen = effect.get("regen", {}) or {}
        hp_gain = max(0, int(regen.get("hp", 0) or 0))
        if hp_gain > 0 and pet.hp > 0:
            before_hp = pet.hp
            pet.hp = min(pet.hp + hp_gain, pet.hp_max)
            gained = pet.hp - before_hp
            healing_done += gained
            overhealing_done += max(0, hp_gain - gained)
            if gained > 0 and log is not None:
                log.append(f"{label} recovers {gained} HP{resource_cue(pet, hp=gained)} from {effect.get('name', 'an effect')}.")
    return {"damage_sources": damage_sources, "healing_done": healing_done, "overhealing_done": overhealing_done}
