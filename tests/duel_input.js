// Real template and assets with controlled Socket.IO delivery, including delayed callbacks.
const handlers = {}, sent = [];
window.io = () => ({
  on(event, fn) { (handlers[event] ??= []).push(fn); },
  emit(event, data, ack) { sent.push({ event, data, ack }); },
});
function receive(event, ...args) { handlers[event].forEach(fn => fn(...args)); }
function start(key, phase = "combat") {
  receive("duel_role", "P1", key);
  receive("duel_prep_options", { abilities: fixture.abilities });
  receive("duel_snapshot", { ...fixture.snapshots[key], phase });
}
function mode(value) {
  document.querySelector('#mgPrefs input[value="' + value + '"]').click();
}
function tile(cmd) { return document.querySelector('[data-cmd="' + cmd + '"]'); }
function check(ok, label) { if (!ok) throw Error(label); }
function reply(request, status, extra = {}) { request.ack({ ...request.data, status, ...extra }); }

function testInput() {
  mode("buttons");
  start("mage", "prep");
  cmdInput.value = "/class mage";
  sendBtn.click();
  cmdInput.value = "/item weapon wand_of_fire";
  cmdInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  lockBtn.click();
  check(sent.length === 3 && sent[0].data.class_id === "mage" &&
    sent[1].data.items.weapon === "wand_of_fire" && sent[2].event === "duel_lock_in", "prep");
  sent.length = 0;
  for (const key of Object.keys(fixture.snapshots)) {
    start(key);
    const expected = Object.entries(fixture.abilities).filter(([, a]) =>
      a.classes?.includes(key) && !a.tags.includes("passive"));
    check(expected.every(([cmd]) => tile(cmd)) && tile("basic_attack") &&
      document.querySelectorAll(".mg-tile").length === expected.length + 1, key + " catalog");
    check(sendBtn.disabled && lockBtn.disabled, key + " initial state");
    tile(expected[0][0]).click();
    check(!sendBtn.disabled && !sent.length, key + " selection");
  }
  start("mage");
  const snap = (turn, extra = {}) => receive("duel_snapshot", { ...fixture.snapshots.mage, turn, ...extra });
  snap(0, { friendly_cooldowns: { blink: 2 } });
  tile("blink").click();
  check(sendBtn.disabled, "cooldown");
  tile("fireball").click();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "1" }));
  check(tile("basic_attack").classList.contains("is-selected") && !sent.length, "hotkey");
  passBtn.click();
  check(passBtn.classList.contains("mg-selected") && !sent.length, "Pass must wait");
  sendBtn.click();
  sendBtn.click();
  mode("text");
  passBtn.click();
  check(sent.length === 1 && sent[0].event === "duel_action" &&
    sent[0].data.ability_id === "pass_turn" && sendBtn.disabled, "pending");
  reply(sent[0], "accepted", { match_id: "other" });
  reply(sent[0], "rejected", { turn: 10 });
  check(passBtn.disabled, "wrong scope");
  receive("duel_system", "Action received. Pass Turn");
  reply(sent[0], "rejected");
  check(!sendBtn.disabled, "retry in text mode");
  cmdInput.value = "Fire Blast";
  cmdInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  mode("buttons");
  reply(sent[0], "accepted");
  check(sent[1].data.ability_id === "Fire Blast" && passBtn.disabled, "late same-turn reply");
  reply(sent[1], "rate_limited");
  tile("fireball").click();
  sendBtn.click();
  reply(sent[2], "accepted");
  mode("text");
  passBtn.click();
  mode("buttons");
  snap(0);
  check(sent.length === 3 && passBtn.disabled && tile("fireball").disabled, "accepted");
  snap(1);
  snap(0, { your_action: "pass_turn" });
  passBtn.click();
  sendBtn.click();
  check(sent[3].data.turn === 1, "stale turn");
  snap(2);
  reply(sent[3], "accepted");
  check(!passBtn.disabled && sendBtn.disabled, "late turn reply");
  snap(2, { your_action: "fireball" });
  check(passBtn.disabled, "snapshot restored acceptance");
  snap(3, { phase: "ended" });
  snap(3);
  check(document.body.dataset.mgBar === "off", "ended");
  start("warrior");
  tile("execute").click();
  sendBtn.click();
  start("druid");
  reply(sent[4], "accepted");
  snap(4, { your_action: "fireball" });
  check(!tile("maul").disabled && sendBtn.disabled, "consecutive duels");
  tile("maul").click();
  sendBtn.click();
  reply(sent[5], "rejected");
  tile("bear").click();
  sendBtn.click();
  reply(sent[6], "duplicate", { ability_id: "pass_turn" });
  check(passBtn.disabled && passBtn.classList.contains("mg-selected"), "duplicate");
  receive("duel_system", "Closed", { match_id: "druid", closed: true });
  receive("duel_snapshot", fixture.snapshots.druid);
  check(document.body.dataset.mgBar === "off", "room closed");
  start("mage");
  mode("text");
  passBtn.click();
  check(sent[7].data.ability_id === "pass_turn", "text Pass");
  reply(sent[7], "accepted");
  mode("buttons");
  check(passBtn.disabled && sendBtn.disabled, "text acceptance");
  receive("duel_system", "Duel ended.", { match_id: "mage", log_length: 0 });
  snap(0);
  check(document.body.dataset.mgBar === "off", "terminal notice without final snapshot");
  start("warrior");
  passBtn.click();
  sendBtn.click();
  receive("disconnect");
  reply(sent[8], "accepted");
  check(document.body.dataset.mgBar === "off" && localStorage.getItem("mkg-input-mode") === "buttons", "disconnect");
  start("druid");
}

document.addEventListener("DOMContentLoaded", () => {
  try {
    testInput();
    document.title = "PASS - combat input";
  } catch (error) {
    document.title = "FAIL - " + error.message;
    throw error;
  }
});
