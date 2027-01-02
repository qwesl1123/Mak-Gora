// Everything the What's new page says, newest first. The fixed labels around the updates are at the end.
//
// A new expansion is one new entry at the top. Only number, name and one part are needed:
//
//   {
//     number: "0.5.0",
//     expansion: true,
//     name: "Name of the expansion",
//     date: "Month 2027",
//     intro: "One or two sentences.",
//     parts: [{ title: "New thing", text: "What it does in a duel." }],
//   },
//
// A small update is shorter: { number: "0.4.1", name: "Title", lines: ["One change.", "Another."] }
//
// Optional on an expansion:
//   picture   address of the expansion's logo. Without one the page letters the name itself.
//             The homepage's title is a picture too: change it in makgora-home.html.
//   colors    six colors from black to the hottest, for the lettering and the ground under it.
//
// Optional on a part, in the order they are drawn:
//   kicker    a few words over the title
//   color     color of the title. ground is the color of the whole band
//   legendary "shadowmourne" gives the title the weapon's own effect from the duel
//   text      one string, or a list of paragraphs
//   facts     [["Health", "110"], ...]
//   steps     [["Name", "What happens"], ...], drawn as a numbered sequence
//   harvest   { base, rows, after }, the weapon that grows each turn
//   link      { owner, totem, from, to }, two bars that even out
//   groups    [{ name, abilities: [{ name, cost, wait, text }] }]
//   changes   [{ name, who, was, now, note }]
//   notes     [["Name", "Text"], ...]
//   lines     ["One change.", ...]
//   end       one last sentence
window.WHATS_NEW = [
  {
    number: "0.4.0",
    expansion: true,
    name: "Death and Decay",
    date: "December 2026",
    intro:
      "The Death Knight joins the duel with fifteen abilities, three undead servants and a resource of its own. Shadowmourne is the fourth legendary weapon, and Shamans get a new totem. Black stone carvings now decorate the champion and pet panels, the combat log and the Champion's Codex.",
    picture: "/static/branding/death-and-decay.webp",
    colors: ["#050208", "#120620", "#2f0d55", "#6c1cb4", "#b548ff", "#f2c9ff"],
    parts: [
      {
        title: "Death Knight",
        kicker: "New class",
        color: "#c41e3a",
        ground: "#12060a",
        text: "The tenth class spreads disease, raises the dead and heals back what it just lost. Its resource, Runic Power, starts at 0 and fills as you fight.",
        facts: [
          ["Health", "110"],
          ["Attack", "11"],
          ["Defense", "8"],
          ["Runic Power", "0 to 100"],
        ],
        steps: [
          ["Infect", "Howling Blast and Blood Boil hurt now and leave a disease that hurts for 6 turns."],
          ["Gather", "Both also fill your Runic Power. Spend it on Death Coil, Runic Strike and Death Strike."],
          ["Burst", "Apocalypse deals everything the diseases had left, all at once, and turns the damage into Runic Power."],
        ],
        groups: [
          {
            name: "Disease",
            abilities: [
              { name: "Howling Blast", cost: "Free", wait: 3, text: "Frost damage and 15 Runic Power. Infects with Frost Fever." },
              { name: "Blood Boil", cost: "Free", wait: 5, text: "Shadow damage to the enemy, their pets and totems. Infects each one it hits with Blood Plague and gives Runic Power equal to the damage." },
              { name: "Apocalypse", cost: "Free", wait: 15, text: "Bursts Frost Fever, Blood Plague and Virulent Plague on the target." },
            ],
          },
          {
            name: "Strikes",
            abilities: [
              { name: "Runic Strike", cost: "15", wait: 0, text: "A heavy weapon strike, every turn if you can pay for it." },
              { name: "Death Coil", cost: "10", wait: 0, text: "The same idea with Shadow magic, for enemies in heavy armor." },
              { name: "Death Strike", cost: "5", wait: 4, text: "Heals you for 60% of the HP you lost in the last 2 turns. The current turn doesn't count." },
            ],
          },
          {
            name: "The dead",
            abilities: [
              { name: "Raise Dead", cost: "Free", wait: 10, text: "A Ghoul that fights until it dies. It can infect with Virulent Plague." },
              { name: "Dark Transformation", cost: "10", wait: 15, text: "Your Ghoul becomes a Monstrosity for 4 turns." },
              { name: "Empower Rune Weapon", cost: "Free", wait: 15, text: "30 Runic Power, and your pets use their special this turn." },
              { name: "Sacrificial Pact", cost: "Free", wait: 15, text: "Gives up your Ghoul or Monstrosity to hit every enemy, then heals you and gives Runic Power for the HP it had left." },
              { name: "Summon Gargoyle", cost: "60", wait: 40, text: "Nature damage from the sky for 4 turns." },
            ],
          },
          {
            name: "Survival",
            abilities: [
              { name: "Icebound Fortitude", cost: "Free", wait: 18, text: "20% less damage and no stuns for 3 turns. Works while you're stunned." },
              { name: "Lichborne", cost: "Free", wait: 30, text: "Undead for 2 turns: immune to fear, and healed for half of the damage you deal. Works while you're feared." },
            ],
          },
          {
            name: "Control",
            abilities: [
              { name: "Asphyxiate", cost: "Free", wait: 10, text: "Stuns the enemy for 2 turns." },
              { name: "Dark Simulacrum", cost: "10", wait: 30, text: "Steals the ability the enemy casts this turn. Cast it once in the next 4 turns, for free." },
            ],
          },
        ],
        notes: [
          ["Getting rid of diseases", "Ice Block, Cloak of Shadows and Divine Shield remove them. Mass Dispel doesn't. The effects panel now lists diseases as a type of their own."],
        ],
        end: "The exact numbers are in the Champion's Codex, under the duel.",
      },
      {
        title: "Shadowmourne",
        kicker: "New legendary weapon",
        color: "#ff8000",
        ground: "#07080d",
        legendary: "shadowmourne",
        text: "Any class can carry it, and it gives 8 Attack. Soul Harvest adds 10% Attack at the start of each turn. After the fifth, Chaos Bane lets it all out and the count starts again.",
        harvest: {
          base: "A Death Knight holding it starts from 19 Attack.",
          rows: [
            ["Turn 1", 10, "20"],
            ["Turn 2", 20, "22"],
            ["Turn 3", 30, "24"],
            ["Turn 4", 40, "26"],
            ["Turn 5", 50, "28"],
          ],
          after: ["Chaos Bane", "At the end of turn 5, Shadow damage worth 60% of your Attack hits the enemy champion and all their pets and summons. It no longer harms you or your own pets."],
        },
      },
      {
        title: "Spirit Link Totem",
        kicker: "New for Shamans",
        color: "#7fd4e8",
        ground: "#05131a",
        text: "A totem with 100 HP that stands for 3 turns. At the end of each turn, it and the Shaman add up their HP and split it evenly. A hurt Shaman is pulled back up. A healthy one pays for a hurt totem.",
        link: { owner: "Shaman", totem: "Spirit Link Totem", from: [30, 100], to: [65, 65], max: [95, 100] },
        facts: [
          ["Cost", "10 Mana"],
          ["Cooldown", "25 turns"],
          ["At 0 HP", "Can't save you"],
        ],
      },
      {
        title: "Balance",
        ground: "#17110d",
        changes: [
          { name: "Drain Life", who: "warlock", what: "Damage and healing", was: "0.8 x Intellect", now: "0.4 x Intellect" },
          { name: "Healthstone", who: "warlock", what: "Cooldown", was: "8", now: "13" },
          { name: "Flash Heal", who: "priest", what: "Healing", was: "1.5 x Intellect", now: "0.9 x Intellect" },
          { name: "Shadow Word: Death", who: "priest", what: "Damage", was: "1.0 x Intellect", now: "0.4 x Intellect" },
          { name: "Shadow Word: Death", who: "priest", what: "Cost", was: "Free", now: "5 Mana" },
          { name: "Shadowfiend", who: "priest", what: "Attack", was: "8", now: "5" },
          { name: "Wrath", who: "druid", what: "Damage", was: "1.0 x Intellect", now: "0.4 x Intellect" },
          { name: "Wrath", who: "druid", what: "Cost", was: "15 Mana", now: "5 Mana" },
          { name: "Wrath", who: "druid", what: "Cooldown", was: "0", now: "3" },
          { name: "Wrath", who: "druid", what: "Chance to enable Starfire", was: "25%", now: "Every hit, for 3 turns" },
          { name: "Starfire", who: "druid", what: "Damage", was: "2.0 x Intellect", now: "1.1 x Intellect" },
          { name: "Starfire", who: "druid", what: "Cost", was: "20 Mana", now: "7 Mana" },
          { name: "Claw", who: "druid", what: "Damage", was: "1.0 x Attack", now: "0.3 x Attack" },
          { name: "Claw", who: "druid", what: "Chance to enable Rip", was: "25%", now: "Every hit, for 3 turns" },
          { name: "Shred", who: "druid", what: "Damage", was: "1.5 x Attack", now: "0.5 x Attack, and 30% more for each different bleed on the target" },
          { name: "Rip", who: "druid", what: "Damage", was: "2.0 x Attack", now: "0.7 x Attack, and a bleed for 0.15 x Attack per turn over 4 turns" },
          { name: "Frenzied Regeneration", who: "druid", what: "Price", was: "All Rage", now: "Up to 50 Rage" },
          { name: "Chain Lightning", who: "shaman", what: "Damage", was: "0.6 x Intellect", now: "0.9 x Intellect" },
          { name: "Earth Shock", who: "shaman", what: "Makes these miss", was: "Attacks", now: "Single-target attacks, spells and crowd control. Area attacks land." },
        ],
        lines: [
          "Moonkin Form now grants +6 Intellect, and the Codex lists every stat change for all four Druid forms.",
          "Druids get Moonfire and Sunfire, two cheap Moonkin Form spells that burn for 5 turns. Sunfire reaches every enemy.",
          "Druids get Starsurge, an Arcane hit that deals 30% more for each Moonfire and Sunfire on the target.",
          "Druids get Starfall, which strikes every enemy for 3 turns, including pets and totems summoned after the cast.",
          "Druids get Celestial Alignment, which makes Nature and Arcane spells free and 20% stronger for 3 turns.",
          "Druids get the passive Shooting Stars: in Moonkin Form, each turn of Moonfire or Sunfire on the enemy champion has a 15% chance to ready Starsurge again and make the next one free.",
          "Druids get Mangle in Bear Form, which gives 15 Rage when it hits.",
          "Druids get Thrash in Bear Form, which hits every enemy and leaves them bleeding for 4 turns.",
          "Druids get Ironfur in Bear Form, 5 Armor for 3 turns at the price of 5 Rage.",
          "Druids get Pulverize in Bear Form, a heavy hit that deals 50% more to a bleeding target.",
          "Druids get Rake in Cat Form, a hit with a 5-turn bleed. From Stealth the hit deals double damage.",
          "Druids get Ferocious Bite in Cat Form, which deals 50% more to an enemy below 30% HP.",
          "Druids get Tiger's Fury in Cat Form, which restores 35 Energy and adds 20% Physical damage for 3 turns.",
          "Druids get Primal Wrath in Cat Form, a 4-turn bleed on every enemy.",
          "Druids get Rejuvenation in Tree Form, a cheap heal over 5 turns.",
          "Druids get Nature's Cure in Tree Form, which removes up to 2 random harmful magical effects, including any the opponent casts on the same turn.",
          "Druids get Ironbark in Tree Form, 30% less damage for 3 turns in any form, also together with Barkskin.",
          "Druids get Nature's Swiftness in Tree Form, which makes the next Wild Growth, Regrowth or Rejuvenation free.",
          "Totems are immune to crowd control.",
          "Shamans get Elemental Blast, a heavy Nature hit with a 30% chance each for Lava Surge and Flame Dance.",
          "Shamans get Thunderstorm, which makes all new hostile casts of the enemy miss this turn and next, area attacks and crowd control included.",
          "Shamans get Elemental Insight, a free cast that restores 15 Mana.",
          "Shamans get Cure Toxins, which removes 1 random poison and 2 random diseases from the Shaman, including any the opponent casts on the same turn.",
          "Flame Dance now stacks up to 3 times. Each Fire spell uses 1 stack and deals 50% more damage.",
          "Elemental Blast and Elemental Insight each extend a running Ancestral Guidance by 1 turn. Elemental Blast has to hit for it.",
          "Typhoon now makes all new hostile casts miss, Twin Blades can strike again only on single-target Physical hits, and we fixed healing, damage credit against pets, empowered casts and Frenzied Regeneration at zero Rage.",
          "Mass Dispel no longer removes Stealth.",
          "Pets can hit a champion who left Stealth earlier in the same turn.",
          "Rogues get Venom Flask, a poison for every enemy in range, and Crimson Vial, which heals 30% of max HP over 4 turns.",
          "Vanish now grants Shot in the Dark: the next Cheap Shot stuns for 2 turns.",
          "An Ambush proc now lasts 2 turns instead of 1. Each new proc restarts the timer.",
          "Warriors get Storm Bolt, a free hammer throw that stuns for 1 turn and gives Rage for the damage it deals.",
          "Dragon Roar's bleed and Wildfire Bomb's burn land even when a shield takes the whole hit.",
          "Every hit that lands now deals at least 1 damage before shields, including each strike of a multi-hit attack, damage over time, pets and equipment.",
          "Frenzied Regeneration heals even when you have only 1 to 3 Rage.",
          "The log says that Astral Shift is ready on the turn it becomes usable, not one turn late.",
          "Champions and pets now hit based on Accuracy minus Evasion, with a minimum of 15% and a maximum of 95%.",
          "Base Evasion is now 4% for Rogues, 2% for Mages, Druids and Hunters, 0% for Death Knights and 1% for everyone else.",
          "Bear Form reduces Evasion by 2 percentage points, leaving an unequipped Druid at 0%.",
          "Area attacks skip the accuracy roll, but Typhoon can still make them miss.",
          "Damage bonuses now apply before each champion or pet reduces the damage.",
          "Shadow Word: Death hits back only if the champion or pet that took the hit survives after healing.",
          "Vampiric Touch costs 30 Mana and lasts 4 turns.",
          "When Unstable Affliction is dispelled, it hits the carrier for 70% of the caster's Intellect plus d6 Shadow damage.",
          "Corruption now lasts 7 turns instead of 8.",
          "Unstable Affliction now lasts 8 turns instead of 10.",
          "Eviscerate deals 1.2 x Attack plus d10 again, after a short time at 1.5 x Attack.",
          "Runic Strike now deals 1.3 x Attack plus d6, up from 0.8 x Attack.",
          "Death Coil now costs 10 Runic Power instead of 15 and deals 0.9 x Attack plus d4, up from 0.7 x Attack.",
          "Empower Rune Weapon now gives 30 Runic Power instead of 20.",
          "The log shows a defense before what it stops, and weapon and pet hits right under the attack that caused them.",
          "When an immunity stops an attack, the log names it.",
          "The War Council box keeps its size, and totems show what they are.",
          "Pets and totems come, change and fall when the log says so, and a pet is called before anything can hit it.",
          "Mindgames, Apocalypse, Ice Block, Cyclone, Wildfire Bomb, Venom Flask, Dragon Roar, a Rogue's Stealth and the Death Knight's diseases have animations of their own.",
          "Druid form buttons are pointed plates, and buttons that summon something carry carved horns.",
        ],
      },
    ],
  },
  {
    number: "0.3.9",
    name: "New health and resource bars",
    date: "December 2026",
    lines: [
      "Every hit and heal has its own effect on the health bar, by damage school or by the healer's class. Criticals get a bigger one.",
      "New bars: blood for Health, moonlit water for Mana, hot iron for Rage and charged amber for Energy.",
      "Holy Light, Flash Heal, Penance, Wild Growth, Victory Rush, Kill Command and Thunderfury's heal can crit for 150%.",
      "Ice Block, Divine Shield and Unending Resolve end the crowd control you're in and block any more.",
      "Execute, Shadow Word: Death and Astral Shift go by the HP you had when the turn began.",
      "Cloak of Shadows stops Hammer of Justice, which is now Holy magic.",
      "The Capacitor Totem goes off before anything else and pulls champions out of stealth.",
      "Vanish lasts its full three turns, and a guarding boar takes the whole hit.",
      "Stealthed and Mindgamed have animations of their own.",
      "On a phone, the main page fits one screen.",
    ],
  },
  { number: "0.3.8", name: "Bars move with the log", lines: ["Health, shields and resources move when the log reaches the hit, not before it."] },
  { number: "0.3.7", name: "Animated status text", lines: ["Stuns, freezes, fears, forms and stealth each play their own animation on the champion's status."] },
  { number: "0.3.6", name: "Status on time", lines: ["A champion's status changes at the moment the log tells you why."] },
  { number: "0.3.5", name: "The log plays live", lines: ["The Combat Chronicle plays a turn out hit by hit instead of all at once."] },
  { number: "0.3.4", name: "The log in order", lines: ["Crowd control shows first, then dodges and protection, then everything else."] },
  { number: "0.3.3", name: "Damage schools in color", lines: ["Damage numbers glow in the color of their school, from Holy to Arcane."] },
  {
    number: "0.3.2",
    name: "Ability buttons",
    lines: [
      "Preferences lets you fight with buttons instead of typing. Pick an ability, then press Execute.",
      "Buttons show cooldowns, costs and which abilities are empowered.",
      "Choose your class and gear from your own champion card.",
    ],
  },
  {
    number: "0.2",
    name: "Steadier duels",
    lines: [
      "The game recovers when matchmaking fails or log lines go missing.",
      "The log names the right champion, even when both players pick the same class.",
      "Victory Rush heals for 1.3 x Attack, down from 1.6.",
    ],
  },
  { number: "0.1", name: "Duels on a phone", lines: ["The duel page fits a phone screen.", "An ability you can't use is refused before your turn is locked in."] },
  {
    number: "Before",
    name: "Epic gear",
    date: "Summer 2026",
    lines: [
      "Challenger's Chestplate, Scourgelord Chestplate, Unstable Arcanocrystal and Vial of Shadows.",
      "A summary of damage and healing after each duel.",
    ],
  },
];

// The labels that stay the same with every update.
window.WHATS_NEW_LABELS = {
  title: "What's new",
  earlier: "Earlier updates",
  showAll: "Show all of it",
  home: "Back to the main page",
  swing: "Tap the name to swing it.",
  changes: ["Ability", "What", "Before", "Now"],
  free: "Free",
  resource: "Runic Power",
  cooldown: "cooldown",
  noCooldown: "no cooldown",
  attack: "Attack",
  from: "from",
  hp: "HP",
};
