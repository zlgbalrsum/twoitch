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

  // 응답이 멎어도 자막을 끄는 다음 요청까지 함께 멎지 않게 해요.
  async function bounded(request) {
    const controller = new AbortController();
    let timer;
    try {
      const expired = new Promise((_, reject) => {
        timer = window.setTimeout(() => {
          reject(new Error("응답이 늦어요. 연결을 확인해 주세요."));
          controller.abort();
        }, 12000);
      });
      return await Promise.race([request(controller.signal), expired]);
    } finally {
      window.clearTimeout(timer);
    }
  }

  let saving = Promise.resolve();
  let addressUnconfirmed = false;
  const pending = new Map();
  const adjusting = new Set();
  function save(key, value, note) {
    pending.set(key, (pending.get(key) || 0) + 1);
    if (key === "overlay_key" || key === "overlay_enabled") paintAddress(TW.getConfig());
    saving = saving.then(() => {
      // 방향키로 바꾸는 동안 아직 보내지 않은 중간값은 건너뛰어요.
      if ((key === "overlay_font_size" || key === "overlay_hold_sec") && pending.get(key) > 1) return;
      // 저장과 다시 읽기가 모두 실패하면 마지막 설정에 옛 주소가 남아요.
      if (key === "overlay_key") addressUnconfirmed = true;
      return bounded((signal) => TW.patchConfig({ [key]: value }, note, signal));
    })
      .catch(() => {
        // 서버에서 주소가 이미 바뀌었을 수 있어요. 설정을 다시 받을 때까진 옛 주소를 감춰요.
        if (key === "overlay_key") addressUnconfirmed = true;
        TW.toast("자막 설정이 저장됐는지 확인하지 못했어요. 연결을 확인해 주세요.", "err");
      })
      .finally(() => {
        pending.set(key, pending.get(key) - 1);
        paint(TW.getConfig(), key);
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
    input.addEventListener("input", () => {
      adjusting.add(key);
      say();
    });
    input.addEventListener("change", () => {
      adjusting.delete(key);
      save(key, Number(input.value));
    });
    // 잡은 자리로 돌아와 놓으면 change가 오지 않아요. 앞 저장이 그동안 실패했다면 실제 값을 다시 보여 줘요.
    const finish = () => {
      if (!adjusting.has(key)) return;
      window.setTimeout(() => {
        if (!input.matches(":active") && adjusting.delete(key)) paint(TW.getConfig(), key);
      }, 0);
    };
    input.addEventListener("lostpointercapture", finish);
    input.addEventListener("blur", finish);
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
  renew.addEventListener("keydown", (ev) => {
    if (ev.repeat && (ev.key === "Enter" || ev.key === " ")) ev.preventDefault();
  });

  let testing = false;
  const test = button("시험 대사 보내기", async () => {
    if (testing || !address.value) return;
    testing = true;
    test.disabled = true;
    try {
      const { count } = await bounded((signal) => TW.apiFetch("/api/overlay/test", { method: "POST", body: {}, signal }));
      if (count) TW.toast("자막 화면에 시험 대사를 보냈어요.", "ok");
      else TW.toast("아직 연결된 자막 화면이 없어요. OBS 에 주소를 넣었는지 봐 주세요.", "warn");
    } catch (err) {
      TW.toast(`시험 대사를 보내지 못했어요. ${err.message}`, "err");
    } finally {
      testing = false;
      paintAddress(TW.getConfig());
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

  const hint = make("p", { className: "hint" });
  slot.append(
    make(
      "details",
      { className: "panel", id: "panelOverlay", open: true },
      make("summary", { className: "panel-summary", textContent: "방송 자막 (OBS)" }),
      make("div", { className: "panel-body" }, enabled.row, hint, details),
    ),
  );

  function paintAddress(cfg) {
    const busy = pending.get("overlay_key") || pending.get("overlay_enabled");
    details.hidden = !enabled.input.checked || !cfg.overlay_enabled;
    const url = !busy && !addressUnconfirmed && !details.hidden && cfg.overlay_key ? `${location.origin}/overlay?k=${cfg.overlay_key}` : "";
    if (address.value !== url) address.value = url;
    address.placeholder = busy ? "주소를 확인하고 있어요." : addressUnconfirmed ? "새로고침해 주소를 확인해 주세요." : "";
    address.disabled = copy.disabled = !url;
    test.disabled = testing || !url;
    renew.disabled = Boolean(busy);
  }

  function paint(cfg, settled) {
    if (!pending.get("overlay_enabled")) enabled.input.checked = Boolean(cfg.overlay_enabled);
    if (!pending.get("overlay_show_name")) named.input.checked = cfg.overlay_show_name !== false;
    hint.textContent = cfg.livechat_enabled && cfg.livechat_on_overlay && !cfg.pilot_enabled
      ? "캐릭터 대사와 시청자 말을 함께 띄워요. 시청자 말은 링크만 가려요."
      : "방송 화면에 캐릭터 대사만 투명하게 띄워요. 내가 쓴 말은 나오지 않아요.";
    for (const [part, value] of [[size, cfg.overlay_font_size], [hold, cfg.overlay_hold_sec]]) {
      const key = part.input.id;
      // 실패한 막대만 되돌려요. 같은 막대를 다시 끄는 중이어도 새 값은 지켜요.
      if (!pending.get(key) && !adjusting.has(key) && value !== undefined && (key === settled || document.activeElement !== part.input)) part.input.value = value;
      part.say();
    }
    paintAddress(cfg);
  }

  TW.onConfig((cfg) => {
    addressUnconfirmed = false;
    paint(cfg);
  });
})();
