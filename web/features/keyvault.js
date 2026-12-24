// 키 보관함 — 키 칸 아래에 지금 쓰는 키와 고르기를 보여요. 쓰던 키나 고른 키를 못 쓰면 고칠 때까지 까닭이 남아요.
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

  const lines = new Map();
  for (const slot of SLOTS) {
    const text = make("span", "hint", { "aria-live": "polite" });
    const menu = make("select", "control control-compact");
    menu.addEventListener("change", () => choose(slot, menu.value));
    const line = make("div", "keyvault-line", {}, text, menu);
    line.hidden = true;
    TW.slot(`keyvault-${slot}`).append(line);
    lines.set(slot, { line, text, menu, drawn: "" });
  }

  // 멈춘 동안 대화 위에 남는 띠. 채팅과 음성이 다른 까닭으로 멈추면 한 줄씩이에요.
  const bars = [0, 1].map(() => {
    const text = make("span", "session-mismatch-text");
    const keep = make("button", "btn btn-xs", { type: "button" });
    const again = make("button", "btn btn-primary btn-xs", { type: "button" });
    const bar = make(
      "div",
      "session-mismatch-banner banner",
      { role: "status", "aria-live": "polite" },
      text,
      make("div", "session-mismatch-actions", {}, keep, again),
    );
    bar.hidden = true;
    TW.slot("keyvault-stop").append(bar);
    const row = { bar, text, keep, again, slot: "" };
    keep.addEventListener("click", async () => {
      keep.disabled = true;
      await choose(row.slot, "own");
      keep.disabled = false;
    });
    again.addEventListener("click", () => {
      const { line, menu } = lines.get(row.slot);
      TW.reveal(line.closest("details.panel"), menu);
    });
    return row;
  });

  // 단추 둘짜리 창. Esc 와 바깥 누르기는 「그대로」와 같아요. Tab 은 app.js 가 창 안에 가둬요.
  function question(id, onKeep, onGo) {
    const [title, about, note] = [make("h2", "modal-title", { id: `${id}Title` }), make("p", "hint"), make("p", "hint")];
    const names = make("ul", "keyvault-names");
    const keep = make("button", "btn", { type: "button" });
    const go = make("button", "btn btn-primary", { type: "button" });
    const node = make(
      "div",
      "modal-backdrop",
      { id, role: "dialog", "aria-modal": "true", "aria-labelledby": `${id}Title` },
      make("div", "modal-card", {}, make("div", "modal-head", {}, title), about, names, note, make("div", "btn-row", {}, keep, go)),
    );
    node.hidden = true;
    document.body.append(node);
    keep.addEventListener("click", onKeep);
    go.addEventListener("click", onGo);
    node.addEventListener("click", (ev) => ev.target === node && onKeep());
    node.addEventListener("keydown", (ev) => {
      if (ev.key !== "Escape") return;
      ev.stopPropagation();
      onKeep();
    });
    return {
      node,
      fill(name, heading, rows) {
        put(title, heading);
        put(about, info.words[`${name}_about`] || "");
        about.hidden = !about.textContent;
        names.replaceChildren(...rows.map((row) => make("li", "", {}, row)));
        put(note, say(`${name}_note`));
        put(keep, say(`${name}_keep`));
        put(go, say(`${name}_go`));
      },
      open() {
        node.hidden = false;
        keep.focus();
      },
    };
  }

  // 받기를 끄는 창. 멈출 연결이 있을 때만 열려요.
  const offWindow = question("keyVaultOff", closeOff, () => {
    closeOff();
    receive(false);
  });
  function askOff() {
    offWindow.fill("off", info.off.title, info.off.names);
    offWindow.open();
  }
  function closeOff() {
    offWindow.node.hidden = true;
    toggle.focus();
  }

  // 직접 넣은 키를 쓰던 칸에 보관함 키가 생기면 한 번 물어봐요. 답은 이 PC 의 설정에 남고, 답하기 전에는 직접 넣은 키 그대로예요.
  const moveWindow = question("keyVaultMove", () => answer("own", `${kind}_kept`), () => answer("auto", "ask_gone"));
  let kind = "ask"; // ask 는 직접 넣은 키를 쓰던 칸, need 는 지금 주소로 보낼 직접 넣은 키가 없는 칸이에요. 글이 달라서 따로 물어봐요.
  let asked = "";
  let shown = []; // 창에 보인 칸들. 여는 사이에 늘어난 칸까지 답한 것으로 치지 않아요.
  let answering = false;
  function askMove() {
    const own = info.ask.some((row) => row.own);
    const wanted = info.ask.filter((row) => row.own === own);
    const rows = wanted.map((row) => say("ask_row", row.label).replace("{name}", () => row.name));
    const now = JSON.stringify(rows);
    if (!rows.length) moveWindow.node.hidden = true; // 다른 창에서 이미 답했어요.
    if (!rows.length || answering || now === asked || document.querySelector(".modal-backdrop:not([hidden])")) return;
    asked = now;
    kind = own ? "ask" : "need";
    shown = wanted.map((row) => row.slot);
    moveWindow.fill(kind, say(`${kind}_title`), rows);
    moveWindow.open();
  }
  async function answer(way, said) {
    if (answering) return;
    answering = true;
    moveWindow.node.hidden = true;
    const wanted = Object.fromEntries(shown.map((slot) => [slot, way]));
    await TW.patchConfig({ key_vault_choose: wanted }, say(said)); // 저장하지 못하면 다음에 켤 때 다시 물어요.
    answering = false;
  }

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

  // 고를 수 있는 것: 자동 · 이 주소로 보낼 수 있는 보관함 키 모두 · 직접 넣은 키. 골라 둔 키가 없어졌으면 고를 수 없는 채로 보여요.
  function drawMenu(entry, found) {
    const at = info.slots[found.via] || found;
    const pin = found.pin === "vault" ? info.pick[found.via] : null;
    const rows = [["auto", say("auto")], ...at.keys.map((key) => [`vault:${key.id}`, say("pin_vault", key.label)])];
    if (pin && !at.keys.some((key) => key.id === pin.id)) rows.push([`vault:${pin.id}`, say("pin_vault", pin.label), true]);
    if (at.has_own || found.pin === "own") rows.push(["own", say("pin_own")]);
    const value = pin ? `vault:${pin.id}` : found.pin || "auto";
    const drawn = JSON.stringify([rows, value]);
    if (drawn !== entry.drawn) {
      entry.menu.replaceChildren(
        ...rows.map(([name, label, gone]) => make("option", "", { value: name, ...(gone ? { disabled: "" } : {}) }, label)),
      );
      entry.menu.value = value;
      entry.menu.setAttribute("aria-label", say("choose"));
      entry.drawn = drawn;
    }
  }

  function draw() {
    box.hidden = info.state === "none";
    toggle.checked = info.state !== "closed";
    put(toggleName, say("toggle"));
    put(about, aboutText());
    for (const [slot, entry] of lines) {
      const { line, text, menu } = entry;
      const found = info.slots[slot];
      const shared = slot === "openai_tts" && reuse.checked; // 채팅 키를 같이 쓰면 고르기는 채팅 쪽에서 해요. 멈췄을 때만 여기서도 고르게 해요.
      line.hidden = !found || (shared && !found.used && !found.stop);
      if (line.hidden) continue;
      text.className = `hint ${found.stop || (found.used && found.refused) ? "is-err" : found.used ? "is-ok" : ""}`;
      put(text, lineText(found));
      menu.hidden = shared && !found.stop;
      drawMenu(entry, found);
    }
    const stops = info.stops.filter((slot, i, all) => all.findIndex((other) => info.slots[other].stop === info.slots[slot].stop) === i);
    bars.forEach((row, i) => {
      row.slot = stops[i] || "";
      row.bar.hidden = !row.slot;
      if (!row.slot) return;
      const { stop, keep } = info.slots[row.slot];
      put(row.text, stop);
      put(row.again, say("again"));
      put(row.keep, keep);
      row.keep.hidden = !keep;
    });
  }

  // value 는 "auto" · "own" · "vault:<번호>". 칸의 고르기와 띠의 단추가 함께 써요.
  async function choose(name, value) {
    const entry = lines.get(name);
    const slot = info.slots[name].via;
    const key = (info.slots[slot] || info.slots[name]).keys.find((item) => `vault:${item.id}` === value);
    const done = key ? say("pinned_vault", key.label) : say(value === "own" ? "pinned_own" : "now_auto");
    entry.menu.disabled = true;
    const saved = await TW.patchConfig({ key_vault_choose: { [slot]: value } }, done);
    entry.menu.disabled = false;
    if (saved) return;
    entry.drawn = ""; // 저장하지 못했으면 원래대로 보여요.
    draw();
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

  async function receive(on) {
    toggle.disabled = true;
    await TW.patchConfig({ key_vault: on }, say(on ? "toggled_on" : "toggled_off"));
    toggle.disabled = false;
    draw(); // 저장하지 못했으면 원래대로 보여요.
  }
  toggle.addEventListener("change", () => {
    if (toggle.checked || !info.off.names.length) return void receive(toggle.checked);
    toggle.checked = true; // 창에서 끄기로 할 때까지는 켜진 채예요.
    askOff();
  });
  reuse.addEventListener("change", () => info && draw());
  TW.onState((data) => {
    const next = data.features && data.features.keyvault;
    if (!next) return;
    const was = info;
    info = next;
    draw();
    askMove();
    tellBackToVault(was);
  });
})();
