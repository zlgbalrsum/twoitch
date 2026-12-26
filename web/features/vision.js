// 그림 값 줄이기 — TW.slot("vision") 자리에 그려요. 「이미지 해상도」 바로 아래라 GPT 를 쓸 때 두 칸의 뜻을 함께 적어요.
(() => {
  "use strict";
  const slot = TW.slot("vision");
  if (!slot) return;

  function make(tag, className, attrs = {}, ...inside) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    node.append(...inside);
    return node;
  }

  // 고르기 전에도 알아야 하는 말이라 두 쪽에 모두 붙여요.
  const SMALL = "작게 보내면 작은 글자를 놓칠 수 있어요. 화면 글 낭독과 대리 플레이는 늘 크게 보내요.";
  const TEXTS = {
    gemini: {
      label: "그림 값 줄이기",
      same: `그림을 원래 크기로 보내요. 작게 보내도 값이 줄지 않은 때가 있어서 처음 값은 이쪽이에요. ${SMALL}`,
      saver: `그림을 작게 보내요. 그림 값은 줄지만 AI가 더 오래 생각하면 전체 값은 오를 수도 있어요. ${SMALL}`,
    },
    openai: {
      label: "지시문 값 줄이기",
      same: "지시문을 한 덩이로 보내요. 그림 크기는 위의 「이미지 해상도」에서 골라요.",
      saver: "카드를 따로 떼어 보내서, 기억이 바뀌어도 카드 값을 처음부터 다시 내지 않아요. 공식 OpenAI 주소의 GPT-5.6부터만 바뀌어요. 그림 크기는 위의 「이미지 해상도」에서 골라요. Gemini나 Vertex로 바꾸면 그림을 작게 보내요.",
    },
  };

  const option = (value, name) =>
    make("label", "seg-item", {}, make("input", "", { type: "radio", name: "visionCost", value }), make("span", "", {}, name));
  const label = make("span", "field-label", { id: "visionCostLabel" });
  const hint = make("p", "hint", { id: "visionCostHint", "aria-live": "polite" });
  slot.append(make("div", "field", {},
    label,
    make("div", "seg", { role: "radiogroup", "aria-labelledby": "visionCostLabel", "aria-describedby": "visionCostHint" },
      option("same", "그대로"),
      option("saver", "아끼기")),
    hint));
  const radios = [...slot.querySelectorAll("input")];

  function show(cost) {
    const picked = cost === "saver" ? "saver" : "same";
    const provider = document.querySelector('input[name="provider"]:checked');
    const texts = provider && provider.value !== "openai_compat" ? TEXTS.gemini : TEXTS.openai;
    for (const radio of radios) radio.checked = radio.value === picked;
    label.textContent = texts.label;
    if (hint.textContent !== texts[picked]) hint.textContent = texts[picked];
  }

  let saved = TW.getConfig().vision_cost; // 서버에 적힌 값
  let news = 0; // 새 값을 들은 횟수. 그사이 더 새 값을 들었으면 늦게 온 답은 버려요.
  let looking = false;
  let picking = false;

  async function pick(cost) {
    news += 1;
    picking = true; // 저장하는 동안 다른 설정이 바뀌어도 고른 것이 도로 넘어가지 않게 해요.
    show(cost);
    for (const radio of radios) radio.disabled = true;
    try {
      await TW.patchConfig({ vision_cost: cost }, cost === "saver" ? "이제 아껴서 보내요" : "이제 그대로 보내요");
    } catch {
      TW.toast("설정을 저장하지 못했어요. 다시 선택해 주세요.", "err");
    } finally {
      for (const radio of radios) radio.disabled = false;
      picking = false;
      show(saved);
    }
    if (document.activeElement === document.body) radios.find((radio) => radio.checked).focus({ preventScroll: true });
  }

  const refresh = () => picking || show(saved);

  // 다른 창에서 바꿨을 수 있으니 이 창으로 돌아오면 다시 읽어요. 이 칸만 고치고, 못 읽으면 그대로 둬요.
  async function look() {
    if (document.hidden || looking || picking) return;
    looking = true;
    const before = news;
    try {
      const res = await fetch("/api/config");
      const cfg = res.ok ? await res.json() : null;
      if (cfg && before === news) {
        saved = cfg.vision_cost;
        refresh();
      }
    } catch {
      // 서버가 끊긴 것은 본 화면이 알려요.
    }
    looking = false;
  }

  for (const radio of radios) radio.addEventListener("change", () => pick(radio.value));
  // 아직 저장하지 않았어도 지금 보이는 공급자에 맞는 글을 보여요.
  for (const radio of document.querySelectorAll('input[name="provider"]')) radio.addEventListener("change", refresh);
  // 본 화면이 새 설정으로 공급자를 옮긴 다음에 봐요.
  TW.onConfig((cfg) => {
    news += 1;
    saved = cfg.vision_cost;
    setTimeout(refresh, 0);
  });
  window.addEventListener("focus", look);
  document.addEventListener("visibilitychange", look);
  refresh();
})();
