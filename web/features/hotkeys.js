// 단축키 바꾸기 — TW.slot("hotkeys") 자리에 그려요. 바뀐 키 이름은 [data-hotkey] 에 넣어요(kbd · span 은 글자, 단추는 title 과 aria-keyshortcuts).
(() => {
  const ACTIONS = { capture: "지금 보기", pause: "일시정지 · 대리 플레이 멈춤" };
  const slot = TW.slot("hotkeys");
  let keys = {}; // 기능마다의 지금 키 이름. 서버 상태가 원본이에요(다른 창에서 바꾸면 상태만 와요).
  let state = {};
  let picking = ""; // 새 키를 기다리는 기능
  let working = Promise.resolve(); // 빠르게 이어 골라도 고른 차례대로 하나씩 해요.
  let problems = {}; // 고르다 난 문제. 다시 고르거나 키 사정이 바뀌면 지워요.
  let seen = ""; // 마지막으로 그린 키 사정

  function make(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...children);
    return node;
  }

  const rows = {};
  for (const [action, label] of Object.entries(ACTIONS)) {
    const [labelId, pickId, hintId] = ["Label", "Pick", "Hint"].map((part) => `hotkey${part}-${action}`);
    const button = make("button", {
      type: "button", class: "btn btn-sm hotkey-pick", id: pickId, title: "눌러서 새 키 고르기", disabled: "", "aria-labelledby": `${labelId} ${pickId}`, "aria-describedby": hintId,
    });
    const off = make("button", { type: "button", class: "btn btn-sm", id: `hotkeyOff-${action}`, "aria-label": `${label} 단축키 끄기`, disabled: "" }, "끄기");
    const hint = make("p", { class: "hint", id: hintId, role: "status", hidden: "" });
    const line = make("div", { class: "hotkey-line" }, make("span", { class: "field-label", id: labelId }, label), button, off);
    rows[action] = { button, off, hint, node: make("div", { class: "field" }, line, hint) };
  }
  slot.append(
    make("details", { class: "panel", id: "panelHotkeys", open: "" },
      make("summary", { class: "panel-summary" }, "단축키"),
      make("div", { class: "panel-body" },
        ...Object.values(rows).map((row) => row.node),
        make("p", { class: "hint" }, "게임 창이 앞에 있어도 먹어요. 게임과 겹치지 않게 보기나 대리 플레이를 하는 동안만 잡아요."),
      ),
    ),
  );

  // 이전 서버에서 받은 설정이 남아 있어도 창 복구 단축키를 가로채지 않아요.
  const windowReset = "Ctrl+Alt+0";
  const keyOf = (action) => keys[action] === windowReset ? "" : String(keys[action] || "");
  // 잡았는지는 상태가 적힌 그 키의 이야기예요. 방금 바꾼 키면 다음 상태를 기다려요.
  const isLost = (action) =>
    Boolean(state.hotkeys_wanted && keyOf(action) && state.hotkeys && !state.hotkeys[action] && state.hotkey_names?.[action] === keyOf(action));

  function showNames() {
    for (const node of document.querySelectorAll("[data-hotkey]")) {
      const key = keyOf(node.dataset.hotkey);
      if (node.tagName === "KBD") {
        node.textContent = key;
      } else if (node.tagName === "BUTTON") {
        node.title = (globalThis.TWControls?.titleOf(node) ?? node.title).replace(/ \([^()]*\)$/, "") + (key ? ` (${key})` : "");
        if (key) node.setAttribute("aria-keyshortcuts", key.replace("Ctrl", "Control"));
        else node.removeAttribute("aria-keyshortcuts");
      } else {
        node.textContent = key ? `${key} 키` : "「자동 진행 멈춤」 단추"; // 뒤에 「를 누르면」이 이어져요.
      }
    }
  }

  function hintOf(action) {
    if (picking === action) {
      const busy = state.hotkeys_wanted ? " 보는 동안에는 지금 쓰는 키를 누르면 그 일이 먼저 돼요." : "";
      return [`새 키를 눌러 주세요. Ctrl · Alt · Shift 를 함께 눌러도 돼요. 그만두려면 Esc 예요.${busy}`, false];
    }
    if (problems[action]) return [problems[action], true];
    if (keys[action] === windowReset) return ["Ctrl+Alt+0은 창 크기를 복구하는 키예요. 다른 키를 골라 주세요.", true];
    if (isLost(action)) return [`${keyOf(action)} 키를 못 잡았어요. 다른 프로그램이 쓰고 있어요. 다른 키를 골라 주세요.`, true];
    if (action === "pause" && !keyOf(action)) return ["꺼 두면 게임 중에는 키로 멈출 수 없어요. 투위치 창의 단추로 멈춰 주세요.", false];
    return ["", false];
  }

  function show() {
    if (keys.capture === undefined) return; // 설정도 상태도 아직 못 받았어요.
    for (const action of Object.keys(ACTIONS)) {
      const { button, off, hint } = rows[action];
      button.textContent = picking === action ? "키 기다리는 중" : keyOf(action) || "꺼짐";
      button.classList.toggle("is-picking", picking === action);
      button.disabled = false;
      off.disabled = !keyOf(action);
      const [text, warn] = hintOf(action);
      if (hint.textContent !== text) hint.textContent = text;
      hint.classList.toggle("is-warn", warn);
      hint.hidden = !text;
    }
  }

  function pressed(ev) {
    const code = String(ev.code || ev.key || "");
    if (/^(Control|Shift|Alt|Meta|OS)/.test(code)) return ""; // 함께 누르는 키만 눌린 상태예요.
    const mods = [ev.ctrlKey && "Ctrl", ev.altKey && "Alt", ev.shiftKey && "Shift", ev.metaKey && "Win"].filter(Boolean);
    return [...mods, code.replace(/^(Key|Digit)(?=.$)/, "")].join("+"); // 한글 자판이어도 같은 글자예요.
  }

  async function save(action, key) {
    delete problems[action];
    try {
      const saved = await TW.patchConfig({ [`hotkey_${action}`]: key }, key ? `${ACTIONS[action]} 키를 ${key} 로 바꿨어요.` : `${ACTIONS[action]} 단축키를 껐어요.`);
      if (saved) useKeys({ ...keys, [action]: TW.getConfig()[`hotkey_${action}`] }); // 다른 창에서 고른 나머지 키는 그대로 둬요.
    } catch {
      problems[action] = "단축키를 저장하지 못했어요. 다시 골라 주세요.";
    }
    show();
  }

  async function tryKey(action, typed) {
    delete problems[action];
    try {
      const { key, free } = await TW.apiFetch("/api/hotkeys/check", { method: "POST", body: { key: typed } });
      const other = Object.keys(ACTIONS).find((one) => one !== action && keyOf(one) === key);
      const mine = key === keyOf(action);
      if (other) problems[action] = `${key} 키는 「${ACTIONS[other]}」에서 쓰고 있어요.`;
      else if (key === (state.features?.ptt?.ptt_key ?? TW.getConfig()?.ptt_key)) problems[action] = `${key} 키는 「누르고 말하기」에서 쓰고 있어요.`;
      else if (!free && !(mine && state.hotkeys && state.hotkeys[action])) problems[action] = `${key} 키를 못 잡았어요. 다른 프로그램이 쓰고 있어요. 다른 키를 골라 주세요.`;
      else if (!mine) return await save(action, key);
      else if (isLost(action)) problems[action] = `${key} 키가 이제 비었어요. 보기를 멈췄다가 다시 시작하면 잡아요.`;
    } catch (err) {
      problems[action] = err.message;
    }
    show();
  }

  function pick(action) {
    if (picking) document.removeEventListener("keydown", catchKey, true);
    picking = action;
    if (action) {
      delete problems[action];
      document.addEventListener("keydown", catchKey, true);
    }
    show();
  }

  function catchKey(ev) {
    if (ev.key === "Tab") return; // 다음 칸으로 가면 고르기도 끝나요.
    ev.preventDefault();
    ev.stopImmediatePropagation(); // 옛 단축키나 화면의 다른 키가 함께 먹지 않게 해요.
    const typed = pressed(ev);
    if (!typed || ev.repeat) return;
    const action = picking;
    pick("");
    if (ev.key !== "Escape") working = working.then(() => tryKey(action, typed));
  }

  for (const [action, { button, off }] of Object.entries(rows)) {
    button.addEventListener("click", () => {
      button.focus();
      pick(picking === action ? "" : action);
    });
    button.addEventListener("blur", () => {
      if (picking === action) pick("");
    });
    off.addEventListener("click", () => {
      working = working.then(() => save(action, ""));
    });
  }

  // 투위치 창 안에서 누를 때: 혼자 누르는 키는 app.js 가 받고, 함께 누르는 키는 여기서 받아요. 전역으로 잡았으면 여기까지 안 와요.
  document.addEventListener("keydown", (ev) => {
    if (ev.repeat || ev.defaultPrevented) return;
    const typed = pressed(ev);
    const action = Object.keys(ACTIONS).find((one) => typed.includes("+") && keyOf(one) === typed);
    if (!action || (state.hotkeys && state.hotkeys[action])) return;
    if (action === "capture" && !TW.canCaptureKey(ev)) return;
    const buttons = action === "capture" ? ["btnCaptureNow"] : ["btnPause", "btnPilotStop"];
    const button = buttons.map((id) => document.getElementById(id)).find((one) => one && !one.disabled);
    if (!button) return;
    ev.preventDefault();
    button.click();
  });

  function useKeys(next) {
    keys = next;
    const now = JSON.stringify([keys.capture, keys.pause, state.hotkeys, state.hotkeys_wanted, state.features?.ptt?.ptt_key]);
    if (now !== seen) {
      seen = now;
      problems = {};
      showNames();
    }
    show();
  }

  const useConfig = (cfg) => useKeys({ capture: cfg.hotkey_capture, pause: cfg.hotkey_pause });

  TW.onConfig((cfg) => {
    if (!state.hotkey_names) useConfig(cfg); // 늦게 온 옛 설정이 새 상태를 덮지 않게, 상태를 받은 뒤에는 안 봐요.
  });
  TW.onState((data) => {
    state = { ...state, ...data };
    useKeys(data.hotkey_names || keys);
  });
})();
