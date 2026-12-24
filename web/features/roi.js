// 작은 곳만 견주기 — TW.slot("roi") 자리에 목록을, 미리보기 그림 위에 네모를 그려요.
(() => {
  const slot = TW.slot("roi");
  const box = document.getElementById("previewBox");
  const img = document.getElementById("previewImg");
  if (!slot || !box || !img) return;

  const MAX_REGIONS = 4; // app/features/roi.py 의 MAX_REGIONS · MIN_SIDE · MAX_NAME 과 같아요.
  const MIN_SIDE = 0.01;
  const MAX_NAME = 20;
  const WHOLE = [0, 0, 1, 1];

  function make(tag, className, props = {}, ...inside) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    Object.assign(node, props);
    node.append(...inside);
    return node;
  }
  const button = (look, textContent, onclick) => make("button", `btn btn-sm ${look}`, { type: "button", textContent, onclick });

  const list = make("div", "roi-list");
  const drawBtn = button("", "네모 그리기", () => (drawing ? stopDrawing() : askThenDraw()));
  drawBtn.dataset.icon = "edit";
  const ask = make("div", "btn-row", { hidden: true },
    button("flex-1", "잠깐 풀고 그리기", () => startDrawing()),
    button("flex-1", "그만두기", () => {
      stopDrawing();
      drawBtn.focus();
    }));
  const status = make("p", "hint is-warn", { hidden: true });
  status.setAttribute("role", "status");
  const label = make("span", "field-label", { id: "roiLabel", textContent: "따로 볼 곳" });
  const field = make("div", "field roi-field", {},
    label,
    make("p", "hint", {
      textContent: "체력 막대나 대사 칸에 네모를 치면, 화면 전체는 그대로여도 그 안이 바뀔 때 말을 걸어요. 자주 바뀌는 곳에 두면 AI 요금이 늘어요.",
    }),
    make("p", "hint", { textContent: "네모는 언제 말을 걸지만 정해요. 고른 자리 밖을 포함한 화면 전체가 AI 로 가요." }),
    list,
    make("div", "btn-row", {}, drawBtn),
    status,
    ask);
  field.setAttribute("role", "group");
  field.setAttribute("aria-labelledby", label.id);
  slot.append(field);

  const layer = make("div", "roi-layer", { hidden: true });
  layer.setAttribute("aria-hidden", "true");
  const draft = make("span", "roi-box is-draft", { hidden: true });
  layer.append(draft);
  box.append(layer);

  const rows = new Map(); // 네모 자리 → 목록 줄과 그림 위의 네모
  let regions = [];
  let part = WHOLE; // 미리보기가 창 안쪽의 어디인가(창이 화면 밖으로 나가면 줄어요)
  let drawing = false;
  let agreed = "none"; // 그리기 시작할 때의 안심 미리보기
  let start = null;
  let saving = Promise.resolve();

  const keyOf = (r) => [r.x, r.y, r.w, r.h].join();
  const shield = () => box.dataset.shield || "none";
  const hasPicture = () => !img.hidden && img.naturalWidth > 0;
  const saved = () => TW.getConfig().watch_regions || [];
  const now = (data) => (data.features && data.features.roi) || {}; // 네모도 없고 창도 다 보이면 비어 있어요.

  function tell(text) {
    status.textContent = text;
    status.hidden = !text;
  }

  /* ---------- 저장 ---------- */

  // 빠르게 이어 고치거나 다른 창에서 고쳐도 앞의 것이 사라지지 않게, 차례대로 서버의 지금 목록을 고쳐 저장해요.
  function change(edit, okMsg) {
    saving = saving.then(async () => {
      await TW.apiFetch("/api/config").catch(() => {}); // 못 받으면 아래 저장도 실패하고, 그쪽이 알려요.
      const done = await TW.patchConfig({ watch_regions: edit(saved()) }, okMsg);
      show(saved(), !done);
      return done;
    });
    return saving;
  }

  function rename(key, input) {
    const name = input.value.trim();
    const region = regions.find((r) => keyOf(r) === key);
    if (!region || name === region.name) return;
    if (!name) {
      input.value = region.name;
      return;
    }
    change((all) => all.map((r) => (keyOf(r) === key ? { ...r, name } : r)), "이름을 바꿨어요");
  }

  async function remove(key) {
    if (await change((all) => all.filter((r) => keyOf(r) !== key), "네모를 지웠어요")) drawBtn.focus();
  }

  /* ---------- 목록 ---------- */

  function makeRow(key) {
    const number = make("span", "roi-number");
    const name = make("input", "control control-compact", { type: "text", maxLength: MAX_NAME, autocomplete: "off" });
    name.addEventListener("change", () => rename(key, name));
    name.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.isComposing) name.blur();
    });
    const del = button("btn-icon btn-danger", "지우기", () => remove(key));
    del.dataset.icon = "delete";
    const frame = make("span", "roi-box", {}, make("span", "roi-number"));
    layer.insertBefore(frame, draft);
    return { row: make("div", "input-row", {}, number, name, del), number, name, del, frame, shown: "" };
  }

  function show(next, force = false) {
    regions = Array.isArray(next) ? next : [];
    const keys = regions.map(keyOf);
    for (const [key, item] of rows) {
      if (keys.includes(key)) continue;
      item.row.remove();
      item.frame.remove();
      rows.delete(key);
    }
    regions.forEach((region, i) => {
      const key = keys[i];
      if (!rows.has(key)) rows.set(key, makeRow(key));
      const item = rows.get(key);
      item.number.textContent = item.frame.firstChild.textContent = String(i + 1);
      const typing = document.activeElement === item.name && item.name.value !== item.shown;
      if (force || !typing) item.name.value = region.name;
      item.shown = region.name;
      item.name.setAttribute("aria-label", `네모 ${i + 1} 이름`);
      item.del.title = `「${region.name}」 지우기`;
      item.del.setAttribute("aria-label", item.del.title);
      if (list.children[i] !== item.row) list.insertBefore(item.row, list.children[i] || null);
    });
    list.hidden = !regions.length;
    syncButton();
    place();
  }

  function syncButton() {
    const full = regions.length >= MAX_REGIONS;
    drawBtn.textContent = drawing ? "그리기 그만두기" : full ? `${MAX_REGIONS}개를 다 그렸어요` : "네모 그리기";
    drawBtn.disabled = full && !drawing;
  }

  /* ---------- 미리보기 위에 얹기 ---------- */

  function put(node, x, y, w, h) {
    node.style.left = `${x * 100}%`;
    node.style.top = `${y * 100}%`;
    node.style.width = `${w * 100}%`;
    node.style.height = `${h * 100}%`;
  }

  // 그림은 칸 안에 비율을 지켜 들어가요. 그 그림 자리에 딱 맞춰요.
  function place() {
    const seen = hasPicture();
    layer.hidden = !seen || (!drawing && !regions.length);
    if (!seen && drawing) stopDrawing("미리보기가 사라져서 그리기를 멈췄어요.");
    if (layer.hidden) return;
    const w = img.offsetWidth; // 흐리게 가리면 그림이 살짝 커져서, 커지기 전 크기로 재요.
    const h = img.offsetHeight;
    const scale = Math.min(w / img.naturalWidth, h / img.naturalHeight);
    if (!(scale > 0)) return;
    layer.style.width = `${img.naturalWidth * scale}px`;
    layer.style.height = `${img.naturalHeight * scale}px`;
    layer.style.left = `${img.offsetLeft + (w - img.naturalWidth * scale) / 2}px`;
    layer.style.top = `${img.offsetTop + (h - img.naturalHeight * scale) / 2}px`;
    const [px, py, pw, ph] = part;
    for (const region of regions) {
      const { frame } = rows.get(keyOf(region));
      const top = (region.y - py) / ph;
      const tall = region.h / ph;
      put(frame, (region.x - px) / pw, top, region.w / pw, tall);
      // 번호표는 네모 아래에, 자리가 없으면 위에, 거기도 없으면 안에 붙여요.
      const room = frame.firstChild.offsetHeight * 1.5;
      const full = img.naturalHeight * scale;
      frame.dataset.tag = (1 - top - tall) * full >= room ? "below" : top * full >= room ? "above" : "inside";
    }
  }

  /* ---------- 그리기 ---------- */

  function askThenDraw() {
    if (!hasPicture()) {
      tell("보기를 시작하고 「미리보기 표시」를 켜면 그릴 수 있어요.");
      return;
    }
    if (shield() === "none") {
      startDrawing();
      return;
    }
    tell("안심 미리보기로 가려 둔 화면이에요. 그리는 동안만 잠깐 풀까요? 다 그리면 다시 가려요.");
    ask.hidden = false;
    ask.firstChild.focus();
  }

  function startDrawing() {
    drawing = true;
    agreed = shield();
    ask.hidden = true;
    box.classList.add("is-roi-drawing");
    box.classList.toggle("is-roi-peek", agreed !== "none");
    tell("미리보기 위를 끌어서 네모를 그려 주세요. Esc 를 누르면 그만둬요.");
    syncButton();
    place();
    if (drawing) box.scrollIntoView({ block: "nearest" });
  }

  function stopDrawing(text = "") {
    drawing = false;
    start = null;
    draft.hidden = true;
    ask.hidden = true;
    box.classList.remove("is-roi-drawing", "is-roi-peek");
    tell(text);
    syncButton();
    place();
  }

  function pointAt(ev) {
    const rect = layer.getBoundingClientRect();
    const inside = (v) => Math.max(0, Math.min(1, v));
    return [inside((ev.clientX - rect.left) / rect.width), inside((ev.clientY - rect.top) / rect.height)];
  }

  const between = ([ax, ay], [bx, by]) => [Math.min(ax, bx), Math.min(ay, by), Math.abs(ax - bx), Math.abs(ay - by)];

  layer.addEventListener("pointerdown", (ev) => {
    if (!drawing || start || ev.button !== 0) return;
    ev.preventDefault();
    layer.setPointerCapture(ev.pointerId);
    start = { id: ev.pointerId, at: pointAt(ev) };
  });

  layer.addEventListener("pointermove", (ev) => {
    if (!start || ev.pointerId !== start.id) return;
    put(draft, ...between(start.at, pointAt(ev)));
    draft.hidden = false;
  });

  layer.addEventListener("pointercancel", () => {
    start = null;
    draft.hidden = true;
  });

  layer.addEventListener("pointerup", async (ev) => {
    if (!start || ev.pointerId !== start.id) return;
    const [x, y, w, h] = between(start.at, pointAt(ev));
    start = null;
    draft.hidden = true;
    const [px, py, pw, ph] = part;
    const drawn = { x: px + x * pw, y: py + y * ph, w: w * pw, h: h * ph };
    if (drawn.w < MIN_SIDE || drawn.h < MIN_SIDE) {
      tell("너무 작아요. 조금 더 크게 끌어 주세요.");
      return;
    }
    stopDrawing();
    const done = await change((all) => {
      let number = 1;
      while (all.some((r) => r.name === `네모 ${number}`)) number += 1;
      return [...all, { name: `네모 ${number}`, ...drawn }];
    }, "이제 이 네모 안도 따로 봐요");
    const added = regions[regions.length - 1];
    if (done && added && ev.pointerType === "mouse") rows.get(keyOf(added)).name.select(); // 바로 이름을 적을 수 있게 해요.
  });

  document.addEventListener("keydown", (ev) => {
    if (ev.key !== "Escape" || (!drawing && ask.hidden)) return;
    ev.stopPropagation(); // 설정 창까지 같이 닫히지 않게 해요.
    stopDrawing();
    drawBtn.focus();
  }, true);

  /* ---------- 따라가기 ---------- */

  img.addEventListener("load", place);
  new MutationObserver(place).observe(img, { attributes: true, attributeFilter: ["hidden"] });
  new ResizeObserver(place).observe(box);
  // 그리는 중에 안심 미리보기를 켜거나 바꾸면, 풀기로 한 것이 아니니 바로 가리고 그리기를 멈춰요.
  new MutationObserver(() => {
    if (!drawing || shield() === agreed) return;
    if (shield() === "none") {
      agreed = "none";
      box.classList.remove("is-roi-peek");
    } else {
      stopDrawing("안심 미리보기로 가려서 그리기를 멈췄어요.");
    }
  }).observe(box, { attributes: true, attributeFilter: ["data-shield"] });
  TW.onConfig((cfg) => show(cfg.watch_regions));
  TW.onState((data) => {
    const next = now(data).part || WHOLE;
    const moved = next.join() !== part.join();
    part = next;
    // 다른 창에서 네모를 고친 것도 따라가요.
    const latest = now(data).regions || [];
    if (JSON.stringify(latest) !== JSON.stringify(regions)) show(latest);
    else if (moved) place();
  });
  show(saved());
})();
