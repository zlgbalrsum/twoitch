/* 투위치 아이콘을 화면에 그리고 움직이는 코드예요. 그림과 숫자는 icons.js 에만 있어요.

   쓰는 법: 요소에 data-icon="이름" 을 적으면 맨 앞에 그림(svg)이 들어가요. 이름을 바꾸면 그림도 바뀌어요.
   글을 textContent 로 통째로 바꿔도 그림을 다시 넣어 줘요(그래서 부르는 쪽은 아이콘을 신경 쓰지 않아요).
     data-icon-size="small" 16px 자리 꼴 · "tiny" 14px 아래 꼴 · data-icon-enter 처음 나타날 때 한 번 움직임
   CSS 가 가면으로 쓰는 두 그림(접는 칸 꺾쇠 · 끝난 단계)은 --icon-mask-이름 으로 내줘요.

   움직임: 누르면 그 단추가 하는 일을 한 번 보여 줘요. 마우스를 올리면 40% 만, 켜지면 초록 불이 톡, aria-busy 인 동안은 되풀이해요.
   세기는 <html data-icon-motion="off | soft | rich"> 이고(처음 값 rich), 기기의 「움직임 줄이기」가 켜져 있으면 늘 멈춰요. */
(() => {
  "use strict";
  const { icons, soft, lamp } = window.TwoitchIcons;
  const NS = "http://www.w3.org/2000/svg";
  const HOST = "[data-icon]";
  const PRESS = "button, a, label, summary, [role=button], [data-icon-press]";
  const EASE = { soft: "cubic-bezier(.3, .1, .35, 1)", rich: "cubic-bezier(.4, 0, .3, 1)" };
  const HOVER_SHARE = 0.4;
  const PRESS_WINDOW_MS = 700;   // 누른 뒤 이 안에 그림이 바뀌면 새 그림도 한 번 움직여요
  const BUSY_REST_MS = 260;      // 되풀이 사이의 쉼
  const MASKS = ["expandDown", "check"];
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const canHover = matchMedia("(hover: hover)");
  const pressedAt = new WeakMap();
  const pictures = new WeakMap();  // svg → { icon, name, els }
  const last = new WeakMap();      // 요소 → 마지막에 넣은 svg. 글만 바뀌었으면 같은 그림을 도로 넣어 움직임이 안 끊겨요

  const level = () => (still.matches ? "off" : document.documentElement.dataset.iconMotion || "rich");

  /* ---------- 그리기 ---------- */
  function draw(name, size) {
    const icon = Object.hasOwn(icons, name) ? icons[name] : null;
    if (!icon) return null;
    const els = (size === "tiny" && icon.tiny) || (size && icon.small) || icon.els;
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    svg.classList.add("tw-icon");
    if (els === icon.tiny) svg.classList.add("is-tiny");
    for (const el of els) {
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", el.d);
      path.setAttribute("class", `i-${el.kind}${el.lit ? " i-lit" : ""}${el.glow ? " i-glow" : ""}${el.tr ? " i-tr" : ""}`);
      if (el.draw) path.setAttribute("pathLength", "1");
      svg.append(path);
    }
    pictures.set(svg, { icon, name, els });
    return svg;
  }

  const ownPicture = (host) => host.querySelector(":scope > svg.tw-icon");

  function dress(host) {
    const name = host.dataset.icon;
    const old = ownPicture(host) || last.get(host);
    if (old && pictures.get(old)?.name === name) {
      if (host.firstChild !== old) host.prepend(old);
      if (host.getAttribute("aria-busy") === "true") busy(host); // 떼었다 다시 붙인 자리면 되풀이를 이어요
      return;
    }
    const svg = draw(name, host.dataset.iconSize);
    if (!svg) { old?.remove(); last.delete(host); return; }
    if (old?.parentNode === host) old.replaceWith(svg); else host.prepend(svg);
    last.set(host, svg);
    if (host.getAttribute("aria-busy") === "true") busy(host);
    else if (!old && host.dataset.iconEnter) play(svg, "press");
    else if (performance.now() - (pressedAt.get(host.closest(PRESS) || host) ?? -Infinity) < PRESS_WINDOW_MS) play(svg, "press");
  }

  function dressAll(root) {
    if (root.matches?.(HOST)) dress(root);
    for (const host of root.querySelectorAll?.(HOST) ?? []) dress(host);
  }

  /* ---------- 움직이기 ---------- */
  function transform(f, o, share) {
    const part = (v, rest) => rest + ((v ?? rest) - rest) * share;
    const s = part(f.s, 1);
    return `translate(${part(f.x, 0)}px, ${part(f.y, 0)}px) translate(${o[0]}px, ${o[1]}px) rotate(${part(f.r, 0)}deg) scale(${s * part(f.sx, 1)}, ${s * part(f.sy, 1)}) translate(${-o[0]}px, ${-o[1]}px)`;
  }

  // mode: press(누름) · hover(올림 40%) · lamp(켜짐)
  function play(svg, mode) {
    const now = level();
    const picture = pictures.get(svg);
    if (now === "off" || !picture || svg.classList.contains("is-tiny")) return [];
    const { icon, els } = picture;
    const share = mode === "hover" ? HOVER_SHARE : 1;
    const isOn = Boolean(svg.parentElement?.matches("[aria-pressed=true], [aria-expanded=true], [aria-busy=true], .is-lit"));
    const made = [];
    [...svg.children].forEach((path, i) => {
      const el = els[i];
      if (el.lit && !isOn) return;
      let part, dur, ease = EASE.soft;
      if (mode === "lamp") {
        if (!isOn || (!el.lit && !el.glow)) return;
        const b = path.getBBox();
        part = { o: [b.x + b.width / 2, b.y + b.height / 2], k: lamp.k };
        dur = lamp.dur;
      } else if (now === "rich") {
        part = icon.scene.parts[el.part];
        dur = icon.scene.dur;
        ease = EASE.rich;
      } else if (!el.tr) {
        part = soft[icon.soft];
        dur = part.dur;
      }
      if (!part) return;
      const o = part.o || [12, 12];
      const rest = el.tr ? 0 : 1;
      const frames = part.k.map(([at, f]) => ({
        offset: at,
        transform: transform(f, o, share),
        opacity: rest + ((f.op ?? rest) - rest) * share,
        ...(el.draw && now === "rich" ? { strokeDasharray: "1 1", strokeDashoffset: String((1 - (f.d ?? 1)) * share) } : {}),
      }));
      for (const running of path.getAnimations()) running.cancel();
      made.push(path.animate(frames, { duration: dur, easing: ease }));
    });
    return made;
  }

  const moving = (svg) => svg.getAnimations({ subtree: true }).length > 0;
  const settled = (list) => Promise.allSettled(list.map((a) => a.finished));

  async function lightUp(host) {
    const before = ownPicture(host);
    const running = before ? before.getAnimations({ subtree: true }) : [];
    if ((await settled(running)).some((r) => r.status === "rejected")) return; // 그 사이 다시 눌렀어요
    if (running.length && level() === "rich" && before.querySelector(".i-glow")) return; // 누름 장면에서 불이 이미 뛰었어요
    const svg = ownPicture(host);
    if (svg?.getClientRects().length) play(svg, "lamp"); // 접힌 칸 안이면 자리를 잴 수 없어요
  }

  async function busy(host) {
    if (host.dataset.iconBusy) return;
    host.dataset.iconBusy = "1";
    while (host.isConnected && host.getAttribute("aria-busy") === "true") {
      const svg = ownPicture(host);
      const made = svg ? play(svg, "press") : [];
      if (!made.length) break;
      await settled(made);
      await new Promise((next) => setTimeout(next, BUSY_REST_MS));
    }
    delete host.dataset.iconBusy;
  }

  // 세기를 「없음」에서 되돌렸을 때, 아직 기다리는 자리는 다시 돌아요
  function resumeBusy() {
    if (level() === "off") return;
    for (const host of document.querySelectorAll(`${HOST}[aria-busy=true]`)) busy(host);
  }
  still.addEventListener("change", resumeBusy);

  /* ---------- 듣기 ---------- */
  const picturesIn = (target) => {
    const press = target.closest?.(PRESS);
    if (!press || press.matches(":disabled, [aria-disabled=true]") || press.control?.matches(":disabled, [aria-disabled=true]")) return null;
    return { press, list: press.querySelectorAll("svg.tw-icon") };
  };

  function onPress(event) {
    if (event.type === "keydown" && (event.repeat || (event.key !== "Enter" && event.key !== " "))) return;
    if (event.type === "pointerdown" && event.button !== 0) return;
    const hit = picturesIn(event.target);
    if (!hit) return;
    pressedAt.set(hit.press, performance.now());
    for (const svg of hit.list) play(svg, "press");
  }

  addEventListener("pointerdown", onPress, { passive: true, capture: true });
  addEventListener("keydown", onPress, { capture: true });
  addEventListener("pointerover", (event) => {
    if (!canHover.matches || event.pointerType === "touch") return;
    const hit = picturesIn(event.target);
    if (!hit || hit.press.contains(event.relatedTarget)) return;
    for (const svg of hit.list) if (!moving(svg)) play(svg, "hover");
  }, { passive: true });

  new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === "childList") {
        if (r.target.matches?.(HOST)) dress(r.target);
        for (const node of r.addedNodes) if (node.nodeType === 1 && node.namespaceURI !== NS) dressAll(node);
      } else if (r.attributeName === "data-icon") {
        dress(r.target);
      } else if (r.attributeName === "data-icon-motion") {
        resumeBusy();
      } else {
        const value = r.target.getAttribute(r.attributeName);
        if (value !== "true" || r.oldValue === "true") continue;
        if (!r.target.matches(HOST)) continue;
        dress(r.target); // 같은 순간에 글도 바뀌었으면 그림부터 도로 넣어요
        if (r.attributeName === "aria-busy") busy(r.target); else lightUp(r.target);
      }
    }
  }).observe(document.documentElement, {
    subtree: true, childList: true, attributes: true, attributeOldValue: true,
    attributeFilter: ["data-icon", "data-icon-motion", "aria-pressed", "aria-expanded", "aria-busy"],
  });
  for (const name of MASKS) {
    const shape = icons[name].tiny.map((el) => `<path d='${el.d}'/>`).join("");
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='#000' stroke-width='2.5' stroke-linecap='round' stroke-linejoin='round'>${shape}</svg>`;
    document.documentElement.style.setProperty(`--icon-mask-${name}`, `url("data:image/svg+xml,${encodeURIComponent(svg)}")`);
  }
  dressAll(document);

  window.TwoitchIcons.draw = draw;
  window.TwoitchIcons.play = play;
})();
