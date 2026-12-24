# New Class Implementation Specification

This is a reusable specification and definition-of-done template for adding a class to Mak'Gora. Its job is to surface missing design information **before** any code is written.

How to use it:

- Copy this template into a class-specific issue, design document, or PR plan — do not fill it in here.
- Resolve every load-bearing question before implementation begins.
- Do not invent unspecified values; ask for the design decision instead.
- Mark non-applicable fields explicitly as `N/A`.
- Keep design decisions separate from implementation notes.

See [`AGENTS.md`](AGENTS.md) for the binding architecture contracts and the class delivery rules, and [`ROADMAP.md`](ROADMAP.md) for the current phase and status table.

---

## 1. Identity

- **Class ID:**
- **Display name:**
- **Class color (#RRGGBB):**
- **HP bar effects (normal heal and critical heal, both required even with no critical heal yet):**
- **Class description (Codex and champion tooltip):**
- **Intended playstyle:**
- **Strengths:**
- **Weaknesses:**
- **Comparable existing class/mechanics:**

## 2. Base stats

| Field | Value |
|---|---|
| HP | |
| Attack (`atk`) | |
| Intellect (`int`) | |
| Defense (`def`) | |
| Speed (`spd`) | |
| Crit (`crit`) | |
| Accuracy (`acc`) | |
| Evasion (`eva`) | |
| Spirit (`spirit`) | |

- **Justification / relationship to existing classes:**

## 3. Resources

- **Resource name:**
- **Currently supported by the engine (Mana / Energy / Rage)?**
- **Starting value:**
- **Maximum value:**
- **Passive generation:**
- **Action-generated gains:**
- **Costs:**
- **End-of-turn behavior:**
- **Cap behavior:**
- **UI label and color:**
- **Snapshot fields:**
- **Foundation PR required?**

Resource decision (pick exactly one):

- [ ] Existing resource system reused with user approval
- [ ] New resource foundation required
- [ ] No gameplay resource

## 4. Class-wide passive and signature mechanics

Repeat this block for each mechanic:

- **ID:**
- **Name:**
- **Trigger:**
- **Formula:**
- **Timing / resolution layer:**
- **Duration / stacks:**
- **Resource interaction:**
- **Damage / healing interaction:**
- **Dispel behavior:**
- **Logging:**
- **UI display:**
- **Edge cases:**

## 5. Ability specification

Repeat this block for **every** ability:

- **Ability ID:**
- **Display name:**
- **Role / type:**
- **Tags:**
- **Target mode:**
- **Cost:**
- **Cooldown:**
- **School:**
- **Subschool:** Required for every magical damage component (Arcane, Fire, Frost, Holy, Nature or Shadow). Keep the magical parent. Physical packets have no subschool. Identify any intentionally untyped damage explicitly.
- **Damage propagation:** Specify the source or inheritance of each component through application, refresh, ticks, redirects, AoE, pets, procs, reflections and conversions. Verify the final packets and matching resistance.
- **Damage descriptions and logs:** Name each component's school in the Codex, descriptions and tooltips. Use the shared damage formatter with resolved metadata for each amount, including multihits. Color only the amount and school. Leave the word `damage` in the default log color. Keep mixed totals neutral and untyped amounts white. Check plain text, school colors, escaping, participant labels and recovery.
- **Scaling:**
- **Dice:**
- **Hit behavior:**
- **Crit behavior:**
- **Damage instances:**
- **Healing:**
- **Absorb:**
- **Buff / debuff:**
- **Duration:**
- **Stacks:**
- **Dispellability:**
- **Effect tags:**
- **Resolution layer:**
- **Empowered variant:**
- **Resource gain (how much, once per cast or per point of damage, and which log text its bar moves with):**
- **Pet / summon interaction:**
- **Log text:**
- **Tooltip / documentation text:**
final ability implementation check: does this ability shows status text?(immune/stealth/empower/xxx) If so what animation does it use? Does this ability show or proc one or more physical/magical buff/debuff under active effects panel? if so how many stacks if stackable? and what will the mouseover text be?

## 6. Interaction matrix

Provide an explicit entry for each:

- **Mindgames — damage-to-healing:**
- **Mindgames — healing-to-damage:**
- **Cyclone:**
- **Immunity (all):**
- **Physical immunity:**
- **Magical immunity:**
- **Absorbs:**
- **Damage reduction:**
- **Redirects:**
- **Stealth / untargetable:**
- **Crowd-control denial:**
- **Dispels:**
- **Break-on-damage effects:**
- **Pets / totems / summons:**
- **AoE:**
- **Temporary negative HP:**
- **Double KO / winner timing (where relevant):**

## 7. Pets, summons, or forms

Mark this whole section `N/A` if the class has none.

- **Entity type:**
- **Owner:**
- **Stats / resources:**
- **Duration:**
- **Action timing:**
- **AI:**
- **Attacks:**
- **Healing:**
- **Owner modifiers:**
- **Death / cleanup:**
- **Display:**
- **Accounting attribution:**

## 8. Required engine foundations

Review each requirement explicitly. If a foundation PR is required, it must land before the class PR.

| Requirement | Already supported | Reusable change needed | Foundation PR required | Notes |
|---|---:|---:|---:|---|
| Resource model | | | | |
| Target modes | | | | |
| Damage source kind | | | | |
| Effect tags | | | | |
| Resolution layers | | | | |
| Costs | | | | |
| Cooldowns | | | | |
| Pets | | | | |
| Snapshots | | | | |
| UI / resource bars | | | | |

## 9. Required file changes

Check each file this class will touch; mark unused files `N/A`.

- [ ] classes.py
- [ ] abilities.py
- [ ] effects.py
- [ ] pets.py
- [ ] pet_ai.py
- [ ] models.py
- [ ] resolver.py
- [ ] sockets.py
- [ ] duel.html
- [ ] tests/regression/*
- [ ] tests/regression/registry.py
- [ ] AGENTS.md
- [ ] ROADMAP.md

## 10. Regression plan

Cover every ability and every signature mechanic.

| Scenario | Ability/Mechanic | Setup | Expected result | Existing interaction protected |
|---|---|---|---|---|
| | | | | |

## 11. Documentation and UI checklist

Define the canonical ID as the key in `classes.py` → `CLASSES`. Set `name`,
`color`, `description` and `resource_display.primary` (`id`, `label`, `color`)
alongside the stats and starting resources. Use the ID for commands, snapshots
and references even when the display name has spaces. New classes follow
registry order by default. Optional `doc_order` and `help_order` preserve
existing differences in the Codex and quick help.

The picker, command help, class cards, colors, tooltips and log highlighting
use the registries. Keep ability descriptions and command cards in `duel.html`
under `{{ class_heading("class_id") }}` using the actual registry key. Ability
log colors follow `ABILITIES` class membership. Check special procs, pets,
forms and dynamic resources separately when applicable.

- [ ] Verify picker and typed commands submit the same ID
- [ ] Verify champion, ability and log colors and class descriptions
- [ ] Verify resource bars and any form changes
- [ ] Normal and critical heal effects in `static/js/duel-bar-effects.js`
- [ ] Ability buttons
- [ ] Tooltips
- [ ] In-game static docs (`duel.html`)
- [ ] Mouseover / status display
- [ ] Pet / form display
- [ ] Snapshot IDs and hidden opponent choices during preparation
- [ ] Desktop and mobile layouts in text and button modes

## 12. Unresolved questions

List every open design question here, numbered:

1.

**Implementation must not begin while this section contains unresolved load-bearing design questions.**

## 13. Definition of done

- [ ] Complete and selectable class
- [ ] No placeholders / TODO values
- [ ] All abilities functional
- [ ] All effects registered
- [ ] All canonical pipelines respected (costs, `grant_player_resource()`, `apply_player_healing()`, shared damage pipeline)
- [ ] Docs match backend behavior
- [ ] Deterministic regressions registered exactly once
- [ ] All five validation suites pass
- [ ] `ROADMAP.md` updated
- [ ] No unrelated changes
