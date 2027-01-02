/* 브라우저 기본 모양을 대신하는 부품: 확인 창 · 설명 쪽지 · 숫자 단추 · 오른쪽 클릭 · 글꼴 목록 · 색 고르기.
   값과 저장은 원래 칸이 그대로 맡고, 여기서는 고른 값을 넣은 뒤 원래의 input · change 를 알려요. */
(() => {
  "use strict";

  function make(tag, cls, attrs, ...kids) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    for (const [name, value] of Object.entries(attrs || {})) node.setAttribute(name, value);
    node.append(...kids);
    return node;
  }
  const tell = (node, ...names) => names.forEach((name) => node.dispatchEvent(new Event(name, { bubbles: true })));
  const canFocus = (node) => Boolean(node && node.isConnected && !node.disabled && node !== document.body);
  let toast = () => {}; // app.js 가 준비되면 이어 줘요.

  /* ---------- 앞에 뜨는 창 하나 ---------- */
  // 초점은 창 안에만 있고, 닫으면 있던 자리로 돌아가요. Tab 은 app.js 가 창 안에 가둬요.
  function layer(id, role) {
    const title = make("h2", "modal-title", { id: `${id}Title` });
    const card = make("div", "modal-card", {}, make("div", "modal-head", {}, title));
    const node = make("div", "modal-backdrop", { id, role, "aria-modal": "true", "aria-labelledby": `${id}Title` }, card);
    node.hidden = true;
    let first = null, back = null, answer = null, opened = 0;
    function close(value) {
      if (node.hidden) return;
      node.hidden = true;
      document.removeEventListener("focusin", hold, true);
      const done = answer;
      answer = null;
      if (canFocus(back)) back.focus({ preventScroll: true });
      // 두 번 누른 둘째 누름이 창 뒤의 단추까지 내려가지 않게 해요.
      const swallow = (ev) => {
        if (ev.detail < 2) return;
        ev.preventDefault();
        ev.stopImmediatePropagation();
      };
      window.addEventListener("click", swallow, true);
      setTimeout(() => window.removeEventListener("click", swallow, true), 400);
      done(value);
    }
    function hold(ev) {
      if (!node.contains(ev.target)) first.focus({ preventScroll: true });
    }
    // 여는 누름이 이어져서 답까지 눌리지 않게 해요.
    node.addEventListener("click", (ev) => {
      if (ev.detail > 1 && performance.now() - opened < 500) {
        ev.preventDefault();
        ev.stopImmediatePropagation();
      }
    }, true);
    node.addEventListener("keydown", (ev) => {
      if ((ev.key === "Enter" || ev.key === " ") && ev.repeat) ev.preventDefault();
      if (ev.key !== "Escape" || ev.isComposing) return;
      ev.preventDefault();
      ev.stopPropagation();
      if (!ev.repeat) close(node.cancelValue);
    });
    node.addEventListener("click", (ev) => ev.target === node && close(node.cancelValue));
    return {
      node, card, title, close,
      open(focus) {
        if (!node.isConnected) document.body.append(node);
        hideTip();
        closeMenu();
        back = document.activeElement;
        first = focus;
        opened = performance.now();
        node.hidden = false;
        document.addEventListener("focusin", hold, true);
        first.focus({ preventScroll: true });
        return new Promise((done) => { answer = done; });
      },
    };
  }

  /* ---------- 확인 창 ---------- */
  let asking = null, turn = Promise.resolve();
  function buildAsk() {
    const box = layer("askWindow", "alertdialog");
    const text = make("p", "hint ask-text", { id: "askWindowText" });
    const no = make("button", "btn", { type: "button" });
    const yes = make("button", "btn", { type: "button" });
    box.node.setAttribute("aria-describedby", text.id);
    box.node.cancelValue = false;
    box.card.append(text, make("div", "btn-row", {}, no, yes));
    no.addEventListener("click", () => box.close(false));
    yes.addEventListener("click", () => box.close(true));
    return { box, text, no, yes };
  }
  // 처음 초점은 언제나 취소예요. 한꺼번에 둘을 물으면 차례로 떠요.
  function ask({ title, text, yes, no = "취소", danger = false }) {
    const answer = turn.then(() => {
      asking ??= buildAsk();
      asking.box.title.textContent = title;
      asking.text.textContent = text || "";
      asking.text.hidden = !text;
      asking.no.textContent = no;
      asking.yes.textContent = yes;
      asking.yes.className = danger ? "btn btn-danger" : "btn btn-primary";
      return asking.box.open(asking.no);
    });
    turn = answer.catch(() => {});
    return answer;
  }

  /* ---------- 설명 쪽지 ---------- */
  // 보이는 동안에만 title 을 맡아 둬요. 그래야 브라우저 쪽지가 같이 뜨지 않고, 화면 읽기 이름도 남아요.
  const tip = make("div", "tip", { "aria-hidden": "true" });
  tip.hidden = true;
  let held = [], tipOwner = null, tipTimer = 0, tipWatch = 0;
  const rename = new MutationObserver((changes) => {
    for (const { target } of changes) {
      const item = held.find((one) => one.node === target);
      if (!item || !target.hasAttribute("title")) continue;
      item.title = target.getAttribute("title");
      nameHeld(item);
      target.removeAttribute("title");
      rename.takeRecords();
      if (item === held[0]) {
        if (!item.title) hideTip(true);
        else if (!tip.hidden) { tip.textContent = item.title; placeTip(); }
      }
    }
  });
  function nameHeld(item) {
    if (item.extra) item.node.removeAttribute(item.extra);
    const { node, title } = item;
    const named = node.hasAttribute("aria-label") || node.hasAttribute("aria-labelledby") || node.labels?.length || node.textContent.trim();
    item.extra = !title || node.getAttribute("aria-label") === title || node.hasAttribute("aria-description") ? ""
      : named ? "aria-description" : "aria-label";
    if (item.extra) node.setAttribute(item.extra, title);
  }
  function release() {
    clearTimeout(tipTimer);
    clearInterval(tipWatch);
    rename.disconnect();
    for (const { node, title, extra } of held) {
      if (extra) node.removeAttribute(extra);
      if (!node.hasAttribute("title")) node.setAttribute("title", title);
    }
    held = [];
    tipOwner = null;
    tip.hidden = true;
  }
  // keep: 글은 치우되, 아직 그 위에 있으니 브라우저 쪽지가 대신 뜨지 않게 title 은 맡아 둬요.
  function hideTip(keep = true) {
    if (!keep) return release();
    clearTimeout(tipTimer);
    tip.hidden = true;
  }
  function placeTip() {
    const at = tipOwner.getBoundingClientRect(), gap = 6, edge = 8;
    tip.style.left = tip.style.top = "0";
    const { width, height } = tip.getBoundingClientRect();
    const below = at.bottom + gap + height <= innerHeight - edge;
    tip.style.left = `${Math.max(edge, Math.min(at.left + (at.width - width) / 2, innerWidth - width - edge))}px`;
    tip.style.top = `${below ? at.bottom + gap : Math.max(edge, at.top - gap - height)}px`;
  }
  function showTip(target, wait) {
    const owner = target?.closest?.("[title]") || (tipOwner?.contains(target) ? tipOwner : null);
    if (owner === tipOwner) return;
    release();
    if (!owner || tip.contains(owner)) return;
    tipOwner = owner;
    if (!owner.title) return; // 빈 title 은 「여기는 쪽지를 띄우지 마」라는 뜻이라 그대로 둬요.
    for (let node = owner; node; node = node.parentElement) {
      if (!node.hasAttribute("title")) continue;
      const item = { node, title: node.getAttribute("title"), extra: "" };
      held.push(item);
      if (node === owner) nameHeld(item);
      node.removeAttribute("title");
      rename.observe(node, { attributes: true, attributeFilter: ["title"] });
    }
    if (!held[0].title.trim()) return;
    tipTimer = setTimeout(() => {
      if (!owner.isConnected || !owner.getClientRects().length) return release();
      tip.textContent = held[0].title;
      if (!tip.isConnected) document.body.append(tip);
      tip.hidden = false;
      placeTip();
      tipWatch = setInterval(() => {
        if (!owner.isConnected || !owner.getClientRects().length) release();
      }, 300);
    }, wait);
  }
  document.addEventListener("pointerover", (ev) => {
    if (ev.pointerType !== "touch") showTip(ev.target, 450);
  }, true);
  document.addEventListener("pointerout", (ev) => {
    if (!ev.relatedTarget && !tipOwner?.contains(document.activeElement)) release();
  }, true);
  document.addEventListener("focusin", (ev) => {
    if (ev.target.matches?.(":focus-visible")) showTip(ev.target, 120);
  }, true);
  document.addEventListener("focusout", (ev) => {
    if (tipOwner?.contains(ev.target)) release();
  }, true);
  document.addEventListener("pointerdown", () => hideTip(), true);
  document.addEventListener("keydown", (ev) => {
    if (!["Tab", "Shift"].includes(ev.key)) hideTip();
  }, true);
  document.addEventListener("scroll", () => hideTip(), { capture: true, passive: true });
  window.addEventListener("blur", () => release());
  // 쪽지가 맡아 둔 동안에도 원래 글을 읽어요.
  const titleOf = (node) => held.find((item) => item.node === node)?.title ?? node.title;

  /* ---------- 펼침 목록 ---------- */
  // 펼친 목록에서 누른 Esc · 글자 키는 목록이 써요. 뒤의 설정창이 함께 닫히면 안 돼요.
  document.addEventListener("keydown", (ev) => {
    if (ev.target.tagName === "OPTION" && ev.key !== "Tab") ev.stopPropagation();
  }, true);

  /* ---------- 숫자 더하기 · 빼기 ---------- */
  // 자판은 칸의 위아래 화살표가 그대로 맡아요. 그래서 단추는 탭 순서와 화면 읽기에서 빼요.
  function addTally(input) {
    const box = make("span", "tally");
    input.replaceWith(box);
    box.append(input);
    for (const [name, move, mark] of [["빼기", "stepDown", "minus"], ["더하기", "stepUp", "plus"]]) {
      const button = make("button", `tally-btn is-${mark}`, { type: "button", tabindex: "-1", "aria-hidden": "true", "data-step": name });
      let timer = 0, moved = false, pointer = null;
      const step = () => {
        if (input.disabled || input.readOnly || !input.isConnected || document.hidden ||
            !button.getClientRects().length || button.closest("[inert]")) return stop();
        const before = input.value;
        input[move]();
        if (input.value === before) return;
        moved = true;
        tell(input, "input");
      };
      const stop = (ev) => {
        if (ev?.pointerId != null && ev.pointerId !== pointer) return;
        clearTimeout(timer);
        timer = 0;
        pointer = null;
        window.removeEventListener("pointerup", stop, true);
        window.removeEventListener("pointercancel", stop, true);
        window.removeEventListener("pointermove", track, true);
        window.removeEventListener("keydown", stop, true);
        document.removeEventListener("visibilitychange", stop);
        window.removeEventListener("blur", stop);
        window.removeEventListener("pagehide", stop);
        if (moved) tell(input, "change"); // 누르고 있던 동안은 한 번만 저장해요.
        moved = false;
      };
      // 손가락으로 끌면 브라우저가 누른 단추에 계속 신호를 줘요. 실제 위치도 확인해요.
      const track = (ev) => {
        if (ev.pointerId !== pointer) return;
        const { left, top, right, bottom } = button.getBoundingClientRect();
        if (ev.clientX < left || ev.clientX >= right || ev.clientY < top || ev.clientY >= bottom) stop();
      };
      const again = () => {
        // 칸이 잠기면 step 안에서 다음 반복까지 끊을 수 있게 먼저 예약해요.
        timer = setTimeout(again, 60);
        step();
      };
      button.addEventListener("pointerdown", (ev) => {
        if (timer || ev.button || input.disabled || input.readOnly) return;
        ev.preventDefault();
        pointer = ev.pointerId;
        if (ev.pointerType === "mouse") input.focus({ preventScroll: true }); // 폰에서는 자판이 튀어나오지 않게 해요.
        window.addEventListener("pointerup", stop, true);
        window.addEventListener("pointercancel", stop, true);
        window.addEventListener("pointermove", track, true);
        window.addEventListener("keydown", stop, true);
        document.addEventListener("visibilitychange", stop);
        window.addEventListener("blur", stop);
        window.addEventListener("pagehide", stop);
        timer = setTimeout(again, 420);
        step();
      });
      button.addEventListener("pointerleave", stop);
      button.addEventListener("mousedown", (ev) => ev.preventDefault());
      button.addEventListener("click", (ev) => ev.preventDefault()); // 이름표 안에 있어도 칸을 다시 누르지 않아요.
      button.addEventListener("contextmenu", (ev) => ev.preventDefault());
      box.append(button);
    }
  }
  document.querySelectorAll('input[type="number"].control').forEach(addTally);

  /* ---------- 오른쪽 클릭 ---------- */
  // 글칸의 초점과 고른 글을 그대로 둔 채 떠요. Shift 를 누르고 누르면 브라우저 메뉴가 나와요(맞춤법 등).
  const menu = make("div", "context-menu", { role: "menu", id: "contextMenu", "aria-label": "글 메뉴" });
  menu.hidden = true;
  let menuField = null, menuBefore = null, pasteBlocked = !navigator.clipboard?.readText;
  let roomRevision = 0;
  function roomChanged() {
    roomRevision += 1;
    closeMenu();
  }
  if (!pasteBlocked) {
    navigator.permissions?.query({ name: "clipboard-read" }).then((found) => {
      const look = () => { pasteBlocked = found.state === "denied"; };
      look();
      found.addEventListener("change", look);
    }).catch(() => {});
  }
  const WRITABLE = 'textarea, input:is(:not([type]), [type="text"], [type="search"], [type="password"], [type="number"], [type="url"], [type="email"], [type="tel"])';

  async function paste(field) {
    // 읽는 동안 다른 창이 방을 바꾸면 빈 입력칸도 새 방의 것이에요.
    const rooms = document.getElementById("sessionSelect"), room = rooms?.value;
    const revision = roomRevision;
    const active = document.activeElement;
    const { value, selectionStart, selectionEnd } = field;
    try {
      const text = await navigator.clipboard.readText();
      if (!text || !field.isConnected || field.disabled || field.readOnly) return;
      if (revision !== roomRevision || rooms?.value !== room || document.activeElement !== active || field.value !== value
          || field.selectionStart !== selectionStart || field.selectionEnd !== selectionEnd) {
        return toast("입력할 곳이 바뀌었어요. 다시 붙여넣어 주세요.", "warn");
      }
      field.focus({ preventScroll: true });
      if (document.activeElement === field) document.execCommand("insertText", false, text); // 되돌리기와 글자 수 한도가 그대로 먹어요.
    } catch {
      toast("브라우저가 붙여넣기를 막았어요. Ctrl+V로 붙여 주세요.", "warn");
    }
  }

  function menuItems(target) {
    const field = target.closest?.(WRITABLE);
    if (field && !field.disabled) {
      const can = (name) => document.queryCommandEnabled(name);
      const write = !field.readOnly, secret = field.type === "password";
      return [
        !secret && write && ["잘라내기", "Ctrl+X", can("cut"), () => document.execCommand("cut")],
        !secret && ["복사", "Ctrl+C", can("copy"), () => document.execCommand("copy")],
        write && ["붙여넣기", "Ctrl+V", true, () => paste(field)],
        ["모두 고르기", "Ctrl+A", Boolean(field.value), () => { field.focus({ preventScroll: true }); field.select(); }],
      ].filter(Boolean);
    }
    const link = target.closest?.("a[href]");
    const picked = String(getSelection() || "").trim();
    return [
      picked && ["복사", "Ctrl+C", true, () => document.execCommand("copy")],
      link && ["링크 열기", "", true, () => link.click()],
      link && ["링크 주소 복사", "", true, () => navigator.clipboard?.writeText(link.href).catch(() => toast("주소를 복사하지 못했어요.", "warn"))],
    ].filter(Boolean);
  }

  function light(item) {
    for (const one of menu.children) one.classList.toggle("is-on", one === item);
    if (item) menuField?.setAttribute("aria-activedescendant", item.id);
  }
  function closeMenu() {
    if (menu.hidden) return;
    menu.hidden = true;
    if (menuBefore === null) menuField?.removeAttribute("aria-activedescendant");
    else menuField?.setAttribute("aria-activedescendant", menuBefore);
    menuField = null;
  }
  function openMenu(ev) {
    closeMenu();
    if (ev.shiftKey && ev.button === 2) return;
    if (ev.pointerType === "touch") return; // 손가락의 글 고르기 도구는 폰의 것을 써요.
    const target = ev.target;
    if (pasteBlocked && target.closest?.(WRITABLE)) return; // 붙여넣기를 못 하는 메뉴로 바꾸지 않아요.
    ev.preventDefault();
    const items = menuItems(target);
    if (!items.length) return;
    hideTip();
    menuField = document.activeElement;
    menuBefore = menuField?.getAttribute("aria-activedescendant") ?? null;
    menu.replaceChildren(...items.map(([label, key, on, run], i) => {
      const item = make("div", "context-item", { role: "menuitem", id: `contextItem${i}`, "aria-disabled": String(!on) },
        make("span", "", {}, label), make("span", "context-key", { "aria-hidden": "true" }, key));
      item.run = () => {
        if (!on) return;
        closeMenu();
        run();
      };
      item.addEventListener("click", item.run);
      item.addEventListener("pointermove", () => on && light(item));
      return item;
    }));
    if (!menu.isConnected) document.body.append(menu);
    menu.hidden = false;
    const { width, height } = menu.getBoundingClientRect(), edge = 8;
    const x = ev.clientX, y = ev.clientY;
    menu.style.left = `${Math.max(edge, Math.min(x, innerWidth - width - edge))}px`;
    menu.style.top = `${Math.max(edge, y + height + edge <= innerHeight ? y : y - height)}px`;
    if (ev.button !== 2) light(menu.querySelector('[aria-disabled="false"]'));
  }
  document.addEventListener("contextmenu", (ev) => ev.defaultPrevented || openMenu(ev));
  menu.addEventListener("mousedown", (ev) => ev.preventDefault());
  menu.addEventListener("contextmenu", (ev) => { ev.preventDefault(); ev.stopPropagation(); });
  document.addEventListener("pointerdown", (ev) => menu.contains(ev.target) || closeMenu(), true);
  document.addEventListener("scroll", closeMenu, { capture: true, passive: true });
  window.addEventListener("blur", closeMenu);
  window.addEventListener("resize", () => { closeMenu(); hideTip(); });
  document.addEventListener("keydown", (ev) => {
    if (menu.hidden || ["Shift", "Control", "Alt", "Meta"].includes(ev.key)) return;
    const items = [...menu.querySelectorAll('[aria-disabled="false"]')];
    const now = items.findIndex((item) => item.classList.contains("is-on"));
    const next = { ArrowDown: now + 1, ArrowUp: now < 0 ? -1 : now - 1, Home: 0, End: -1 }[ev.key];
    if (next === undefined && !["Escape", "Enter", " "].includes(ev.key)) return closeMenu();
    ev.preventDefault();
    ev.stopImmediatePropagation();
    if (next !== undefined) light(items[(next + items.length) % items.length]);
    else if (ev.key === "Escape" || now < 0) closeMenu();
    else if (!ev.repeat) items[now].run();
  }, true);

  /* ---------- 글꼴 목록 ---------- */
  // 이름마다 그 글꼴로 보여 줘요. 고르면 칸에 넣기만 하고, 적용은 그대로 「적용」이나 Enter 예요.
  function fontList(input, list) {
    let names = [], on = -1;
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", list.id);
    input.setAttribute("aria-expanded", "false");
    const close = () => {
      list.hidden = true;
      on = -1;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    };
    const point = (index) => {
      const items = list.children;
      if (!items.length) return;
      items[on]?.setAttribute("aria-selected", "false");
      on = (index + items.length) % items.length;
      items[on].setAttribute("aria-selected", "true");
      items[on].scrollIntoView({ block: "nearest" });
      input.setAttribute("aria-activedescendant", items[on].id);
    };
    const pick = (name) => {
      input.value = name;
      tell(input, "input");
      close();
    };
    const open = (all) => {
      const typed = all ? "" : input.value.trim().toLowerCase();
      const found = names.filter((name) => name.toLowerCase().includes(typed));
      on = -1;
      input.removeAttribute("aria-activedescendant");
      if (!found.length || (found.length === 1 && found[0] === input.value)) return close();
      list.replaceChildren(...found.map((name, i) => {
        const item = make("div", "font-option", { role: "option", id: `${list.id}-${i}`, "aria-selected": "false" }, name);
        item.style.fontFamily = `"${name.replace(/["\\]/g, "")}", var(--font)`;
        item.addEventListener("click", () => pick(name));
        return item;
      }));
      list.hidden = false;
      list.scrollTop = 0;
      input.setAttribute("aria-expanded", "true");
    };
    list.addEventListener("mousedown", (ev) => ev.preventDefault());
    input.addEventListener("click", () => list.hidden ? open(true) : close());
    input.addEventListener("input", (ev) => ev.isTrusted && open(false));
    input.addEventListener("blur", close);
    input.addEventListener("keydown", (ev) => {
      if (ev.isComposing) return;
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        if (list.hidden) open(true);
        point(ev.key === "ArrowDown" ? on + 1 : on < 0 ? -1 : on - 1);
      } else if (ev.key === "Escape" && !list.hidden) {
        ev.preventDefault();
        ev.stopPropagation();
        close();
      } else if (ev.key === "Enter" && !list.hidden) {
        if (on < 0) return close();
        ev.preventDefault();
        ev.stopImmediatePropagation();
        pick(list.children[on].textContent);
      }
    });
    return (next) => {
      names = next;
      if (document.activeElement === input) open(true);
    };
  }
  const fontInput = document.getElementById("customFont"), fontBox = document.getElementById("pcFontList");
  const setFonts = fontInput && fontBox ? fontList(fontInput, fontBox) : () => {};

  /* ---------- 색 고르기 ---------- */
  const COLORS = ["#b18bff", "#e07bff", "#ff7fb6", "#ff8a7a", "#ffb762", "#e7d680", "#9fdc6a", "#2af2bd", "#5cc8f2", "#7f9dff", "#b5b3c8", "#ffffff"];
  function toHsl(hex) {
    const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255);
    const top = Math.max(r, g, b), low = Math.min(r, g, b), gap = top - low, l = (top + low) / 2;
    const h = !gap ? 0 : top === r ? ((g - b) / gap + 6) % 6 : top === g ? (b - r) / gap + 2 : (r - g) / gap + 4;
    return [Math.round(h * 60) % 360, Math.round(gap ? gap / (1 - Math.abs(2 * l - 1)) * 100 : 0), Math.round(l * 100)];
  }
  function toHex(h, s, l) {
    const a = s / 100 * Math.min(l / 100, 1 - l / 100);
    return "#" + [0, 8, 4].map((n) => {
      const k = (n + h / 30) % 12;
      return Math.round(255 * (l / 100 - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, "0");
    }).join("");
  }
  let palette = null;
  function buildPalette() {
    const box = layer("colorWindow", "dialog");
    box.node.cancelValue = null;
    let color = "#ffffff";
    const chip = make("span", "color-chip", { "aria-hidden": "true" });
    const code = make("input", "control mono", { type: "text", maxlength: "7", spellcheck: "false", autocomplete: "off", "aria-label": "색 번호" });
    const swatches = COLORS.map((hex) => {
      const button = make("button", "color-swatch", { type: "button", "aria-label": hex });
      button.style.setProperty("--swatch", hex);
      button.addEventListener("click", () => show(hex));
      return button;
    });
    const bars = [["색", 359], ["진하기", 100], ["밝기", 100]].map(([name, max]) => {
      const bar = make("input", "range", { type: "range", min: "0", max: String(max), "aria-label": name });
      bar.addEventListener("input", () => show(toHex(...bars.map((one) => Number(one.value))), "bars"));
      return bar;
    });
    function show(hex, from = "") {
      color = hex.toLowerCase();
      box.card.style.setProperty("--picked", color);
      if (from !== "code") code.value = color;
      code.removeAttribute("aria-invalid");
      go.disabled = false;
      if (from !== "bars") toHsl(color).forEach((value, i) => { bars[i].value = String(value); });
      swatches.forEach((button, i) => button.setAttribute("aria-pressed", String(COLORS[i] === color)));
    }
    const no = make("button", "btn", { type: "button" }, "취소");
    const go = make("button", "btn btn-primary", { type: "button" }, "적용");
    code.addEventListener("input", () => {
      const typed = code.value.trim().replace(/^#?/, "#");
      const good = /^#[0-9a-f]{6}$/i.test(typed);
      if (good) show(typed, "code");
      else code.setAttribute("aria-invalid", "true");
      go.disabled = !good;
    });
    code.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.repeat && !ev.isComposing && !go.disabled) { ev.preventDefault(); box.close(color); }
    });
    no.addEventListener("click", () => box.close(null));
    go.addEventListener("click", () => box.close(color));
    box.card.classList.add("color-card");
    box.card.append(make("div", "color-now", {}, chip, code), make("div", "color-swatches", { role: "group", "aria-label": "추천 색" }, ...swatches),
      ...bars.map((bar) => make("label", "color-bar", {}, make("span", "field-label", {}, bar.getAttribute("aria-label")), bar)),
      make("div", "btn-row", {}, no, go));
    return { box, show, code };
  }
  document.addEventListener("click", async (ev) => {
    const input = ev.target;
    if (!input.matches?.('input[type="color"]') || input.disabled) return;
    ev.preventDefault();
    palette ??= buildPalette();
    if (!palette.box.node.hidden) return;
    palette.box.title.textContent = input.getAttribute("aria-label") || "색 고르기";
    palette.show(input.value);
    const picked = await palette.box.open(palette.code);
    if (picked === null || picked === input.value) return;
    input.value = picked;
    tell(input, "input", "change");
  }, true);

  window.TWControls = Object.freeze({ ask, titleOf, setFonts, roomChanged, useToast: (fn) => { toast = fn; } });
})();
