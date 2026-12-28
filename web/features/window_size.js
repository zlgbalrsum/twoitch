// 앱 창 바깥 크기예요. 게임의 캡처 크기나 다른 브라우저는 바꾸지 않아요.
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const panel = $("panelWindowSize"), page = $("pageLook");
  if (!panel || !page) return;
  // 마우스도 연결된 터치 화면에서는 주 포인터가 마우스로 보고되기도 해요.
  panel.toggleAttribute("data-touch", navigator.maxTouchPoints > 0);
  const options = $("windowOptions"), preset = $("windowPreset"), input = $("windowManual");
  const wide = $("windowWidth"), tall = $("windowHeight"), apply = $("windowApply");
  const cancel = $("windowCancel"), max = $("windowMax"), lock = $("windowLock");
  const current = $("windowCurrent"), hint = $("windowHint"), retry = $("windowRetry");
  const sizes = [
    ["세로", [[390, 760], [480, 800], [540, 960], [600, 900], [680, 920], [720, 1080], [800, 1200]]],
    ["아담하게", [[640, 480], [800, 600], [940, 860], [960, 640], [1024, 768], [1152, 864]]],
    ["넓게", [[1280, 720], [1280, 800], [1280, 960], [1366, 768], [1440, 900], [1536, 864], [1600, 900], [1680, 1050]]],
    ["큰 화면", [[1920, 1080], [1920, 1200], [2048, 1152], [2560, 1440], [2560, 1600], [3440, 1440], [3840, 2160]]],
  ];
  const dimensions = (w, h) => w + " × " + h;
  const choices = new Map();
  for (const [group, entries] of sizes) {
    const list = document.createElement("optgroup");
    list.label = group;
    for (const [w, h] of entries) {
      const id = w + "x" + h;
      choices.set(id, [w, h]);
      list.append(new Option(dimensions(w, h), id));
    }
    preset.append(list);
  }

  let known = null, serial = 0, waiting = false, refresh;
  function note(message, error = false) {
    hint.toggleAttribute("data-error", error);
    hint.textContent = message;
  }

  function explain() {
    if (!known) return;
    if (!known.saved) {
      note("크기는 바뀌었지만 아직 이 PC에 저장하지 못했어요. 다시 확인해 주세요.", true);
      return;
    }
    const requested = choices.get(preset.value) ||
      (preset.value === "custom" ? [wide.valueAsNumber, tall.valueAsNumber] :
       [known.normalWidth, known.normalHeight]);
    if (!["fit", "default"].includes(preset.value) &&
        (requested[0] > known.limitWidth || requested[1] > known.limitHeight)) {
      note("이 화면은 " + dimensions(known.limitWidth, known.limitHeight) + " 안에서 맞춰요. 고른 크기는 기억해요.");
    } else {
      note(known.locked ? "가장자리를 끌어도 크기가 고정돼요. Ctrl + Alt + 0으로 고정을 풀고 처음 크기로 돌아가요." :
                         "마지막 크기와 최대화 여부를 이 PC에 기억해요.");
    }
  }

  function selectSize() {
    const manual = preset.value === "custom";
    if (manual && input.hidden && known) {
      wide.value = String(known.normalWidth);
      tall.value = String(known.normalHeight);
    }
    input.hidden = !manual;
    cancel.hidden = preset.value === "current";
    apply.disabled = waiting || cancel.hidden;
    max.hidden = !cancel.hidden;
    explain();
  }

  function reset() {
    preset.value = "current";
    selectSize();
  }

  async function update(command = {}) {
    if (waiting) return;
    const editing = !!command.mode, turn = ++serial;
    waiting = editing;
    const origin = document.activeElement;
    const selection = () => [preset.value, wide.value, tall.value].join("|");
    const draft = selection();
    if (editing) panel.setAttribute("aria-busy", "true");
    try {
      const result = await TW.apiFetch("/api/window/size", { method: "POST", body: command });
      if (turn !== serial) return;
      if (!result?.available) {
        known = null;
        current.textContent = "";
        options.hidden = true;
        retry.hidden = false;
        note("Windows에서 전용 창으로 열면 크기를 고르고 고정할 수 있어요.");
        if (command.mode === "reset") TW.toast(hint.textContent, "warn");
        return;
      }
      known = result;
      retry.hidden = known.saved;
      options.hidden = false;
      lock.checked = known.locked;
      max.textContent = known.maximized ? "이전 크기" : "최대화";
      const size = dimensions(known.width, known.height);
      current.textContent = (known.maximized ? "최대화 · " : "") + size + (known.locked ? " · 고정" : "");
      preset.options[0].textContent = size;
      if (editing && command.mode !== "lock" && draft === selection()) {
        const focused = document.activeElement === origin;
        reset();
        if (focused && (origin === apply || origin === wide || origin === tall)) preset.focus();
      } else selectSize();
      if (command.mode === "reset") {
        if (known.saved) TW.toast("고정을 풀고 처음 크기로 돌아갔어요.", "ok");
        else TW.toast(hint.textContent, "warn");
      }
    } catch (error) {
      if (turn !== serial) return;
      if (known) lock.checked = known.locked;
      retry.hidden = false;
      note(error.status && error.message ? error.message : "전용 창을 맨 앞에 두고 다시 확인해 주세요.", true);
      if (command.mode === "reset") TW.toast(hint.textContent, "warn");
    } finally {
      if (turn === serial) {
        waiting = false;
        panel.removeAttribute("aria-busy");
        apply.disabled = preset.value === "current";
      }
    }
  }

  function useSize() {
    if (!known || waiting || preset.value === "current") return;
    let command = { mode: preset.value };
    if (preset.value === "custom") {
      for (const field of [wide, tall]) {
        if (!field.validity.valid || !Number.isInteger(field.valueAsNumber)) {
          note("가로와 세로에 360~16384 사이의 정수를 입력해 주세요.", true);
          field.focus();
          return;
        }
      }
      command = { mode: "size", width: wide.valueAsNumber, height: tall.valueAsNumber };
    } else if (choices.has(preset.value)) {
      const [width, height] = choices.get(preset.value);
      command = { mode: "size", width, height };
    }
    update(command);
  }
  preset.addEventListener("change", selectSize);
  input.addEventListener("input", explain);
  apply.addEventListener("click", useSize);
  cancel.addEventListener("click", () => { reset(); preset.focus(); });
  max.addEventListener("click", () => update({ mode: known?.maximized ? "restore" : "maximize" }));
  lock.addEventListener("change", () => {
    if (waiting || !known) { lock.checked = !!known?.locked; return; }
    update({ mode: "lock", locked: lock.checked });
  });
  panel.addEventListener("keydown", event => {
    if (event.isComposing || event.keyCode === 229 || event.defaultPrevented) return;
    if (event.key === "Escape" && !cancel.hidden) {
      event.preventDefault();
      reset();
      preset.focus();
    } else if (event.key === "Enter" && input.contains(event.target)) {
      event.preventDefault();
      useSize();
    }
  });

  // 좁게 고정해 메뉴를 찾기 어려울 때도 앱 안에서 처음 크기로 돌아갈 수 있어요.
  document.addEventListener("keydown", event => {
    if (!event.ctrlKey || !event.altKey || event.metaKey || event.shiftKey || event.key !== "0" ||
        event.repeat || event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
        event.getModifierState("AltGraph") ||
        event.target.closest?.("input:not([type=checkbox]):not([type=radio]), textarea, [contenteditable]")) return;
    event.preventDefault();
    update({ mode: "reset" });
  });

  function sync() {
    clearTimeout(refresh);
    if (page.hidden || !panel.open || document.hidden) return;
    refresh = setTimeout(() => update(), 110);
  }
  panel.addEventListener("toggle", sync);
  retry.addEventListener("click", () => update());
  new MutationObserver(sync).observe(page, { attributes: true, attributeFilter: ["hidden"] });
  window.addEventListener("resize", sync);
  window.addEventListener("focus", sync);
  document.addEventListener("visibilitychange", sync);
  sync();
})();
