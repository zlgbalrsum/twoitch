// 키 보관함 — 키 칸 아래에 「보관함에서 가져옴 · 이름표」를 보여요. 보관함이 없는 PC 에서는 아무것도 안 그려요. 키 값은 화면에 안 와요.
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

  const toggle = make("input", "", { type: "checkbox", id: "chkKeyVault" });
  const about = make("p", "hint", { id: "keyVaultAbout", "aria-live": "polite" });
  toggle.setAttribute("aria-describedby", "keyVaultAbout");
  box.append(make("label", "check-row", {}, toggle, make("span", "", {}, "키 보관함에서 받기")), about);
  box.hidden = true;

  const lines = new Map();
  for (const slot of SLOTS) {
    const text = make("span", "hint", { "aria-live": "polite" });
    const link = make("button", "link-btn", { type: "button" });
    const line = make("div", "keyvault-line", {}, text, link);
    line.hidden = true;
    link.addEventListener("click", () => choose(slot));
    TW.slot(`keyvault-${slot}`).append(line);
    lines.set(slot, { line, text, link });
  }

  let info = { state: "none", slots: {}, own: [] };

  function aboutText() {
    if (info.state === "closed") return "보관함에 등록한 키를 받지 않아요. 이 앱에 넣은 키만 써요.";
    if (info.state === "on") return "보관함에 등록한 키를 알아서 받아 써요. 이 앱에 넣은 키는 지우지 않아요.";
    return Object.keys(info.slots).length
      ? "보관함이 꺼져 있어서, 받아 둔 키를 이 앱을 끌 때까지 써요."
      : "보관함이 꺼져 있어서 이 앱에 넣은 키를 써요. 보관함을 켜면 알아서 이어져요.";
  }

  function put(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }

  function draw() {
    box.hidden = info.state === "none";
    toggle.checked = info.state !== "closed";
    put(about, aboutText());
    for (const [slot, { line, text, link }] of lines) {
      const found = info.slots[slot];
      const shared = slot === "openai_tts" && reuse.checked; // 채팅 키를 같이 쓰면 고르기는 채팅 쪽에서 해요.
      line.hidden = !found || (shared && !found.used);
      if (line.hidden) continue;
      text.className = `hint ${found.used ? (found.refused ? "is-err" : "is-ok") : ""}`;
      if (!found.used) put(text, "직접 넣은 키를 써요");
      else if (found.refused) put(text, `보관함의 「${found.label}」 키가 거절됐어요`);
      else put(text, `보관함에서 가져옴 · ${found.label}`);
      link.hidden = shared || (found.used && !found.has_own);
      put(link, found.used ? "직접 넣은 키 쓰기" : `보관함의 「${found.label}」 쓰기`);
    }
  }

  async function choose(slot) {
    const { link } = lines.get(slot);
    const own = info.slots[slot].used;
    link.disabled = true;
    await TW.patchConfig(
      { key_vault_own: own ? [...info.own, slot] : info.own.filter((name) => name !== slot) },
      own ? "이제 직접 넣은 키를 써요" : "이제 보관함의 키를 써요",
    );
    link.disabled = false;
  }

  toggle.addEventListener("change", async () => {
    toggle.disabled = true;
    await TW.patchConfig({ key_vault: toggle.checked }, toggle.checked ? "이제 보관함에서 키를 받아요" : "이제 보관함에서 키를 받지 않아요");
    toggle.disabled = false;
    draw(); // 저장하지 못했으면 원래대로 보여요.
  });
  reuse.addEventListener("change", draw);
  TW.onState((data) => {
    const next = data.features && data.features.keyvault;
    if (!next) return;
    info = next;
    draw();
  });
})();
