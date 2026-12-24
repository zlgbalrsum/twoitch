// 방송 자막 화면(OBS 브라우저 소스). 새 대사를 받아 정한 시간만 보여 줘요.
(() => {
  "use strict";
  const MAX_LINES = 4;
  const RETRY_MS = 3000;
  const FADE_MS = 400;
  const box = document.getElementById("lines");
  const lines = new Map(); // 대사 번호 → { node, text, timer }
  let holdMs = 8000;

  function drop(id) {
    const line = lines.get(id);
    if (!line) return;
    clearTimeout(line.timer);
    lines.delete(id);
    line.node.remove();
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
    if (name) {
      const who = document.createElement("span");
      who.className = "name";
      who.textContent = name;
      node.append(who);
    }
    const body = document.createElement("span");
    body.textContent = text;
    node.append(body);
    box.append(node);
    lines.set(id, { node, body, timer: setTimeout(() => fade(id), holdMs) });
    while (lines.size > MAX_LINES) drop(lines.keys().next().value);
  }

  function clear() {
    [...lines.keys()].forEach(drop);
  }

  function connect() {
    const es = new EventSource(`/overlay/events${location.search}`);
    const on = (name, fn) => es.addEventListener(name, (ev) => fn(JSON.parse(ev.data)));
    on("look", ({ size, hold }) => {
      document.documentElement.style.setProperty("--size", `${size}px`);
      holdMs = hold * 1000;
    });
    on("line", show);
    on("edit", ({ id, text }) => {
      if (!text) drop(id);
      else if (lines.has(id)) lines.get(id).body.textContent = text;
    });
    on("remove", ({ id }) => drop(id));
    on("clear", clear);
    // 자막을 끄면 떠 있던 대사도 바로 지워요. 껐다 켜거나 투위치를 다시 켜도 OBS 에서 손대지 않고 이어지게 계속 두드려요.
    es.onerror = () => {
      es.close();
      clear();
      setTimeout(connect, RETRY_MS);
    };
  }

  connect();
})();
