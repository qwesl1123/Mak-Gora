// Which bar effect a hit or a heal shows. duel-bar-fx.js runs them, the duel-bar-fx-*.js
// files draw them.
//
// A combat log cue that carries a hit or a heal says so in `event`:
//   kind      "damage" or "healing"
//   by        the damage school, or for a heal the healer's class or "item"
//   source    the id of the ability, effect or item, when there is one
//   critical  true for a critical hit or heal
// The heal's own flag picks the critical effect, whatever made it critical. So every class has
// both, also the ones without a critical heal today, and a new one needs no work here.
// tests/regression/test_bar_effects.py fails when a class or a school lacks one.
(() => {
  const { barFx } = window;
  if (!barFx) return;
  // [normal, critical]
  const damage = {
    physical: ["flinch", "hemorrhage"],
    fire: ["smolder", "pyre"],
    frost: ["frostsplinter", "deepfreeze"],
    nature: ["chainspark", "stormsplitter"],
    shadow: ["blacktide", "voidrift"],
    holy: ["smite", "verdict"],
    arcane: ["unmaking", "orrery"],
  };
  const healing = {
    warrior: ["transfusion", "warheart"],
    mage: ["winterbloom", "refuge"],
    rogue: ["smokescreen", "vanishingact"],
    warlock: ["siphon", "soulharvest"],
    druid: ["overgrowth", "worldroot"],
    paladin: ["sunlight", "wings"],
    priest: ["vigil", "rosewindow"],
    hunter: ["rawhide", "fulldraw"],
    shaman: ["clearwater", "hightide"],
    death_knight: ["corruptedground", "deathanddecay"],
    item: ["mending", "elixir"],
  };
  // Single spells and items with an effect of their own, by source. One without a critical
  // effect falls back to its school or class.
  const special = {
    damage: {
      execute: ["execution", "execution"],
    },
    healing: {
      lay_on_hands: ["titan", "titan"],
      healthstone: ["healthstone", "healthstone"],
      frenzied_regeneration: ["regrowth"],
      vampiric_touch: ["communion"],
      devouring_plague: ["communion"],
      mindgames: ["communion"],
    },
  };
  const resource = { spend: "spend", gain: "gain" };

  function effectFor({ kind, by, source, critical }) {
    const pick = critical ? 1 : 0;
    return special[kind]?.[source]?.[pick] ?? { damage, healing }[kind]?.[by]?.[pick];
  }

  // Runs after the page rendered the bars of a champion or a pet. `now` holds the shares they
  // show, from 0 to 1, and the cue's event. Only a cue of the playing log has an effect. A cost
  // paid in HP has no event, so like every other quiet change it only slides the bar. A pet may
  // have no resource bar.
  window.renderBarEffects = (bars, now, phase) => {
    const { hpContainer, shown } = bars,
      powerContainer = bars.primaryBar?.parentElement;
    bars.shown = now;
    if (phase === "instant" || !now) {
      barFx.stop(hpContainer);
      if (powerContainer) barFx.stop(powerContainer);
    }
    if (!now || !shown) return;
    const { hp, absorb, power, resource: id, event } = now;
    if (hp !== shown.hp || absorb !== shown.absorb) {
      const values = { from: shown.hp, to: hp, shield: { from: shown.absorb, to: absorb } };
      if (phase === "cue" && event && hp !== shown.hp && hp > shown.hp === (event.kind === "healing")) {
        barFx.play(hpContainer, effectFor(event), values);
      } else barFx.slide(hpContainer, values);
    }
    if (powerContainer && power !== shown.power) {
      const values = { from: shown.power, to: power };
      if (phase === "cue" && id === shown.resource) {
        barFx.play(powerContainer, power < shown.power ? resource.spend : resource.gain, values);
      } else barFx.slide(powerContainer, values);
    }
  };
  window.barEffects = { damage, healing, special, resource, effectFor };
})();
