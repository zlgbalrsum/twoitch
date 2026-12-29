// 방송 자막 화면(OBS 브라우저 소스). 새 대사를 받아 정한 시간만 보여 줘요.
(() => {
  "use strict";
  const MAX_LINES = 4;
  const RETRY_MS = 3000;
  const FADE_MS = 400;
  const box = document.getElementById("lines");
  const lines = new Map(); // 대사 번호별 자막과 표시 시간
  let holdMs = 8000;
  let revision = 0;

  function refitAll() {
    revision++;
    layout();
  }

  // 자막이 잘리는 경우에만 크기를 낮춰요. 원래 크기는 새 줄과 다음 화면에도 그대로 쓰여요.
  function fit(line, room) {
    const { node, copy } = line;
    clearTimeout(line.pageTimer);
    node.style.removeProperty("--size");
    node.classList.remove("is-paged");
    copy.style.removeProperty("height");
    if (node.offsetHeight <= room) return;
    const max = parseInt(getComputedStyle(node).fontSize, 10);
    let low = Math.min(16, max), high = max;
    while (low < high) {
      const size = Math.ceil((low + high) / 2);
      node.style.setProperty("--size", size + "px");
      if (node.offsetHeight <= room) low = size;
      else high = size - 1;
    }
    node.style.setProperty("--size", low + "px");
    if (node.offsetHeight <= room) return;

    // 작은 방송 창에 한 대사조차 들어가지 않을 때만 원래 표시 시간 안에서 나눠 보여요.
    const padding = node.offsetHeight - copy.offsetHeight;
    node.classList.add("is-paged");
    copy.style.height = Math.max(1, room - padding - 1) + "px";
    const step = copy.getBoundingClientRect().width + low;
    const pages = Math.round((copy.scrollWidth + low) / step);
    // 창 크기나 옛 대사가 바뀌어도 지금 읽는 자막을 처음부터 반복하거나 연장하지 않아요.
    return function pageAtTime() {
      const now = performance.now();
      const stepMs = line.duration / pages;
      const page = Math.min(pages - 1, Math.floor((now - line.start) / stepMs));
      copy.scrollLeft = page * step;
      if (page + 1 < pages) {
        const wait = line.start + (page + 1) * stepMs - now;
        line.pageTimer = setTimeout(pageAtTime, Math.max(16, Math.ceil(wait)));
      }
    };
  }

  let scheduled = 0;
  function layout() {
    if (scheduled || !lines.size) return;
    scheduled = requestAnimationFrame(() => {
      scheduled = 0;
      if (!lines.size) return;
      const style = getComputedStyle(box);
      const top = parseFloat(style.paddingTop);
      const room = Math.floor(box.clientHeight - top - parseFloat(style.paddingBottom));
      if (room < 1) {
        for (const line of lines.values()) {
          clearTimeout(line.pageTimer);
          line.paused = true;
        }
        return;
      }
      // 새 대사가 와도 앞 대사의 폭과 높이는 같아요. 바뀐 대사만 다시 재요.
      for (const line of lines.values()) {
        if (line.revision === revision) continue;
        line.page = fit(line, room);
        line.revision = revision;
        line.paused = true;
      }
      // 한 칸에 뜨는 최신 자막은 온전히 보여 주고, 위쪽이 걸친 옛 대사는 통째로 가려요.
      for (const line of lines.values()) {
        const hidden = line.node.offsetTop < Math.floor(top);
        line.node.style.visibility = hidden ? "hidden" : "";
        if (hidden) clearTimeout(line.pageTimer);
        else if (line.paused) line.page?.();
        line.paused = hidden;
      }
    });
  }

  window.addEventListener("resize", refitAll);
  document.addEventListener("visibilitychange", refitAll);
  document.fonts?.ready.then(refitAll);
  document.fonts?.addEventListener("loadingdone", refitAll);

  function drop(id) {
    const line = lines.get(id);
    if (!line) return;
    clearTimeout(line.timer);
    clearTimeout(line.pageTimer);
    lines.delete(id);
    line.node.remove();
    layout();
  }

  function fade(id) {
    const line = lines.get(id);
    line.node.classList.add("is-gone");
    line.timer = setTimeout(() => drop(id), FADE_MS);
  }

  function show({ id, name, text }) {
    drop(id);
    const node = document.createElement("div");
    node.className = "line";
    const copy = document.createElement("div");
    copy.className = "caption-copy";
    node.append(copy);
    if (name) {
      const who = document.createElement("span");
      who.className = "name";
      who.textContent = name;
      copy.append(who);
    }
    const body = document.createElement("span");
    body.textContent = text;
    copy.append(body);
    box.append(node);
    lines.set(id, { node, copy, body, start: performance.now(), duration: holdMs, timer: setTimeout(() => fade(id), holdMs) });
    layout();
    while (lines.size > MAX_LINES) drop(lines.keys().next().value);
  }

  function clear() {
    [...lines.keys()].forEach(drop);
  }

  function connect() {
    const es = new EventSource(`/overlay/events${location.search}`);
    let closed = false;
    const on = (name, fn) => es.addEventListener(name, (ev) => {
      if (!closed) fn(JSON.parse(ev.data));
    });
    on("look", ({ size, hold }) => {
      holdMs = hold * 1000;
      const style = document.documentElement.style;
      if (style.getPropertyValue("--size") === `${size}px`) return;
      style.setProperty("--size", `${size}px`);
      refitAll();
    });
    on("line", show);
    on("edit", ({ id, text }) => {
      if (!text) drop(id);
      else if (lines.has(id)) {
        const line = lines.get(id);
        line.body.textContent = text;
        line.revision = undefined;
        layout();
      }
    });
    on("remove", ({ id }) => drop(id));
    on("clear", clear);
    // 자막을 끄면 떠 있던 대사도 바로 지워요. 껐다 켜거나 투위치를 다시 켜도 OBS 에서 손대지 않고 이어지게 계속 두드려요.
    es.onerror = () => {
      if (closed) return;
      closed = true;
      es.close();
      clear();
      setTimeout(connect, RETRY_MS);
    };
  }

  connect();
})();
