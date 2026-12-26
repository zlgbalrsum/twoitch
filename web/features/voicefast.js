// 목소리 빨리 나오기 — TW.slot("voicefast") 자리에 그려요. 실제로 흘려 트는 일은 app.js 의 음성 재생이 해요.
(() => {
  "use strict";
  const slot = TW.slot("voicefast");
  if (!slot) return;

  const make = (tag, props, ...kids) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  };
  const chk = make("input", { type: "checkbox", className: "switch", id: "chkTtsStream" });
  chk.setAttribute("aria-describedby", "ttsStreamHint");
  const modelHint = make("p", { className: "hint", id: "ttsFastModelHint" },
    "첫 소리를 더 앞당기려면 위 모델명에서 「모델 불러오기」를 눌러 이름 뒤에 「빠름」이 붙은 모델을 고르세요. 목소리 느낌이 달라질 수 있으니 들어 보고 정하세요.");
  const box = make("div", { className: "voicefast", hidden: true },
    make("label", { className: "check-row" }, chk, make("span", {}, "목소리 빨리 나오기")),
    make("p", { className: "hint", id: "ttsStreamHint" }, "음성을 다 받기 전에 오는 대로 틀어요. 값은 같고, 안 되면 저절로 옛 방식으로 틀어요."),
    modelHint);
  slot.append(box);

  let saving = Promise.resolve();
  let pending = 0;
  function draw(cfg) {
    box.hidden = !["elevenlabs", "openai_tts"].includes(cfg.tts_provider);
    modelHint.hidden = cfg.tts_provider !== "elevenlabs";
    if (!pending) chk.checked = cfg.tts_stream !== false;
  }

  chk.addEventListener("change", () => {
    const value = chk.checked;
    pending += 1;
    saving = saving.then(() => TW.patchConfig({ tts_stream: value }))
      .catch(() => TW.toast("목소리 설정을 저장하지 못했어요.", "err"))
      .finally(() => {
        pending -= 1;
        if (!pending) draw(TW.getConfig());
      });
  });
  TW.onConfig(draw);
})();
