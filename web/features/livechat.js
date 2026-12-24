// 방송 채팅 읽기 — TW.slot("livechat") 자리에 그려요.
(() => {
  "use strict";
  const slot = TW.slot("livechat");
  if (!slot) return;
  const TONE = { ok: "is-ok", err: "is-err", need: "is-warn", rest: "is-warn", wait: "is-warn" };
  const NAMES = { twitch: "트위치", chzzk: "치지직" };

  function make(tag, props = {}, ...kids) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  }

  const button = (text, onclick) => make("button", { type: "button", className: "btn btn-sm", textContent: text, onclick });
  const hint = (text) => make("p", { className: "hint", textContent: text });

  function field(label, input, ...more) {
    input.classList.add("control");
    return make("div", { className: "field" }, make("label", { className: "field-label", htmlFor: input.id, textContent: label }), more.length ? make("div", { className: "input-row" }, input, ...more) : input);
  }

  function toggle(key, text) {
    const input = make("input", { type: "checkbox", className: "switch", id: key });
    input.addEventListener("change", async () => {
      if (!(await TW.patchConfig({ [key]: input.checked }))) paint(TW.getConfig());
    });
    return { input, row: make("label", { className: "check-row" }, input, make("span", { textContent: text })) };
  }

  // 등록 값 · 로그인. 저장한 값은 다시 보여 주지 않아요.
  async function ask(what, body, done) {
    try {
      const got = await TW.apiFetch(`/api/livechat/${what}`, { method: "POST", body });
      if (done) TW.toast(done, "ok");
      return got;
    } catch (err) {
      TW.toast(err.message, "err");
      return null;
    }
  }

  function account(platform, fields) {
    const inputs = fields.map(([name, label]) => ({
      name,
      label,
      input: make("input", { type: name === "secret" ? "password" : "text", id: `livechat_${platform}_${name}`, autocomplete: "off", spellcheck: false, maxLength: 200 }),
    }));
    const save = button("등록 값 저장", async () => {
      const body = { platform };
      for (const { name, input } of inputs) body[name] = input.value;
      if (await ask("keys", body, "등록 값을 이 PC 에 잠가서 저장했어요.")) inputs.forEach(({ input }) => (input.value = ""));
    });
    let asking = 0;
    const calm = () => {
      window.clearTimeout(asking);
      asking = 0;
      forget.textContent = "등록 값 지우기";
    };
    const forget = button("등록 값 지우기", () => {
      if (!asking) {
        forget.textContent = "한 번 더 누르면 지워져요";
        asking = window.setTimeout(calm, 4000);
        return;
      }
      calm();
      ask("keys", { platform, clear: true }, "등록 값과 로그인을 지웠어요.");
    });
    const login = button(`${NAMES[platform]} 로그인`, async () => {
      const got = await ask("login", { platform });
      if (got) window.open(got.url, "_blank", "noopener");
    });
    const logout = button("로그아웃", () => ask("logout", { platform }, "로그아웃했어요."));
    const link = make("a", { target: "_blank", rel: "noopener noreferrer", textContent: "로그인 화면 열기" });
    const code = make("strong", { className: "mono" });
    const codeRow = make("span", {}, " 코드 ", code, " 를 넣어 주세요.");
    const waiting = make("p", { className: "hint" }, "브라우저에서 허락하면 이어져요. 창이 안 열렸으면 ", link, "를 눌러 주세요.", codeRow);
    const failed = make("p", { className: "hint is-err" });
    const node = make("div", { className: "livechat-more" }, ...inputs.map(({ label, input }) => field(label, input)), make("div", { className: "btn-row" }, save, login, logout, forget), waiting, failed);
    return {
      node,
      paint(view) {
        const keys = Boolean(view[platform === "chzzk" ? "chzzk_keys" : "twitch_id"]);
        const signed = Boolean(view[`${platform}_login`]);
        const now = view.login || {};
        for (const { input } of inputs) input.placeholder = keys ? "저장돼 있어요. 바꿀 때만 넣어요" : "";
        login.hidden = !keys || signed;
        logout.hidden = !signed;
        forget.hidden = !keys;
        waiting.hidden = now.platform !== platform;
        if (now.url) link.href = now.url;
        codeRow.hidden = !now.code;
        code.textContent = now.code || "";
        failed.hidden = !now.error;
        failed.textContent = now.error || "";
      },
    };
  }

  const enabled = toggle("livechat_enabled", "방송 채팅 읽기");
  const onOverlay = toggle("livechat_on_overlay", "방송 자막에 시청자 말도 띄우기");
  const status = make("p", { className: "hint", id: "livechatStatus" });
  status.setAttribute("role", "status");

  const platform = make("select", { id: "livechat_platform" }, ...Object.entries(NAMES).map(([value, textContent]) => make("option", { value, textContent })));
  platform.addEventListener("change", async () => {
    if (!(await TW.patchConfig({ livechat_platform: platform.value }))) paint(TW.getConfig());
  });

  const channel = make("input", { type: "text", id: "livechat_channel", autocomplete: "off", spellcheck: false, maxLength: 100, placeholder: "채널 이름이나 주소" });
  const saveChannel = async () => {
    const typed = channel.value.trim();
    if (typed === (TW.getConfig().livechat_private_channel || "")) return;
    const ok = await TW.patchConfig({ livechat_private_channel: typed });
    channel.value = ok ? TW.getConfig().livechat_private_channel || "" : typed;
    if (ok && typed && !channel.value) TW.toast("채널 이름을 알아보지 못했어요. 주소 끝의 영문 이름을 넣어 주세요.", "warn");
  };
  channel.addEventListener("change", saveChannel);

  const twitchAccount = account("twitch", [["id", "Client ID"]]);
  const twitchBox = make(
    "div",
    { className: "livechat-more" },
    field("채널", channel),
    hint("로그인 없이 읽기만 해요. 채팅을 쓰지는 않아요."),
    make("details", {}, make("summary", { className: "hint", textContent: "내 계정으로 로그인해서 읽기 (안 해도 돼요)" }), make("div", { className: "livechat-more" }, hint("트위치 개발자 콘솔에서 「공개(Public)」로 등록한 앱의 Client ID 가 있어야 해요."), twitchAccount.node)),
  );

  const back = make("input", { type: "text", id: "livechatBack", readOnly: true, onfocus: () => back.select() });
  const copy = button("복사", async () => {
    try {
      await navigator.clipboard.writeText(back.value);
      TW.toast("주소를 복사했어요.", "ok");
    } catch {
      back.focus();
      TW.toast("주소를 골라 뒀어요. Ctrl+C 를 눌러 주세요.", "info");
    }
  });
  const chzzkAccount = account("chzzk", [["id", "Client ID"], ["secret", "Client Secret"]]);
  const steps = ["치지직 개발자 센터(developers.chzzk.naver.com)에서 앱을 등록해요.", "아래 주소를 「로그인 리디렉션 URL」에 넣고, 「채팅 메시지 조회」 권한을 켜요.", "받은 두 값을 저장하고, 방송하는 계정으로 로그인해요."];
  const chzzkBox = make(
    "div",
    { className: "livechat-more" },
    hint("공식 방법이라 로그인한 내 채널의 채팅만 읽어요."),
    make("ol", { className: "hint livechat-steps" }, ...steps.map((textContent) => make("li", { textContent }))),
    field("로그인 리디렉션 URL", back, copy),
    chzzkAccount.node,
  );

  const more = make("div", { className: "livechat-more", hidden: true }, field("방송하는 곳", platform), twitchBox, chzzkBox, onOverlay.row, hint("위의 「방송 자막」을 켰을 때만 떠요. 링크만 가리고 말은 그대로 나와요."));
  slot.append(
    make(
      "details",
      { className: "panel", id: "panelLivechat", open: true },
      make("summary", { className: "panel-summary", textContent: "방송 채팅 (트위치 · 치지직)" }),
      make("div", { className: "panel-body" }, enabled.row, hint("새로 온 시청자 말 몇 줄을 다음 반응에 함께 보여 줘요. 저장하지 않고, 대리 플레이를 켜면 쉬어요."), status, more),
    ),
  );

  function paint(cfg) {
    enabled.input.checked = Boolean(cfg.livechat_enabled);
    onOverlay.input.checked = Boolean(cfg.livechat_on_overlay);
    platform.value = cfg.livechat_platform || "twitch";
    if (document.activeElement !== channel) channel.value = cfg.livechat_private_channel || "";
    more.hidden = !cfg.livechat_enabled;
    twitchBox.hidden = platform.value !== "twitch";
    chzzkBox.hidden = platform.value !== "chzzk";
  }

  function show(view) {
    if (!view) return;
    const text = view.level === "ok" ? `${view.text} 최근 ${view.lines}줄이 다음 반응을 기다려요.` : view.text;
    if (status.textContent !== text) status.textContent = text; // 그대로인 글을 화면 읽기가 다시 읽지 않게 해요.
    status.className = `hint ${TONE[view.level] || ""}`;
    status.hidden = !text;
    back.value = view.back;
    twitchAccount.paint(view);
    chzzkAccount.paint(view);
  }

  TW.onConfig(paint);
  TW.onState((data) => show(data.features && data.features.livechat));
  TW.onEvent("livechat", show);
})();
