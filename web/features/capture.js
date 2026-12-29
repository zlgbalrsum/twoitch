// 창만 찍기 — TW.slot("capture") 자리에 그려요.
(() => {
  const slot = TW.slot("capture");
  if (!slot) return;

  function make(tag, className, attrs = {}, ...inside) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...inside);
    return node;
  }

  const option = (value, name, title) =>
    make("label", "seg-item", { title }, make("input", "", { type: "radio", name: "captureMethod", value }), make("span", "", {}, name));

  const hint = make("p", "hint", { id: "captureMethodHint" });
  const now = make("p", "hint is-warn", { role: "status", hidden: "" });
  slot.append(make("div", "field", {},
    make("span", "field-label", { id: "captureMethodLabel" }, "찍는 방식"),
    make("div", "seg", { role: "radiogroup", "aria-labelledby": "captureMethodLabel", "aria-describedby": "captureMethodHint" },
      option("screen", "화면 자리", "창이 놓인 화면 자리를 보이는 그대로 찍어요"),
      option("window", "창만", "그 창만 찍어요. 위에 겹친 창은 빠져요")),
    hint,
    now));

  const HINTS = {
    screen: "위에 겹친 메신저나 알림도 같이 찍혀요.",
    window: "위에 겹친 메신저나 알림은 안 찍혀요. 윈도우 10에서는 창에 노란 테두리가 보일 수 있고, HDR 화면은 색을 맞춰 찍어요.",
  };
  const radios = [...slot.querySelectorAll("input")];
  const confirmArea = make("button", "btn btn-sm", { type: "button", id: "confirmScreenArea" }, "화면 자리로 선택");
  const fallback = make("div", "scope-fallback", { id: "scopeFallback", hidden: "" },
    make("p", "hint", { role: "status" }, "창만 찍기로 바꾸지 못했어요. 화면 자리는 겹친 창과 알림도 찍혀요."),
    confirmArea);
  slot.append(fallback);
  confirmArea.addEventListener("click", () => {
    // 이 단추는 직전 범위만 확인해요. 보기 시작은 별도로 눌러야 해요.
    fallback.hidden = true;
    radios.find((radio) => radio.checked)?.focus({ preventScroll: true });
  });

  // 위쪽 표시가 이 값을 봐요. 저장하는 동안에는 아직 정해지지 않은 거예요.
  function mark() {
    const app = document.getElementById("app");
    const picked = radios.find((radio) => radio.checked);
    if (app.dataset.capture !== picked?.value) app.dataset.capture = picked?.value || "";
    app.toggleAttribute("data-capture-ready", Boolean(picked && !picked.disabled));
  }

  function show(method) {
    const picked = method === "window" ? "window" : "screen";
    for (const radio of radios) radio.checked = radio.value === picked;
    hint.textContent = HINTS[picked];
    if (picked === "window") fallback.hidden = true;
    mark();
  }

  // 못 쓰는 PC 면 까닭과 할 일을 알리고 false 를 돌려줘요.
  async function usable(signal) {
    const got = await TW.apiFetch("/api/capture/support", { signal });
    if (got.available) return true;
    TW.toast(
      `이 PC에서는 「창만」을 못 써요. ${got.reason}. 따로 깔 것은 없고, 윈도우 업데이트를 하거나 투위치를 새로 받은 뒤 다시 골라 주세요.`,
      "warn",
    );
    return false;
  }

  let picking = false;

  async function pick(method) {
    if (picking) return;
    picking = true; // 저장하는 동안 다른 설정이 바뀌어도 고른 것이 도로 넘어가지 않게 해요.
    show(method);
    for (const radio of radios) radio.disabled = true;
    mark();
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 12000);
    try {
      if (method !== "window" || (await usable(controller.signal))) {
        await TW.patchConfig({ capture_method: method }, method === "window" ? "이제 그 창만 찍어요" : "이제 화면 자리를 찍어요", controller.signal);
        if (controller.signal.aborted) TW.toast("찍는 방식 저장이 늦어지고 있어요. 설정을 다시 확인해 주세요.", "warn");
      }
    } catch (err) {
      TW.toast(controller.signal.aborted ? "창만 찍기 확인이 늦어져 멈췄어요. 다시 시도해 주세요." : `찍는 방식을 바꾸지 못했어요: ${err.message}`, "err");
    } finally {
      window.clearTimeout(timer);
      for (const radio of radios) radio.disabled = false;
      picking = false;
    }
    const saved = TW.getConfig().capture_method;
    show(saved);
    // 지원 확인 뒤 실패했을 때 직전의 더 넓은 범위로 곧장 시작하지 않아요.
    fallback.hidden = method !== "window" || saved === "window";
    if (document.activeElement === document.body) radios.find((radio) => radio.checked).focus({ preventScroll: true });
  }

  for (const radio of radios) radio.addEventListener("change", () => pick(radio.value));
  TW.onConfig((cfg) => picking || show(cfg.capture_method));
  TW.onState((data) => {
    if (!data.features) return;
    const live = data.features.capture || {}; // 「창만」일 때만 와요.
    if (!picking) show(data.features.capture ? "window" : "screen"); // 다른 창에서 바꾼 것도 따라가요.
    const text = live.failed
      ? "지금은 창만 찍지 못해서 AI에게 화면을 보내지 않고 있어요."
      : [
        live.border && "이 윈도우에서는 노란 테두리를 끌 수 없어요. 보기를 멈추면 사라져요.",
        live.hdr && "HDR 화면이라 색을 맞춰 찍고 있어요. 색이 이상하면 「화면 자리」로 바꿔 보세요.",
      ].filter(Boolean).join(" ");
    if (now.textContent !== text) now.textContent = text;
    now.hidden = !text;
  });
  show(TW.getConfig().capture_method);
})();
