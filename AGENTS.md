# Mak'Gora agent instructions

## Project architecture

Mak'Gora is a mature Python turn-based PvP engine with Flask/Socket.IO frontend integration.

This repository is not a rewrite target. Treat the current engine as production gameplay code. Prefer small, targeted, data-driven changes that preserve existing timing and deterministic behavior.

Core files:

* `classes.py`: class metadata, base stats, and resource-display configuration.
* `abilities.py`: data-driven ability definitions.
* `effects.py`: reusable effect templates plus passive, healing, mitigation, and resource helpers.
* `resolver.py`: generic turn-resolution coordination (turn order, targeting, redirects, damage application, resource spending, final logs). Keep generic; avoid class- or ability-specific hacks.
* `models.py`: match/player state and shared data structures (including combat-total shapes).
* `items.py`: item definitions and item passive data.
* `pets.py`: pet/totem definitions.
* `pet_ai.py`: pet/totem action behavior and pet resource handling.
* `sockets.py`: viewer-relative snapshot serialization and the post-combat summary line.
* `duel.html`: frontend UI and player-facing static documentation.
* `makgora-home.html`: the main hub. Its title is the current expansion's logo from `static/branding/`. Its background is `/static/art/mak-home-art.webp`, which exists only on the server: never replace it, restyle it or add a file with that name.
* `whats-new.html` and `static/js/whats-new-data.js`: the What's new page. The data file holds every text on it, newest update first, and its first comment lists the fields. `whats-new.js` draws the page and `expansion-fx.js` the moving ground.
* `static/css/duel-mobile.css`: phone layout, responsive spacing and tooltip sizing. Keep every rule inside the 600 CSS pixel maximum-width breakpoint.
* `static/css/duel-art.css` uses the arena wall until a class has its own carving. For Demon Hunter or another new class, add a grayscale WebP to `static/duel-art/` with the front on the left and the effects side on the right, then copy one class rule with the new class ID and filename.
* `static/css/duel-button-kinds.css` and `static/button-art/`: the look of ability buttons that change the champion's own form or summon something. A pet's change of form, such as Dark Transformation, stays plain. `_ability_kind()` in `sockets.py` reads the kind from the data of the ability that will be cast, so a new class needs no list of names.
* `static/js/duel-bar-effects.js`: the one table from a hit or heal to its HP bar effect. `duel-bar-fx.js` is the drawing engine and the other `duel-bar-fx-*.js` files hold the effects.
* `static/js/duel-bar-looks.js` and `static/css/duel-bar-looks.css`: the animated contents of the HP, mana, rage, energy and Runic Power bars, for champions and pets.
* `static/js/duel-spirit-link.js` and `static/css/duel-spirit-link.css`: the link that carries HP between a totem and its owner.
* `static/js/duel-fx-stage.js` and `static/css/duel-special.css`: the one canvas over both champion boxes, for class effects that need more room than a bar. Each effect has its own file: `duel-mindgames.js`, `duel-apocalypse.js`, `duel-plagues.js` (the Death Knight's diseases), `duel-ice-block.js`, `duel-cyclone.js`, `duel-wildfire.js`, `duel-poison.js` (Venom Flask), `duel-stealth.js`, `duel-dragon-roar.js`, `duel-turtle-shell.js` (Aspect of the Turtle), `duel-divine-shield.js`, `duel-druid-forms.js`, `duel-pyroblast.js` and `duel-lava-lash.js` (three strengths, by how many empowers the line names).
* `static/js/duel-mobile.js`: phone tap and tooltip interactions, panel expansion and viewport handling. Activate only at the same breakpoint and undo mobile bindings on exit.
* `static/js/duel-pet-summons.js`: how a pet arrives in its box, drawn on `duel-fx-stage.js`. Its first comment explains an entrance. The looks are in `duel-summon-shadowfiend.js`, `duel-summon-ghoul.js`, `duel-summon-gargoyle.js`, `duel-summon-imp.js`, `duel-summon-hunter-pets.js` and `duel-summon-totem.js`, which all three totems share.
* `tests/regression/`: domain-organized deterministic regression scenarios.
* `tests/regression/registry.py`: authoritative scenario registration and execution order (`SCENARIOS`, `run_all`, `validate_scenario_registry`).
* `tests/architecture_guardrail_suite.py`: static guardrails (e.g. direct player-HP-write rejection).
* `tests/source_kind_validation_suite.py`: damage source-kind metadata validation.
* `tests/effect_tags_validation_suite.py`: effect-tag metadata validation.
* `tests/subschool_validation_suite.py`: school/subschool metadata validation.
* `tests/path_discovery.py`: canonical, engine-free test-time path discovery for `duel.html` and the repository root.

New regression scenarios belong in the appropriate `tests/regression/` domain module and must be registered in `tests/regression/registry.py`. `tests/regression_suite.py` is now only a compatibility import shim and is not the place to add scenarios.

## Static asset versioning

Use `{{ versioned_static('css/example.css') }}` for local CSS and JavaScript
in Jinja templates. Leave CDN URLs unchanged. The app-wide helper in
`routes.py` resolves paths inside Flask's static folder and uses the first
16 hex digits of SHA-256. File identity, size and nanosecond timestamps
invalidate a bounded per-process cache. Keep revalidation scoped to the
HTML that references these assets and preserve Flask's static validators.
Deploy the route and template together, then replace assets by atomic rename
as described in README.md. Run `python tests/test_app_config.py` separately
from the standard suite when changing this behavior. It also fails when a page
uses a `/static/` file that is not in the repository.

## Non-goals

Do not rewrite the engine.

Do not perform broad refactors unless the task explicitly asks for an architecture cleanup.

Do not change balance numbers unless the task explicitly asks.

Do not change turn timing, duration semantics, cooldown behavior, proc timing, or deterministic test behavior unless the task explicitly asks.

Do not perform unrelated formatting-only changes.

Do not add new mechanics while fixing bugs unless the requested fix requires it.

## General coding rules

Keep diffs tight and targeted.

Prefer data-driven behavior over hardcoded resolver branches.

Preserve existing logs unless the task is specifically about log correctness or the old log is provably wrong.

When adding an item, ability, pet, effect, or passive, update all required surfaces:

* backend data
* resolver/effects integration if needed
* static docs in `duel.html`
* frontend display/mouseover surfaces if applicable
* deterministic regression tests

### Design-completeness rule

If the user has not supplied enough information to define a class, ability, item, pet, summon, totem, passive, resource, buff, debuff, effect, formula, cost, cooldown, duration, target mode, school, subschool, timing rule, log, or interaction unambiguously, stop and ask for the missing design decisions. Do not invent balance numbers or gameplay behavior silently.

Distinguish, and treat differently:

* **Design decisions** — balance numbers, formulas, resource behavior, playstyle, and any gameplay-visible choice — require user approval before implementation.
* **Implementation details** — how to wire an already-decided design into the engine — can be derived from existing engine conventions and the contracts in this document without asking.

When in doubt about whether something is a design decision or an implementation detail, ask.

## Adding a New Class

The remaining classes (Monk, Demon Hunter, Evoker) are added one at a time under the rules below. These requirements are mandatory; a class that skips any of them is not ready to merge.

### Design gate

Before writing any implementation:

1. Read `ROADMAP.md` for the current phase, class status, and delivery rules.
2. Create a class-specific specification by copying `CLASS_IMPLEMENTATION.md` into a class-specific issue, design document, or PR plan, then complete that copy (or provide an equivalent complete specification). Never place class-specific design values into the canonical template.
3. Inspect at least one existing class with similar mechanics to reuse established conventions.
4. List the unresolved design questions.
5. Do not begin implementation while any load-bearing design question remains unresolved.

`CLASS_IMPLEMENTATION.md` is the canonical reusable, class-neutral template:

* It must remain reusable and class-neutral — never fill it with a specific class design.
* Editing the template itself is allowed only when improving the template's structure or requirements.
* Completed class designs belong in a class-specific issue, design document, or PR plan.

Load-bearing questions include:

* base stats;
* HP and resources;
* initial and maximum resource values;
* resource generation and spending;
* every ability's formula and dice;
* accuracy/crit behavior;
* costs and cooldowns;
* targets;
* schools and subschools;
* durations;
* effect behavior;
* dispel behavior;
* tags and resolution layers;
* pets or summons;
* logs;
* Mindgames behavior;
* Cyclone behavior;
* immunity, absorb, and redirect interactions;
* class color and UI representation.

### Resource foundation rule

The current engine directly models **Mana**, **Energy**, **Rage**, and **Runic Power**.

When a class requires another resource — such as Fury, Runes, Chi, or Essence — do **not** silently map it onto an existing resource merely because the mechanics appear similar. Instead:

1. Determine whether the resource can legitimately reuse an existing canonical system.
2. Obtain explicit user approval for any intentional reuse.
3. Otherwise, propose a small reusable foundation PR that adds the resource properly.
4. Add the complete class in a later PR, on top of the merged foundation.

Do not replace the entire resource model with a generic dictionary unless explicitly requested.

### Complete-class rule

A class must not become selectable until all required surfaces are complete.

A complete class requires:

* class metadata and base stats;
* resource initialization and display;
* class color;
* complete ability data;
* effect templates;
* passive/signature mechanics;
* pet/summon data when applicable;
* generic engine integration;
* frontend selection/display integration;
* player-facing documentation in `duel.html`;
* deterministic regression coverage;
* validator compliance.

Do not merge:

* empty class shells;
* selectable classes with placeholder abilities;
* undocumented abilities;
* TODO balance values;
* dead buttons;
* incomplete resource UI;
* unregistered effects;
* untested signature mechanics.

### Mandatory implementation surfaces

For each new class, audit and update whichever of these are applicable — do not require every file to change when it is unnecessary:

```
classes.py
abilities.py
effects.py
pets.py
pet_ai.py
models.py
resolver.py
sockets.py
duel.html
tests/regression/*
tests/regression/registry.py
AGENTS.md
ROADMAP.md
```

### Architecture rules for classes

* Abilities remain data-driven wherever practical.
* Reusable mechanics become generic helpers rather than class-specific resolver branches.
* Ability costs use the canonical cost pipeline (`adjusted_resource_costs()` / `can_pay_costs()` / `consume_costs()`).
* Player resource gains use `grant_player_resource()`.
* Player HP restoration uses `apply_player_healing()`.
* Damage uses the shared damage pipeline.
* Damage packets carry a valid source kind.
* Magical effects and damage carry valid subschools.
* Effects carry appropriate tags and resolution layers.
* Logs use actual gained/dealt values where required.
* Pet-produced healing remains separate from player-produced healing.
* Damage totals continue to represent actual HP damage.
* Deterministic RNG order is preserved.

If a new generic hook is added for a class, add regressions proving both:

1. the new class behavior;
2. unchanged behavior for any existing mechanic sharing that hook.

### Class regression matrix

Require deterministic coverage for:

* every ability;
* success and failure/denial paths;
* resource affordability and spending;
* cooldown application and expiry;
* buffs/debuffs and duration timing;
* damage, healing, and absorbs;
* immunity;
* Mindgames where relevant;
* Cyclone where relevant;
* crowd-control denial;
* dispels where relevant;
* pets, redirects, or AoE where relevant;
* class signature mechanics;
* logs and player-facing documentation;
* selection and snapshot/UI integration.

Register every scenario exactly once (see `tests/regression/registry.py`).

### Scope control

One class per implementation series. Use separate PRs when appropriate:

* a foundation PR for a reusable resource or engine mechanic;
* a complete class PR after the foundation merges;
* an optional balance-only PR after functional correctness is established.

Do not combine unrelated cleanup, refactors, items, or other classes with a class implementation.

## Resolver/effects boundaries

`resolver.py` coordinates turn order, action resolution, targeting, redirects, damage application, resource spending, and final combat logs.

`effects.py` owns reusable effect/passive/mitigation/resource helpers.

Avoid ability-specific hacks in `resolver.py`.

If behavior can be represented as ability/effect/item/pet data, prefer data.

If a helper is reusable across multiple abilities/items/effects, put it in `effects.py` or another focused helper module instead of embedding it inside one resolver branch.

## Global periodic-item stage

Scheduled equipment effects use the single global `periodic_item_stage`. It runs exactly once for the active one-based global match turn, after normal end-of-turn pet/player ticks, deferred explosions, class mechanics, and their phase logs, but before duration/expiry cleanup, pet cleanup, and final alive/winner evaluation. Never run periodic equipment inside an individual player loop or create a separate stage per item.

Periodic item passives use `trigger: "periodic_end_of_turn"` plus a non-empty `type`, positive integer `interval`, and positive integer `first_trigger_turn`. An activation is eligible when `current_turn >= first_trigger_turn` and `(current_turn - first_trigger_turn) % interval == 0`. The collector reads canonical equipped-item slots, supports dictionary or list passive data, snapshots all eligible activations before dispatch, and orders them by match player order, `EQUIPMENT_SLOT_ORDER`, then passive-list index.

`PERIODIC_ITEM_HANDLERS` owns type-to-handler dispatch. The stage owns scheduling, collection, snapshotting, ordering, and dispatch only; handlers own formulas, RNG, targets, damage/healing, logs, and combat-total attribution. Future periodic items must use this metadata and registry: do not hardcode item IDs in the resolver or add item-specific stage branches. Missing handlers and invalid periodic schedules fail loudly. An empty stage must append nothing and consume no RNG.

Temporary effect/HoT regeneration remains in normal player `end_of_turn`
processing. Equipped periodic-item healing runs later in the global periodic
item stage, after normal player/pet ticks, deferred explosions, and class
mechanics, but before cleanup and winner evaluation. Both paths must route
final player HP restoration through `apply_player_healing()`.

Damage from the committed periodic-item dispatch may consume reactive absorbs.
The post-periodic Shield of Vengeance causal chain (see "Shield of Vengeance
end-of-turn cascade" below) therefore runs only when the periodic batch actually
produced activations, after the complete dispatch and before cleanup or winner
evaluation; never insert that reaction checkpoint between individual periodic
activations. This gate is not a substitute for ordinary cascading: the earlier
pre-periodic checkpoint already resolves ordinary cascades completely.

Every deferred damage-reaction log (stealth break, break-on-damage, and any
future reaction queue) produced during or after the periodic dispatch must be
flushed through the single periodic-boundary helper. On a turn with periodic
activations that helper runs three times -- before dispatch, immediately after
dispatch, and again after the post-periodic reaction checkpoint -- because the
post-periodic Shield of Vengeance explosion can itself queue break-on-damage
and stealth-break reactions that must surface before duration/expiry cleanup,
pet cleanup, and winner evaluation. Turns with no periodic activation keep the
legacy timing: break-on-damage stays deferred to the final end-of-turn flush.
Do not add a periodic-boundary flush that drains only one reaction queue.

### Stacking equipment and final global damage

A periodic global damage passive may name a champion-bound stat buff in
`cycle_effect`. Its first trigger, interval and maximum stack count must agree.
`prepare_equipment_turn()` sets the stack count from completed turns at build
commit and after each surviving turn, before action selection. Never advance it
from a snapshot, a reconnect or an action. `modify_stat()` and the panel share
one additive per-stack multiplier. Soul Harvest grants 10% Attack per stack.

A periodic global damage passive with its own name sets `damage_name`, and its
hit and immunity lines use that name instead of the item's.

Use explicit `dice: None` for scaling alone. In the same periodic batch,
dispatch ordinary items first, then commit all cycle finishers' effective
damage, outgoing modifiers and Mindgames state before applying any of them.
Keep canonical ordering within each group. `target_mode` picks the targets:
`all_players_and_pets` (Vial of Shadows) covers both champions regardless of HP
and all then-living owned entities. `aoe_enemy` (Chaos Bane) covers the same on
the opposing side only, never the wielder or anything they own. Consume the
cycle buffs after the last packet and before the existing reaction checkpoint.
For Shadowmourne this means Vial of Shadows sees the fifth stack, both Chaos
Banes can fire on a lethal turn, and Shield of Vengeance reacts afterward.
Chaos Bane opts into `respect_untargetable`. Blink-like abilities skip only
the dodging champion, while their owned entities still take their own packets.
Vial retains its existing behavior through Blink.

### Periodic self-sacrifice empowerment

`periodic_self_sacrifice_empower` is the reusable metadata-driven handler for
scheduled item effects that pay a nonlethal current-HP cost and refresh one
ordinary `empower_next_offense` effect. HP paid through
`apply_player_hp_sacrifice()` is a cost, not damage: it bypasses
`apply_damage()`, mitigation, absorbs, immunity, Mindgames, damage reactions,
rage-from-damage, stealth/break-on-damage handling, Shield of Vengeance
accumulation, and combat damage totals.

Every active `empower_next_offense` effect snapshots onto the same next valid,
committed, player-selected cast with direct damage. The snapshot is immutable
and ordered canonically by effect ID, so damage, consumption, and logs never
depend on runtime effect insertion order. Simultaneous damage multipliers
combine multiplicatively into one scalar before the canonical damage stage
performs integer truncation. All snapshotted effects consume together at the
committed direct-offense boundary, and each effect's empowerment log emits
exactly once per cast in canonical order.

Every direct hit and direct AoE packet from that cast receives the combined
snapshot. Attached future DoT ticks, strike-again packets, item/on-hit procs,
duplicate spells, autonomous entities, periodic items, and shield-derived
explosions do not. Secondary damage receives a separately resolved parent-hit
basis that excludes only the generic next-offense multiplier; critical strikes,
ability formula overrides, Flame Dance, Death doubling, Challenger snapshots,
ordinary outgoing modifiers, target mitigation, and ignore-mitigation flags
remain part of that basis unless the secondary mechanic explicitly excludes
them.

The effects consume even when the cast misses, is evaded, is immune, is fully
absorbed, or deals zero HP damage. Rejected or unavailable selections,
insufficient resources, inability to act, Pass, healing, defense, utility, pure
control, and pure DoT casts do not consume them.

`direct_damage` is a strict boolean ability-definition property. When omitted,
the shared classifier infers direct damage only from immediate `dice`,
`scaling`, or `flat_damage` formula metadata. Offensive-action classification
remains broader and separate: hostile effects, pure DoTs, and crowd control may
be offensive without dispatching a direct packet or consuming next-offense
effects. Fixed-value shield-derived damage is explicitly non-direct for this
contract.

Scheduled empowerment refreshes pay their HP cost again, replace the existing
same-ID effect, and never stack charges. A failed nonlethal payment leaves an
existing charge unchanged.

Fixed-value shield-derived damage, including Astral Explosion and Shield of
Vengeance, uses the exact committed absorb value. It ignores Attack, Intellect,
critical strikes, ordinary outgoing attack multipliers, and next-offense
effects, and it never consumes a next-offense charge.

## Shield of Vengeance end-of-turn cascade

Shield of Vengeance is resolved through an explicit causal chain, not a blind
one-pass scan of both players. Every checkpoint begins in deterministic player
order, P1 then P2. Whenever one player's Shield of Vengeance actually explodes,
the opponent's Shield of Vengeance is immediately rechecked, because the
exploding shield's absorbed damage may have consumed the opponent's absorb and
made it eligible. If that opponent now explodes it immediately rechecks the
first player, and this alternation continues until the causal chain ends (a
checked side has no eligible explosion). The entire chain resolves in the same
turn.

`trigger_shield_of_vengeance_explosion(owner, enemy)` returns `True` only when an
actual explosion event fires and `False` otherwise (no shield, the shield is not
ready, or a ready shield had nothing absorbed to explode). "Fired" means the
explosion event happened, not that it dealt positive HP damage: a fully absorbed
packet still returns `True`, because that absorbed damage can consume the
opponent's shield and form the next link. The owner's shield instance is removed
(resolved) before its explosion damage is applied, so a shield can explode at
most once and the chain is naturally finite -- no iteration cap. The chain helper
simply loops `while trigger(owner, enemy): swap owner/enemy`, and the
deterministic checkpoint is expressed as `resolve_chain(P1, P2)` then
`resolve_chain(P2, P1)`.

There are two checkpoints. The pre-periodic checkpoint runs the chain in P1->P2
order and resolves ordinary cascades completely, in the same turn, regardless of
whether any periodic item activates. Same-turn ordinary cascades -- P2 explodes,
consumes P1's remaining absorb, and P1 immediately explodes in that same turn --
are intentional gameplay behavior, not an accidental fixed-point regression, and
must not be deferred to a later turn merely because P1 was checked before P2. The
post-periodic checkpoint exists only to resolve shields changed by the committed
periodic-item stage; it runs the same chain but only when `periodic_activations`
is non-empty, and it is never a substitute for the pre-periodic cascade.

The whole periodic batch finishes before any post-periodic explosion starts:
complete periodic activation dispatch, flush reactions produced by periodic
handlers, resolve the complete Shield of Vengeance causal chain, flush reactions
produced by the chain, then duration cleanup, pet cleanup, and winner evaluation.
Cleanup and winner evaluation occur only after the chain and its deferred
reaction-log flushes. Explosion and damage logs are emitted in actual execution
order -- each explosion and its hit line as the chain runs -- never collected and
logged afterward.

## Ability empowerment contract

Fixed ability-specific empowered formula variants (an effect that changes one specific ability's scaling/dice/log, e.g. empowered Mind Blast or Final Verdict) belong in `abilities.py` under the ability's `empowered_by` metadata:

```python
"empowered_by": {
    "effect_id": "mind_blast_empowered",
    "scaling_override": {"int": 1.3},          # replaces base scaling
    "dice_override": {"type": "d8", "power_on": "roll"},  # replaces base die
    "log": "Empowered by Mind Flay!",
    "consume": {"mode": "remove"},             # or {"mode": "stack", "amount": 1}
}
```

Contract rules:

* `resolver.py` must not add new `ability_id == ...` empowered formula branches; the generic `active_ability_empowerment()` / `consume_ability_empowerment()` path handles all `empowered_by` specs.
* `scaling_override` and `dice_override` REPLACE the base values; they never merge or multiply.
* `target_effects_override` replaces the whole target list for immediate effects. After denial checks, log and consume the empowerment once, even on a dodge or immunity. A self effect with `separate_log` puts its reminder in `pre_logs`.
* Broad modifiers are separate systems and must not be folded into `empowered_by`: Flame Dance (next qualifying Fire ability, 1.5x raw, one stack per cast), Avenging Wrath's global `outgoing_damage_mult` on its effect template, Onslaught stacks, and generic `empower_next_offense` effects.
* Consumption timing must be explicitly declared via `consume`. No `consume` entry means the empowering effect is never consumed by the ability (Avenging Wrath). Use `commit_ability_empowerment()` once per committed cast, before any dodge, stealth, immunity or accuracy check can end it. Rejected and denied actions keep the charge. Unknown consume modes raise instead of guessing.
* Deterministic RNG order is part of current behavior and must be preserved unless intentionally changed: the base ability die is rolled first, then accuracy resolves, and the empowered override die is rolled only then (replacing the displayed base-roll log line), also on a miss, so the log always shows the die of the empowered cast. Rolling the override die earlier would shift every later seeded roll.

## Resource pipeline rules

Player resource gains must route through:

```python
effects.grant_player_resource()
```

Do not directly mutate these for gameplay resource generation/restoration:

```python
player.res.mp
player.res.energy
player.res.rage
player.res.runic_power
```

Allowed direct mutations:

* player initialization/setup
* test setup
* explicit resource spending
* resource caps/clamps inside `grant_player_resource()`
* tightly documented exceptional mechanics

Gameplay resource spending must use the resolver cost pipeline:

```python
adjusted_resource_costs()
consume_costs()
can_pay_costs()
```

Do not subtract ability costs manually in unrelated branches.

Start every cost check from `ability_costs(ps, ability_id, ability)`, never from `ability["cost"]`. It leaves out what an
active effect waives, and the three helpers above then add item passives. Admission, payment, `ability_buttons` and the
reminders all do this, so a cost is never worked out twice.

* `free_cost` on an effect names one `resource` and what it waives: `abilities` by ID, or every spell of its `spell_schools`.
* With `"consumed": True` the committed cast uses the effect up in `pay_for_cast()`, also on a miss, on an immune target, or
  when another effect made the cast free already. A refused or denied cast keeps it. Its button glows.
* `variable_cost()` is the price of a `spends_all` cast: everything, or at most `spends_up_to`. A stolen cast keeps the amount
  that its first caster would have spent.

When a resource gain is logged, the log must use the actual amount returned by `grant_player_resource()`, not the base amount from ability data.

Every gain needs a cue in the log text, or its bar moves only after the whole turn has played:

* A gain set in ability data (`resource_gain`, `resource_gain_on_dealt`, `on_hit_resource_gains`) has one already. It needs no words of its own, because its bar moves with the number of the hit. A flat `resource_gain` on an ability without damage gets its own sentence, "Restores" for Mana and Energy and "Generates" for the others.
* Use `on_hit_resource_gains` for a fixed gain from every hit that lands, such as Mangle's 15 Rage, also when a shield takes the whole hit. Without `chance` it always comes. `log` gives it a sentence of its own, as for Aimed Shot, and without `log` it comes with the number of its hit. Gains that depend on the damage stay in `resource_gain_on_dealt`.
* New code that grants a resource puts `resource_cue(player, rage=gained)` on the text of what caused it, with the returned amount.
* A flat gain moves its bar once, with the first hit. A gain from damage is still one grant, but each hit shows its own part, extra strikes and pets hit by an area attack included. `reserve_gain_cues()` keeps a place at each number and `fill_gain_cues()` splits the granted amount over them. Log those lines only after the grant.
* Only the small mana and energy refill at the end of a turn has no cue.

`scenario_every_ability_shows_its_resource_changes` casts every ability and fails when a resource changes without a cue.

Runic Power is champion-only, starts at 0 of 0 unless set by class data, and has no passive refill or drain. Use the primary resource ID for Challenger. Use the full resource name in text and "Runic" on the bar.
For post-hit gains, `damage` counts actual HP damage. `damage_with_absorbed` also credits shield consumption after mitigation, with a cue for each hit. Mindgames conversions contribute zero to both.

Same-action resource gains that depend on an action-start state must use the correct action snapshot. Do not let paying an action cost change that same action’s resource-gain stance mid-cast.

## Player healing application contract

Player healing is separate from `grant_player_resource()`. The resource helper ignores HP and must not gain an `"hp"` branch.

`effects.apply_player_healing()` is the canonical final application primitive for player HP restoration. It owns only the upper `hp_max` cap, the `res.hp` mutation, and the actual-gained return value, and it must not lower-clamp transient negative HP. Formulas/dice, eligibility, timing, ordinary log wording, and combat-total attribution remain caller-owned. Mindgames-aware player-produced healing resolves through `resolve_player_produced_healing()`, which still delegates normal player HP restoration to `apply_player_healing()`. Pet HP restoration remains explicit and local.

All known production player HP restoration now routes through `effects.apply_player_healing()`: the action-time paths (Healthstone, Holy Light, Flash Heal, Lay on Hands, Wild Growth, Penance Self, and generic on-hit healing such as Victory Rush), the damage-derived paths (full `heal_from_dealt_damage` — Fury of Azzinoth; fractional `heal_from_damage` — Drain Life; periodic DoT `lifesteal_pct` — Vampiric Touch and Devouring Plague; and the final HP application inside `apply_damage()`'s Mindgames damage-to-healing branch), passive on-hit item healing (`heal_on_hit`, e.g. Thunderfury), equipped periodic-item healing (`periodic_self_heal`, e.g. Staff of Immortality), effect/HoT regeneration (`regen["hp"]` — Regrowth, Frenzied Regeneration, Healing Stream, Ice Block, Vanish, etc.), Ancestral Knowledge, and Emerald Serpent Lightning Breath owner healing. Normal pet HP application remains locally clamped (Kill Command, pet regen, and the serpent's own half of Lightning Breath); Kill Command nevertheless uses the shared player-produced-healing resolver so its producer classification and Mindgames behavior are correct. Whenever a healing log displays a numeric normal-healing amount, that number is the actual HP gained, never the pre-cap requested amount; the capped remainder is tracked as overhealing (see the healing accounting policy below).

Ancestral Knowledge follows the same temporary-negative-HP semantics as other player healing: its former `hp > 0` liveness gate is removed, so it can restore a Shaman from zero or negative HP before the final winner check and insufficient healing may leave the Shaman negative. Cyclone suppresses only its healing portion and takes precedence over Mindgames, preventing both healing and converted self-damage. Otherwise, Mindgames converts the requested pre-cap healing into magical Shadow self-damage through the shared damage pipeline. The passive's Intellect increase remains independent and still occurs in the normal, full-HP, Cyclone, Mindgames, zero-HP, and negative-HP cases. Final survival is determined only by the end-of-turn winner check.

The architecture guardrail suite (`guardrail_player_hp_writes` in `tests/architecture_guardrail_suite.py`) statically rejects new direct production player-resource HP mutations outside `effects.apply_player_healing()` and narrow documented non-healing exceptions. Pet HP mutations remain outside this player-only guardrail. Concretely: player HP restoration must use the helper; damage subtraction, HP sacrifice/spending, and explicit debug/setup writes are not healing and may remain local `*.res.hp` writes only when they carry a narrow documented `ALLOWED_PLAYER_HP_MUTATIONS` entry; allowlisting must never be used to bypass the helper for ordinary restoration; and pet HP (bare `pet.hp`) stays explicit and local.

Current load-bearing application behavior, pinned by regression tests; do not change it incidentally:

* Player HP restoration caps only at `hp_max`.
* Healing applies to the current HP value as-is. Transient negative HP must not be lower-clamped to zero before healing: healing a player at `-6` by 12 leaves them at `6`; healing by less than the deficit leaves them negative until the end-of-turn winner check.
* Action-time healing resolves before direct damage application. Damage-derived healing (lifesteal, heal-from-dealt) uses actual dealt HP damage and resolves only after it is known. Player-produced HoTs resolve after both champions’ scheduled DoT damage and lifesteal. Equipped periodic-item healing applies later, after queued DoT damage and class mechanics but before cleanup and the winner check.
* Callers currently own formulas, dice, eligibility, timing, Mindgames decisions, log wording, and combat-total attribution. Wherever a healing source is credited to combat totals or logged with a number, the amount used is the actual HP delta, not the request.
* Mindgames healing-to-damage converts the requested pre-clamp healing amount, not the portion that would have fit below `hp_max`.
* `DamageApplicationResult.mindgames_healing` represents nominal converted damage, not actual HP restored. Direct-DoT application uses it as evidence that the source hit resolved; do not rename or redefine the field. Its sibling `mindgames_healing_gained` carries the actual HP the flip target gained and drives healing/overhealing totals and flip-log wording.
* Pet HP application (`pet.hp`) remains outside this player-only helper contract.
* Do not add a universal healing pipeline, healing modifier stack, or entity-generic healing abstraction without a concrete mechanic that needs it. Overhealing is tracked only through the combat-total counters described below, not through a per-event ledger.

An effect with `heal_damage_dealt_pct` heals its bearer once per turn for that share of `damage_dealt_this_turn`, rounded down. `apply_damage()` counts it there: all HP damage by the champion to the enemy and their pets, items and DoTs included, but not the damage of their own pets. A pet that dies counts for the HP it had left. The heal comes after the last damage of the turn and before cleanup and the winner check.

An ability with `backlash_from_damage`, such as Shadow Word: Death, hits its caster for that share of the HP damage it dealt, rounded down, if the actual recipient (champion or guarding pet) survives. Check the hit packet's `recipient` after damage-based heals and before either backlash. The champion's turn-start HP still controls Shadow Word: Death's doubling. Backlash keeps the ability's school, can be absorbed, and Mindgames never turns it into healing.

A hit with `heal_recent_damage_pct` heals from the sum of the two most recently finished turns, rounded to the nearest HP. Record all champion HP damage at application, close the history after the last damage of the turn, and use the ordinary on-hit healing phase. This heal uses no critical roll.

### Critical and percentage healing

Two small helpers in `effects.py`, next to `apply_player_healing()`, cover these heals. They are not a healing pipeline, and the rule above against one still holds.

* `roll_critical_heal()` rolls a heal that has `"heal_can_crit": True` on its ability or `heal_on_hit` passive. It uses the healer's own live crit stat, and `CRITICAL_MULTIPLIER` in `balance.py`, the same 150% as a critical hit. Without the flag a heal never crits and uses no RNG.
* `percent_of_max_hp()` turns a whole-number percent into HP, rounded to the nearest HP. Call it when the heal lands, never when it is cast, so an active effect follows a change of max HP. Ancestral Knowledge keeps its own 3%, rounded down.
* `spread_percent_heal_tick()` handles an effect whose `regen` also has `hp_pct_turns`, such as Frenzied Regeneration. There `hp_pct` is the total for all turns. The effect carries the fraction of an HP from one tick to the next, so never divide the percent by the turns beforehand. Frenzied Regeneration stores the Rage it spent, for 1% each.

To add a heal, set one field:

* `"heal_can_crit": True` for a heal with its own formula and die. A new handler calls `roll_critical_heal()` right after the die and passes `critical` to the resolver.
* `"hot"` on an ability (`id`, `duration`, `scaling`, `dice`, `log`) for a heal over time on the caster that needs nothing else, such as Rejuvenation. It rolls once, at the cast.
* `"regen": {"hp_pct": 11}` for an effect on a champion, `"hp_pct": 3` for a `periodic_self_heal` item (with `"log_at_full_hp": False` it says nothing when there was nothing to heal), `"heal_hp_pct": 25` for an ability whose handler heals at once, such as Healthstone. `regen["hp"]` stays for heals over time with their own formula, such as Regrowth.

Rules:

* The order is formula and die, crit, Clarity of Mind, then the max HP cap. Mindgames converts the full critical amount.
* Leave `dice`, `scaling` and `flat_damage` empty on an ability that only heals its caster or their pet. They mean damage to the enemy, so the enemy's dodge or stealth would make the heal miss. Its handler rolls the healing die.
* Every heal rolls for itself, apart from the damage of the same cast, and only when it will land. A Victory Rush that deals nothing or a Wild Growth stopped by Cyclone rolls nothing. Kill Command uses the Hunter's crit, not the pet's.
* Never flag a heal over time, a percentage or full heal, or a heal for an amount dealt. The last kind follows a critical hit only through its bigger damage.
* `resolve_player_produced_healing()` takes `critical` and returns it in its result for champions and pets. Read that flag, and never guess it from the log or the amount. It is not sent to the browser.
* The log puts `Critical heal!` right before the heal it belongs to, after any `Hit 2:` prefix. The number stays the HP actually gained.

## Mindgames damage-to-healing contract

Mindgames damage conversion is producer-aware and final-recipient entity-aware. Player-produced damage carries an explicit `mindgames_flip_damage` packet/action flag; `apply_damage()` must never infer the flip from its `source` object because autonomous pet, totem, and summon attacks may pass their owner as that object and do not inherit the owner's Mindgames state.

After redirects, immunity, and mitigation resolve, every eligible champion or pet recipient converts independently before absorbs or HP damage. A converted packet restores the final entity's HP up to its own maximum, consumes no absorbs, triggers no post-damage reactions, and contributes zero actual damage. Its positive nominal `mindgames_healing` still counts as a resolved hit for attached effects even when the recipient gains zero HP at full health. AoE producers must forward the same explicit action snapshot to every champion and pet packet; that snapshot is captured from the producer independently of any one recipient's immunity, untargetability, mitigation, or skipped packet.

The explicit flag remains authoritative for self-target packets: an eligible player-owned periodic item packet may convert when it targets its owner. Callers that create non-flippable self-damage, especially Mindgames-twisted healing-to-damage packets, must explicitly pass `mindgames_flip_damage=False` and retain `DAMAGE_SOURCE_SELF` where applicable so the damage cannot recursively flip back into healing.

Player-produced DoT ticks against champions and pets use the source player's live Mindgames state at tick time, while one periodic-item activation snapshots its owner's Mindgames state once before dispatching its deterministic all-entity target batch. Autonomous pet-, summon-, and totem-produced damage remains excluded even when the owner's `PlayerState` is passed through the damage API.

Player-produced special-case damage branches that return before the generic action-result path must capture the producer's Mindgames action snapshot before the branch and dispatch eligible packets through `apply_damage()`; direct HP mutation must not bypass the explicit packet contract.

## Mindgames healing-to-damage contract

Mindgames healing conversion is producer-aware and final-recipient entity-aware. `resolve_player_produced_healing()` handles only HP healing explicitly classified as player-produced. It accepts the producing player and the final player or pet recipient; normal player HP restoration delegates to `apply_player_healing()`, while normal pet HP restoration keeps its local `pet.hp` cap. Resource restoration such as mana, rage, and energy is never part of this resolver.

When the healing producer has Mindgames at resolution time, the full requested pre-cap healing amount becomes terminal magical Shadow damage to the actual recipient. The packet goes through `apply_damage()` with the producer as source, the final player or pet as target, redirects disabled, ordinary armor/magic-resistance mitigation disabled, an explicit self-damage source kind, and `mindgames_flip_damage=False`. Immunity and absorbs still apply; actual HP damage triggers the normal damage reactions, and a defeated pet follows canonical defeat/permanent-death cleanup exactly once. The canonical result and log distinguish requested healing, actual normal gain, overhealing, actual twisted HP damage, absorbed damage and breakdown, immunity, and the final entity label.

Player abilities, equipped items, player-produced on-hit healing, player-produced lifesteal, explicitly marked player HoTs/regeneration, Ancestral Knowledge, periodic equipped-item healing, and Kill Command use this resolver. Scheduled player HoTs carry explicit producer metadata and evaluate the producer's live Mindgames state when each tick resolves. `effects.end_of_turn()` collects marked player HoT/regeneration ticks as typed player-produced-healing events instead of applying them there; `resolver.resolve_end_of_turn_stage()` applies those events after both champions take all queued DoT damage and then receive their damage-derived lifesteal. Pet upkeep and the Shield of Vengeance checkpoint follow. Cyclone or another eligibility rule that suppresses the healing event also suppresses conversion and is not overhealing. Unclassified/autonomous regeneration may remain local, and resource regeneration stays separate from these HP-healing events.

Player-produced-healing integration fails closed. Explicitly marked player HoTs/regeneration, player `heal_on_hit` passives, and player-owned periodic-item healing require the resolver callback and raise `RuntimeError` when it is missing; they must never silently fall back to ordinary healing that bypasses Mindgames. Autonomous pet-, summon-, and totem-produced healing and resource restoration do not require this callback.

Autonomous pet-, summon-, and totem-produced healing never inherits the owner's Mindgames merely because an engine call receives the owner's `PlayerState`. Emerald Serpent Lightning Breath, pet HoTs, and pet regeneration remain normal pet-produced healing credited only to `pet_healing`/`pet_overhealing`. Mindgames damage-to-healing conversion inside `apply_damage()` also bypasses the player-produced-healing resolver, so neither direction can recursively convert back.

Twisted player-produced healing credits zero normal healing, zero normal overhealing, and zero pet healing. It is not ordinary outgoing damage merely because the producer harmed themselves or an owned pet; retain only narrowly established self-damage attribution such as the existing Ancestral Knowledge regression. Absorbed or immune damage is never credited as HP damage.

## Healing accounting policy

Combat totals (`match.combat_totals`, shaped by `models.COMBAT_TOTAL_KEYS` and accessed through `models.combat_totals_entry()`) carry five counters per combatant SID:

```python
{
    "damage": 0,
    "healing": 0,
    "pet_healing": 0,
    "overhealing": 0,
    "pet_overhealing": 0,
}
```

Finalized policies, pinned by regression tests:

* Visible numeric healing amounts use actual HP gained. When a healing log displays a number, that number is the actual HP restored, never the pre-cap request. (Whether a path emits a log is unchanged; Lay on Hands includes the actual amount restored.)
* Player-produced and pet-produced healing are separate accounting categories. `healing` covers champion abilities, lifesteal, item healing, HoTs/regeneration, Ancestral Knowledge, Kill Command (the champion ability produces the pet's healing), and Mindgames damage-to-healing credited to the Mindgames caster. `pet_healing` covers healing produced by pets/totems/summons — Emerald Serpent Lightning Breath (both the serpent's self-heal and the owner heal) and pet HoT/regen ticks. Classification follows the producer, not the recipient.
* `pet_healing` is stored under the owner SID for routing/summary purposes but is semantically pet-produced healing and must never be added to the owner's regular `healing` value. No healing event is counted in both buckets.
* Effective healing totals use actual gain. Overhealing — `max(0, requested - actual)` — is tracked in `overhealing`/`pet_overhealing` for future mechanics but is never included in effective healing totals.
* Overhealing counts only requested healing lost to an upper maximum-HP cap. Temporary negative-HP recovery is not overhealing: healing a player at `-8` by 12 is 12 actual healing and 0 overhealing. Cyclone/immunity suppression and Mindgames healing-to-damage twists are also not overhealing.
* Mindgames damage-to-healing tracks nominal conversion and actual gain separately. The nominal `mindgames_healing` amount keeps qualifying direct-DoT application; `mindgames_healing_gained` (actual) drives the caster's `healing`/`overhealing` credit and the flip log ("Mindgames flips N damage into healing; X restores M HP."). The conversion is credited to the player who applied Mindgames, read from the active Mindgames effect's `source_sid` (target-applied effects record the caster's SID at application time); the healed target is only a fallback when that metadata is absent.
* Use `can_receive_healing()` before healing or converting it with Mindgames. Cyclone also prevents a pet from healing its owner. The pet can still heal itself.
* Lifesteal derived from actual dealt damage still produces zero healing when Mindgames flips the damage (actual dealt HP damage is zero).

## Damage totals, snapshots, and the post-combat summary

`combat_totals[sid]["damage"]` represents actual HP damage dealt. It excludes damage absorbed by shields, damage prevented by immunity or pre-application mitigation, damage converted into healing by Mindgames, and any nominal or pre-application value. Attribution (which SID owns pet damage or intentionally credited self-damage) is unchanged; only actual amounts are credited.

* For pets, cap `hp_damage` against remaining HP in hit order. Only the combat log uses `overkill` to show the full roll. Champions can still go below zero until the winner check.
* `ActionResult["damage"]` is a pre-application mechanics value used for damage application; it is NOT authoritative combat-total credit. Direct-action damage is credited after `apply_damage()` returns, from `dealt_data["hp_damage"]`. A fully Mindgames-converted hit therefore credits the attacker zero damage while the caster's healing/overhealing credit comes from the actual/nominal conversion amounts.
* Queued proc events, DoT ticks, pet attacks, AoE pet damage, Shield of Vengeance explosions, and Mindgames-twisted Ancestral Knowledge self-damage keep their own separate hp_damage-based crediting sites; never double-count a packet that is credited elsewhere.
* Viewer snapshots (`sockets.snapshot_for()`) expose `friendly_total_pet_healing` / `enemy_total_pet_healing` alongside the existing damage/healing fields; the post-combat summary displays pet healing as its own statistic and never folds it back into regular healing. Overhealing buckets are tracked internally and are not yet displayed.
* DPT (Damage Per Turn) is derived, not stored: actual credited damage divided by completed resolved turns, computed in `snapshot_for()` as `completed_turns = max(1, int(match.turn))` (snapshots are produced after the resolved-turn counter advances, so the final resolved turn is included and a first-turn kill divides by 1). DPT is viewer-relative and displayed with exactly one decimal place.
* The tokenized post-combat log line is `Post-Combat Summary|T:{turns}|FD:..|FH:..|FPH:..|FDPT:..|ED:..|EH:..|EPH:..|EDPT:..`; the backend formatter in `sockets.py` and the parser in `duel.html` must agree exactly, and the parser guards every field so it never renders NaN/undefined/Infinity or raw placeholders.

## Damage pipeline rules

Damage that can be modified, mitigated, redirected, absorbed, immuned, logged, or used for resource/healing calculations must go through the shared damage pipeline.

Canonical damage order:

1. Compute base raw damage.
2. Apply outgoing modifiers.
3. Resolve target and redirects.
4. Apply incoming modifiers and mitigation, down to the universal minimum of 1.
5. Apply immunity/absorb/HP damage.
6. Produce actual dealt HP damage.
7. Trigger resource gains, lifesteal, healing, and post-damage reactions from actual dealt damage.
8. Format logs from final resolved damage data.

### Universal minimum damage

A hit with positive raw damage deals at least 1 after everything that scales or reduces it, and before shields.
This holds for every class and item, each hit of a multi-hit cast, each target of an area attack, DoT ticks, bleeds, pets and
queued packets.

* `mitigate_damage()` is the one place that reduces damage, and it applies the minimum. Never reduce damage anywhere else.
* Code that scales a hit by itself, such as an item proc, passes the amount before and after to `rules.minimum_damage()`.
* Raw damage of 0 stays 0. Misses, dodges and immunity are decided separately and still stop all of it.
* A shield can absorb that 1. Gains, lifesteal and totals still count the HP or shield that was really taken.

Do not use speculative pre-mitigation damage for damage-based resource gains, healing, lifesteal, or combat totals.

If queued damage is stored for later application, store raw damage and enough metadata to resolve it correctly later.

If queued damage will be re-mitigated later, do not also count its pre-mitigated value as final damage.

Preserve multihit damage instances when queuing damage so logs can render real per-hit values.

`outgoing_damage_mult` on an effect raises every direct hit and no ticks. Add `outgoing_damage_schools`, such as
`["physical"]`, and it raises only damage of those schools: direct hits, and every tick of a DoT or battlefield effect cast
under it. Running ticks keep the strength of their cast. Pass the ability's `ability_damage_school()` to
`outgoing_damage_multiplier()`. Equipment passes none and gets no limited buff.

`conditional_damage` on a single-target ability lists bonuses to its hit, each with a whole `bonus_pct` and one condition.
They add up, and the sum applies once in `resolve_damage_modification_stage()`, before defenses. Attached DoTs never get it.

* `target_effect_tag` counts the different effects with a tag, such as `bleed`, and `target_effects` those with a listed ID, on
  `hit_recipient`. `max_count` limits the count.
* `from_stealth` reads the caster's Stealth before their own attack breaks it.
* `target_hp_below` uses the turn-start HP of the champion who was aimed at, and is strict: 30% is not below 30%.

For each direct hit, `resolve_damage_modification_stage()` returns the outgoing
amount before mitigation. Use that same basis for a champion, a guard and each
area recipient. Apply the recipient's defenses once. The secondary proc basis
omits only next-offense empowerment.

## Damage source-kind rules

When adding or modifying damage behavior, be explicit about the damage source kind.

Common source kinds:

* direct ability damage
* direct DoT application
* DoT tick
* dispel damage
* on-hit proc damage
* strike-again damage
* pet damage
* reflect damage
* absorb explosion damage
* self damage
* environmental damage
* periodic item damage

Items/passives should define which source kinds they affect whenever the behavior is not obvious.

Example: fixed reflected or absorb-explosion damage should not accidentally inherit generic outgoing-damage modifiers unless explicitly intended.

## Packet / result dict contracts

The engine intentionally passes packets/results between stages as plain dicts. `TypedDict` declarations document the key schemas but do not change runtime behavior; do not migrate these shapes to dataclasses or classes.

Documented contracts:

* `ActionResult` (`resolver.py`): the dict returned by `resolve_action()`. It remains a plain dict. Early-return paths return partial dicts, so consumers must read keys with `.get(...)`.
* `DamageApplicationResult` (`resolver.py`): the dict returned by `apply_damage()` / `_empty_damage_result()`. It remains a plain dict.
* `PassiveDamageEvent` (`damage_events.py`): the producer-side on-hit event built by `make_passive_damage_event()`. It remains a plain dict.
* `QueuedDamageEvent` (`damage_events.py`): the resolver-side queued `"damage_event"` extra-log entry built by `make_queued_damage_event()`. It remains a plain dict.

Contract rules:

* `raw_incoming` on a passive damage event means the queued event carries pre-mitigation damage and must be re-mitigated at apply time. Fully resolved events must not carry it.
* `source_kind` is metadata-only: it classifies the packet for rules/tests and never alters damage math unless a consumer explicitly opts into filtering on it.
* Optional keys should be OMITTED when absent, not stored as `None`, whenever consumers distinguish absence from `None` (e.g. `event.get("raw_incoming") is not None`).
* When adding a key to one of these shapes, update the matching TypedDict and keep constructing plain dicts via the existing factories.

## Snapshot-vs-live state rules

Be explicit when a mechanic reads state.

Use action-start or turn-start snapshots for:

* same-action damage modifiers
* same-action resource cost modifiers
* same-action resource-gain modifiers
* simultaneous-turn fairness
* effects where spending a cost should not change the current action’s mode

During a turn, every check of a champion's HP percentage uses the HP and max HP they had when the turn began, whoever is player 1. Read it with `hp_share()` and the turn's `hp_pct_by_sid`, also for new abilities. The action bar, submission, next-turn reminders, panel rows and end-of-turn items use live HP.

Use live state only when the mechanic is intentionally reactive to the current board state, such as end-of-turn regen or passive effects that are meant to observe the current resource/HP state.

`None` snapshot values should mean “no modifier,” not “low-resource/wrath/default negative state.”

Add a short comment whenever snapshot-vs-live behavior is non-obvious.

## Effect lifecycle rules

Preserve existing duration semantics.

Current-turn application, expiry timing, cooldown ticking, and crowd-control duration behavior are gameplay-sensitive. Do not change them incidentally.

Copies of a non-stacking effect run side by side, and each expires on its own. `on_reapply: "refresh"` on the template makes a new application replace the running copy instead, which absorbs always do. `persists_until_consumed` stops the duration from ticking.

An entry of type `extend_effect` (`effect_id`, `turns`) makes a running effect on the caster last longer. The engine words it the same for every ability, as in `Extends Ancestral Guidance by 1 turn.` In `self_effects` it happens on the cast, in `self_effects_on_hit` only when the hit lands. Without a running effect it does nothing and stays out of the log.

When modifying effect duration behavior, add regression tests for:

* same-turn application
* next-turn behavior
* expiry timing
* crowd-control denial
* break-on-damage behavior if relevant

Effect templates should carry metadata such as:

* category
* school
* subschool
* flags
* display metadata
* tags, when available

Avoid encoding effect behavior only in display text.

## Ability tags vs effect tags

Ability tags describe action-layer behavior.

Examples:

* `attack`
* `spell`
* `defense`
* `control`
* `aoe`
* `physical`
* `magic`

Effect tags describe active state on a player, pet, or entity.

Examples:

* `immune_all`
* `immune_part`
* `stealth`
* `incapacitating_cc`
* `break_on_damage`
* `blink_like`
* `redirect`
* `absorb`
* `damage_reduction`
* `dot`
* `bleed`
* `hot`
* `proc`
* `form`

Do not mix ability tags and effect tags in the same helper.

Prefer explicit helpers:

```python
ability_has_tag(ability, "spell")
effect_has_tag(effect, "blink_like")
target_has_effect_tag(target, "incapacitating_cc")
```

Avoid vague generic helpers such as:

```python
has_tag(obj, tag)
```

unless the object type is explicit and constrained.

`display.priority` is for UI ordering only. Do not use display priority for gameplay resolution priority.

## Harmful effect protection

`effects.harmful_effect_block()` decides whether a harmful effect can land for abilities, on-hit item effects, pets and totems. It returns `None` on success or an `EffectBlock` with the log text, miss status and, when available, the protecting champion and effect IDs. Use `block.log` for the message. Name the source of immunity from the effect that supplied the winning flag, even if it expires this turn. Never repeat the protection checks or infer a block from the ability name.

* `target` is who the source aimed at. Their `incoming_cc_miss` and `untargetable` flags are dodges.
* `recipient` is who receives the effect after a redirect. Their `immune_all` and `immune_magic` flags are immunities.
* For champion and pet attacks, `damage_immunity_source()` checks the actual recipient, with full immunity taking precedence over school-specific immunity. Use `immunity_log()` for the same wording as blocked control and debuffs. Name the protection on the first blocked hit and keep each later hit's outcome short. Misses and absorbs retain their own messages.
* An effect only counts as harmful when its template says so (a `debuff`, `dot` or `cc` category, or `harmful`). The effect-tag suite checks this for everything abilities and pet specials put on enemies.
* Every harmful effect that an ability or pet special puts on an enemy is `physical`, or `magical` with a subschool, and so is its ability. The shared `stunned` effect has no school of its own, so an ability that uses it, such as Kidney Shot or Hammer of Justice, sets the school in that entry's `overrides` too. The effect-tag suite checks this as well.
* The effect's own school decides whether magic immunity stops it. Physical immunity, such as Die by the Sword, stops physical damage only, never a physical stun.
* An area effect asks once per target, so a protected champion never shields their pets.
* Totems (`entity_type: "totem"`) are immune to crowd control, and the log never mentions it. `ignores_crowd_control()` tells callers which blocks to leave out.
* A control ability that stops its target from acting still lands on the turn a dodge is cast, and denies the dodge.
* A single-target hit with `priority_control` and `cannot_miss` checks hit protection and forced misses in both prediction and immediate resolution. Apply its control once and record the actual block for display order. Normally this is immediate. When a guard leaves the target free to act on their own pets, apply control after that action so it lands on whoever takes the hit. The committed hit survives returning control. It pays, rolls, logs the saved control cue and any interception, and starts cooldown once in the attack stage.
* A pet special aimed at `enemies`, such as the Capacitor Totem's discharge, opens the turn. A champion it stops from acting is denied at once, like one who started the turn crowd controlled. No dodge, stealth, pet command or crowd control of their own goes off, only a `priority_defensive` that blocks the special.
* A weaker harmful effect cast on that turn, such as Typhoon or Mindgames, always misses, whoever is player 1.
* A `priority_defensive` goes off even when a stun it cannot block is cast on the same turn, such as Kidney Shot on a Rogue casting Cloak of Shadows, whoever is player 1. A fear that gets through still stops it. One with `cast_through` goes through that kind of crowd control only, so a stun stops Lichborne.
* Immunity beats crowd control and debuffs cast on the same turn, whoever is player 1. That includes an immunity cast while already crowd controlled (`allow_while_crowd_control`), such as Ice Block.
* An unfiltered `remove_crowd_control` self effect ends all crowd control its caster is in, Cyclone included. It goes by the `incapacitating_cc` tag, which every effect that stops an enemy from acting must have.

An effect's `cant_act_reason` names its kind of crowd control. A denied cast says it, as in `but is stunned and cannot act.`, also for control cast on the same turn. The `immune_stun` flag blocks `stunned` and `immune_fear` blocks `feared`. An ability with `cast_through` set to one reason ignores only those locks, including during same-turn control prediction. A `remove_crowd_control` entry with a `reason` ends only matching control.

`FORM_CLEAR_EFFECT_IDS` lists what ends with every Druid form cast, a recast of the same form included. Everything else a
Druid started keeps its duration and strength, so a new effect that belongs to one form must be added there.

An effect with `entity_type`, such as Lichborne, changes what its bearer is while it runs. Read it with `current_entity_type()` and never from the champion's own field.

Disease and poison use `dispel_kind` for the panel and typed dispels. Damage and immunity still use school and subschool. Ice Block, Cloak of Shadows and Divine Shield cleanse dispellable magical DoTs (including poison DoTs) and dispellable magical diseases of any category. Mass Dispel leaves diseases and poisons in place.

A `self_effects` entry of type `dispel` with `random`, such as Cure Toxins'
`{"poison": 1, "disease": 2}`, removes that many random harmful effects per `dispel_kind`.
`magical` stands for the school and never takes diseases or poisons.
`log` fills `{effects}` with their names and `nothing_log` replaces it when there
were none. It uses no RNG unless there is more to choose from than it may remove.

An ability with `resolves_last`, such as Mass Dispel or Cure Toxins, resolves and
is shown after both casts, before end-of-turn ticks and pets. It therefore also
removes what the opponent's cast put there on the same turn.

All cleanses and Mass Dispel use `dispel_matching()` to identify the exact
instances removed. An effect can declare `dispel_damage` with scaling and dice.
After removals, roll once per removed instance using its original `source_sid`
and that caster's current stat. Apply its school and subschool to the champion
who lost the effect, never to whoever dispelled it, through `apply_damage()`
with redirects off, normal mitigation, immunity, absorbs and the caster's
Mindgames state. Credit only HP lost. Expiry, refresh and ordinary removal
never trigger this reaction.

## Damage-over-time data

Attached DoTs can supply `dot.log` on application and refresh, such as `Infects {target} with Frost Fever.` It ends the cast line, once per cast. `{target}` is the actual recipient. For an area attack it reads "enemies", or names the pets it landed on when the champion got away. `{actor}` is the caster. A landed cast with `burst_dots` consumes the listed effects on that recipient, reducing each remaining scheduled tick before applying one packet per effect. `burst_log` beside it fills the same two names and replaces the full stop after the ability name, only when at least one listed effect bursts. One sentence at the end of the cast line then names every burst effect and its damage. Use the cast's Mindgames state and credit the packet to its damage and resource gains.

`ability["dot"]` describes a DoT, so never branch on a DoT's ID. `effects.apply_ability_dot()` puts it on a champion or pet and `effects.advance_dot_tick()` moves it by one turn:

* An ability without direct damage is only its DoT. It rolls the tick from its own `dice` and `scaling`, or uses a flat `dot.tick_damage`. A DoT attached to a hit keeps its formula inside `dot`.
* A DoT-only cast with `target_mode: "aoe_enemy"` checks the champion and each living pet or totem independently. Roll once per susceptible recipient in that order. Show one application sentence before any champion miss or immunity. The throw breaks the caster's Stealth even if nobody was hit.
* A DoT attached to a hit applies whenever that hit lands, also when a shield absorbs all of it or Mindgames turns it into healing. A miss or an immune hit applies nothing. Ask `landed_on()` who was hit, as `burst_dots` does, and never decide it from an amount. `from_dealt_damage` still needs damage past the shield.
* `skip_first_tick` starts the ticks on the next turn without losing one, and `log` replaces the "applies" text. `reject_if_active` on the ability refuses a recast while the DoT runs.
* On the effect template, `tick_ramp` (`step`, `max`) raises every tick, `ignore_mitigation` skips all mitigation and `lifesteal_pct` heals the caster.
* A bleed is a physical DoT with the `bleed` tag. Mechanics that care about bleeds read the tag, never a list of IDs.
* `tick_proc` on the template rolls once for every tick that can hurt the enemy champion, after all ticks of the turn, while the caster is in `requires_form`. Ticks on pets and totems never roll. It resets one cooldown and applies one effect, announced once per turn.
* `mitigate_dot_tick()` reduces every tick, on champions, on pets and in a burst. Like any hit it stays at 1 or more, and only immunity stops it completely.

### Battlefield effects

An ability with `battlefield` (`id`, `duration`, `log`), such as Starfall, puts an effect on the battlefield instead of on an
enemy. It needs `direct_damage: False` and `target_mode: "aoe_enemy"`, and its own `scaling` and `dice` are the tick.

* The effect is kept with its caster, so the match and its owner are never in doubt. It can't be dispelled, and a new cast
  renews it. The cast stores the caster's offense, as for a DoT.
* `resolve_battlefield_ticks()` runs once per turn, right after the DoT ticks of both champions and before any heal. Each
  owner's effect hits the enemy champion and every living pet and totem that is there at that moment, later summons included.
* Each recipient rolls its own die and uses its own defenses. Immune recipients and a blinked champion are left out and roll
  nothing. Stealth doesn't help. The packets are DoT ticks for Mindgames, shields, totals and the log.
* Both sides resolve before anyone's HP is checked, so two of them can cause a double KO.

## Stolen abilities

An ability with `steals_ability` holds a copy of what the enemy casts this turn in the effect `effect_id`, except what is listed in `never`. `log` or `nothing_log` replaces the full stop after the ability name.

* A steal goes first unless the opposing cast can stop it. A forced miss resolves before a steal, so an unprotected thief misses. A thief protected by immunity or a guard can still steal the committed spell. Denied or refused casts cannot be stolen.
* While the effect runs, the button and command cast the stolen ability. Submissions keep the button's ID. `button_for_command()` also accepts the stolen ability's command or name, unless the player has that ability from their own class or weapon. Ask `castable_ability()` for the ability behind it and never look the submitted ID up in `ABILITIES`.
* `_STOLEN_ABILITY_DROPS` lists what only the original class can have, such as costs, forms and required procs. HP limits, pet requirements and pet commands stay, so a stolen Kill Command heals the thief's own pet and forces its special. As for a Hunter, a denied cast forces nothing after actions. Damage and healing use the thief's own stats.
* `spends_effect` is the price of a stolen cast. It is used up when the cast is committed, also when it misses, and never when it is denied.
* `spends_all` requires a positive balance at selection and resolution. A stolen cast uses the original `amount_spent` and is free.

## Pets, totems, redirects, and AoE

A `transform_pet` action names the source template (`from`), destination (`to`) and `duration`, with `log` for the cast line and `end_log` for the line when the pet turns back. `end_log` fills `{actor}` with the owner. It resolves with other actions on owned pets. Preserve pet ID, effects and missing HP, with a minimum of one HP when a living pet changes form. Revert after the last turn's attack. `requires_pet_template` and `blocked_by_living_pets` test living forms at selection and resolution.
A `sacrifice_pet` cast uses up the caster's living pet from `templates`, as its price. It heals the caster for the HP the pet had left and grants `resource_gain` for the HP actually healed, before anything can stop the hit. `log` replaces the full stop after the ability name and fills `{pet}`. The heal never crits, and Mindgames turns it into self-damage without a gain.

A pet special with an `attack` profile supplies stat, scaling, die and school to the normal attack path. Its `action_text` belongs on the special.
A special with a `dot` profile replaces the attack with a strike of its `school` that deals no damage and puts the DoT on whoever it lands on. The DoT is the owner's: it uses their Attack, damage modifiers and Mindgames, and its `log` fills `{target}`.
A `pet_command` reaches every pet of its caster, not only the companion, and the pet phase clears it. Costs, crowd control and pets without a special still apply.

Pets and totems are gameplay entities, but they do not automatically inherit all player item passives.

Be explicit when an owner’s modifier should or should not apply to pet/totem behavior.

Timed pet specials are data in the pet's `specials` entry, never a check for one pet ID:

* `timing: "pre_action"` fires `effect_id` before actions, on the `owner` (default) or on `enemies`.
* `target: "enemies"` covers the enemy champion and each living pet, with one `harmful_effect_block()` check per target. `hit_text` words the log line that each target it lands on gets, right after `action_text`. `remove_effects` then ends the listed effects on that target, such as stealth, and logs each one. Whoever the special stops is denied first, so a Vanish that never went off is not logged as broken.
* Specials aimed at `enemies` fire before those aimed at the `owner`, whoever is player 1, so a stunned boar cannot guard.
* `charge_turns` and `charge_text` make the pet charge one turn at a time. This replaces the `special_chance` roll and uses no RNG.
* Crowd control holds the charge unless `allow_while_crowd_control` is set. `consumes_self` uses the pet up when it fires.

A pet with `behavior_id: "links_owner_hp"`, such as the Spirit Link Totem, does nothing in the pet phase. `balance_linked_hp()` splits its HP and its owner's evenly once per turn, after the last damage and healing and before durations, cleanup and the winner check. The owner gets the odd HP, both stay within their max HP, and the sum never changes. It is an exact exchange: no crit, shield, modifier, Mindgames or reaction takes part. HP the owner gains is `pet_healing`, HP the owner gives is a cost and not damage. It never saves an owner at 0 HP or below, and skips an owner in Cyclone.

Name pets hit by an area effect with `living_pet_labels()`. It numbers the kinds that come in groups, such as Imps.

Pets act at the same time. `run_pet_phase()` checks once, before the first pet acts, that both champions are alive. A champion who falls in that phase still gets their own pets' actions, so pets can cause a double KO. If an attack has already felled a champion, no pet acts. A pet whose attack heals returns that healing from its `BEHAVIOR_RUNNERS` entry, and the phase applies it after both sides' attacks.

Redirect behavior must be resolved before final target-specific mitigation whenever possible.

AoE should not accidentally use single-target redirect logic.

Champions and pets use `rules.hit_chance()` for ordinary accuracy rolls.
Subtract effective Evasion from effective Accuracy in percentage points, then
clamp the result to 15–95%. Keep signed gear and form modifiers until that
final clamp.

Use `is_aoe_ability()` to skip the ordinary Accuracy/Evasion roll for an area
cast and all its recipients. Keep explicit misses, weapon misfires, immunity,
control and per-recipient dodge checks. Never adjust the global hit chance
to implement a cast-specific guarantee.

An `on_hit` passive may restrict its parent hit with `requires_hit_school` and `requires_single_target`. Check both before rolling. Twin Blades rolls once per landed, damaging single-target Physical hit, including a fully absorbed one. Each bonus packet respects immunity to its own school even if its damage was already mitigated.

`resolve_action()` works out once who an attack lands on (`hit_recipient`): the champion, the pet guarding them, or `None` when an area attack misses a blinked champion, even though the area still damages pets. Weapon procs, strike-again, ability on-hit effects, DoTs and immunity checks read it and nothing else. Dodges, hit chance and target HP conditions stay with the champion who was aimed at.

Look up a guarding pet only with `effects.single_target_redirect_pet()`. A guarded hit, from a champion or a pet, stays unmitigated until `apply_damage()` mitigates it once for whoever takes it, so never apply the champion's armor first. The result's `recipient` is where an attached DoT goes, and a DoT ends with a pet that the hit killed.

An action on the caster's own pets (`summon_pet_id` or `pet_heal`) resolves before the enemy's attack, whoever is player 1, because it can end a guard, start one or add a pet for an area attack to hit.

Pet attacks go by the stealth their target has when the pet acts, never by a snapshot. A champion who left Stealth earlier in the turn can be hit.

Pets other than totems obey effects that stop or spoil an attack, such as crowd control, `forced_miss` and `forced_miss_single_target`, like champions do.

The `forced_miss` flag spoils every new hostile cast by the affected combatant, including control, new DoTs, all targets of an area attack and enemy-facing utility. Self effects, existing ticks, independent pets and automatic effects continue. For immediate effects, a dodge avoids Typhoon and Thunderstorm, and hard control can prevent them. Opposing Typhoons both check the state before either lands. Predict control with the same miss check used for resolution. `forced_miss_reason()` names the effect for champions and pets, as in `Miss because of Typhoon!`

`forced_miss_single_target`, such as Earth Shock's, spoils every harmful single-target cast, crowd control and pure DoTs included, and lets area attacks through. It also counts in same-turn control prediction, and its miss names the effect.

Queued proc damage must resolve against the actual final target at application time, not the originally assumed target.

If a direct hit kills a redirect pet before queued damage lands, queued damage must fall through or resolve according to the current redirect state.

Add regression coverage for redirect/pet/AoE/proc interactions whenever touching these systems.

## School and subschool rules

Use normalized schools consistently:

* `physical`
* `magical`

Every magical damage packet must resolve to one of these subschools.

* `fire`
* `frost`
* `nature`
* `arcane`
* `shadow`
* `holy`

Physical damage should not carry a magical subschool.

If `school == "physical"`, clear or ignore `subschool`.

If `subschool` exists, the damage/effect should normally be magical.

### Magical subschool resistance

Magical subschool resistances use the centralized mapping in `damage_types.py`:
`arcane_resist`, `fire_resist`, `frost_resist`, `holy_resist`,
`nature_resist`, and `shadow_resist`. Only the resistance matching the
damage subschool contributes to mitigation. The resistance lookup tolerates
missing metadata, but damage producers must supply a valid subschool. `ignore_magic_resist` ignores both
general Magic Resist and the matching subschool resistance, but no other
mitigation stage. Future resistance items must reuse this mapping, and
gameplay code must never hardcode specific item IDs.

When adding damage, DoTs, pet attacks, or proc damage, preserve school/subschool metadata through:

* initial ability data
* effect templates
* queued damage packets
* `apply_damage()`
* logs/tooltips where relevant

Use `damage_phrase(amount, packet)` for each numeric damage component.
Only explicitly untyped damage uses `school="none"`. Keep mixed totals
neutral. Never infer a school from a name or log text. After participant
and item formatting, `_combat_log_payload()` returns plain log strings plus
`log_damage` ranges keyed by zero-based index within that payload. Each
range is `[start, end, school]` in Unicode code points, with an exclusive
end. Color only the number and school name. Leave `damage` and absorption
notes in the default log color. Use the same path for snapshots and recovery.
The renderer escapes the phrase and only accepts known school colors.

Run subschool validation when changing school/subschool behavior.

## Frontend and static docs

When adding or changing an item, ability, pet, effect, or command, update `duel.html` if the player-facing docs or UI should expose it.

The What's new page covers gameplay changes that affect what players decide in a duel: new classes, abilities, items and pets, buffs, nerfs and other balance changes, and changes or fixes to how something behaves in combat. Add one plain sentence for each to the newest entry in `static/js/whats-new-data.js`. Leave out everything else, such as animations, visual polish, loading screens, performance and technical work. A new version number or expansion name comes from the owner, never from you.

Define class names, colors, descriptions and primary resource display in
`classes.py` under `CLASSES`. Use canonical registry keys in snapshots and
`class_heading()` in the manually authored ability docs. Keep opponent class
IDs behind the same visibility check as their labels and resources. Let the
duel template generate generic class presentation from the registry.

For visual/frontend changes:

* follow existing CSS and tooltip patterns
* do not invent a new style system
* keep rarity colors consistent
* ensure champion-box equipment, docs, and mouseover surfaces stay aligned
* do not change gameplay logic for visual-only tasks

Static docs should match backend behavior. If a mechanic has an intentional exception, document it clearly.

Include weapon actives in `ability_buttons` only with the required weapon.
Use the same admission checks as typed commands. The item card supplies the
tooltip. Fury of Azzinoth keeps its green color even on cooldown or when stolen.

The price on a button and in its tooltip comes from `costOf()` in `duel-input.js`, which reads the live `cost` of `ability_buttons`.
A free cast shows 0, and an open tooltip follows every snapshot. Tooltips in the log and the Codex show the usual price.

IDs have no apostrophe, but players also type names such as Tiger's Fury. `normalize_command_input()` and the page's
`normalizeCommandInput()` therefore drop the straight and the curly ones. Log lines are escaped before names are marked. Look
such a name up with `unescapeHtml()` and put only the escaped text back into the HTML.

In effect-panel text, write a multiplier as its data field in braces, such as
`{damage_mult}`, instead of typing the percentage. For a direct share use
`{lifesteal_pct:percent}` or a nested value such as `{dispel_damage.scaling.int:percent}`.
`_fill_panel_text()` fills it in from the item or effect. Rows for equipped items are listed by passive type
in `_ITEM_PASSIVE_PANEL_ROWS`, so a new item with a known passive needs no
engine change. A regression compares every Codex ability card with `ABILITIES`,
so keep the cards' `Cost: 10 Mana`, `Cooldown: 6`, `Type: Fire` and
`[Intellect (0.4x) + d6]` notation. `Type:` is for damage only. A crowd control
card has the Physical or Magical icon, and a magical one names its subschool in
the description.

Keep one duel template and DOM. Use Flask's static URLs for both phone assets.
Reuse the template's renderers, tooltip data, FX and command handlers. Keep
phone-specific code in the two static files and desktop behavior in `duel.html`.

### Frontend animation lifecycle

Reuse unchanged presentations, including FX tags and rarity. Mount each effect
once per element. Before replacing or removing animated DOM, dispose its effects
and release listeners, observers, intervals, frames and delayed callbacks.
Cleanup must be repeatable, and stale callbacks must be inert after remount.
Suspend work for hidden pages, inactive panels and offscreen entries. Resume
without replaying missed updates. Preserve the visible geometry, timing,
interactions and accessibility behavior on desktop and mobile.

For the isolated legendary FX, history and log recovery checks, run `python tests/run_legendary_fx.py`
and open the printed local URL in a browser.

### Browser history retention

Keep the newest 500 rendered combat entries and 200 chat messages independently
across duels. Remove oldest rows first, dismiss any tooltip owned by the row
and call `disposeLegendaryFx(entry)` before detaching a combat row. Preserve
retained nodes. Follow new content only from near the bottom of each panel.
Otherwise keep the reader's position, accounting for browser scroll anchoring,
or clamp to the first surviving row. Never derive or adjust the server log
cursor (`lastLogLength`) from DOM retention.

### Combat log participant identity

Keep combat entries as viewer-independent strings. Use
`engine.combat_log.participant_ref(sid)` with the complete authoritative SID
for each participant, including in deferred logs, damage templates and
`{actor}`/`{target}` substitutions. For pets, summons, totems and owned items
attach the possessive to the owner's reference and keep the existing name
and instance suffix. A line that already names the owner as the one who gives
or receives may leave the possessive out, because it could only repeat the same
champion: `Spirit Link Totem transfers 37 HP to Shaman(you).` is clear even when
both champions have that totem, since it only ever shares HP with its owner.
Never use SID prefixes, raw SIDs or class names as participant labels. Keep
gameplay keys, ownership and private admission messages separate from log
formatting.

The internal reference encloses the hex-encoded UTF-8 SID between reserved
U+E000 and U+E001 delimiters. Only `sockets._combat_log_payload()` builds
the viewer label map from match members and the requesting SID. Use
`format_participants()` once per entry for both snapshots and recovery,
before summary expansion and item FX markup. Unknown or invalid complete
references render as `Unknown`. An unmatched delimiter makes the entire
entry `Unknown participant.` so no payload escapes. Keep its sequence
position. Never serialize the internal log directly.

### Combat log presentation order

Keep resolution, queued damage, attached DoT rolls and RNG in their existing
order. Before appending to the bounded log, stably order completed action
lines by submitted ability and effect metadata, including denied attempts.
Place proc reminders directly under the turn header, in player order. The lines
of a pet special aimed at `enemies` come next, above every action. The Astral
Shift, Execute and Shadow Word: Death reminders depend on HP. Check them after
the end-of-turn stage and keep them at the end of the turn, so that they appear
before the next action is chosen.

1. Keep fixed ordering for steals, pre-action interceptions and dodges that
   prevent a debuff. Show a priority defense before the control or debuff it
   stopped only when the resolved block belongs to that champion and matches
   an effect applied by that cast. Prediction, an older immunity, a pet's
   protection and a denied defense cannot promote the new cast.
2. Otherwise show crowd control, then protection and immediate forced misses,
   then ordinary actions including heals. Within ordinary actions, put casts
   with a recorded post-damage reaction (such as Shadow Word: Death backlash)
   after those without one. Casts with `heal_from_damage` or
   `heal_from_dealt_damage` keep the last slot. Preserve player order for ties.
   On-hit forced misses do not interrupt committed attacks.
   An action on the caster's own pets that decided who the other cast landed on
   comes right before that cast. `record_pet_action()` and `record_landing()` note
   the actual pets and recipients, so a pet is called, swapped, healed or used up
   before the first word that hits it, its replacement or the champion it no
   longer guards. A hit that had landed before the pets changed keeps its place.
3. Keep redirects, attached DoTs, weapon procs, duplicates and pet hits with
   their cast. Show `resolves_last` casts once after both groups, with no blank row.
4. Append `_resolve_actor_post_damage_reactions_stage` messages in player
   order before end-of-turn processing, then each `backlash_from_damage` line in
   player order. This puts both hits before either heal in a Drain Life mirror
   and shows shield consumption before backlash. Combat runs in the same order.
   A target saved by a damage-based heal counts as a survivor, and both
   survival checks come before either backlash lands.
   Keep the HP and shield cues on the numbers that caused each change.

Never infer priority from log text or reorder an already sequenced entry.
Check both seats and both viewers, including capped healing and shields
exhausted by a weapon proc. Verify intermediate bar values and the final snapshot.

### Combat log playback

Each `log_damage` range carries the start, exclusive end and school. Only
critical components append a fourth field, `true`, from the resolved hit.
Offsets count Unicode code points after viewer and equipment formatting.
Keep the damage suffix outside the colored range. Never infer critical
hits from the amount, adjacent log text or another hit in the cast.

Only animate the contiguous new suffix of a live resolved turn. Advance the
cursor as each row is rendered into the batch. Keep one batch and one timer
in `duel-playback.js`. Finish accepted rows before a newer turn or reset.
Keep initial snapshots and recovery immediate, and keep the terminal summary,
outcome and banner behind the final combat rows. Exercise both input modes
with `python tests/run_duel_input.py` and open the printed URL in a browser.

Attach `status_cue(champion, *effect_ids)` to the log fragment that reports
a successful status change. Only the named effects are projected in log
order. Keep the cues for the current turn only. Snapshot `log_status` ends
count visible Unicode code points after name expansion, excluding damage
and item markup. Apply cues on the existing reveal steps and reconcile
durations and unlogged expiry from the authoritative snapshot at completion.
Initial and recovered history never replays cues.

Attach `resource_cue(champion, *shield_layers, hp=..., mp=...)` beside the
number that reports an HP, resource or shield change. Pass the actual delta,
never the requested amount. Damage, healing and cost helpers already return
a cue as `resource_cue`. Append it to the visible damage or healing text, and
use the cue on each `instances` entry when hits are shown separately. Hits
spend shields with their damage text, and costs land on the cast text.

A cue that changes HP by a hit or a heal also says what it was. Pass
`event=damage_event(school, ...)` or `event=healing_event(healer, ...)` with the
packet's own `critical` flag. The shared damage and healing pipelines do this, so
give them `source_id` (ability, effect or item ID), and `from_item=True` when an
item heals. HP paid as a cost has no event. The event never changes combat math.

Deltas are summed in presentation order from turn-start values, because the
log may show events in a different order from the engine. Each cue applies
once. Snapshot `log_resources` uses the same offsets as `log_status` and
sends bounded HP, shield and resource values for the viewer's side. HP may be
zero or below mid-turn, so only the snapshot declares a champion dead.

The bars, the status text and the pet panels share one reveal timeline. A live
turn never writes its final bars or pets before playback completes. Changes
without a log line, such as passive regeneration, land with the final snapshot.
Initial snapshots, recovery and skipped playback update everything immediately.

### Pets during combat log playback

The pet panels show the turn before until a word or a number tells a change.
Snapshot `log_pets` has the same keys and offsets as `log_status`. Each cue names
the viewer's `side`, the pet's `id` and an `op`:

* `create` carries the whole row, exactly as a snapshot would, with the values the
  pet came with.
* `update` carries only the fields that differ from the row before it, with an
  `event` for a hit or a heal, as for champions.
* `remove` takes the row away. A fallen pet stays at 0 HP until its line says so.

`pet_row()` in `effects.py` is the only place that decides what players may see of a
pet, for snapshots and cues alike. Never send an effect object, a hidden charge, a
Hunter's pet memory or a private SID. Playback belongs to the pet object and not to
its ID, because the next Imp may get the ID of a fallen one. Values are summed in the
order of the log and kept between 0 and the maximum only for the viewer.

To add a pet, add its data to `pets.py`. An existing behavior, summon, attack, cost,
heal, DoT or crowd control needs no code for its timing, in the engine or in the page.

To log a change that no shared helper makes, put one of these on the word or number
that tells it, right after the change, with the actual amount:

| Change | Cue |
| --- | --- |
| A new pet, before anything else happens to it | `pet_called_cue(pet)` |
| HP or a resource | `resource_cue(pet, hp=-dealt, event=damage_event(...))`, `resource_cue(pet, mp=-paid)` |
| An effect that came or went | `status_cue(pet, effect_id)` |
| A new form, or a refresh with new limits | `pet_changed_cue(pet, hp=gained)` |
| A pet that dies, expires, is sent away or used up | `pet_gone_cue(pet)` |

The shared damage, healing and cost helpers return their cue as `resource_cue`.
Append that and don't make a second one. Only what has no line of its own may wait
for the final snapshot: the refill of Mana or Energy at the end of a turn, and a
status that runs out.

In `duel.html`, `petPanels` holds what is on the page. `renderPetCue()` applies one cue
and `settlePets()` brings both sides to the snapshot. They update rows in place by
pet ID, so a bar keeps its effects and an open tooltip its row. A delayed callback
looks its row up again, checks that it is still the same one and writes nothing
after a later cue, a snapshot or a reset. `markClassEffects()` keeps pet cues apart
from those of champions, so what a pet takes never plays on its owner's bar.

A pet with `behavior_id: "links_owner_hp"` is the one paired change. One cue on the
owner's HP carries `link` with the pet's `id`, `name`, `hp` before and after, and
`hp_max`, right before the number of the log line. `playLink()` moves both bars through
`duel-spirit-link.js`, and the log holds back the number until the HP lands. Without
WebGL both bars move at once. Never add a pet cue for the same HP.

`tests/regression/test_pet_playback.py` replays the cues of real turns for both viewers and
fails when they don't lead from one snapshot to the next. It takes every template,
behavior and ability from the game's data, new ones included. Add a scenario when a
pet does something no other pet does. Then run `python tests/run_pet_playback.py`, open
the printed URL in a browser and wait for PASS or FAIL in the title. It steps through
real turns at 3 to 60 FPS and compares the page with the cues after every picture.
`?only=testTimeline&part=1/4` runs a part of it. A new effect over the pet box needs a
turn there and in `tests/run_class_effects.py`.

Champion status transitions live in `static/js/duel-status.js`. Use the
effect's `source_sid` for external applications (including a pet owner's
SID), and the champion for self effects. Send only the visible class ID
to the browser. Keep the last visible source for exits and use the
`blink_like` tag for new Wraith transitions. Canvas overlays must leave
the DOM value authoritative and never schedule combat playback.

A new status needs a line in `styles`. A new effect needs an entry in
`statusEffects` with its timing, fades and drawing. Give a larger one its own
file, like `duel-status-water.js` or `duel-status-mind.js`, and load it after `duel-status.js`. Keep
effect names out of `animate()`.

HP and resource bar effects live in `static/js/duel-bar-*.js`. The server sends
only the event. `duel-bar-effects.js` turns it into an effect, by damage school or
by the healer's class (or `item`), with a normal and a critical one for each and
a short list of special sources. A new class or school needs both, even when it
has no critical heal, because the heal's own flag decides which one plays. To draw
a new effect, `add()` it in the matching `duel-bar-fx-*.js` file and name it in the
table. Give it one visible tick, because more would read as more hits or heals.

Only cues of a live log play effects. Snapshots, history, recovery and skipped
playback set the bars at once, and a change with no event or no visible difference
only slides. Effects also play when the device asks for reduced motion. They
draw on a canvas and move the fill through CSS variables. Never write a bar's
text, width or shield from an effect.

While an effect plays, the shield is one piece that reaches left behind the
health. A heal pushes it along, so every heal names its `room`: when it needs that
space. Its `edge()` brings the real fill to the new HP while the paint still
covers it, and the paint then thins out through `settle()`, `cool()` or `melt()`.
Paint that stays until the end leaves a line at the old HP.

The class effects over the champion boxes draw on `duel-fx-stage.js`, whose first
comment explains its tools. `markClassEffects()` in `duel.html` reads a live log line,
adds a cue with an `act()` where an effect begins, and lets the cue with the number land
it. `renderLastingEffects()` keeps Ice Block, Cyclone, Wildfire Burn, Aspect of the Turtle,
Divine Shield and the smoke of Stealth, whatever the class, on the box for as long as the panel or the snapshot names
them. A Druid's form plays once, at the change, and leaves nothing: the status word names it. They depend on the log's
wording, so when you reword one of those lines, change the page with it.
`tests/regression/test_class_effects.py` fails when the two no longer agree.

A gain that an effect carries to a bar, like Apocalypse's Runic Power, lands through
`resourceInFlight()`. It moves only that resource, and nothing once a later cue or snapshot
has rendered the champion. Never render a cue's whole `res` from a delayed callback.
An effect that lasts, Mindgames included, registers with `fxStage.keep()` and leaves with
`free()`, so it returns settled after a flipped card, a hidden tab or a scroll, and never after
it has ended. Call `fxStage.moved()` after code that moves the boxes. The next picture then
measures once. A lifted number stays in the text for screen readers, and its copy is hidden from them.
The copy takes its font from the number again at every measure, so never set a size on it.
Check all this with `python tests/run_class_effects.py` and open the printed URL in a browser,
at phone and desktop widths.

Every one of them is presentation only. Without WebGL or with a file missing, the page
plays its usual effects. Numbers and the status word stay readable, and one blow or heal reads
as one. The wind, the fire, the smoke, the shell, the bubble and the forms go on while the card is
flipped. The ice and the
turned bar are on its front. They always move, also with reduced motion. Only the totem,
Mindgames, Apocalypse and Pyroblast draw from one champion to the other. Pyroblast's sun is thrown from the Mage's box
to the enemy's on purpose, and only when it hits the champion. Never do that in another new class effect unless the owner asks for it.
Mindgames does so only for damage that the other champion dealt. The event of damage that
champions dealt to themselves has `self_hit`, so take the source from there and never from the
`by` of the heal. Dragon Roar shakes the champion and the pet box each at their own first hit.

A pet arrives through `renderPetCue()`: after a live `create` cue the row is in the box already, and
`petSummons.arrive()` moves that box or row in and draws round it. It answers how long the log holds back
the next words, which is the only pause that a pet cue can ask for. An entrance is found by the pet's `name`
in `pets.py`, so rename both together. A new pet without one slides in as before. The Monstrosity has none,
because it is a Ghoul that changes. Snapshots, recovery and a turn that is cut short never play one: the pet
is simply there. Entrances always move, also with reduced motion, leave nothing behind, and keep
off the pet's name and numbers once it has landed. A swapped Hunter pet gets its `remove` and `create` on the same word,
which the page marks as `swapped`, so that the box on a phone doesn't close in between.

`duel-bar-looks.js` paints what is in the bars, one shader for HP and one per
resource. It only reads the width and class that the page sets on a `.bar-fill`,
so never give it values, timing or layout of its own. A new resource needs an entry in `LOOKS`
and a plain `.bar-fill` gradient in `duel.html`, which stays the bar wherever a
look can't be drawn. Code that builds new bars, such as `renderPetList()`, calls
`barLooks.dress()`, also when it leaves none, which frees the removed bars even
without a WebGL context. The looks always move, also with reduced motion, and rest
when their bar is out of sight.

Colors that go with a bar follow its look and must fall back with it. Effects
paint loose health with `RED`, `HEALTH` or `blood()` and never with a red of their
own. Resource effects take theirs from the look's `match`. Labels use a CSS variable
that `duel-bar-looks.css` changes under `look-health`, `look-rage` and so on.

### Match-scoped combat log delivery

`duel_role` sends the role and room ID as separate arguments. Reset the cursor,
pending request, timeout and end banner on role assignment and connection
changes, keeping visible history. Prep and combat share one sequence.

Under `match.turn_lock`, use `_combat_log_payload()` for both the latest 30
snapshot entries and recovery. Only `BoundedCombatLog` owns the sequence.
`match_id` identifies the room. `log_length` is the cumulative append count,
`log_retained_start = log_length - len(match.log) + 1` and `log_start` is the
first included sequence. Ranges are one-based and inclusive. An empty suffix
starts at `log_length + 1`.

`duel_log_sync_request` accepts exactly `{match_id, after}`. Charge the dedicated
SID bucket first. Resolve by request SID and recheck registration, membership
and cursor bounds under the match lock. Reply only to that SID with
`duel_log_sync_response`, echoing `after` and formatting the retained suffix
through the same viewer-specific path. Allow registered ended rooms during
grace. Never refresh activity, resolve combat or retain per-client logs.

The cursor starts at zero. Advance only after `appendLine()` renders the next
entry or reports the exact expired range below `log_retained_start`. Ignore
overlap and stale matches. Keep one outstanding request and the highest seen
sequence. After three attempts four seconds apart without progress, report
incomplete synchronization. Show the end banner once after catching up to
the final sequence supplied by the ended snapshot or terminal system event.

## Atomic combat turns

`MatchState.turn_lock` is the sole combat-turn synchronization primitive. A
transport action carries the authoritative non-negative integer `turn`, which
is compared with `match.turn` only after the match semaphore is acquired and
registration/phase are revalidated. Stale and future actions are rejected.
Transport metadata never enters the canonical action stored in
`match.submitted`.

The browser sends `match_id` alongside `turn` for both combat input modes.
Check it against the SID's registered match under the same lock. The private
Socket.IO callback identifies the submitted match and turn even if resolution
advanced the turn. Only the submitter receives their accepted ability ID on
acceptance or duplicate, and `your_action` in snapshots is viewer-only. Never
infer acceptance from system text. Selection is local until Execute, and
Lock In is reserved for preparation.

After the private snapshots, send `duel_turn_committed` with only `match_id`
and `turn`. A connected browser behind that turn sends `duel_snapshot_request`
with its match ID and last received turn, at most three times four seconds
apart. Recheck SID, registration, phase and turn under `turn_lock`. Only send
the requester their own newer `snapshot_for()`. Never resubmit, resolve or
refresh activity. Use normal live playback for a contiguous next turn, and
the existing log recovery for gaps. Cancel retries on progress or reset.

Each authoritative player may have one accepted action per turn, and the first
accepted submission wins. Resolver readiness requires one action from every
SID in `match.players`; arbitrary extra submissions do not satisfy it. The
resolver entry point owns readiness, `last_resolved_key`, and
`turn_in_progress`, clears submissions and increments `match.turn` only on a
successful commit, and resolves one logical turn at most once.

`turn_in_progress` is temporary and must unwind on both success and exception.
`last_resolved_key` records only a successfully committed turn. An unexpected
resolver exception fails closed: detach the duel through the authoritative
lifecycle path while holding `turn_lock`, then notify players, close the room,
and recover capacity outside locks. Never replay the turn or automatically
requeue its players. Resolution never runs while `state_lock` is held, and no
additional turn lock, lease, background task, or synchronization state is
used.

## Deployment

Read Flask secrets and an explicit list of exact Socket.IO origins from the
deployment environment. Fail startup on missing or invalid settings. Never
commit or log a secret. Run one Eventlet process with one worker behind a
trusted TLS reverse proxy and restrict direct backend access to trusted peers.

## Admission state and Socket.IO event rates

Draw a fresh server-only 128-bit seed with `secrets.randbits(128)` for each
production pairing attempt, including every recovery retry. Never derive it
from clocks or other seeds, accept it from clients, log it or serialize it.
Preserve the full seed in deterministic turn RNG and support explicit fixed
seeds in tests.

Matchmaking admission remains process-local and is coordinated by the single
Eventlet `Semaphore(1)` in `state.py`. It protects `duel_queue`,
`queued_at_by_sid`, `duel_rooms`, `sid_to_room`, the lifetime room-ID sequence,
and limiter records. Treat the semaphore as non-reentrant: public state
functions acquire it once, while private `_locked` helpers require the caller
to hold it and never emit, call Socket.IO, resolve turns, sleep, or yield.
Transport joins, leaves, emits, snapshot building, prep application, and turn
resolution must occur after the admission lock is released.

The queue is capped and timestamped with an injectable monotonic clock.
Expiration is inclusive (`now >= deadline`) and runs both lazily before
matchmaking admission/pairing and proactively in the single process lifecycle
sweeper. Room capacity counts every retained prep, combat, or ended room. Room
IDs come from a monotonic process-lifetime sequence and are never recycled by
cleanup.

Every registered match snapshots `created_at`, `phase_started_at`, and
`last_gameplay_activity_at` from that same monotonic clock. `ended_at` is set
once when combat becomes ended. Prep has 10-minute idle and 30-minute absolute
TTLs; combat has 15-minute idle and 2-hour absolute TTLs; ended rooms have a
2-minute grace period. Only an accepted state-changing prep submission, a
SID's first lock-in, the prep-to-combat transition, or an accepted first action
submission for the turn refreshes idle activity. Invalid, rejected, duplicate,
throttled, snapshot, system, queue, and chat traffic does not. Absolute phase
deadlines never refresh.

`MatchState.turn_lock` is the one non-reentrant Eventlet `Semaphore(1)` for
match operations and lifecycle cleanup. The canonical lock order is the match
semaphore and then `state_lock`; never wait for a match semaphore while holding
`state_lock`. After acquiring the match semaphore, handlers and cleanup must
revalidate the registered match identity under `state_lock` before mutating or
delivering it. Setup delivery and turn resolution may hold only that match's
semaphore, never the registry semaphore.

One startup-guarded sweeper runs per process every 30 seconds. Each pass expires
queued SIDs through the shared queue-expiration helper, snapshots registered
matches under `state_lock`, then tries each match semaphore without blocking.
Busy rooms are skipped until the next sweep. Disconnect waits cooperatively for
only the affected match semaphore. All removal routes use
`detach_match_if_current()` for atomic registry/queue detachment, then perform
notices, Socket.IO room closure, replacement pairing, and replacement setup
outside locks. Each detached room releases one capacity slot, and only a FIFO
replacement whose setup returns `True` fills that slot or appears in recovery
results.

A player may leave an ended match before its grace runs out. After its own rate
and payload checks, `duel_queue` calls `leave_ended_match()` to release only the
requester under the match semaphore, then requests matchmaking. The opponent
keeps the room, its chat and log recovery. Once no player of the match is
registered, the room detaches at once and frees its slot. Read that from the
remaining registrations, never from a player count, so a side without a
connection cannot hold a room open. Detachment only unregisters and dequeues
players still registered to that room, because one who left may already be
queued or in a newer match.

On initial or replacement setup exceptions, reacquire the failed match's
semaphore and call `detach_match_if_current()` with reason `setup_failed`.
Only the successful detacher owns cleanup and capacity recovery. After releasing
all locks, attempt direct notices to both original SIDs and close the partial
Socket.IO room independently. Initial matchmaking immediately recovers one
slot. Replacement matchmaking retries that slot in its existing FIFO loop.
Failed players must explicitly queue again. Recheck queue membership before
acknowledging an unrelated requester after setup or recovery.

A `False` setup result means the match is already stale. Initial matchmaking
attempts interruption notices to both players. Replacement matchmaking retries
the slot without duplicate detachment or failure notices. Individual notification,
room-close, pairing, and setup failures must not stop later cleanup work or
later released slots.

Expiration may occur up to one sweep interval late when a match is busy.
This is intentional and avoids cleanup leases or a deferred-operation state
machine.

Lifecycle state remains process-local. Multiple application workers are not
supported.

The protected incoming events (`duel_queue`, `duel_prep_submit`,
`duel_lock_in`, `duel_action`, `duel_chat`, `duel_snapshot_request` and `duel_log_sync_request`) use
independent per-SID, per-category token buckets. Recovery defaults to 3 events
per 10 seconds with burst 2 (`MAKGORA_LOG_SYNC_RATE_*`). This allows a prompt
follow-up while limiting repeated full-history formatting.
Limiter records have a hard cap with deterministic
least-recently-seen eviction, warnings share one SID-wide cooldown, and
disconnect removes the SID's limiter immediately. Arbitrary event names must
not create buckets. These controls are not per-IP and do not replace external
reverse-proxy or identity-based rate limits.

## Development infrastructure

* Keep runtime imports and transitive pins in `requirements.txt` accurate. Include it from `requirements-dev.txt` and add test-only dependencies there. Avoid unrelated upgrades.
* Register each new regression exactly once in `tests/regression/registry.py`.
* Before merging into `main`, require **Engine and validation suites**, **Application configuration** and **Frontend syntax and duel smoke** to pass, including `python -m pip check` in each job.
* Never bypass or weaken CI checks. Report any checks you could not run and why.

## Testing rules

Add deterministic regression coverage for gameplay changes.

Use fixed seeds where randomness is involved.

Regression tests should verify behavior, not implementation details, unless the test is specifically a guardrail test.

For bug fixes, add a test that would have failed before the fix.

For visual/static-doc changes, update existing string/static UI checks where practical.

Run the five standard suites, the separate Flask configuration tests and the frontend check from the checkout root.

```bash
python tests/run_all_tests.py
python tests/test_app_config.py
python tests/run_duel_smoke.py
```

The smoke test checks shipped files and inline scripts with Node, then runs two
Chromium clients against the real duel route and socket handlers. Keep the
production script and stylesheet tags in their original order. See README
for browser setup and the offline Socket.IO client option.

The five standard validation suites remain individually runnable for targeted development:

```bash
python tests/run_regression.py
python tests/run_architecture_guardrails.py
python tests/run_source_kind_validation.py
python tests/run_effect_tags_validation.py
python tests/run_subschool_validation.py
```

* Keep the configuration tests separate from the aggregate runner because the regression harness stubs Flask.
* The aggregate runner contains no test logic. It launches each of the five runners exactly once, each in its own subprocess, so module bootstrapping and process state stay isolated exactly as they are for a standalone run.
* Child output streams straight to the terminal and is never captured, so the exact per-suite pass counts are still reported by the child runners themselves. Report those counts, not the aggregate summary alone.
* Every suite runs even when an earlier one fails; the command exists to produce one complete validation report. The final summary lists each suite with `PASS`/`FAIL`.
* A successful aggregate exit (`0`) means all five suites passed. Exit code `1` means at least one suite failed or a declared runner file is missing.
* Every standard suite depends only on source and runtime artifacts, so none of them requires development Markdown to be present.
* Run targeted scenarios during development to iterate quickly.
* Run all five suites before merging a class or any shared engine foundation.
* Report exact pass counts.
* Do not claim a suite passed if it was not executed.

The aggregate runner is test infrastructure, not gameplay behavior, so its own coverage lives in the architecture guardrail suite (`guardrail_aggregate_runner_declaration`, `guardrail_aggregate_runner_subprocess_contract`, `guardrail_aggregate_runner_failure_semantics`) and drives it with an injected fake subprocess runner rather than launching the five real suites again.

### Test dependencies and path discovery

Gameplay regressions (`tests/run_regression.py`) may depend only on runtime artifacts: engine/content source modules, their data, and the `duel.html` template. They must never read development Markdown (`AGENTS.md`, `ROADMAP.md`, `README.md`, ...), because the deployed runtime tree legitimately ships without a documentation checkout, and a missing document must never fail a gameplay scenario.

Architecture guardrails (`tests/architecture_guardrail_suite.py`) must run in both supported layouts. Engine source files (`resolver.py`, `effects.py`, ...) resolve through the nested `engine/` directory; content/data files (`abilities.py`, ...) resolve through the nested `content/` directory. Each falls back to the repository root for the flat checkout, so resolving a content file as an engine file is a bug. No standard suite may require development Markdown (`AGENTS.md`, `ROADMAP.md`, `README.md`, ...) to be present.

Test path discovery is centralized in `tests/path_discovery.py` and must support every documented layout:

* the flat repository checkout (`<repo>/duel.html`, `<repo>/AGENTS.md`); and
* the deployed nested application layout (`<app>/games/duel/` with `<app>/templates/duel.html`).

Rules:

* Resolve the template with the canonical detector (`_detect_duel_html_path()` / `path_discovery.detect_duel_html_path()`); never hardcode `Path(__file__).resolve().parents[N] / "duel.html"`.
* Resolve repository documentation with `path_discovery.detect_repository_root()`; never derive it from the template directory (`_detect_duel_html_path().parent / "AGENTS.md"` is prohibited), and never copy documentation into `templates/`. Root discovery offers at most two roots — the package root first (a flat checkout is its own repository root, wherever it happens to be cloned), then the application root two levels above a `games/duel` package as a fallback — and raises rather than searching further up. Artifacts decide the layout: whichever candidate actually carries the documentation wins, directory names never override that, the intermediate `games/` directory is never a candidate, and architecture validation can never silently validate an unrelated checkout further up the tree.
* All discovery is anchored on `Path(__file__).resolve()`, never on the invocation directory. Running `python games/duel/tests/run_regression.py` from the application root and `python run_regression.py` from inside `games/duel/tests/` must resolve identically.

`guardrail_test_path_discovery_contract` enforces these rules statically over the test tree. Its Markdown check is AST-based and rejects *every* executable `.md` / `.markdown` path literal (case-insensitive, any filename or directory) inside `tests/regression/`, however the literal is consumed — `Path(...)`, `/` composition, `open()`, `.read_text()`, `.read_bytes()`, or any helper/loader call. Comments and module/class/function docstrings that merely discuss Markdown are ignored, and `guardrail_markdown_reference_detector_self_test` pins that detector's behavior with synthetic sources.

## Guardrail expectations

Future cleanup should add guardrail tests for risky patterns, especially direct resource mutation.

Examples of suspicious patterns in gameplay code:

* `.res.mp = min(`
* `.res.energy = min(`
* `.res.rage = min(`
* direct resource restoration outside `grant_player_resource()`
* damage-based resource gain before final damage application
* queued raw damage counted as final damage before `apply_damage()`

These patterns may be valid in setup, tests, or tightly documented exceptions, but should be reviewed carefully.

## Comments and architecture notes

When modifying complex engine code, add short high-signal comments explaining non-obvious invariants.

Add comments for:

* turn-resolution ordering assumptions
* snapshot-vs-live state decisions
* effect lifecycle rules
* damage/cost/resource modifier pipelines
* redirect, pet, AoE, or passive-proc edge cases
* places where a future contributor may accidentally reintroduce a bug

Do not add comments that merely restate syntax.

Good:

```python
# Use the action-start Challenger snapshot here. Paying the action cost may
# drop the actor into Wrath, but same-action gains must not change mode mid-cast.
```

Bad:

```python
# Add 1 to x.
x += 1
```

## Documentation maintenance

The active documentation set has distinct, non-overlapping roles:

* `ROADMAP.md` is the authoritative current planning document (active phase, class status, delivery rules).
* `CLASS_IMPLEMENTATION.md` is the reusable specification template and definition-of-done checklist for a new class.
* `AGENTS.md` is the authoritative architecture and implementation contract.
* `README.md` is project-facing and must not contain detailed engine internals.
* `duel.html` remains the player-facing source for ability and gameplay documentation.

Keep them in sync:

* When a class begins or completes, update `ROADMAP.md` in the same PR.
* When a new reusable architecture contract is introduced, update `AGENTS.md` in the same PR.

## Change summaries

When returning a completed change, summarize:

1. Files changed.
2. Gameplay behavior changed, if any.
3. Tests added or updated.
4. Commands run and results.
5. Any intentional exceptions or follow-up risks.
