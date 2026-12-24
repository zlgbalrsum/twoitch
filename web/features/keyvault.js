// 키 보관함 — 키 칸 아래에 지금 쓰는 키와 고르기를 보여요. 고른 키를 못 쓰면 고칠 때까지 까닭이 남아요.
// 보관함이 없는 PC 에서는 멈춘 것이 있을 때만 그려요. 키 값은 화면에 안 와요. 글은 app/vault_text.py 가 원본이에요.
(() => {
  "use strict";
  const box = TW.slot("keyvault");
  if (!box) return;
  const SLOTS = ["openai", "gemini", "vertex", "elevenlabs", "openai_tts"];
  const reuse = document.getElementById("chkOpenaiTtsReuse");

  function make(tag, className, attrs = {}, ...inside) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...inside);
    return node;
  }

  let info = null;
  const say = (name, label = "") => info.words[name].replace("{label}", () => label);

  const toggle = make("input", "", { type: "checkbox", id: "chkKeyVault" });
  const toggleName = make("span", "");
  const about = make("p", "hint", { id: "keyVaultAbout", "aria-live": "polite" });
  toggle.setAttribute("aria-describedby", "keyVaultAbout");
  box.append(make("label", "check-row", {}, toggle, toggleName), about);
  box.hidden = true;

  const PICKS = ["vault", "own", "auto"];
  const lines = new Map();
  for (const slot of SLOTS) {
    const text = make("span", "hint", { "aria-live": "polite" });
    const links = {};
    for (const pick of PICKS) {
      links[pick] = make("button", "link-btn", { type: "button" });
      links[pick].addEventListener("click", () => choose(slot, pick));
    }
    const line = make("div", "keyvault-line", {}, text, ...PICKS.map((pick) => links[pick]));
    line.hidden = true;
    TW.slot(`keyvault-${slot}`).append(line);
    lines.set(slot, { line, text, links });
  }

  // 멈춘 동안 대화 위에 남는 띠. 단추는 그 키 칸으로 가요.
  const stopText = make("span", "session-mismatch-text");
  const again = make("button", "btn btn-primary btn-xs", { type: "button" });
  const stopBar = make(
    "div",
    "session-mismatch-banner banner",
    { role: "status", "aria-live": "polite" },
    stopText,
    make("div", "session-mismatch-actions", {}, again),
  );
  stopBar.hidden = true;
  TW.slot("keyvault-stop").append(stopBar);
  again.addEventListener("click", () => {
    const slot = info.stops[0];
    if (!slot) return;
    const { line, links } = lines.get(slot);
    TW.reveal(line.closest("details.panel"), PICKS.map((pick) => links[pick]).find((link) => !link.hidden));
  });

  function aboutText() {
    if (info.state === "closed") return say("about_closed");
    if (info.state === "on") return say("about_on");
    return say(Object.values(info.slots).some((found) => found.used) ? "about_off_held" : "about_off");
  }

  function put(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }

  function lineText(found) {
    if (found.stop) return found.stop;
    if (!found.used) return say(found.pin === "own" ? "own_pinned" : "own");
    if (found.refused) return say("used_refused", found.label);
    return say(found.pin ? "used_pinned" : "used", found.label);
  }

  function draw() {
    box.hidden = info.state === "none";
    toggle.checked = info.state !== "closed";
    put(toggleName, say("toggle"));
    put(about, aboutText());
    for (const [slot, { line, text, links }] of lines) {
      const found = info.slots[slot];
      const shared = slot === "openai_tts" && reuse.checked; // 채팅 키를 같이 쓰면 고르기는 채팅 쪽에서 해요. 멈췄을 때만 여기서도 고르게 해요.
      line.hidden = !found || (shared && !found.used && !found.stop);
      if (line.hidden) continue;
      text.className = `hint ${found.stop || (found.used && found.refused) ? "is-err" : found.used ? "is-ok" : ""}`;
      put(text, lineText(found));
      const at = info.slots[found.via] || found;
      const mine = found.used && !found.pin;
      links.vault.hidden = (shared && !found.stop) || !at.offer || (found.used && Boolean(found.pin));
      links.own.hidden = (shared && !found.stop) || !at.has_own || (found.pin === "own" && !found.stop);
      links.auto.hidden = (shared && !found.stop) || !found.pin;
      put(links.vault, mine ? say("pin_this") : say("pin_vault", at.offer ? at.offer.label : ""));
      put(links.own, say("pin_own"));
      put(links.auto, say("auto"));
    }
    stopBar.hidden = !info.stops.length;
    put(stopText, info.stops.map((slot) => info.slots[slot].stop).filter((text, i, all) => all.indexOf(text) === i).join(" "));
    put(again, say("again"));
  }

  async function choose(line, pick) {
    const { links } = lines.get(line);
    const slot = info.slots[line].via;
    const offer = (info.slots[slot] || info.slots[line]).offer;
    const own = info.own.filter((name) => name !== slot);
    const picks = { ...info.pick };
    delete picks[slot];
    if (pick === "own") own.push(slot);
    if (pick === "vault") picks[slot] = offer;
    const done = pick === "vault" ? say("pinned_vault", offer.label) : say(pick === "own" ? "pinned_own" : "now_auto");
    for (const link of Object.values(links)) link.disabled = true;
    await TW.patchConfig({ key_vault_own: own, key_vault_pick: picks }, done);
    for (const link of Object.values(links)) link.disabled = false;
  }

  // 직접 넣은 키를 지워서 자동으로 돌아간 때. 앞으로 어느 키로 나가는지 그 자리에서 알려요.
  function tellBackToVault(was) {
    if (!was) return;
    for (const slot of SLOTS) {
      const [old, now] = [was.slots[slot], info.slots[slot]];
      if (old && now && old.pin === "own" && old.has_own && !now.has_own && !now.pin && now.used && now.via === slot) {
        TW.toast(say("back_to_vault", now.label), "info");
      }
    }
  }

  toggle.addEventListener("change", async () => {
    toggle.disabled = true;
    await TW.patchConfig({ key_vault: toggle.checked }, say(toggle.checked ? "toggled_on" : "toggled_off"));
    toggle.disabled = false;
    draw(); // 저장하지 못했으면 원래대로 보여요.
  });
  reuse.addEventListener("change", () => info && draw());
  TW.onState((data) => {
    const next = data.features && data.features.keyvault;
    if (!next) return;
    const was = info;
    info = next;
    draw();
    tellBackToVault(was);
  });
})();
