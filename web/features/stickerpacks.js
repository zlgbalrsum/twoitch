// 콘 묶음 넣고 빼기 — TW.slot("stickerpacks") 자리에 그려요.
(() => {
  "use strict";

  const TW = window.TW;
  const slot = TW && TW.slot("stickerpacks");
  if (!slot) return;

  const BASE = "base"; // 하나씩 올린 스티커가 들어가는 「기본」 묶음(app/config.py 의 BASE_PACK)
  const WANTED_RE = /\.(png|jpe?g|webp|gif)$|(^|\/)pack\.json$/i;
  const MAX_BYTES = 100 * 1024 * 1024; // app/features/stickerpacks.py 의 MAX_PACK_BYTES 와 같아요. 넘으면 보내기 전에 알려요

  function make(tag, className, props = {}, ...children) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    Object.assign(node, props);
    node.append(...children);
    return node;
  }
  const button = (look, text) => make("button", `btn ${look} btn-xs`, { type: "button", textContent: text });

  const idleStatus = "끈 묶음은 AI 에게 알려 주지 않아서 토큰도 안 들어요.";
  const list = make("div", "pack-list");
  const note = make("p", "hint is-warn", { hidden: true });
  const status = make("p", "hint", { role: "status", textContent: idleStatus });
  const zipBtn = button("flex-1", "ZIP 넣기");
  const folderBtn = button("flex-1", "폴더 넣기");
  const zipInput = make("input", "", { type: "file", accept: ".zip,application/zip", hidden: true });
  const folderInput = make("input", "", { type: "file", webkitdirectory: true, multiple: true, hidden: true });
  slot.append(
    make(
      "div",
      "field pack-box",
      {},
      make("span", "field-label", { textContent: "스티커 묶음" }),
      list,
      note,
      make("div", "btn-row", {}, zipBtn, folderBtn),
      status,
      zipInput,
      folderInput
    )
  );

  const rows = new Map(); // 묶음 id → 줄
  let packs = [];
  let lastSig = "";
  let packOf = new Map(); // 스티커 id → 묶음 id
  let busy = false;
  let importMax = 0;
  let unsaved = 0;

  /* ---------- 끈 묶음의 스티커를 흐리게 ---------- */

  const grids = ["stickerGrid", "stickerPopoverGrid"].map((id) => document.getElementById(id)).filter(Boolean);

  function dimTiles() {
    const off = new Set(packs.filter((p) => !p.on).map((p) => p.id));
    for (const grid of grids) {
      for (const tile of grid.querySelectorAll("[data-sticker-id]")) {
        const isOff = off.has(packOf.get(tile.dataset.stickerId) || BASE);
        if (tile.classList.contains("is-pack-off") === isOff) continue;
        tile.classList.toggle("is-pack-off", isOff);
        const label = (globalThis.TWControls?.titleOf(tile) ?? tile.title).replace(/ · 꺼 둔 묶음$/, "");
        tile.title = isOff ? `${label} · 꺼 둔 묶음` : label;
      }
    }
  }

  const watcher = new MutationObserver(dimTiles);
  grids.forEach((grid) => watcher.observe(grid, { childList: true }));

  function noteStickers(stickers) {
    if (!Array.isArray(stickers)) return;
    packOf = new Map(stickers.map((st) => [st.id, st.pack || BASE]));
    dimTiles();
  }

  /* ---------- 묶음 목록 ---------- */

  function makeRow(id) {
    const toggle = make("input", "switch", { type: "checkbox" });
    const name = make("span", "pack-name");
    const count = make("span", "hint pack-count");
    const exportBtn = button("btn-ghost", "내보내기");
    const removeBtn = button("btn-danger", "빼기");
    const memo = make("input", "control control-compact pack-memo", {
      type: "text",
      maxLength: 120, // app/config.py 의 MAX_PACK_MEMO
      autocomplete: "off",
      placeholder: "말투 메모",
      title: "말투 메모 (예: 할로윈 인사를 가끔 섞어요)",
    });
    const row = make("div", "pack-row", {}, make("label", "check-row", {}, toggle, name, count), make("div", "pack-tools", {}, exportBtn, removeBtn), memo);
    removeBtn.hidden = id === BASE;
    toggle.addEventListener("change", () => save({ id, on: toggle.checked }));
    memo.addEventListener("change", () => save({ id, memo: memo.value }, "말투 메모를 저장했어요."));
    memo.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.isComposing) memo.blur();
    });
    exportBtn.addEventListener("click", async () => {
      await saving;
      const pack = packs.find(p => p.id === id);
      if (!pack || busy) return;
      try {
        const response = await fetch(`/api/stickerpacks/export?id=${encodeURIComponent(id)}`);
        if (!response.ok) throw new Error((await response.json()).error || "묶음을 내보내지 못했어요.");
        const link = document.createElement("a");
        link.href = URL.createObjectURL(await response.blob());
        link.download = `${pack.name}.zip`;
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(link.href), 30000);
        if (importMax && pack.count > importMax) TW.toast(`다시 넣을 때는 그림을 ${importMax}개씩 나눠 주세요.`, "info");
      } catch (err) {
        TW.toast(`내보내지 못했어요. ${errorText(err)}`, "err");
      }
    });
    removeBtn.addEventListener("click", () => remove(id));
    return { row, toggle, name, count, memo, exportBtn, removeBtn };
  }

  function render() {
    for (const [id, item] of rows) {
      if (packs.some((p) => p.id === id)) continue;
      item.row.remove();
      rows.delete(id);
    }
    for (const pack of packs) {
      let item = rows.get(pack.id);
      if (!item) {
        item = makeRow(pack.id);
        rows.set(pack.id, item);
        list.appendChild(item.row);
      }
      item.row.classList.toggle("is-off", !pack.on);
      if (!unsaved) item.toggle.checked = pack.on;
      item.toggle.disabled = busy;
      item.name.textContent = pack.name;
      item.name.title = pack.name;
      item.count.textContent = `${pack.count}개`;
      item.memo.setAttribute("aria-label", `${pack.name} 말투 메모`);
      item.memo.disabled = busy;
      if (!unsaved && document.activeElement !== item.memo) item.memo.value = pack.memo;
      item.exportBtn.setAttribute("aria-label", `${pack.name} 내보내기`);
      item.exportBtn.disabled = busy || pack.count === 0;
      item.removeBtn.setAttribute("aria-label", `${pack.name} 빼기`);
      item.removeBtn.disabled = busy;
    }
    zipBtn.disabled = folderBtn.disabled = busy;
    dimTiles();
  }

  function noteState(data) {
    const mine = data && data.features && data.features.stickerpacks;
    if (data) noteStickers(data.stickers);
    if (!mine || !Array.isArray(mine.packs)) return;
    importMax = mine.import_max || 0;
    const sig = JSON.stringify(mine);
    if (sig === lastSig) return;
    lastSig = sig;
    packs = mine.packs.map((pack) => ({ ...pack })); // 다른 화면도 읽는 상태 원본은 바꾸지 않아요.
    const on = packs.reduce((sum, p) => sum + (p.on ? p.count : 0), 0);
    note.hidden = on <= mine.prompt_max;
    note.textContent = `켜진 스티커가 ${on}개예요. AI 에게는 묶음마다 고르게 ${mine.prompt_max}개까지만 알려 줘요.`;
    render();
  }

  /* ---------- 바꾸기 ---------- */

  const errorText = (err) => String((err && err.message) || err);

  // 빠르게 켰다 꺼도 누른 차례대로 저장하고, 다 저장될 때까지는 늦게 온 앞 상태가 누른 값을 되돌리지 않아요.
  let saving = Promise.resolve();
  function save(patch, okMsg) {
    unsaved += 1;
    saving = saving.then(() => sendPatch(patch, okMsg)).then(() => {
      unsaved -= 1;
      render(); // 못 바꾼 스위치와 메모는 저장된 값으로 돌아가요.
    });
  }

  async function sendPatch(patch, okMsg) {
    try {
      const reply = await TW.apiFetch("/api/stickerpacks/update", { method: "POST", body: patch });
      const pack = packs.find((p) => p.id === patch.id);
      if (pack) {
        Object.assign(pack, reply?.pack || patch);
        lastSig = ""; // 직전 상태와 같은 새 소식도 다시 받아요.
      }
      if (okMsg) TW.toast(okMsg, "ok");
    } catch (err) {
      TW.toast(`묶음을 바꾸지 못했어요: ${errorText(err)}`, "err");
    }
  }

  async function remove(id) {
    const pack = packs.find((p) => p.id === id);
    if (!pack || busy) return;
    if (!await TW.ask({
      title: "스티커 묶음을 뺄까요?",
      text: `「${pack.name}」 묶음과 스티커 ${pack.count}개를 빼요.\n옛 대화에 나온 이 스티커도 안 보이게 돼요. 다시 쓸 거면 끄기만 하거나 먼저 내보내 두세요.`,
      yes: "묶음 빼기", danger: true,
    })) return;
    if (!packs.some((p) => p.id === id)) return void TW.toast("그사이 묶음이 이미 빠졌어요.", "info");
    await work("빼는 중...", async () => {
      await saving;
      await TW.apiFetch("/api/stickerpacks/delete", { method: "POST", body: { id } });
      TW.toast(`「${pack.name}」 묶음을 뺐어요.`, "ok");
    });
  }

  async function work(text, job) {
    if (busy) return;
    busy = true;
    status.textContent = text;
    render();
    try {
      await job();
    } catch (err) {
      TW.toast(errorText(err), "err");
    } finally {
      busy = false;
      status.textContent = idleStatus;
      render();
    }
  }

  // 큰 그림 묶음을 글자로 바꿔 부풀리지 않게, 첫 줄에 목록을 적고 파일을 그대로 이어 보내요.
  function add(name, files, isZip) {
    const total = files.reduce((sum, f) => sum + f.file.size, 0);
    if (total > MAX_BYTES) {
      TW.toast("묶음이 너무 커요. 100MB 까지 넣을 수 있어요.", "warn");
      return;
    }
    work("묶음을 넣는 중...", async () => {
      const head = { name, zip: isZip, files: files.map((f) => ({ name: f.name, size: f.file.size })) };
      const res = await fetch("/api/stickerpacks/add", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: new Blob([`${JSON.stringify(head)}\n`, ...files.map((f) => f.file)]),
      });
      const out = await res.json().catch(() => null);
      if (!res.ok || !out) throw new Error((out && out.error) || `묶음을 넣지 못했어요 (HTTP ${res.status})`);
      TW.toast(`「${out.pack.name}」 묶음에 스티커 ${out.count}개를 넣고 켰어요.`, "ok");
      if (out.same) TW.toast(`같은 그림 ${out.same}장은 한 번만 넣었어요.`);
      if (out.skipped.length) {
        const names = out.skipped.slice(0, 3).join(", ");
        TW.toast(`못 넣은 파일 ${out.skipped.length}개: ${names}${out.skipped.length > 3 ? " …" : ""}`, "warn");
      }
    });
  }

  zipBtn.addEventListener("click", () => zipInput.click());
  folderBtn.addEventListener("click", () => folderInput.click());

  zipInput.addEventListener("change", () => {
    const file = zipInput.files[0];
    if (file) add(file.name.replace(/\.zip$/i, ""), [{ name: file.name, file }], true);
    zipInput.value = "";
  });

  folderInput.addEventListener("change", () => {
    const all = [...folderInput.files];
    folderInput.value = "";
    if (!all.length) return;
    const folder = (all[0].webkitRelativePath || "").split("/")[0] || "묶음";
    const files = all
      .map((file) => ({ name: (file.webkitRelativePath || file.name).split("/").slice(1).join("/") || file.name, file }))
      .filter((f) => WANTED_RE.test(f.name));
    if (files.length) add(folder, files, false);
    else TW.toast("이 폴더에는 넣을 수 있는 그림(PNG · JPG · WEBP · GIF)이 없어요.", "warn");
  });

  TW.onConfig((cfg) => noteStickers(cfg.stickers));
  TW.onState(noteState);
})();
