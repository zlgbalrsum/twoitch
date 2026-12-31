// 준비 화면. 상태는 app/prepare.py 가 정하고, 여기서는 그리기와 단추만 맡아요.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const key = new URLSearchParams(location.search).get("k") || "";
  let drawn = "", lost = 0, sending = false;
  const call = (path, body) => fetch(path, { method: body ? "POST" : "GET", headers: { "X-Key": key }, body: body && JSON.stringify(body) }).then((r) => {
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  });

  async function press(name) {
    if (sending) return;
    sending = true;
    for (const button of $("actions").children) button.disabled = true;
    try {
      await call("/do", { do: name, voice: document.querySelector("input[name=voice]:checked")?.value });
    } catch { /* 다음 확인 때 끊긴 것을 알려요. */ }
    sending = false;
    if (name === "close") return window.close();
    drawn = "";
    look(false);
  }

  function draw(s) {
    const busy = ["wait", "work"].includes(s.phase);
    $("bar").hidden = !busy;
    $("bar").classList.toggle("is-open", s.progress === null);
    $("bar").firstElementChild.style.setProperty("--done", `${Math.round((s.progress || 0) * 100)}%`);
    if (s.progress === null) $("bar").removeAttribute("aria-valuenow");
    else $("bar").setAttribute("aria-valuenow", String(Math.round(s.progress * 100)));
    if ($("now").textContent !== s.now) $("now").textContent = s.now;
    if ($("log").textContent !== s.log) {
      const end = $("log").scrollHeight - $("log").scrollTop - $("log").clientHeight < 20;
      $("log").textContent = s.log;
      if (end) $("log").scrollTop = $("log").scrollHeight;
    }
    $("more").hidden = !s.log;
    const face = JSON.stringify([s.phase, s.title, s.text, s.actions]);
    if (face === drawn) return;
    drawn = face;
    document.body.dataset.phase = s.phase;
    $("title").textContent = s.title;
    $("text").textContent = s.text;
    $("text").hidden = !s.text;
    $("live").textContent = `${s.title}. ${s.text}`;
    $("steps").hidden = s.mode === "report" || !s.step;
    [...$("steps").children].forEach((step, i) => {
      step.hidden = i === 1 && s.mode !== "install";
      step.classList.toggle("is-done", i + 1 < s.step || s.phase === "done");
      if (i + 1 === s.step && s.phase !== "done") step.setAttribute("aria-current", "step");
      else step.removeAttribute("aria-current");
    });
    $("voices").hidden = !s.voices.length;
    if (s.voices.length) {
      $("voices").replaceChildren($("voices").firstElementChild, ...s.voices.map(([value, name, about], i) => {
        const card = document.createElement("label"), pick = document.createElement("input");
        card.className = "voice-card";
        Object.assign(pick, { type: "radio", name: "voice", value, checked: !i });
        const title = document.createElement("b"), more = document.createElement("span");
        title.textContent = name;
        more.textContent = about;
        card.append(pick, title, more);
        return card;
      }));
    }
    $("actions").replaceChildren(...s.actions.map(([name, label], i) => {
      const button = document.createElement("button");
      button.type = "button";
      const asking = s.phase === "ask"; // 묻는 화면은 앱의 확인 창처럼 처음 초점이 취소예요.
      button.className = asking ? (name === "stop" ? "btn btn-danger" : "btn") : i ? "btn" : "btn btn-primary";
      button.textContent = label;
      button.addEventListener("click", (ev) => {
        if (asking && ev.detail > 1) return; // 앞 단추를 두 번 누른 것이 여기까지 오지 않게 해요.
        press(name);
      });
      return button;
    }));
    if (s.phase === "failed") $("title").focus();
    else if (s.phase === "choose") document.querySelector("input[name=voice]").focus();
    else $("actions").firstElementChild?.focus();
  }

  async function look(again = true) {
    try {
      const state = await call("/state");
      lost = 0;
      if (state.bye) return window.close();
      draw(state);
    } catch {
      if (++lost === 3) draw({ phase: "failed", title: "준비가 멈췄어요", text: "이 창을 닫고 처음 누른 파일을 다시 눌러 주세요.", step: 0, progress: 0, actions: [["close", "닫기"]], voices: [], log: $("log").textContent, now: "", mode: "" });
    }
    if (again) setTimeout(look, 400);
  }
  $("copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("log").textContent);
      $("copy").textContent = "복사했어요";
    } catch {
      getSelection().selectAllChildren($("log"));
      $("copy").textContent = "Ctrl+C를 눌러 주세요";
    }
    setTimeout(() => { $("copy").textContent = "기록 복사"; }, 1800);
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && document.body.dataset.phase === "ask") press("stuck"); });
  document.addEventListener("contextmenu", (ev) => { if (!String(getSelection())) ev.preventDefault(); });
  look();
})();
