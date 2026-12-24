// 누르고 말하기 — TW.slot("ptt") 자리에 그려요. 듣는 중 불빛은 맨 위 띠의 상태 칸에 넣어요.
(() => {
  const slot = TW.slot("ptt");
  let cfg = null;
  let live = {}; // 서버가 알려 준 지금 상태: 고른 값 · 키를 잡았는지 · 듣는 중인지 · 모델 받는 중인지
  let ready = null; // 마이크와 두 길을 지금 쓸 수 있는지
  let picking = false; // 새 키를 기다리는 중
  let problem = ""; // 고르다 난 문제
  let working = Promise.resolve(); // 빠르게 이어 골라도 고른 차례대로 하나씩 해요.

  function make(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...children);
    return node;
  }

  const toggle = make("input", { type: "checkbox", class: "switch", id: "pttEnabled", "aria-describedby": "pttHint" });
  const pickButton = make("button", { type: "button", class: "btn btn-sm hotkey-pick", id: "pttPick", title: "눌러서 새 키 고르기", "aria-labelledby": "pttKeyLabel pttPick", "aria-describedby": "pttKeyHint" });
  const keyHint = make("p", { class: "hint", id: "pttKeyHint", role: "status", hidden: "" });
  const wayHint = make("p", { class: "hint", id: "pttWayHint" });
  const modelButton = make("button", { type: "button", class: "btn btn-sm", id: "pttModel" });
  const modelRow = make("div", { class: "btn-row", hidden: "" }, modelButton);
  const mainHint = make("p", { class: "hint", id: "pttHint", role: "status" });
  const way = (value, name) => make("label", { class: "seg-item" }, make("input", { type: "radio", name: "pttWay", value }), make("span", {}, name));
  const ways = make("div", { class: "seg seg-2", role: "radiogroup", "aria-labelledby": "pttWayLabel", "aria-describedby": "pttWayHint" }, way("api", "AI 열쇠로"), way("local", "PC 안에서"));
  slot.append(
    make("details", { class: "panel", id: "panelPtt", open: "" },
      make("summary", { class: "panel-summary" }, "누르고 말하기"),
      make("div", { class: "panel-body" },
        make("label", { class: "check-row" }, toggle, make("span", {}, "키를 누르고 있는 동안 듣기")),
        mainHint,
        make("div", { class: "field" },
          make("div", { class: "hotkey-line" }, make("span", { class: "field-label", id: "pttKeyLabel" }, "누를 키"), pickButton),
          keyHint),
        make("div", { class: "field" }, make("span", { class: "field-label", id: "pttWayLabel" }, "받아쓰는 곳"), ways, wayHint, modelRow))));

  const lamp = make("span", { class: "ptt-lamp", id: "pttLamp", hidden: "" });
  document.getElementById("statusPill").append(lamp);

  const picked = (from) => Object.fromEntries(Object.entries(from).filter(([name]) => name.startsWith("ptt_")));

  function setHint(node, text, warn = false) {
    if (node.textContent !== text) node.textContent = text;
    node.classList.toggle("is-warn", warn);
    node.hidden = !text;
  }

  function mainText() {
    if (ready && ready.mic) return [ready.mic, true];
    if (!cfg.ptt_enabled) return ["꺼 두면 마이크를 열지 않아요. 켜도 키를 누르고 있는 동안만 들어요.", false];
    if (!cfg.ptt_key) return ["누를 키를 골라 주세요.", true];
    if (!cfg.ptt_way) return ["어디서 받아쓸지 골라 주세요.", true];
    if (live.ptt_way && live.ptt_key === cfg.ptt_key && live.ptt_enabled && !live.held) return [`${cfg.ptt_key} 키를 못 잡았어요. 다른 프로그램이 쓰고 있어요. 다른 키를 골라 주세요.`, true];
    return [`${cfg.ptt_key} 키를 누르고 있는 동안 말하고, 떼면 채팅으로 보내요. 한 번에 30초까지예요. 스피커로 들으면 캐릭터 목소리도 같이 들어가요.`, false];
  }

  function wayText() {
    if (!ready) return "";
    if (cfg.ptt_way === "api") return `소리가 바깥(${ready.api.to})으로 나가요. ${ready.api.cost} 한 번 말할 때마다 전송 횟수도 하나 더 써요.`;
    if (cfg.ptt_way === "local") return (!ready.local.can_download && ready.local.why) || "무료이고 소리가 PC 밖으로 안 나가요. 받아쓰는 동안 CPU 를 써요.";
    return `「AI 열쇠로」는 소리가 바깥(${ready.api.to})으로 나가고 돈이 들어요. 「PC 안에서」는 무료이고 밖으로 안 나가요.`;
  }

  function show() {
    if (!cfg) return;
    toggle.checked = Boolean(cfg.ptt_enabled);
    for (const radio of ways.querySelectorAll("input")) radio.checked = radio.value === cfg.ptt_way;
    pickButton.textContent = picking ? "키 기다리는 중" : cfg.ptt_key || "고르기";
    pickButton.classList.toggle("is-picking", picking);
    setHint(mainHint, ...mainText());
    setHint(keyHint, picking ? "새 키를 눌러 주세요. Ctrl · Alt · Shift 를 함께 눌러도 돼요. 그만두려면 Esc 예요." : problem, !picking);
    setHint(wayHint, wayText(), Boolean(ready && cfg.ptt_way === "local" && ready.local.why && !ready.local.can_download));
    modelRow.hidden = !(ready && cfg.ptt_way === "local" && ready.local.can_download);
    modelButton.disabled = Boolean(live.downloading);
    modelButton.textContent = live.downloading ? "모델 받는 중 (몇 분 걸려요)" : `받아쓰기 모델 받기${ready ? ` (약 ${ready.local.mb}MB)` : ""}`;
    lamp.hidden = !live.doing;
    lamp.dataset.doing = live.doing || "";
    lamp.textContent = live.doing === "listening" ? "듣는 중" : live.doing ? "받아쓰는 중" : "";
  }

  async function check() {
    try {
      ready = await TW.apiFetch("/api/ptt/ready");
    } catch {
      return; // 다음에 설정을 받을 때 다시 물어봐요.
    }
    show();
  }

  // 저장이 안 됐으면 cfg 가 그대로라 화면도 앞 값으로 돌아가요.
  async function store(values, done) {
    if (await TW.patchConfig(values, done)) cfg = { ...cfg, ...values };
  }

  function save(values, done) {
    problem = "";
    working = working.then(() => store(values, done)).then(show);
  }

  toggle.addEventListener("change", () => save({ ptt_enabled: toggle.checked }, toggle.checked ? "누르고 말하기를 켰어요." : "누르고 말하기를 껐어요."));
  ways.addEventListener("change", (ev) => save({ ptt_way: ev.target.value }, ev.target.value === "api" ? "이제 AI 열쇠로 받아써요." : "이제 PC 안에서 받아써요."));
  modelButton.addEventListener("click", async () => {
    modelButton.disabled = true;
    try {
      await TW.apiFetch("/api/ptt/model", { method: "POST", body: {} });
    } catch (err) {
      TW.toast(err.message, "err");
      show();
    }
  });

  // --- 키 고르기 ---
  async function tryKey(typed) {
    problem = "";
    try {
      const { key, free } = await TW.apiFetch("/api/hotkeys/check", { method: "POST", body: { key: typed } });
      if (key === cfg.hotkey_capture || key === cfg.hotkey_pause) problem = `${key} 키는 「${key === cfg.hotkey_capture ? "지금 보기" : "일시정지"}」에서 쓰고 있어요.`;
      else if (key !== cfg.ptt_key && !free) problem = `${key} 키를 못 잡았어요. 다른 프로그램이 쓰고 있어요. 다른 키를 골라 주세요.`;
      else if (key !== cfg.ptt_key) await store({ ptt_key: key }, `누르고 말하기 키를 ${key} 로 바꿨어요.`);
    } catch (err) {
      problem = err.message;
    }
    show();
  }

  function pick(on) {
    picking = on;
    if (on) document.addEventListener("keydown", catchKey, true);
    else document.removeEventListener("keydown", catchKey, true);
    show();
  }

  function catchKey(ev) {
    if (ev.key === "Tab") return; // 다음 칸으로 가면 고르기도 끝나요.
    ev.preventDefault();
    ev.stopImmediatePropagation();
    const code = String(ev.code || ev.key || "");
    if (ev.repeat || /^(Control|Shift|Alt|Meta|OS)/.test(code)) return; // 함께 누르는 키만 눌린 상태예요.
    pick(false);
    if (ev.key === "Escape") return;
    const mods = [ev.ctrlKey && "Ctrl", ev.altKey && "Alt", ev.shiftKey && "Shift", ev.metaKey && "Win"].filter(Boolean);
    const typed = [...mods, code.replace(/^(Key|Digit)(?=.$)/, "")].join("+"); // 한글 자판이어도 같은 글자예요.
    working = working.then(() => tryKey(typed));
  }

  pickButton.addEventListener("click", () => {
    pickButton.focus();
    pick(!picking);
  });
  pickButton.addEventListener("blur", () => picking && pick(false));

  TW.onConfig((next) => {
    cfg = { ...next, ...picked(live) }; // 늦게 온 옛 설정이 새 상태를 덮지 않게 해요.
    show();
    check(); // 연결을 바꾸면 소리가 가는 곳도 바뀌어요.
  });
  TW.onState((data) => {
    const was = live;
    live = (data.features && data.features.ptt) || {};
    if (cfg) cfg = { ...cfg, ...picked(live) };
    if (was.downloading && !live.downloading) check();
    show();
  });
})();
