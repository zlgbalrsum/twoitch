// 수다 정도 3단계와 움직이는 화면의 간격 — TW.slot("chatter") 자리에 그려요. 고를 값은 서버(app/features/chatter.py)가 준 표를 써요.
(() => {
  const SLIDERS = { cooldown_sec: "cooldownSec", threshold: "diffThreshold", stability_sec: "settleSec" };
  const slot = TW.slot("chatter");
  const slider = (key) => document.getElementById(SLIDERS[key]);
  let levels = [];
  let loading = false;
  let saving = Promise.resolve();

  function make(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...children);
    return node;
  }

  const nowText = make("span", { class: "range-val", id: "chatterNow", "aria-live": "polite" });
  const hint = make("p", { class: "hint", id: "chatterHint" });
  const box = make("div", { class: "seg seg-3", id: "chatterLevels", role: "radiogroup", "aria-labelledby": "chatterLabel", "aria-describedby": "chatterHint" });
  const field = make("div", { class: "field", hidden: "" },
    make("div", { class: "field-head" }, make("span", { class: "field-label", id: "chatterLabel" }, "수다 정도"), nowText),
    box,
    hint,
  );
  const moving = make("select", { class: "control", id: "movingSec", "aria-describedby": "movingHint" });
  const movingField = make("div", { class: "field", hidden: "" },
    make("label", { class: "field-label", for: "movingSec" }, "계속 움직이는 화면 (달리기 · 영상)"),
    moving,
    make("p", { class: "hint", id: "movingHint" }, "멈추지 않는 화면을 얼마나 자주 저절로 AI 에 보낼지예요. 보내게 고르면 장면이 바뀐 뒤의 반응도 빨라지고, 보내는 횟수와 요금이 늘어요. 저절로 보내지 않아도 「지금 보기」를 누르면 그때 봐요."),
  );
  slot.append(field, movingField);

  function showMoving() {
    const now = String(TW.getConfig()?.moving_sec ?? "");
    if (!movingField.hidden && now && ![...moving.options].some((item) => item.value === now)) {
      moving.append(make("option", { value: now }, `${now}초에 한 번`)); // 설정 파일에서 직접 맞춘 값
    }
    moving.value = now;
  }

  moving.addEventListener("change", async () => {
    const sec = Number(moving.value);
    moving.disabled = true;
    await TW.patchConfig({ moving_sec: sec }, sec ? "계속 움직이는 화면을 보내는 간격을 바꿨어요." : "이제 계속 움직이는 화면은 저절로 보내지 않아요.");
    moving.disabled = false;
    showMoving(); // 저장하지 못했으면 원래대로 보여요.
  });

  function readSliders() {
    return Object.fromEntries(Object.keys(SLIDERS).map((key) => [key, Number(slider(key).value)]));
  }

  function moveSliders(values) {
    for (const key of Object.keys(SLIDERS)) slider(key).value = String(values[key]);
    slider("cooldown_sec").dispatchEvent(new Event("input", { bubbles: true })); // 옆의 숫자와 움직임 막대가 따라와요.
  }

  function isNow(values) {
    const now = readSliders();
    return Object.keys(SLIDERS).every((key) => Math.abs(values[key] - now[key]) < 0.001);
  }

  function show() {
    const level = levels.find(isNow);
    for (const input of box.querySelectorAll("input")) input.checked = Boolean(level) && input.value === level.id;
    nowText.textContent = level ? level.label : "직접 맞춤";
    hint.textContent = level
      ? `아무리 잦아도 ${level.cooldown_sec}초에 한 번이에요. 자주 말할수록 AI 요금이 늘어요.`
      : "아래 셋을 직접 맞춘 상태예요. 단추를 누르면 셋이 함께 바뀌어요.";
  }

  async function choose(level) {
    const values = Object.fromEntries(Object.keys(SLIDERS).map((key) => [key, level[key]]));
    moveSliders(values);
    // 빠르게 이어 눌러도 누른 차례대로 저장해요.
    const saved = await (saving = saving.then(() => TW.patchConfig(values, `수다 정도를 「${level.label}」로 바꿨어요.`)));
    if (!saved && isNow(values)) moveSliders(TW.getConfig()); // 그사이 다른 값으로 옮겼으면 그대로 둬요.
  }

  async function load() {
    if (levels.length || loading) return;
    loading = true;
    try {
      const found = await TW.apiFetch("/api/chatter/levels");
      levels = found.levels;
      moving.append(...found.moving.map((item) => make("option", { value: String(item.sec) }, item.label)));
    } catch {
      return; // 다음에 설정을 받을 때 다시 물어봐요.
    } finally {
      loading = false;
    }
    for (const level of levels) {
      const input = make("input", { type: "radio", name: "chatterLevel", value: level.id });
      input.addEventListener("change", () => choose(level));
      box.append(make("label", { class: "seg-item" }, input, make("span", {}, level.label)));
    }
    field.hidden = false;
    movingField.hidden = false;
    show();
    showMoving();
  }

  for (const key of Object.keys(SLIDERS)) slider(key).addEventListener("input", show);
  // 본 화면이 새 설정으로 막대를 옮긴 다음에 봐요.
  TW.onConfig(() => {
    load();
    setTimeout(show, 0);
    setTimeout(showMoving, 0);
  });
})();
