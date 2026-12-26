// 방송용 자막 화면 — TW.slot("overlay") 자리에 그려요.
(() => {
  "use strict";
  const slot = TW.slot("overlay");
  if (!slot) return;

  function make(tag, props = {}, ...kids) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  }

  function button(text, onclick) {
    return make("button", { type: "button", className: "btn btn-sm", textContent: text, onclick });
  }

  let saving = Promise.resolve();
  const pending = new Map();
  function save(key, value, note) {
    pending.set(key, (pending.get(key) || 0) + 1);
    saving = saving.then(() => TW.patchConfig({ [key]: value }, note))
      .catch(() => TW.toast("자막 설정을 저장하지 못했어요.", "err"))
      .finally(() => {
        pending.set(key, pending.get(key) - 1);
        paint(TW.getConfig(), true);
      }).catch(() => TW.toast("자막 설정 표시를 새로 고치지 못했어요.", "warn"));
  }

  function toggle(key, text) {
    const input = make("input", { type: "checkbox", className: "switch", id: key });
    input.addEventListener("change", () => save(key, input.checked));
    return { input, row: make("label", { className: "check-row" }, input, make("span", { textContent: text })) };
  }

  function range(key, text, unit, min, max) {
    const input = make("input", { type: "range", className: "range", id: key, min, max, step: 1 });
    const val = make("span", { className: "range-val mono" });
    const say = () => {
      val.textContent = `${input.value}${unit}`;
    };
    input.addEventListener("input", say);
    input.addEventListener("change", () => save(key, Number(input.value)));
    const head = make("div", { className: "field-head" }, make("label", { className: "field-label", htmlFor: key, textContent: text }), val);
    return { input, say, field: make("div", { className: "field" }, head, input) };
  }

  const enabled = toggle("overlay_enabled", "방송 자막 켜기");
  const named = toggle("overlay_show_name", "말한 이 이름 보이기");
  const size = range("overlay_font_size", "글 크기", "px", 16, 80);
  const hold = range("overlay_hold_sec", "머무는 시간", "초", 2, 60);

  const address = make("input", { type: "text", id: "overlayAddress", className: "control", readOnly: true, onfocus: () => address.select() });
  const copy = button("복사", async () => {
    try {
      await navigator.clipboard.writeText(address.value);
      TW.toast("자막 주소를 복사했어요.", "ok");
    } catch {
      address.focus();
      TW.toast("주소를 골라 뒀어요. Ctrl+C 를 눌러 주세요.", "info");
    }
  });

  let asking = 0;
  let confirmAfter = 0;
  const stopAsking = () => {
    window.clearTimeout(asking);
    asking = 0;
    renew.textContent = "주소 새로 만들기";
  };
  const renew = button("주소 새로 만들기", () => {
    if (!asking) {
      confirmAfter = performance.now() + 400;
      renew.textContent = "한 번 더 누르면 옛 주소가 끊겨요";
      asking = window.setTimeout(stopAsking, 4000);
      return;
    }
    if (performance.now() < confirmAfter || pending.get("overlay_key")) return;
    stopAsking();
    save("overlay_key", "", "새 주소를 만들었어요. OBS 에 다시 붙여 넣어 주세요.");
  });
  renew.addEventListener("blur", stopAsking);

  const test = button("시험 대사 보내기", async () => {
    try {
      const { count } = await TW.apiFetch("/api/overlay/test", { method: "POST", body: {} });
      if (count) TW.toast("자막 화면에 시험 대사를 보냈어요.", "ok");
      else TW.toast("아직 연결된 자막 화면이 없어요. OBS 에 주소를 넣었는지 봐 주세요.", "warn");
    } catch (err) {
      TW.toast(`시험 대사를 보내지 못했어요: ${err.message}`, "err");
    }
  });

  const steps = ["OBS 의 「소스」에서 + 를 누르고 「브라우저」를 골라요.", "위 주소를 「URL」 칸에 붙여 넣고, 너비와 높이를 방송 화면 크기로 맞춰요.", "「시험 대사 보내기」로 확인해요. 안 뜨면 OBS 에서 그 소스를 새로고침해요."];
  const details = make(
    "div",
    { className: "overlay-more", hidden: true },
    make(
      "div",
      { className: "field" },
      make("label", { className: "field-label", htmlFor: "overlayAddress", textContent: "OBS 에 넣을 주소" }),
      make("div", { className: "input-row" }, address, copy),
    ),
    make("ol", { className: "hint overlay-steps" }, ...steps.map((textContent) => make("li", { textContent }))),
    make("div", { className: "btn-row" }, test, renew),
    size.field,
    hold.field,
    named.row,
  );

  slot.append(
    make(
      "details",
      { className: "panel", id: "panelOverlay", open: true },
      make("summary", { className: "panel-summary", textContent: "방송 자막 (OBS)" }),
      make("div", { className: "panel-body" }, enabled.row, make("p", { className: "hint", textContent: "방송 화면에 캐릭터 대사만 투명하게 띄워요. 내가 쓴 말은 나오지 않아요." }), details),
    ),
  );

  // force 는 저장에 실패해 앞 값으로 되돌릴 때. 평소에는 끌고 있는 막대를 건드리지 않아요.
  function paint(cfg, force = false) {
    if (!pending.get("overlay_enabled")) enabled.input.checked = Boolean(cfg.overlay_enabled);
    if (!pending.get("overlay_show_name")) named.input.checked = cfg.overlay_show_name !== false;
    for (const [part, value] of [[size, cfg.overlay_font_size], [hold, cfg.overlay_hold_sec]]) {
      if (!pending.get(part.input.id) && value !== undefined && (force || document.activeElement !== part.input)) part.input.value = value;
      part.say();
    }
    details.hidden = !enabled.input.checked;
    address.value = cfg.overlay_key ? `${location.origin}/overlay?k=${cfg.overlay_key}` : "";
  }

  TW.onConfig((cfg) => paint(cfg));
})();
