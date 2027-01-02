(() => {
  "use strict";

  // 모델 이름은 shared-info.js(생성 파일) 한 곳에서만 와요.
  const BRAND = globalThis.BRAND; // 제품 이름은 brand.js(생성 파일) 한 곳에서만 와요.
  const CHAT = globalThis.SHARED_INFO.defaults.chat;
  const DEFAULT_ELEVEN_MODEL = globalThis.SHARED_INFO.defaults.voice.elevenlabs;
  const OPENAI_PRESETS = {
    openai: {
      baseUrl: "https://api.openai.com/v1",
      model: CHAT.openai.standard,
    },
    gemini: {
      baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai",
      model: CHAT.gemini.standard,
    },
    openrouter: {
      baseUrl: "https://openrouter.ai/api/v1",
      model: `google/${CHAT.gemini.standard}`,
    },
  };

  const GEMINI_PRESETS = {
    aistudio: {
      baseUrl: "https://generativelanguage.googleapis.com/v1beta",
      model: CHAT.gemini.standard,
    },
    vertex_express: {
      baseUrl: "https://aiplatform.googleapis.com/v1/publishers/google",
      model: CHAT.gemini.standard,
    },
  };

  const DEFAULT_GEMINI_BASE = GEMINI_PRESETS.aistudio.baseUrl;
  const DEFAULT_GEMINI_MODEL = CHAT.gemini.standard;
  const DEFAULT_VERTEX_REGION = "global";
  const DEFAULT_VERTEX_MODEL = CHAT.gemini.standard;

  // 화자 이름표 색은 theme.css 의 --tw-spk-1 ~ 6 에서 와요(색 값을 여기에 적지 않아요).
  const SPEAKER_TONE_COUNT = 6;

  const CARD_EXT_RE = /\.(png|json|txt|md)$/i;
  const STICKER_EXT_RE = /\.(png|jpe?g|webp|gif)$/i;
  const STICKER_TOKEN_RE = /\[sticker:(st_[a-zA-Z0-9_-]{4,24})\]/g;
  const STICKER_BATCH_SIZE = 4;
  const STICKER_FILTER_MIN_COUNT = 6;
  const STICKER_DELETE_CONFIRM_MS = 2000;
  // 테마는 어두운 판(default)·밝은 판(light)만 있어요.
  // 옛 테마 이름은 가까운 판으로 옮겨요.
  const VALID_THEMES = new Set(["default", "light"]);
  const LEGACY_THEME_MAP = { folklore: "default", halo_dark: "default", office: "default", halo_light: "light" };
  const SETTINGS_TABS = ["watch", "link", "cast", "voice", "look", "auto"];
  const VALID_FONT_SIZES = new Set(["sm", "md", "lg", "xl"]);
  const VALID_DENSITIES = new Set(["compact", "normal"]);
  const VALID_ICON_MOTIONS = new Set(["off", "soft", "rich"]);
  const VALID_CHAT_STYLES = new Set(["bubble", "vn", "stream"]);
  const VALID_FONT_FAMILIES = new Set(["system", "malgun", "serif", "gungsuh", "rounded", "mono", "custom"]);
  const VALID_LINE_HEIGHTS = new Set(["tight", "normal", "relaxed"]);
  const VALID_LETTER_SPACINGS = new Set(["tight", "normal", "wide"]);
  const VALID_EMOJI_MODES = new Set(["off", "auto", "on"]);
  const VALID_STICKER_MODES = new Set(["off", "auto", "on"]);
  const VALID_BUBBLE_RADII = new Set(["sharp", "normal", "round"]);
  const VALID_LAYOUT_MODES = new Set(["split", "theater"]);
  const VALID_DOCK_ASPECTS = new Set(["native", "contain", "16:9", "fill"]);
  const VALID_WATCH_MODES = new Set(["auto", "game", "video", "general"]);
  const VALID_DETECTED_WATCH_MODES = new Set(["", "game", "video", "general"]);
  const WATCH_MODE_SHORT = { game: "게임", video: "영상·뮤비", general: "일반 화면" };
  const VALID_PREVIEW_SHIELDS = new Set(["none", "dim", "blur", "hide"]);
  const PILOT_DOT_TTL_MS = 8000;
  const PILOT_CLICK_TYPES = new Set(["click", "double_click", "right_click"]);
  const VALID_PILOT_READ_MODES = new Set(["summary", "detailed", "off"]);
  const VALID_PILOT_COHOST_MODES = new Set(["auto", "selected", "solo"]);
  const VALID_PILOT_REASONING_EFFORTS = new Set(["", "none", "minimal", "low", "medium"]);
  const PILOT_COHOSTS_MAX = 20;
  const AUTHOR_NOTE_PRESETS = {
    horror: "오늘은 내기에서 져서 밤늦게 공포 게임을 대신 방송하는 중. 평소엔 당당한 척하지만 놀라면 본성이 나오고, 옆 멤버들이 함께 놀리며 응원하는 분위기.",
    video: "모두 편하게 모여 영상과 뮤비를 같이 보며 수다 떠는 중. 장면·연출·가사 포인트를 가볍게 짚어 주고 서로 자연스럽게 맞장구치는 분위기.",
    mystery: "단서와 대사를 꼼꼼히 살피며 진지하게 추리하는 방송. 의심되는 점을 짧게 짚고 각자 다른 가설을 나누며 집중하는 분위기.",
  };
  const PILOT_TYPING_THROTTLE_MS = 1200;
  const PILOT_TYPING_IDLE_MS = 2500;
  const PILOT_PHASE_LABELS = {
    off: "꺼짐",
    paused: "일시정지",
    pending_confirm: "확인 대기",
    thinking: "다음 행동 생각 중",
    waiting_typing: "입력 대기 중",
    waiting_tts: "음성 읽는 중",
    running: "자동 진행 중",
    idle: "대기 중",
  };
  const TTS_QUEUE_MAX = 6;
  const TTS_PREFETCH_DEBOUNCE_MS = 60;
  const PILOT_TTS_HEARTBEAT_MS = 14000;
  const CHAT_DOM_MAX = 500;
  const CHAT_INPUT_PLACEHOLDER_DEFAULT = "지금 장면에 대해 말을 걸어 보세요...";
  const CHAT_INPUT_PLACEHOLDER_PENDING = "위에서 고르거나 대답해 주세요";
  const SSE_BACKOFF_STEPS_MS = [1000, 2000, 4000, 8000, 15000];
  const MSG_DELETE_CONFIRM_MS = 3000;
  const DELETE_CONFIRM_GAP_MS = 400;
  const SEND_REPEAT_MS = 400;
  const QUICK_RETRY_MS = 120000; // 이보다 나중에 누른 같은 빠른 말은 다시 보내기가 아니라 새 말이에요.
  const SERVER_GONE_MS = 6000;
  const SERVER_GONE_TEXT = "투위치가 꺼졌어요. run.bat 을 다시 실행해 주세요.";
  const MSG_EDIT_MAX = 12000;
  const TTS_CACHE_CLEAR_CONFIRM_MS = 3000;
  const CONFIG_IMPORT_MAX_BYTES = 256 * 1024;
  const QUICK_CHIPS_MEDIA = ["ㅋㅋㅋ", "오 예쁘다", "방금 뭐야?", "분위기 좋다", "내용 요약해줘"];
  const QUICK_CHIPS_GAME = ["화이팅!", "무서워...", "스크롤 내려봐", "뒤로 가봐", "잠깐 멈춰", "자세히 읽어줘"];
  const VALID_NOTIFY_SOUNDS = new Set(["off", "soft", "pop"]);
  const VALID_REASONING_EFFORTS = new Set(["", "none", "minimal", "low", "medium", "high"]);
  const TTS_STREAM_STALL_MS = 20000;
  const TTS_STREAM_PROVIDERS = new Set(["elevenlabs", "openai_tts"]);
  const TTS_NO_RETRY_STATUS = new Set([401, 402, 403, 429, 504]); // 키 · 잔액 · 한도 · 시간 초과는 옛 길로 불러도 같아요.
  const VALID_TTS_PROVIDERS = new Set(["browser", "elevenlabs", "openai_tts", "voicevox"]);
  const VALID_TTS_LANGS = new Set(["same", "ja", "ko", "en"]);
  const VALID_TTS_SPEAKER_LANGS = new Set(["", "ja", "ko", "en"]);
  const VALID_ELEVEN_NORMS = new Set(["auto", "on", "off"]);
  const TTS_VOICE_FILTER_MIN = 8;
  const TTS_BLOB_CACHE_MAX = 40;
  const SPEAKER_LEADING_TAGS_RE = /^\s*(?:\[[^\]]*\]\s*)+/;
  const SPEAKER_LEADING_DECOR_RE = /^[\s\p{Extended_Pictographic}\p{So}\p{Sk}\uFE0E\uFE0F\u200D\u00B7\u2022\u2013\u2014\-_:;|/\\~]+/u;
  const PICKED_HWND_KEY = "twoitch.pickedHwnd";
  const STAGE_GUIDE_DEFAULT = "선택한 게임 창이 여기에 쏙 올라와요 · Alt+Tab으로 다른 창 가면 함께 내려가요";
  const STAGE_GUIDE_NO_WINDOW = "게임을 켜고 설정의 보기 탭에서 대상 창을 고르면 자동으로 가운데에 들어가요";
  const STAGE_GUIDE_FAILED = "자동 배치에 실패했어요. 오른쪽 위 '다시 맞추기'를 눌러 주세요";
  const STAGE_GUIDE_SMALL = "창을 키우고 ‘다시 맞추기’를 눌러 주세요.";
  const DOCK_RETRY_MAX = 4;
  const DOCK_RETRY_MS = 150;
  const PAGE_CLIENT_ID = `p_${Math.random().toString(36).slice(2, 10)}_${Date.now().toString(36)}`;
  const SESSION_DELETE_CONFIRM_MS = 2000;
  const MEMORY_CLEAR_CONFIRM_MS = 2000;
  const MEMORY_SUMMARY_MAX = 6000;
  const NOTIFY_DEBOUNCE_MS = 1500;
  const HEX_COLOR_RE = /^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i;
  const SELF_AVATAR_KEY = "__user__";
  const DRAFTS_KEY = "gb_drafts";
  const LS_KEYS = {
    theme: "gb_theme",
    fontSize: "gb_font_size",
    density: "gb_density",
    iconMotion: "gb_icon_motion",
    chatStyle: "gb_chat_style",
    fontFamily: "gb_font_family",
    customFont: "gb_custom_font",
    lineHeight: "gb_line_height",
    letterSpacing: "gb_letter_spacing",
    bubbleRadius: "gb_bubble_radius",
    layoutMode: "gb_layout_mode",
    theaterRatio: "gb_theater_ratio",
    dockAspect: "gb_dock_aspect",
    previewShield: "gb_preview_shield",
    quickChipsOpen: "gb_quick_chips_open",
    settingsTab: "gb_settings_tab",
    stationOpen: "gb_station_open",
    closedPanels: "gb_closed_panels",
  };
  const THEATER_RATIO_MIN = 45;
  const THEATER_RATIO_MAX = 78;
  const DOCK_UPDATE_DEBOUNCE_MS = 150;
  const MSG_GROUP_WINDOW_MS = 2 * 60 * 1000;
  const DIFF_METER_MAX = 18;
  const PREVIEW_INTERVAL_MS = 1800;
  const NEAR_BOTTOM_PX = 76;
  const MODEL_FILTER_MIN_COUNT = 6;
  const MODEL_PROVIDERS = ["openai_compat", "gemini_native", "vertex_sa"];
  const PROFILE_DELETE_CONFIRM_MS = 2000;
  const PERSONA_DESC_MAX = 4000;
  const AUTHOR_NOTE_MAX = 3000;

  const $ = (id) => document.getElementById(id);

  const el = {
    app: $("app"),
    brandLogo: $("brandLogo"),
    settingsTabs: $("settingsTabs"),
    stationLabel: $("stationLabel"),
    stationCode: $("stationCode"),
    studioGuide: $("btnStudioGuide"),
    studioAction: $("studioAction"),
    studioStop: $("btnStudioStop"),
    screenChip: $("screenChip"),
    screenLabel: $("screenLabel"),
    viewPick: $("viewPick"),
    viewLabel: $("viewLabel"),
    setupLabel: $("setupLabel"),
    setupTitle: $("setupTitle"),
    setupHelp: $("setupHelp"),
    sidebarBody: $("sidebarBody"),
    onboardingSteps: $("onboardingSteps"),
    themeColorMeta: $("themeColorMeta"),
    statusPill: $("statusPill"),
    statusTarget: $("statusTarget"),
    statusText: $("statusText"),
    counterBadge: $("counterBadge"),
    channelName: $("channelName"),
    themeSelect: $("themeSelect"),
    btnCaptureNow: $("btnCaptureNow"),
    btnPause: $("btnPause"),
    btnTtsToggle: $("btnTtsToggle"),
    btnTtsSkip: $("btnTtsSkip"),
    btnTtsStop: $("btnTtsStop"),
    btnQuickShield: $("btnQuickShield"),
    btnTheater: $("btnTheater"),
    btnToggleSidebar: $("btnToggleSidebar"),
    btnShortcuts: $("btnShortcuts"),
    btnCloseSidebar: $("btnCloseSidebar"),
    drawerBackdrop: $("drawerBackdrop"),
    sidebar: $("sidebar"),
    mainPane: $("mainPane"),
    gameStage: $("gameStage"),
    stageFrame: $("stageFrame"),
    stageLabel: $("stageLabel"),
    dockAspectSelect: $("dockAspectSelect"),
    stageGuide: $("stageGuide"),
    btnDockFit: $("btnDockFit"),
    btnDockExit: $("btnDockExit"),
    stageResizer: $("stageResizer"),
    chatArea: $("chatArea"),
    panelWindow: $("panelWindow"),
    sessionBar: $("sessionBar"),
    sessionSelect: $("sessionSelect"),
    btnSessionNew: $("btnSessionNew"),
    btnSessionRename: $("btnSessionRename"),
    btnSessionDelete: $("btnSessionDelete"),
    btnDupSession: $("btnDupSession"),
    sessionExportFormat: $("sessionExportFormat"),
    btnExportSession: $("btnExportSession"),
    sessionRenameRow: $("sessionRenameRow"),
    sessionRenameInput: $("sessionRenameInput"),
    btnSessionRenameSave: $("btnSessionRenameSave"),
    btnSessionRenameCancel: $("btnSessionRenameCancel"),
    panelMemory: $("panelMemory"),
    chkMemoryEnabled: $("chkMemoryEnabled"),
    memoryInterval: $("memoryInterval"),
    memorySummary: $("memorySummary"),
    memoryCount: $("memoryCount"),
    btnMemorySave: $("btnMemorySave"),
    btnMemorySummarize: $("btnMemorySummarize"),
    btnMemoryClear: $("btnMemoryClear"),
    panelTts: $("panelTts"),
    chkTtsEnabled: $("chkTtsEnabled"),
    chkTtsAutoPlay: $("chkTtsAutoPlay"),
    ttsProviderTabs: $("ttsProviderTabs"),
    ttsLang: $("ttsLang"),
    ttsVolume: $("ttsVolume"),
    ttsVolumeVal: $("ttsVolumeVal"),
    ttsSpeed: $("ttsSpeed"),
    ttsSpeedVal: $("ttsSpeedVal"),
    ttsSpeedClampHint: $("ttsSpeedClampHint"),
    ttsGroupEleven: $("ttsGroupEleven"),
    elevenApiKey: $("elevenApiKey"),
    btnSaveElevenKey: $("btnSaveElevenKey"),
    btnClearElevenKey: $("btnClearElevenKey"),
    elevenKeyStatus: $("elevenKeyStatus"),
    elevenModel: $("elevenModel"),
    btnFetchElevenModels: $("btnFetchElevenModels"),
    elevenModelSelect: $("elevenModelSelect"),
    panelElevenDetail: $("panelElevenDetail"),
    elevenStability: $("elevenStability"),
    elevenStabilityVal: $("elevenStabilityVal"),
    elevenSimilarity: $("elevenSimilarity"),
    elevenSimilarityVal: $("elevenSimilarityVal"),
    elevenStyle: $("elevenStyle"),
    elevenStyleVal: $("elevenStyleVal"),
    chkElevenBoost: $("chkElevenBoost"),
    elevenTextNorm: $("elevenTextNorm"),
    ttsGroupOpenai: $("ttsGroupOpenai"),
    openaiTtsBaseUrl: $("openaiTtsBaseUrl"),
    chkOpenaiTtsReuse: $("chkOpenaiTtsReuse"),
    openaiTtsKeyWrap: $("openaiTtsKeyWrap"),
    openaiTtsApiKey: $("openaiTtsApiKey"),
    btnClearOpenaiTtsKey: $("btnClearOpenaiTtsKey"),
    openaiTtsModel: $("openaiTtsModel"),
    btnFetchOpenaiTtsModels: $("btnFetchOpenaiTtsModels"),
    openaiTtsModelSelect: $("openaiTtsModelSelect"),
    ttsGroupVoicevox: $("ttsGroupVoicevox"),
    voicevoxBaseUrl: $("voicevoxBaseUrl"),
    btnFetchVoicevoxVoices: $("btnFetchVoicevoxVoices"),
    ttsGroupBrowser: $("ttsGroupBrowser"),
    btnRefreshBrowserVoices: $("btnRefreshBrowserVoices"),
    voiceMapBox: $("voiceMapBox"),
    ttsVoicesMeta: $("ttsVoicesMeta"),
    btnFetchTtsVoices: $("btnFetchTtsVoices"),
    ttsVoiceFilter: $("ttsVoiceFilter"),
    ttsDefaultVoice: $("ttsDefaultVoice"),
    ttsVoiceMapList: $("ttsVoiceMapList"),
    ttsSpeakerInput: $("ttsSpeakerInput"),
    btnAddTtsSpeaker: $("btnAddTtsSpeaker"),
    ttsCacheInfo: $("ttsCacheInfo"),
    btnClearTtsCache: $("btnClearTtsCache"),
    btnSaveTts: $("btnSaveTts"),
    btnTestNotify: $("btnTestNotify"),
    notifyVolume: $("notifyVolume"),
    notifyVolumeVal: $("notifyVolumeVal"),
    panelApi: $("panelApi"),
    panelCard: $("panelCard"),
    panelDisplay: $("panelDisplay"),
    fontFamily: $("fontFamily"),
    customFontWrap: $("customFontWrap"),
    customFont: $("customFont"),
    btnApplyCustomFont: $("btnApplyCustomFont"),
    pcFontList: $("pcFontList"),

    windowSelect: $("windowSelect"),
    btnRefreshWindows: $("btnRefreshWindows"),
    watchModeSelect: $("watchModeSelect"),
    watchModeBadge: $("watchModeBadge"),
    watchModeVideoHint: $("watchModeVideoHint"),
    btnStart: $("btnStart"),
    btnStop: $("btnStop"),
    chkPreview: $("chkPreview"),
    previewBox: $("previewBox"),
    previewImg: $("previewImg"),
    previewEmpty: $("previewEmpty"),
    previewShieldVeil: $("previewShieldVeil"),
    pilotTargetDot: $("pilotTargetDot"),
    previewShieldSelect: $("previewShieldSelect"),
    previewPointRow: $("previewPointRow"),
    btnPreviewPointMode: $("btnPreviewPointMode"),
    previewHint: $("previewHint"),
    diffValue: $("diffValue"),
    diffFill: $("diffFill"),
    diffMark: $("diffMark"),

    providerOpenai: $("providerOpenai"),
    providerGemini: $("providerGemini"),
    providerVertex: $("providerVertex"),
    profileBox: $("profileBox"),
    profileSelect: $("profileSelect"),
    profileName: $("profileName"),
    btnSaveProfile: $("btnSaveProfile"),
    btnSaveProfileAs: $("btnSaveProfileAs"),
    btnDeleteProfile: $("btnDeleteProfile"),
    profileEmptyHint: $("profileEmptyHint"),
    openaiBaseUrl: $("openaiBaseUrl"),
    openaiModel: $("openaiModel"),
    btnFetchOpenaiModels: $("btnFetchOpenaiModels"),
    openaiModelPicker: $("openaiModelPicker"),
    openaiModelFilter: $("openaiModelFilter"),
    openaiModelSelect: $("openaiModelSelect"),
    openaiModelMeta: $("openaiModelMeta"),
    openaiModelWarning: $("openaiModelWarning"),
    openaiModelError: $("openaiModelError"),
    openaiApiKey: $("openaiApiKey"),
    openaiDetail: $("openaiDetail"),
    geminiBaseUrl: $("geminiBaseUrl"),
    geminiModel: $("geminiModel"),
    btnFetchGeminiModels: $("btnFetchGeminiModels"),
    geminiModelPicker: $("geminiModelPicker"),
    geminiModelFilter: $("geminiModelFilter"),
    geminiModelSelect: $("geminiModelSelect"),
    geminiModelMeta: $("geminiModelMeta"),
    geminiModelWarning: $("geminiModelWarning"),
    geminiModelError: $("geminiModelError"),
    geminiApiKey: $("geminiApiKey"),
    vertexSaFile: $("vertexSaFile"),
    vertexSaStatus: $("vertexSaStatus"),
    btnClearVertexSa: $("btnClearVertexSa"),
    vertexProjectId: $("vertexProjectId"),
    vertexRegion: $("vertexRegion"),
    vertexModel: $("vertexModel"),
    btnFetchVertexModels: $("btnFetchVertexModels"),
    vertexModelPicker: $("vertexModelPicker"),
    vertexModelFilter: $("vertexModelFilter"),
    vertexModelSelect: $("vertexModelSelect"),
    vertexModelMeta: $("vertexModelMeta"),
    vertexModelWarning: $("vertexModelWarning"),
    vertexModelError: $("vertexModelError"),
    vertexBaseUrl: $("vertexBaseUrl"),
    vertexProxyKey: $("vertexProxyKey"),
    btnClearVertexProxyKey: $("btnClearVertexProxyKey"),
    btnSaveConfig: $("btnSaveConfig"),
    btnTestConn: $("btnTestConn"),
    clearKeyRow: $("clearKeyRow"),
    btnClearKey: $("btnClearKey"),
    testResult: $("testResult"),

    cardName: $("cardName"),
    cardChars: $("cardChars"),
    cardMeta: $("cardMeta"),
    stCardsWrap: $("stCardsWrap"),
    stCardsLabel: $("stCardsLabel"),
    stCardSelect: $("stCardSelect"),
    btnLoadStCard: $("btnLoadStCard"),
    cardDropzone: $("cardDropzone"),
    cardFileInput: $("cardFileInput"),
    cardsDirInput: $("cardsDirInput"),
    btnApplyCardsDir: $("btnApplyCardsDir"),
    btnResetCardsDir: $("btnResetCardsDir"),
    entriesWrap: $("entriesWrap"),
    entryList: $("entryList"),
    btnEntriesAll: $("btnEntriesAll"),
    btnEntriesChar: $("btnEntriesChar"),
    btnEntriesNone: $("btnEntriesNone"),
    cardEntrySearch: $("cardEntrySearch"),
    btnCardSelectVisible: $("btnCardSelectVisible"),
    btnCardClearVisible: $("btnCardClearVisible"),
    outputLanguage: $("outputLanguage"),
    extraInstruction: $("extraInstruction"),

    panelPersona: $("panelPersona"),
    personaName: $("personaName"),
    personaDesc: $("personaDesc"),
    personaCount: $("personaCount"),
    btnSavePersona: $("btnSavePersona"),
    panelAuthorNote: $("panelAuthorNote"),
    btnNoteScopeSession: $("btnNoteScopeSession"),
    btnNoteScopeGlobal: $("btnNoteScopeGlobal"),
    authorNoteScopeBadge: $("authorNoteScopeBadge"),
    authorNoteInput: $("authorNoteInput"),
    authorNoteCount: $("authorNoteCount"),
    btnSaveAuthorNote: $("btnSaveAuthorNote"),
    btnClearAuthorNote: $("btnClearAuthorNote"),
    panelAvatars: $("panelAvatars"),
    avatarList: $("avatarList"),
    avatarSpeakerInput: $("avatarSpeakerInput"),
    btnAddAvatar: $("btnAddAvatar"),
    avatarFileInput: $("avatarFileInput"),
    panelStickers: $("panelStickers"),
    stickerDropzone: $("stickerDropzone"),
    stickerFileInput: $("stickerFileInput"),
    stickerStatus: $("stickerStatus"),
    stickerGrid: $("stickerGrid"),
    stickerEditor: $("stickerEditor"),
    stickerEditName: $("stickerEditName"),
    stickerEditSpeaker: $("stickerEditSpeaker"),
    stickerEditHint: $("stickerEditHint"),
    btnStickerSave: $("btnStickerSave"),
    btnStickerDelete: $("btnStickerDelete"),

    cooldownSec: $("cooldownSec"),
    cooldownVal: $("cooldownVal"),
    diffThreshold: $("diffThreshold"),
    diffThresholdVal: $("diffThresholdVal"),
    settleSec: $("settleSec"),
    settleVal: $("settleVal"),
    sendWidth: $("sendWidth"),
    maxCalls: $("maxCalls"),
    btnResetCount: $("btnResetCount"),
    skipFlat: $("skipFlat"),
    chkStreamEnabled: $("chkStreamEnabled"),
    historyTurns: $("historyTurns"),
    historyTurnsVal: $("historyTurnsVal"),
    maxTokens: $("maxTokens"),
    panelAdvanced: $("panelAdvanced"),
    tempRange: $("tempRange"),
    tempInput: $("tempInput"),
    topPInput: $("topPInput"),
    reasoningEffort: $("reasoningEffort"),
    btnSaveAuto: $("btnSaveAuto"),
    btnClearChat: $("btnClearChat"),
    btnUndoClear: $("btnUndoClear"),
    btnSaveLog: $("btnSaveLog"),
    btnExportConfig: $("btnExportConfig"),
    btnImportConfig: $("btnImportConfig"),
    configImportInput: $("configImportInput"),

    panelPilot: $("panelPilot"),
    chkPilotEnabled: $("chkPilotEnabled"),
    pilotSpeakerSelect: $("pilotSpeakerSelect"),
    pilotCohostModeSelect: $("pilotCohostModeSelect"),
    pilotCohostsBox: $("pilotCohostsBox"),
    pilotCohostsHint: $("pilotCohostsHint"),
    pilotInterval: $("pilotInterval"),
    pilotMaxActions: $("pilotMaxActions"),
    pilotCallLimitHint: $("pilotCallLimitHint"),
    pilotCountBadge: $("pilotCountBadge"),
    btnPilotReset: $("btnPilotReset"),
    pilotReadModeSelect: $("pilotReadModeSelect"),
    pilotReasoningSelect: $("pilotReasoningSelect"),
    pilotWaitTtsCheck: $("pilotWaitTtsCheck"),
    chkPilotConfirmChoices: $("chkPilotConfirmChoices"),
    chkPilotGrid: $("chkPilotGrid"),
    chkPilotPauseMouse: $("chkPilotPauseMouse"),
    pilotShieldSelect: $("pilotShieldSelect"),
    btnPilotStep: $("btnPilotStep"),
    btnPilotAdvance: $("btnPilotAdvance"),
    btnPilotStart: $("btnPilotStart"),
    btnPilotStop: $("btnPilotStop"),
    pilotStatusText: $("pilotStatusText"),
    pilotLastAction: $("pilotLastAction"),
    btnPilotLog: $("btnPilotLog"),
    pilotLogModal: $("pilotLogModal"),
    pilotLogMeta: $("pilotLogMeta"),
    pilotLogList: $("pilotLogList"),
    btnPilotLogRefresh: $("btnPilotLogRefresh"),
    btnPilotLogCopy: $("btnPilotLogCopy"),
    btnPilotLogClose: $("btnPilotLogClose"),
    shortcutsModal: $("shortcutsModal"),
    btnShortcutsClose: $("btnShortcutsClose"),
    pilotConfirmBanner: $("pilotConfirmBanner"),
    pilotConfirmText: $("pilotConfirmText"),
    btnPilotApprove: $("btnPilotApprove"),
    btnPilotReject: $("btnPilotReject"),
    pilotQuickActions: $("pilotQuickActions"),
    btnQuickPilotStep: $("btnQuickPilotStep"),
    btnQuickPilotStart: $("btnQuickPilotStart"),
    btnQuickPilotStop: $("btnQuickPilotStop"),
    btnQuickPilotAdvance: $("btnQuickPilotAdvance"),
    pilotQuickStatus: $("pilotQuickStatus"),

    speakerBar: $("speakerBar"),
    speakerCount: $("speakerCount"),
    speakerChips: $("speakerChips"),
    chatSearchWrap: $("chatSearchWrap"),
    chatSearchBox: $("chatSearchBox"),
    chatSearchInput: $("chatSearchInput"),
    chatSearchCount: $("chatSearchCount"),
    btnChatSearchPrev: $("btnChatSearchPrev"),
    btnChatSearchNext: $("btnChatSearchNext"),
    btnChatSearchClear: $("btnChatSearchClear"),
    btnChatSearchToggle: $("btnChatSearchToggle"),
    sessionMismatchBanner: $("sessionMismatchBanner"),
    sessionMismatchText: $("sessionMismatchText"),
    btnMismatchNewSession: $("btnMismatchNewSession"),
    btnMismatchKeep: $("btnMismatchKeep"),
    emptyBanner: $("emptyBanner"),
    btnOpenOnboardingSettings: $("btnOpenOnboardingSettings"),
    chatScroll: $("chatScroll"),
    chatList: $("chatList"),
    typingRow: $("typingRow"),
    typingText: $("typingText"),
    btnCancelGen: $("btnCancelGen"),
    btnAnswerNow: $("btnAnswerNow"),
    flexOnceWrap: $("flexOnceWrap"),
    chkFlexOnce: $("chkFlexOnce"),
    speedChat: $("speedChat"),
    speedChatSay: $("speedChatSay"),
    speedMemory: $("speedMemory"),
    speedMemorySay: $("speedMemorySay"),
    speedWait: $("speedWait"),
    speedOver: $("speedOver"),
    speedOverNote: $("speedOverNote"),
    memoryWait: $("memoryWait"),
    memoryWaitText: $("memoryWaitText"),
    btnMemoryNow: $("btnMemoryNow"),
    btnScrollBottom: $("btnScrollBottom"),
    scrollBottomFace: $("scrollBottomFace"),
    composerForm: $("composerForm"),
    chkAttachScreen: $("chkAttachScreen"),
    btnQuickChips: $("btnQuickChips"),
    chatQuickChips: $("chatQuickChips"),
    chatInput: $("chatInput"),
    btnStickerPicker: $("btnStickerPicker"),
    stickerPopover: $("stickerPopover"),
    stickerPopoverEmpty: $("stickerPopoverEmpty"),
    btnOpenStickerPanel: $("btnOpenStickerPanel"),
    stickerPopoverBody: $("stickerPopoverBody"),
    stickerPickerFilter: $("stickerPickerFilter"),
    stickerPopoverGrid: $("stickerPopoverGrid"),
    btnSend: $("btnSend"),

    toastStack: $("toastStack"),
  };

  let didAutoCollapseApi = false;

  const state = {
    running: false,
    paused: false,
    busy: false,
    status: "idle",
    statusText: "대기 중",
    theme: "default",
    settingsTab: "watch",
    unreadBelow: 0,
    wasDesktop: window.innerWidth >= 980,
    fontSize: "md",
    chatDensity: "normal",
    iconMotion: "rich",
    chatStyle: "bubble",
    fontFamily: "system",
    customFont: "",
    lineHeight: "normal",
    letterSpacing: "normal",
    emojiMode: "auto",
    bubbleRadius: "normal",
    layoutMode: "split",
    theaterRatio: 64,
    dockAspect: "native",
    watchMode: "auto",
    detectedWatchMode: "",
    previewShield: "none",
    pilotEnabled: false,
    pilotSpeaker: "",
    pilotCohostMode: "auto",
    pilotCohosts: [],
    pilotReadMode: "summary",
    pilotReasoningEffort: "",
    pilotWaitTts: true,
    pilotIntervalSec: 5,
    pilotMaxActions: 30,
    pilotConfirmChoices: false,
    pilotGridOverlay: true,
    pilotPauseOnMouse: false,
    pilotBusy: false,
    pilotSpeakerSig: "",
    pendingPilotSpeakerRender: false,
    pilotCohostsSig: "",
    pendingPilotCohostsRender: false,
    pilotDotTimer: null,
    pilotPointDot: null,
    previewPointMode: false,
    activeEditRow: null,
    ttsCacheClearConfirm: false,
    ttsCacheClearTimer: null,
    ttsCacheBusy: false,
    shortcutsPrevFocus: null,
    lastPilotTtsPlaying: false,
    lastPilotTtsPending: 0,
    lastPilotTtsTurnId: "",
    lastPilotTtsIsLead: false,
    pilotClientSeq: 0,
    pilotClientId: Math.random().toString(36).slice(2) + Date.now().toString(36), // 창마다 달라요
    pilotClientPendingPatch: null,
    pilotClientInFlight: false,
    pilotClientUnloadSent: false,
    pilotTtsHeartbeatTimer: null,
    lastPilotTyping: false,
    lastPilotTypingSentAt: 0,
    pilotTypingTimer: null,
    pilotComposing: false,
    pilot: {
      auto_running: false,
      action_count: 0,
      max_actions: 30,
      pending_action: null,
      last_action: null,
      last_error: "",
      next_in_sec: null,
      phase: "off",
      turn_id: "",
      has_deferred_action: false,
      resume_auto_after_pending: false,
      pause_on_mouse: false,
      last_action_summary: "",
      last_latency_breakdown: null,
      pipeline_active: false,
    },
    pilotLogLastText: "",
    pilotLogLoading: false,
    pilotLogPrevFocus: null,
    authorNotePresetConfirmKey: "",
    authorNotePresetConfirmTimer: null,
    authorNoteScope: "global",
    globalAuthorNote: "",
    sessionAuthorNote: "",
    noteRoom: "",
    memoryText: "",
    noteDrafts: new Map(),
    noteRequests: new Map(),
    globalNoteRevision: 0,
    globalNoteReady: false,
    sessionNoteReady: false,
    memoryReady: false,
    streamEnabled: true,
    chatSearchOpen: false,
    chatSearchQuery: "",
    chatSearchMatches: [],
    chatSearchIdx: -1,
    regeneratingChat: false,
    regenRestUntil: 0,
    cancellingGen: false,
    messagesLoad: null,
    messagesSessionId: "",
    composerDrafts: new Map(),
    editDrafts: new Map(),
    resumeEdit: new Map(),
    roomNeedsList: false,
    clearEpoch: 0,
    lastRegenButton: null,
    chatSearchFocus: null,
    ttsSkipRequested: false,
    quickChipsOpen: false,
    quickChipsSig: "",
    lastUnhandledRejectionAt: 0,
    sessionContextMismatch: false,
    sessionSourceMode: "",
    dismissedMismatchKeys: new Set(),
    speakerAvatars: {},
    speakerColors: {},
    avatarVersion: 0,
    pendingAvatarSpeaker: "",
    avatarUploading: false,
    stickerMode: "auto",
    stickers: [],
    selectedStickerId: "",
    stickerUploading: false,
    stickerBusy: false,
    stickerDeleteConfirmId: "",
    stickerDeleteConfirmTimer: null,
    sessions: [],
    activeSessionId: "",
    sessionBusy: false,
    sessionRenameId: "",
    sessionRenameDrafts: new Map(),
    sessionDeleteConfirmId: "",
    sessionDeleteConfirmTimer: null,
    memorySummarizing: false,
    memoryClearConfirm: false,
    memoryClearTimer: null,
    notifySound: "soft",
    notifyVolume: 0.5,
    audioCtx: null,
    audioUnlocked: false,
    notifyLastPlayedAt: 0,
    recentToasts: new Map(),
    ttsEnabled: false,
    ttsAutoPlay: true,
    ttsProvider: "browser",
    ttsLang: "same",
    ttsVolume: 0.85,
    ttsSpeed: 1.0,
    ttsDefaultVoice: "",
    ttsVoiceMap: {},
    ttsExtraSpeakers: [],
    ttsOpenIdInputs: new Set(),
    ttsVoicesByProvider: { browser: [], elevenlabs: [], openai_tts: [], voicevox: [] },
    ttsVoicesLoaded: { browser: false, elevenlabs: false, openai_tts: false, voicevox: false },
    hasElevenKey: false,
    elevenKeyHint: "",
    hasOpenaiTtsKey: false,
    openaiTtsKeyHint: "",
    ttsSaving: false,
    ttsQueue: [],
    ttsPlaying: false,
    ttsCurrentKey: "",
    ttsAutoSpeaker: "",
    ttsPlayButton: null,
    ttsCurrentTurnId: "",
    ttsCurrentIsLead: false,
    ttsCurrentProvider: "",
    ttsCurrentEffectiveSpeed: 0,
    ttsRunId: 0,
    ttsAudio: null,
    ttsUtterance: null,
    ttsAutoplayWarned: false,
    ttsWaitResolve: null,
    ttsAbort: null,
    ttsPrefetch: null,
    ttsPrefetchTimer: null,
    ttsBlobCache: new Map(),
    ttsBlobEffectiveSpeed: new Map(),
    ttsMsgSeq: 0,
    voiceMapSig: "",
    pendingVoiceMapRender: false,
    defaultVoiceSig: "",
    pendingDefaultVoiceRender: false,
    avatarListSig: "",
    pendingAvatarListRender: false,
    sessionsSig: "",
    pendingSessionsRender: false,
    pendingDisplay: null,
    pcFontsLoaded: false,
    pcFontsLoading: false,
    dockActive: false,
    dockUpdateTimer: null,
    dockRetryTimer: null,
    dockRetrySeq: 0,
    dockUnloadSent: false,
    pilotStopUnloadSent: false,
    lastWindowThemeSent: "",
    windowThemeSeq: 0,
    resizingStage: false,
    stageObserver: null,
    composerStackObserver: null,
    previewBoxObserver: null,
    cardsDir: "",
    targetHwnd: null,
    pickedHwnd: readPickedHwnd(), // 멈춘 동안 사용자가 고른 창("" 은 비워 둔 것 · null 은 아직 안 고른 것)
    targetTitle: "",
    cooldownRemainingSec: 0,
    configWarning: "",
    lastConfigWarningShown: "",
    lastDiff: 0,
    sentCount: 0,
    maxCalls: 60,
    hotkeys: { f8: false, f9: false },
    chatReady: false,
    hasOpenaiKey: false,
    vaultSlots: {},
    openaiKeyHint: "",
    hasGeminiKey: false,
    geminiKeyHint: "",
    hasVertexSa: false,
    vertexSaEmailHint: "",
    hasVertexProxyKey: false,
    vertexProxyKeyHint: "",
    pendingVertexSaJson: "",
    pendingVertexSaName: "",
    savedUserNote: "",
    cardSignature: "",
    cardEntries: [],
    selectedEntries: [],
    speakers: [],
    activeSpeaker: "",
    seenMsgIds: new Set(),
    lastRenderedMsg: null,
    autoFollow: true,
    sse: null,
    sseDisconnected: false,
    serverGone: false,
    serverGoneTimer: null,
    heldKeys: null,
    sseRetryMs: 1000,
    sseRetryAttempt: 0,
    sseRetryTimer: null,
    previewTimer: null,
    previewUrl: null,
    previewInFlight: false,
    cardSelectTimer: null,
    sendingChat: false,
    pendingSend: null,
    failedSends: new Map(),
    quickSends: [], // 빠른 말의 실패 기록이에요. 입력칸 글과 섞지 않게 따로 둬요.
    loadingCard: false,
    modelsByProvider: {
      openai_compat: { loaded: false, loading: false, items: [], source: "", warning: "", keyMode: "", requestSeq: 0 },
      gemini_native: { loaded: false, loading: false, items: [], source: "", warning: "", keyMode: "", requestSeq: 0 },
      vertex_sa: { loaded: false, loading: false, items: [], source: "", warning: "", keyMode: "", requestSeq: 0 },
    },
    apiProfiles: [],
    activeProfileId: "",
    profileBusy: false,
    profileDeleteConfirmId: "",
    profileDeleteConfirmTimer: null,
  };

  // 기능 파일이 듣고 있는 것. 마지막 값은 .last 에 있어요.
  const featureHooks = { config: new Set(), state: new Set(), events: new Map() };

  /* ---------- Utilities ---------- */

  function clearChildren(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function showToast(message, level = "info", receipt = null) {
    if (!message) return;
    const text = String(message);
    // 문구가 같아도 따로 보낸 글이면 각각 도착했을 때 닫아요.
    const key = receipt ? JSON.stringify([receipt.room, receipt.id]) : text;
    const now = Date.now();
    for (const [k, ts] of state.recentToasts.entries()) {
      if (now - ts >= 1500) state.recentToasts.delete(k);
    }
    if (state.recentToasts.has(key)) return;
    state.recentToasts.set(key, now);
    const isErr = level === "err" || level === "error";
    const isWarn = level === "warn" || level === "warning";
    const item = document.createElement("div");
    item.className = "toast";
    const isOk = level === "ok" || level === "success";
    if (isErr) item.classList.add("is-err");
    item.dataset.icon = isOk ? "ok" : isErr ? "alert" : isWarn ? "warn" : "info";
    item.dataset.iconEnter = "1"; // 뜰 때 한 번 움직여요
    item.textContent = text;
    item.title = "클릭하여 닫기";
    let dismissed = false;
    const dismiss = () => {
      if (dismissed) return;
      dismissed = true;
      window.clearTimeout(timer);
      if (state.recentToasts.get(key) === now) {
        state.recentToasts.delete(key);
      }
      if (item.parentNode === el.toastStack) {
        el.toastStack.removeChild(item);
        syncNoticeFocus();
      }
    };
    item._dismiss = dismiss;
    if (receipt) item._sendReceipt = receipt;
    const timer = window.setTimeout(dismiss, (isErr || isWarn) ? 6000 : 3000);
    item.addEventListener("click", dismiss);
    const follow = state.autoFollow && el.chatList.childElementCount && isNearBottom();
    const actions = state.activeEditRow?.querySelector(".msg-edit-other:not([hidden]) + .msg-edit-actions");
    const keepActions = actions && editActionsOffset(actions) === 0;
    syncNoticeSlot();
    el.toastStack.appendChild(item);
    while (el.toastStack.children.length > 4) {
      const first = el.toastStack.firstChild;
      if (!first) break;
      if (typeof first._dismiss === "function") first._dismiss();
      else el.toastStack.removeChild(first);
    }
    // 앞 그림을 붙인 뒤의 실제 줄바꿈을 반영해요.
    nextFrame(() => {
      if (item !== el.toastStack.lastElementChild) return;
      revealLatestNotice();
      if (follow && state.autoFollow) scrollToBottom(false);
      if (keepActions) revealEditActions(actions);
    });
    if (follow) scrollToBottom(false);
    if (keepActions) revealEditActions(actions);
    const active = document.activeElement;
    if (el.toastStack.parentNode === el.sidebar && el.sidebarBody.contains(active)) {
      active.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }

  // 확인 창. 닫힌 창 안에 알림이 갇히지 않게 제자리로 옮겨요.
  async function askUser(question) {
    const answer = TWControls.ask(question);
    const yes = await answer;
    syncNoticeSlot();
    return yes;
  }

  function formatError(err) {
    if (!err) return "알 수 없는 오류가 발생했습니다.";
    if (typeof err === "string") return err;
    // 서버에 닿지 못했을 때 브라우저가 내는 영어 오류예요.
    if (err instanceof TypeError && /failed to fetch|networkerror|load failed|network error/i.test(String(err.message || ""))) {
      return SERVER_GONE_TEXT;
    }
    return err.message || "요청 처리에 실패했습니다.";
  }

  async function apiFetch(url, options = {}) {
    const toggles = url === "/api/config" ? { ...ttsSwitchEdits } : null;
    const opts = {
      method: options.method || "GET",
      headers: {},
    };
    if (options.signal) opts.signal = options.signal;
    if (url === "/api/chat/messages" && options.pendingSends?.length) {
      opts.headers["X-Pending-Sends"] = options.pendingSends.join(",");
    }
    if (options.body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(options.body);
    }
    if (known.all) opts.headers["X-State-Rev"] = `${known.boot}.${known.rev}`; // 답에 딸린 상태도 바뀐 덩이만 받아요
    const res = await fetch(url, opts);
    if (res.status === 204) return null;
    const contentType = res.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await res.json().catch(() => null)
      : await res.text().catch(() => "");
    if (!res.ok) {
      const msg =
        (payload && typeof payload === "object" && (payload.error || payload.detail || payload.message)) ||
        (typeof payload === "string" && payload.trim()) ||
        `HTTP ${res.status}`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    if (opts.signal?.aborted) throw new DOMException("취소된 요청이에요.", "AbortError");
    if (toggles && payload && typeof payload === "object") {
      // 이 조회보다 늦게 누른 음성 스위치는 옛 응답으로 덮지 않아요.
      if (toggles.enabled !== ttsSwitchEdits.enabled) payload.tts_enabled = state.ttsEnabled;
      if (toggles.auto !== ttsSwitchEdits.auto) payload.tts_auto_play = state.ttsAutoPlay;
      if (voiceWriteCount || toggles.voices !== ttsSwitchEdits.voices) delete payload.tts_voice_map;
      if (!options.configStillCurrent || options.configStillCurrent()) noteConfig(payload);
    }
    return payload;
  }

  // 되돌리기 어려운 단추는 두 번 눌러야 실행돼요. 처음 누르면 글자만 바뀌고, 잠시 뒤 원래대로 돌아가요.
  function cancelConfirm(btn) {
    if (!btn || !btn._confirmTimer) return;
    window.clearTimeout(btn._confirmTimer);
    btn._confirmTimer = null;
    btn.textContent = btn._confirmLabel;
    btn.classList.remove("is-confirming");
  }

  function confirmTwice(btn, question) {
    if (btn._confirmTimer) {
      cancelConfirm(btn);
      return true;
    }
    btn._confirmLabel = btn.textContent;
    btn.textContent = question;
    btn.classList.add("is-confirming");
    btn._confirmTimer = window.setTimeout(() => cancelConfirm(btn), MSG_DELETE_CONFIRM_MS);
    return false;
  }

  function hashString(str) {
    let h = 0;
    const s = String(str || "");
    for (let i = 0; i < s.length; i += 1) {
      h = (h * 31 + s.charCodeAt(i)) | 0;
    }
    return Math.abs(h);
  }

  function syncThemeChrome(theme, opts = {}) {
    const t = normalizeTheme(theme) || "default";
    const notify = Boolean(opts && opts.notify === true);
    const caption = cssColorToHex("var(--head)") || (el.themeColorMeta && el.themeColorMeta.getAttribute("content")) || "";
    if (el.themeColorMeta && el.themeColorMeta.getAttribute("content") !== caption) {
      el.themeColorMeta.setAttribute("content", caption);
    }
    if (state.lastWindowThemeSent === t && !opts.refresh) return;
    state.lastWindowThemeSent = t;
    const seq = ++state.windowThemeSeq;
    // 처음 켤 때는 브라우저가 제목과 기본 아이콘을 정한 뒤에 창을 찾아요.
    // 기기 배율이나 테마가 먼저 바뀌었으면 앞선 예약은 버려요.
    const current = () => seq === state.windowThemeSeq && !state.dockUnloadSent;
    const apply = async (retry) => {
      if (!current()) return;
      const data = await apiFetch("/api/window/theme", {
        method: "POST",
        body: { theme: t, app_title: (document.title || BRAND.short).trim() || BRAND.short },
      }).catch(() => null);
      if (!current()) return;
      if (retry && !data?.applied) {
        window.setTimeout(() => apply(false), 1200);
        return;
      }
      if (notify && data?.titlebar_restart_required) {
        showToast("맨 위 제목 표시줄 색은 투위치를 껐다 켜면 반영돼요.", "info");
      }
    };
    const ready = () => window.setTimeout(() => apply(true), notify ? 0 : 900);
    if (document.readyState === "complete") ready();
    else window.addEventListener("load", ready, { once: true });
  }

// 방송 송출 표시가 아니에요. 선택한 창을 함께 보는 기능의 실제 상태만 읽어요.
  let stoppedReceiver = null;
  function syncBrandLiveState() {
    if (!el.app) return;
    const pilot = state.pilot || {};
    const waiting = Boolean(pilot.pending_action || pilot.has_deferred_action || pilot.phase === "pending_confirm");
    const target = isTargetLocked() ? getValidTargetHwnd() : Number(el.windowSelect?.value) || 0;
    const prev = el.app.dataset.reception;
    const opened = Boolean(state.running || pilot.auto_running);
    // 창을 닫거나 통신이 먼저 끊겨도 보던 창의 정지 표시를 잃지 않아요.
    if (opened) stoppedReceiver = target || stoppedReceiver || 0;
    else if (target && target !== stoppedReceiver) stoppedReceiver = null;
    const next = state.quitting ? "stop" :
      state.sseDisconnected || state.serverGone ? "lost" :
      state.status === "limit" || waiting || (!opened && isTargetLocked()) ? "hold" :
      state.paused && opened ? "pause" :
      opened ? "watch" :
      stoppedReceiver !== null ? "stop" :
      state.chatReady && target ? "ready" : "standby";
    if (next === prev) return;
    el.app.dataset.reception = next;
    el.brandLogo?.classList.toggle("is-live", next === "watch");
  }

  function isLightTheme(theme) {
    return theme === "light";
  }

  function normalizeHexColor(raw) {
    const s = String(raw || "").trim().toLowerCase();
    if (!HEX_COLOR_RE.test(s)) return "";
    if (s.length === 4) {
      return `#${s[1]}${s[1]}${s[2]}${s[2]}${s[3]}${s[3]}`;
    }
    return s;
  }

  function serializeStringMap(map) {
    if (!map || typeof map !== "object") return "{}";
    const out = {};
    for (const k of Object.keys(map).sort()) out[k] = String(map[k] ?? "");
    return JSON.stringify(out);
  }

  function hexToRgb(hex) {
    const clean = normalizeHexColor(hex);
    if (!clean) return null;
    return [
      parseInt(clean.slice(1, 3), 16),
      parseInt(clean.slice(3, 5), 16),
      parseInt(clean.slice(5, 7), 16),
    ];
  }

  function rgbToHex(r, g, b) {
    const ch = (v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0");
    return `#${ch(r)}${ch(g)}${ch(b)}`;
  }

  function srgbToLinear(v255) {
    const v = Math.max(0, Math.min(255, v255)) / 255;
    return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  }

  function relativeLuminance(rgb) {
    return 0.2126 * srgbToLinear(rgb[0]) + 0.7152 * srgbToLinear(rgb[1]) + 0.0722 * srgbToLinear(rgb[2]);
  }

  function contrastRatioRgb(a, b) {
    const la = relativeLuminance(a);
    const lb = relativeLuminance(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }

  function rgbToHsl(r255, g255, b255) {
    const r = r255 / 255;
    const g = g255 / 255;
    const b = b255 / 255;
    const max = Math.max(r, g, b);
    const min = Math.min(r, g, b);
    const l = (max + min) / 2;
    const d = max - min;
    if (d === 0) return [0, 0, l];
    const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    let h = 0;
    if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    return [h / 6, s, l];
  }

  function hslToRgb(h, s, l) {
    if (s === 0) {
      const v = Math.round(Math.max(0, Math.min(1, l)) * 255);
      return [v, v, v];
    }
    const hue2rgb = (p, q, t) => {
      let nt = t;
      if (nt < 0) nt += 1;
      if (nt > 1) nt -= 1;
      if (nt < 1 / 6) return p + (q - p) * 6 * nt;
      if (nt < 1 / 2) return q;
      if (nt < 2 / 3) return p + (q - p) * (2 / 3 - nt) * 6;
      return p;
    };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;
    return [
      Math.round(hue2rgb(p, q, h + 1 / 3) * 255),
      Math.round(hue2rgb(p, q, h) * 255),
      Math.round(hue2rgb(p, q, h - 1 / 3) * 255),
    ];
  }

  function ensureReadableColor(hex, isLight, bg) {
    const clean = normalizeHexColor(hex);
    if (!clean || !bg) return null;
    const alpha = isLight ? 0.11 : 0.17;
    const minRatio = 4.5;
    const orig = hexToRgb(clean);
    if (contrastRatioRgb(orig, bg) >= minRatio) {
      return { color: clean, soft: `rgba(${orig[0]}, ${orig[1]}, ${orig[2]}, ${alpha})` };
    }
    const [h, s, l] = rgbToHsl(orig[0], orig[1], orig[2]);
    let lo = isLight ? 0 : l;
    let hi = isLight ? l : 1;
    for (let i = 0; i < 28; i += 1) {
      const mid = (lo + hi) / 2;
      const cand = hslToRgb(h, s, mid);
      if (contrastRatioRgb(cand, bg) >= minRatio) {
        if (isLight) lo = mid;
        else hi = mid;
      } else if (isLight) {
        hi = mid;
      } else {
        lo = mid;
      }
    }
    let chosenL = isLight ? lo : hi;
    let best = hslToRgb(h, s, chosenL);
    for (let step = 0; step < 8 && contrastRatioRgb(best, bg) < minRatio; step += 1) {
      chosenL = isLight ? Math.max(0, chosenL - 0.004) : Math.min(1, chosenL + 0.004);
      best = hslToRgb(h, s, chosenL);
    }
    return {
      color: rgbToHex(best[0], best[1], best[2]),
      soft: `rgba(${best[0]}, ${best[1]}, ${best[2]}, ${alpha})`,
    };
  }

  function findSpeakerColorKey(speaker) {
    const map = state.speakerColors;
    if (!map || typeof map !== "object") return "";
    const raw = String(speaker || "").trim();
    if (!raw || raw === SELF_AVATAR_KEY) return "";
    if (normalizeHexColor(map[raw])) return raw;
    const norm = normalizeSpeakerName(raw);
    if (!norm || norm === SELF_AVATAR_KEY) return "";
    if (normalizeHexColor(map[norm])) return norm;
    for (const k of Object.keys(map)) {
      if (normalizeHexColor(map[k]) && normalizeSpeakerName(k) === norm) return k;
    }
    return "";
  }

  function findSpeakerColor(speaker) {
    const key = findSpeakerColorKey(speaker);
    return key ? normalizeHexColor(state.speakerColors[key]) : "";
  }

  function syncSpeakerColors(rawMap) {
    if (!rawMap || typeof rawMap !== "object" || Array.isArray(rawMap)) return false;
    const prevSig = serializeStringMap(state.speakerColors);
    const nextMap = {};
    for (const k of Object.keys(rawMap)) {
      const hex = normalizeHexColor(rawMap[k]);
      if (hex) nextMap[k] = hex;
    }
    state.speakerColors = nextMap;
    if (serializeStringMap(nextMap) !== prevSig) {
      refreshAllSpeakerColors();
      renderAvatarPanel();
      return true;
    }
    return false;
  }

  // CSS 색 식(변수 · color-mix)을 지금 테마에서 실제 #rrggbb 로 풀어요.
  function cssColorToHex(expr) {
    if (!expr || !document.body) return "";
    if (/^#[0-9a-f]{6}$/i.test(expr)) return expr.toLowerCase();
    const probe = document.createElement("span");
    probe.hidden = true;
    probe.style.color = expr;
    document.body.appendChild(probe);
    const raw = getComputedStyle(probe).color || "";
    probe.remove();
    const nums = (raw.match(/-?\d*\.?\d+(?:e-?\d+)?/g) || []).slice(0, 3).map(Number);
    if (nums.length < 3 || nums.some((v) => !Number.isFinite(v))) return "";
    const scale = /^color\(/.test(raw) ? 255 : 1;
    return `#${nums
      .map((v) => Math.max(0, Math.min(255, Math.round(v * scale))).toString(16).padStart(2, "0"))
      .join("")}`;
  }

  // 이름 색을 견줄 면은 theme.css 의 --tw-name-ground 예요. 낮밤이 바뀔 때만 다시 읽어요.
  function nameGroundRgb() {
    const theme = document.documentElement.dataset.theme || "";
    if (!state.nameGround || state.nameGround.theme !== theme) {
      const rgb = hexToRgb(cssColorToHex("var(--tw-name-ground)"));
      if (!rgb) return null;
      state.nameGround = { theme, rgb };
    }
    return state.nameGround.rgb;
  }

  function pickSpeakerTheme(speaker) {
    const light = isLightTheme(state.theme);
    const custom = findSpeakerColor(speaker);
    if (custom) {
      const readable = ensureReadableColor(custom, light, nameGroundRgb());
      if (readable) return readable;
    }
    const key = normalizeSpeakerName(speaker) || String(speaker || "");
    const slot = (hashString(key) % SPEAKER_TONE_COUNT) + 1;
    return {
      color: `var(--tw-spk-${slot})`,
      soft: `color-mix(in srgb, var(--tw-spk-${slot}) 14%, transparent)`,
    };
  }

  function applySpeakerColorVars(row, speaker) {
    const tone = pickSpeakerTheme(speaker);
    row.style.setProperty("--spk-color", tone.color);
    row.style.setProperty("--spk-soft", tone.soft);
  }

  function refreshAllSpeakerColors() {
    if (el.chatList) {
      el.chatList.querySelectorAll(".msg-ai").forEach((row) => {
        applySpeakerColorVars(row, row.dataset.speaker || "동행");
      });
    }
    if (el.avatarList) {
      el.avatarList.querySelectorAll(".avatar-thumb").forEach((thumb) => {
        const sp = thumb.dataset.avatarSpeaker || "";
        if (sp && sp !== SELF_AVATAR_KEY) applySpeakerColorVars(thumb, sp);
      });
    }
  }

  function buildCustomFontStack(raw) {
    const parts = String(raw || "")
      .slice(0, 80)
      .split(",")
      .map((s) => s.replace(/["'\\;{}<>()/\r\n\0]/g, "").trim())
      .filter(Boolean);
    if (parts.length === 0) return "";
    return `${parts.map((n) => `"${n}"`).join(", ")}, "Pretendard", "Malgun Gothic", sans-serif`;
  }

  function clampTheaterRatio(raw) {
    const n = parseInt(String(raw ?? ""), 10);
    if (Number.isNaN(n)) return 64;
    return Math.max(THEATER_RATIO_MIN, Math.min(THEATER_RATIO_MAX, n));
  }

  function pickInitial(speaker) {
    const clean = String(speaker || "").trim();
    if (!clean) return "AI";
    const asciiWords = clean.split(/\s+/).filter(Boolean);
    if (asciiWords.length >= 2 && /^[A-Za-z0-9]+$/.test(asciiWords[0]) && /^[A-Za-z0-9]+$/.test(asciiWords[1])) {
      return `${asciiWords[0][0]}${asciiWords[1][0]}`.toUpperCase();
    }
    return Array.from(clean)[0].toUpperCase();
  }

  function formatChars(n) {
    const num = Number(n) || 0;
    return `${num.toLocaleString("ko-KR")}자`;
  }

  function formatCharsWithTokens(n) {
    const num = Math.max(0, Number(n) || 0);
    if (num === 0) return "0자";
    const tokens = Math.ceil(num / 3.5);
    return `${num.toLocaleString("ko-KR")}자 (약 ${tokens.toLocaleString("ko-KR")} 토큰 추정)`;
  }

  function getRadioValue(name, fallback) {
    const checked = document.querySelector(`input[name="${name}"]:checked`);
    return checked ? checked.value : fallback;
  }

  function isFocusInside(container) {
    if (!container) return false;
    const ae = document.activeElement;
    if (!ae) return false;
    if (ae === container) return true;
    return typeof container.contains === "function" && container.contains(ae);
  }

  function setControlValueIfIdle(node, value, force = false) {
    if (!node) return;
    if (!force && isFocusInside(node)) return; // 펼친 목록에서는 초점이 그 안의 줄에 있어요.
    const next = String(value);
    if (node.value !== next) node.value = next;
  }

  function setCheckboxIfIdle(node, checked, force = false) {
    if (!node) return;
    if (!force && isFocusInside(node)) return; // 펼친 목록에서는 초점이 그 안의 줄에 있어요.
    const next = Boolean(checked);
    if (node.checked !== next) node.checked = next;
  }

  function normalizeSpeakerName(name) {
    const raw = String(name || "").trim();
    if (!raw) return "";
    if (raw === SELF_AVATAR_KEY) return SELF_AVATAR_KEY;
    let cur = raw.replace(SPEAKER_LEADING_TAGS_RE, "").trim();
    cur = cur.replace(SPEAKER_LEADING_DECOR_RE, "").trim();
    cur = cur.replace(SPEAKER_LEADING_TAGS_RE, "").trim();
    return cur || raw;
  }

  function getEntrySpeakerName(entry) {
    if (!entry || typeof entry !== "object") return "";
    const raw = entry.clean_title || entry.display_name || entry.title || entry.name || "";
    return normalizeSpeakerName(raw);
  }

  function setRadioValue(name, value) {
    const ae = document.activeElement;
    if (ae && ae.tagName === "INPUT" && ae.type === "radio" && ae.name === name) return;
    const target = document.querySelector(`input[name="${name}"][value="${CSS.escape(value)}"]`);
    if (target && !target.checked) target.checked = true;
  }

  /* ---------- Sidebar / Drawer ---------- */

  function isDesktop() {
    return window.innerWidth >= 980;
  }

  function syncStudioNavigation() {
    if (el.settingsTabs) el.settingsTabs.setAttribute("aria-orientation", "horizontal");
    const blocked = !isDesktop() && el.app.dataset.sidebar === "open";
    // 좁은 창에서는 설정 뒤의 입력칸과 대화 단추를 탭으로 누르지 않아요.
    for (const node of [document.getElementById("mainPane"), document.querySelector(".line-selector")]) {
      if (node) node.inert = blocked;
    }
  }

  function syncNoticeFocus() {
    const stack = el.toastStack;
    if (stack.scrollHeight > stack.clientHeight + 1) {
      stack.tabIndex = 0;
    } else {
      if (document.activeElement === stack) {
        const back = getOpenModal()?.querySelector(".modal-head button") ||
          (stack.parentNode === el.sidebar ? el.btnCloseSidebar : el.chatScroll);
        back?.focus({ preventScroll: true });
      }
      stack.removeAttribute("tabindex");
    }
  }

  function revealLatestNotice() {
    const stack = el.toastStack;
    const last = stack.lastElementChild;
    if (!last) return;
    // 긴 안내도 첫 줄부터 읽을 수 있게 맞춰요.
    stack.scrollTop += last.getBoundingClientRect().top - stack.getBoundingClientRect().top;
    syncNoticeFocus();
  }

  function syncNoticeSlot() {
    const modalBody = getOpenModal()?.querySelector(".modal-head")?.nextElementSibling;
    const next = modalBody || (!isDesktop() && el.app.dataset.sidebar === "open" ? el.sidebarBody : el.chatScroll);
    if (!next || !el.toastStack || next === el.toastStack || el.toastStack.nextElementSibling === next) return;
    next.before(el.toastStack);
    revealLatestNotice();
    if (state.autoFollow && el.toastStack.childElementCount && el.chatList.childElementCount) scrollToBottom(false);
  }

  function setSidebarOpen(open, opts = {}) {
    const wasOpen = el.app.dataset.sidebar === "open";
    const maintain = (isDesktop() || el.toastStack.childElementCount) && wasOpen !== Boolean(open) ? rememberReadingPosition() : null;
    if (isDesktop() && !open && wasOpen && !opts.skipFocus && el.sidebar?.contains(document.activeElement)) {
      el.settingsTabs?.querySelector('.settings-tab[aria-selected="true"]')?.focus();
    }
    el.app.dataset.sidebar = open ? "open" : "closed";
    syncStudioNavigation();
    if (isDesktop() && wasOpen !== Boolean(open)) {
      // 현재 탭을 다시 읽을 때만 조작대 위치를 이어받아요.
      try { window.sessionStorage.setItem(LS_KEYS.stationOpen, el.app.dataset.sidebar); } catch {}
    }
    syncSourceStation();
    syncNoticeSlot();
    el.btnToggleSidebar.setAttribute("aria-expanded", open ? "true" : "false");
    if (maintain) maintain();
    // 좁은 폭에서는 설정이 채팅을 덮는 서랍이라, 열면 안으로 · 닫으면 연 단추로 초점을 돌려줘요.
    if (!isDesktop() && wasOpen !== Boolean(open) && !opts.skipFocus) {
      if (open) {
        const tab = el.settingsTabs ? el.settingsTabs.querySelector('.settings-tab[aria-selected="true"]') : null;
        if (tab && typeof tab.focus === "function") tab.focus();
      } else if (el.sidebar && el.sidebar.contains(document.activeElement)) {
        el.btnToggleSidebar.focus();
      }
    }
    if (state.layoutMode === "theater" && state.dockActive) {
      scheduleDockUpdate(220);
    }
  }

  function toggleSidebar() {
    setSidebarOpen(el.app.dataset.sidebar !== "open");
  }

  function initSidebar() {
    let reopen = false;
    try { reopen = isDesktop() && window.sessionStorage.getItem(LS_KEYS.stationOpen) === "open"; } catch {}
    setSidebarOpen(reopen, { skipFocus: true });
    const stored = readStorage(LS_KEYS.settingsTab);
    setSettingsTab(SETTINGS_TABS.includes(stored) ? stored : "watch", { persist: false });
    let closed = [];
    try {
      const raw = JSON.parse(readStorage(LS_KEYS.closedPanels) || "[]");
      if (Array.isArray(raw)) closed = raw.map((v) => String(v));
    } catch {
      closed = [];
    }
    document.querySelectorAll("#sidebar .tab-page").forEach((page) => {
      const panels = Array.from(page.children).filter((c) => c.tagName === "DETAILS");
      const single = panels.length === 1;
      if (single) page.dataset.single = "1";
      panels.forEach((panel) => {
        panel.open = single || !closed.includes(panel.id);
        panel.addEventListener("toggle", () => {
          if (single && !panel.open) {
            panel.open = true;
            return;
          }
          // 다른 탭에 있는 패널을 코드가 펼치면 그 탭으로 따라가요.
          if (panel.open && page.hidden) setSettingsTab(page.dataset.tabPage);
          if (!single) persistClosedPanels();
        });
      });
    });
  }

  function persistClosedPanels() {
    const closed = [];
    document.querySelectorAll("#sidebar .tab-page:not([data-single]) > details.panel").forEach((panel) => {
      if (!panel.open && panel.id) closed.push(panel.id);
    });
    writeStorage(LS_KEYS.closedPanels, JSON.stringify(closed));
  }

  function setSettingsTab(name, opts = {}) {
    const tab = SETTINGS_TABS.includes(name) ? name : "watch";
    state.settingsTab = tab;
    if (el.app) el.app.dataset.settingsTab = tab;
    document.querySelectorAll("#settingsTabs .settings-tab").forEach((btn) => {
      const on = btn.dataset.settingsTab === tab;
      btn.setAttribute("aria-selected", on ? "true" : "false");
      btn.tabIndex = on ? 0 : -1;
    });
    document.querySelectorAll("#sidebar .tab-page").forEach((page) => {
      page.hidden = page.dataset.tabPage !== tab;
    });
    const activeTab = document.querySelector('#settingsTabs [aria-selected="true"] span');
    if (el.stationLabel && activeTab) el.stationLabel.textContent = activeTab.textContent;
    if (el.stationCode) el.stationCode.textContent = ({
      watch: "MONITOR", link: "CONNECT", cast: "CAST", voice: "AUDIO", look: "DISPLAY", auto: "AUTO"
    })[tab];
    if (el.sidebarBody && !opts.keepScroll) el.sidebarBody.scrollTop = 0;
    if (opts.persist !== false) writeStorage(LS_KEYS.settingsTab, tab);
    if (opts.focus) {
      const btn = document.querySelector(`#settingsTabs .settings-tab[data-settings-tab="${tab}"]`);
      if (btn && typeof btn.focus === "function") btn.focus();
    }
  }

  // 설정 안의 패널 하나를 보여 줘요: 옆창 열기 → 그 탭으로 → 펼치기 → 그 자리로.
  function revealPanel(panel, focusEl) {
    if (!panel) return;
    setSidebarOpen(true, { skipFocus: true });
    const page = typeof panel.closest === "function" ? panel.closest(".tab-page") : null;
    if (page && page.dataset.tabPage) setSettingsTab(page.dataset.tabPage, { keepScroll: true });
    panel.open = true;
    window.setTimeout(() => {
      if (typeof panel.scrollIntoView === "function") panel.scrollIntoView({ block: "start" });
      const target = focusEl || panel.querySelector("summary");
      if (target && typeof target.focus === "function") target.focus({ preventScroll: Boolean(focusEl) });
    }, 60);
  }

  // 시작 안내의 세 단계가 실제 상태를 따라가요.
  function getOnboardingProgress() {
    const api = state.chatReady;
    const win = isTargetLocked() ? getValidTargetHwnd() > 0 : Number(el.windowSelect?.value) > 0;
    const run = Boolean(state.running);
    return { api, window: win, run };
  }

  let studioStopping = false;

  function syncStudioControls() {
    syncBrandLiveState();
    syncSourceStation();
    if (!el.studioGuide || !el.studioStop || !el.studioAction) return;
    const { api, window: hasWindow } = getOnboardingProgress();
    const active = isTargetLocked();
    const sending = pilotIsActive() || (state.running && !state.paused);
    const focusStop = document.activeElement === el.studioStop;
    el.studioGuide.hidden = active;
    el.studioStop.hidden = !active;
    el.studioStop.disabled = studioStopping || (state.running && el.btnStop.disabled);
    const label = state.running ? "보기 멈춤" : "자동 정지";
    if (el.studioStop.textContent !== label) el.studioStop.textContent = label;
    const action = !api ? "AI 연결" : !hasWindow ? "창 고르기" : "시작 준비";
    if (el.studioAction.textContent !== action) el.studioAction.textContent = action;
    if (focusStop && !active) el.btnToggleSidebar.focus();
    el.app.dataset.prepared = String(Boolean(api && hasWindow));
    el.app.dataset.sending = String(Boolean(sending));
    if (el.screenChip && el.screenLabel) {
      const name = sending || !el.chkAttachScreen.checked ? "화면 첨부" : "화면 대기";
      if (el.screenLabel.textContent !== name) el.screenLabel.textContent = name;
      el.screenChip.title = sending ? "이 기능을 켜면 보낼 때 게임 화면도 함께 보내요." :
        "지금은 글만 보내요. 켜 두면 보기를 시작하거나 자동 진행할 때 화면을 함께 보내요.";
    }
  }

  async function stopStudio() {
    if (studioStopping || !isTargetLocked() || (state.running && el.btnStop.disabled)) return;
    if (document.activeElement === el.studioStop) el.btnToggleSidebar.focus();
    studioStopping = true;
    syncStudioControls();
    try {
      // 감시가 켜져 있으면 기존 멈춤이 대리 플레이도 멈춰요.
      if (state.running) await stopWatcher();
      else await stopPilot();
    } finally {
      studioStopping = false;
      syncStudioControls();
    }
  }

  // 게임 대상과 전송 범위는 시작 화면과 조작대가 같은 입력칸을 써요.
  // 창을 오가도 선택한 핸들·동작·저장 주체가 나뉘지 않아요.
  function syncSourceStation() {
    const source = $("sourceGroup");
    const home = $("setupSource");
    const panel = $("sourceRack");
    if (!source || !home || !panel || !el.emptyBanner) return;
    const atHome = el.app.dataset.sidebar === "closed" && !el.emptyBanner.hidden &&
      state.chatReady && !isTargetLocked() && state.layoutMode !== "theater";
    const station = atHome ? home : panel;
    if (source.parentNode !== station) {
      const hadFocus = source.contains(document.activeElement);
      station.appendChild(source);
      if (hadFocus) {
        if (isTargetLocked()) el.studioStop?.focus({ preventScroll: true });
        else if (el.emptyBanner.hidden) el.chatInput?.focus({ preventScroll: true });
      }
    }
    el.app.dataset.sourceAtHome = String(atHome);
  }

  function renderTuning(prog) {
    const stage = state.sseDisconnected || state.serverGone ? "lost" :
      el.app.dataset.reception === "hold" ? "hold" : state.paused ? "pause" : prog.run ? "active" : !prog.api ? "api" : prog.window ? "ready" : "window";
    const text = {
      api: ["STANDBY", "AI를 연결해요", "연결하면 게임을 보며 캐릭터와 대화할 수 있어요."],
      window: ["SELECT INPUT", "같이 볼 게임은?", "컴퓨터에 열려 있는 게임 창을 골라요."],
      ready: ["READY", "같이 볼까요?", "보낼 화면과 찍는 방식을 확인해 주세요."],
      active: ["MONITOR", "함께 보고 있어요", "최근 장면을 두고 캐릭터와 이야기해 보세요."],
      hold: ["HOLD", "확인이 필요해요", "위쪽 상태와 남은 전송 횟수를 확인해 주세요."],
      pause: ["PAUSED", "잠시 멈췄어요", "위쪽의 일시정지 단추를 다시 누르면 이어져요."],
      lost: ["NO SIGNAL", "연결이 끊겼어요", "연결 상태를 위쪽에서 확인해 주세요."],
    }[stage];
    const write = (node, value) => {
      if (node && node.textContent !== value) node.textContent = value;
    };
    el.emptyBanner.dataset.stage = stage;
    write(el.setupLabel, text[0]);
    write(el.setupTitle, text[1]);
    write(el.setupHelp, text[2]);
    write($("tuneLinkDetail"), prog.api ? "설정 바꾸기" : "공급자를 고르고 연결 설정을 저장해요.");
    const current = el.windowSelect?.selectedOptions?.[0]?.textContent;
    write($("tuneWindowDetail"), prog.window && current ? current : "대상 창과 전송 범위를 확인해요.");
    write($("tuneStartDetail"), prog.run ? "보기 설정으로 이동" : "보기 설정에서 시작해요.");
  }

  function openStudioRoom() {
    setSidebarOpen(true, { skipFocus: true });
    setSettingsTab("watch");
    el.sessionSelect?.scrollIntoView({ block: "center" });
    (el.sessionSelect?.disabled ? $("btnSessionNew") : el.sessionSelect)?.focus({ preventScroll: true });
  }

  function renderOnboarding() {
    syncStudioControls();
    const prog = getOnboardingProgress();
    if (!el.onboardingSteps || !el.emptyBanner || el.emptyBanner.hidden) return;
    renderTuning(prog);
    let current = "";
    el.onboardingSteps.querySelectorAll(".onboarding-step").forEach((btn) => {
      const key = btn.dataset.onboardStep;
      const done = Boolean(prog[key]);
      btn.classList.toggle("is-done", done);
      const isCurrent = !done && !current;
      if (isCurrent) current = key;
      btn.classList.toggle("is-current", isCurrent);
      if (isCurrent) btn.setAttribute("aria-current", "step");
      else btn.removeAttribute("aria-current");
      const strong = btn.querySelector("strong");
      const label = strong ? strong.textContent : "";
      btn.setAttribute("aria-label", done ? `${label} — 끝났어요` : label);
    });
    if (el.btnOpenOnboardingSettings) {
      // 준비할 항목은 바로 누를 수 있으니 같은 단추를 아래에서 반복하지 않아요.
      el.btnOpenOnboardingSettings.hidden = Boolean(current);
      el.btnOpenOnboardingSettings.textContent = "말 걸어 보기";
    }
    const tabLink = document.getElementById("tabLink");
    if (tabLink) {
      if (prog.api) delete tabLink.dataset.attn;
      else tabLink.dataset.attn = "1";
    }
  }

  function openOnboardingStep(key) {
    if (key === "api") {
      revealPanel(el.panelApi);
    } else if (key === "run" && getValidTargetHwnd() > 0) {
      revealPanel(el.panelWindow, el.btnStart);
    } else {
      revealPanel(el.panelWindow, el.windowSelect);
    }
  }

  /* ---------- Theme & Display Preferences ---------- */

  function readStorage(key) {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return null;
    }
  }

  function writeStorage(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch {
      // 저장소 접근 불가 환경 무시
    }
  }

  function normalizeTheme(raw) {
    if (raw === undefined || raw === null) return null;
    const val = String(raw).trim();
    if (Object.prototype.hasOwnProperty.call(LEGACY_THEME_MAP, val)) return LEGACY_THEME_MAP[val];
    return VALID_THEMES.has(val) ? val : null;
  }

  function formatDockAspectLabel(aspect) {
    if (aspect === "contain") return "극장 프레임 · 원본 비율 맞춤";
    if (aspect === "16:9") return "극장 프레임 · 16:9";
    if (aspect === "fill") return "극장 프레임 · 채움";
    return "극장 프레임 · 원래 크기";
  }

  function syncLayoutView() {
    const isTheater = state.layoutMode === "theater";
    document.documentElement.dataset.layout = state.layoutMode;
    document.documentElement.dataset.dockAspect = state.dockAspect;
    document.documentElement.style.setProperty("--theater-ratio", `${state.theaterRatio}%`);
    if (el.app) el.app.classList.toggle("layout-theater", isTheater);
    syncSourceStation();
    if (el.btnTheater) el.btnTheater.setAttribute("aria-pressed", isTheater ? "true" : "false");
    if (el.stageLabel) el.stageLabel.textContent = formatDockAspectLabel(state.dockAspect);
    if (el.dockAspectSelect && !isFocusInside(el.dockAspectSelect) && el.dockAspectSelect.value !== state.dockAspect) {
      el.dockAspectSelect.value = state.dockAspect;
    }
    if (el.gameStage) el.gameStage.hidden = !isTheater;
    if (isTheater && !state.dockActive && getValidTargetHwnd() <= 0) {
      setStageGuide(STAGE_GUIDE_NO_WINDOW);
    }
    if (el.stageResizer) {
      el.stageResizer.hidden = !isTheater;
      el.stageResizer.setAttribute("aria-valuenow", String(state.theaterRatio));
    }
    syncComposerStackHeight();
  }

  function applyDisplayPrefs(prefs = {}, opts = {}) {
    const persistLocal = opts.persistLocal !== false;
    const prevTheme = state.theme;
    const normTheme = normalizeTheme(prefs.theme);
    if (normTheme) state.theme = normTheme;

    const rawFont = prefs.font_size !== undefined ? prefs.font_size : prefs.fontSize;
    if (rawFont !== undefined && VALID_FONT_SIZES.has(String(rawFont))) {
      state.fontSize = String(rawFont);
    }
    const rawDensity = prefs.chat_density !== undefined ? prefs.chat_density : prefs.chatDensity;
    if (rawDensity !== undefined && VALID_DENSITIES.has(String(rawDensity))) {
      state.chatDensity = String(rawDensity);
    }
    const rawIconMotion = prefs.icon_motion !== undefined ? prefs.icon_motion : prefs.iconMotion;
    if (rawIconMotion !== undefined && VALID_ICON_MOTIONS.has(String(rawIconMotion))) {
      state.iconMotion = String(rawIconMotion);
    }
    const rawChatStyle = prefs.chat_style !== undefined ? prefs.chat_style : prefs.chatStyle;
    if (rawChatStyle !== undefined && VALID_CHAT_STYLES.has(String(rawChatStyle))) {
      state.chatStyle = String(rawChatStyle);
    }
    const rawFontFamily = prefs.font_family !== undefined ? prefs.font_family : prefs.fontFamily;
    if (rawFontFamily !== undefined && VALID_FONT_FAMILIES.has(String(rawFontFamily))) {
      state.fontFamily = String(rawFontFamily);
    }
    const rawCustomFont = prefs.custom_font !== undefined ? prefs.custom_font : prefs.customFont;
    if (rawCustomFont !== undefined) {
      state.customFont = String(rawCustomFont || "").slice(0, 80);
    }
    const rawLineHeight = prefs.line_height !== undefined ? prefs.line_height : prefs.lineHeight;
    if (rawLineHeight !== undefined && VALID_LINE_HEIGHTS.has(String(rawLineHeight))) {
      state.lineHeight = String(rawLineHeight);
    }
    const rawLetterSpacing = prefs.letter_spacing !== undefined ? prefs.letter_spacing : prefs.letterSpacing;
    if (rawLetterSpacing !== undefined && VALID_LETTER_SPACINGS.has(String(rawLetterSpacing))) {
      state.letterSpacing = String(rawLetterSpacing);
    }
    const rawBubbleRadius = prefs.bubble_radius !== undefined ? prefs.bubble_radius : prefs.bubbleRadius;
    if (rawBubbleRadius !== undefined && VALID_BUBBLE_RADII.has(String(rawBubbleRadius))) {
      state.bubbleRadius = String(rawBubbleRadius);
    }
    const rawLayout = prefs.layout_mode !== undefined ? prefs.layout_mode : prefs.layoutMode;
    if (rawLayout !== undefined && VALID_LAYOUT_MODES.has(String(rawLayout))) {
      state.layoutMode = String(rawLayout);
    }
    const rawRatio = prefs.theater_ratio !== undefined ? prefs.theater_ratio : prefs.theaterRatio;
    if (rawRatio !== undefined && (!state.resizingStage || opts.fromDrag)) {
      state.theaterRatio = clampTheaterRatio(rawRatio);
    }
    const rawDockAspect = prefs.dock_aspect !== undefined ? prefs.dock_aspect : prefs.dockAspect;
    if (rawDockAspect !== undefined && VALID_DOCK_ASPECTS.has(String(rawDockAspect))) {
      state.dockAspect = String(rawDockAspect);
    }

    const root = document.documentElement;
    const resizeChat = root.dataset.chatStyle !== state.chatStyle || root.dataset.fontSize !== state.fontSize ||
      root.dataset.density !== state.chatDensity || root.dataset.fontFamily !== state.fontFamily ||
      root.dataset.lineHeight !== state.lineHeight || root.dataset.tracking !== state.letterSpacing ||
      root.dataset.layout !== state.layoutMode;
    const restoreReading = resizeChat && rememberReadingPosition();
    root.dataset.theme = state.theme;
    root.dataset.fontSize = state.fontSize;
    root.dataset.density = state.chatDensity;
    root.dataset.iconMotion = state.iconMotion;
    root.dataset.chatStyle = state.chatStyle;
    root.dataset.fontFamily = state.fontFamily;
    root.dataset.lineHeight = state.lineHeight;
    root.dataset.tracking = state.letterSpacing;
    root.dataset.bubbleRadius = state.bubbleRadius;

    const customStack = buildCustomFontStack(state.customFont);
    if (customStack) root.style.setProperty("--font-custom", customStack);
    else root.style.removeProperty("--font-custom");

    syncLayoutView();

    const force = Boolean(opts.forceControls);
    setControlValueIfIdle(el.themeSelect, state.theme, force);
    document.querySelectorAll(".swatch-btn[data-theme-pick]").forEach((btn) => {
      btn.setAttribute("aria-pressed", btn.dataset.themePick === state.theme ? "true" : "false");
    });
    setRadioValue("fontSize", state.fontSize);
    setRadioValue("chatDensity", state.chatDensity);
    setRadioValue("iconMotion", state.iconMotion);
    setRadioValue("chatStyle", state.chatStyle);
    if (el.viewLabel) el.viewLabel.textContent = { bubble: "CHAT", stream: "STREAM", vn: "STORY" }[state.chatStyle] || "CHAT";
    el.viewPick?.querySelectorAll("button[data-view]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.view === state.chatStyle));
    });
    setRadioValue("lineHeight", state.lineHeight);
    setRadioValue("letterSpacing", state.letterSpacing);
    setRadioValue("bubbleRadius", state.bubbleRadius);
    setControlValueIfIdle(el.fontFamily, state.fontFamily, force);
    if (el.customFontWrap) el.customFontWrap.hidden = state.fontFamily !== "custom";
    if (el.customFont && (opts.syncCustomFont || document.activeElement !== el.customFont)) {
      el.customFont.value = state.customFont;
    }
    if (state.fontFamily === "custom" && !state.pcFontsLoaded && !opts.skipFontLoad) {
      loadPcFonts(false);
    }
    if (isLightTheme(prevTheme) !== isLightTheme(state.theme)) {
      refreshAllSpeakerColors();
      renderAvatarPanel();
    }
    syncThemeChrome(state.theme, { notify: Boolean(opts.notifyTheme) });
    if (restoreReading) restoreReading();

    if (persistLocal) {
      writeStorage(LS_KEYS.theme, state.theme);
      writeStorage(LS_KEYS.fontSize, state.fontSize);
      writeStorage(LS_KEYS.density, state.chatDensity);
      writeStorage(LS_KEYS.iconMotion, state.iconMotion);
      writeStorage(LS_KEYS.chatStyle, state.chatStyle);
      writeStorage(LS_KEYS.fontFamily, state.fontFamily);
      writeStorage(LS_KEYS.customFont, state.customFont);
      writeStorage(LS_KEYS.lineHeight, state.lineHeight);
      writeStorage(LS_KEYS.letterSpacing, state.letterSpacing);
      writeStorage(LS_KEYS.bubbleRadius, state.bubbleRadius);
      writeStorage(LS_KEYS.layoutMode, state.layoutMode);
      writeStorage(LS_KEYS.theaterRatio, String(state.theaterRatio));
      writeStorage(LS_KEYS.dockAspect, state.dockAspect);
    }
  }

  function restoreDisplayPrefs() {
    const r = document.documentElement.dataset;
    const storedTheme = readStorage(LS_KEYS.theme);
    const migrated = Boolean(storedTheme) && Object.prototype.hasOwnProperty.call(LEGACY_THEME_MAP, storedTheme);
    applyDisplayPrefs(
      {
        theme: storedTheme || r.theme || "default",
        fontSize: readStorage(LS_KEYS.fontSize) || r.fontSize || "md",
        chatDensity: readStorage(LS_KEYS.density) || r.density || "normal",
        iconMotion: readStorage(LS_KEYS.iconMotion) || r.iconMotion || "rich",
        chatStyle: readStorage(LS_KEYS.chatStyle) || r.chatStyle || "bubble",
        fontFamily: readStorage(LS_KEYS.fontFamily) || r.fontFamily || "system",
        customFont: readStorage(LS_KEYS.customFont) ?? "",
        lineHeight: readStorage(LS_KEYS.lineHeight) || r.lineHeight || "normal",
        letterSpacing: readStorage(LS_KEYS.letterSpacing) || r.tracking || "normal",
        bubbleRadius: readStorage(LS_KEYS.bubbleRadius) || r.bubbleRadius || "normal",
        layoutMode: readStorage(LS_KEYS.layoutMode) || r.layout || "split",
        theaterRatio: readStorage(LS_KEYS.theaterRatio) ?? 64,
        dockAspect: readStorage(LS_KEYS.dockAspect) || "native",
      },
      { persistLocal: migrated, skipFontLoad: true }
    );
    const storedShield = readStorage(LS_KEYS.previewShield);
    if (storedShield && VALID_PREVIEW_SHIELDS.has(storedShield)) {
      applyPreviewShield(storedShield, { persistLocal: false });
    }
    state.quickChipsOpen = readStorage(LS_KEYS.quickChipsOpen) === "1";
  }

  async function loadPcFonts(notifyError = false) {
    if (state.pcFontsLoaded || state.pcFontsLoading || !el.pcFontList) return;
    state.pcFontsLoading = true;
    try {
      const data = await apiFetch("/api/fonts");
      const fonts = data && Array.isArray(data.fonts) ? data.fonts : [];
      TWControls.setFonts(fonts.map((name) => String(name || "").trim()).filter(Boolean));
      state.pcFontsLoaded = true;
    } catch (err) {
      if (notifyError) showToast(`PC 글꼴 목록을 불러오지 못했어요: ${formatError(err)}`, "warn");
    } finally {
      state.pcFontsLoading = false;
    }
  }

  function buildDisplayPrefBody() {
    return {
      theme: state.theme,
      font_size: state.fontSize,
      chat_density: state.chatDensity,
      icon_motion: state.iconMotion,
      chat_style: state.chatStyle,
      font_family: state.fontFamily,
      custom_font: state.customFont,
      line_height: state.lineHeight,
      letter_spacing: state.letterSpacing,
      bubble_radius: state.bubbleRadius,
      layout_mode: state.layoutMode,
      theater_ratio: state.theaterRatio,
      dock_aspect: state.dockAspect,
    };
  }

  // Keep display writes in input order, including drags of the theater divider.
  let displayWork = Promise.resolve();
  function postDisplayPrefs(body) {
    state.pendingDisplay = { ...state.pendingDisplay, ...body };
    const save = displayWork.then(async () => {
      const controller = new AbortController();
      const timer = window.setTimeout(() => controller.abort(), 5000);
      try {
        await apiFetch("/api/config", { method: "POST", body, signal: controller.signal });
      } catch (err) {
        if (controller.signal.aborted) throw new Error("응답이 늦어요. 다시 시도해 주세요.");
        throw err;
      } finally {
        window.clearTimeout(timer);
      }
    });
    const tail = save.catch(() => {});
    displayWork = tail;
    return save.finally(() => {
      if (displayWork === tail) state.pendingDisplay = null;
    });
  }

  // A closing tab cannot drain its queue. Only send pending display fields.
  window.addEventListener("pagehide", () => {
    if (!state.pendingDisplay) return;
    fetch("/api/config", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state.pendingDisplay), keepalive: true,
    }).catch(() => {});
  });

  async function updateDisplayPref(patch, opts = {}) {
    applyDisplayPrefs(patch, { persistLocal: true, ...opts });
    try {
      await postDisplayPrefs(buildDisplayPrefBody());
      return true;
    } catch (err) {
      showToast(`화면 설정 저장 실패: ${formatError(err)}`, "err");
      return false;
    }
  }

  // 새로고침해도 쓰던 글과 메모가 남게 해요. 이 탭에만 두고 탭을 닫으면 사라져요.
  function withExtraDraft(failed, draft, extra) {
    if (!extra || !draft || failed?.restored !== draft) return failed;
    return { ...failed, restored: draft + "\n" + extra, tail: [failed.tail, extra].filter(Boolean).join("\n") };
  }

  // 브라우저가 복원한 앞글을 이미 고쳤다면 저장해 둔 뒷글을 그 앞에 다시 붙이지 않아요.
  function editingRecoveredDraft(failed, draft, value) {
    return failed?.raw && draft === failed.restored && value && value !== failed.tail
      && (value.trim() === failed.raw.trim() || value.startsWith(failed.raw + "\n"));
  }

  function keepDrafts() {
    const composer = new Map(state.composerDrafts);
    const receipts = new Map(state.failedSends);
    const room = chatRoomId();
    if (room && el.chatInput.value) {
      const waiting = state.messagesSessionId ? "" : composer.get(room); // 목록이 오기 전이라 아직 못 넣은 글이에요.
      if (editingRecoveredDraft(receipts.get(room), waiting, el.chatInput.value)) {
        composer.set(room, el.chatInput.value);
      } else if (!waiting || (waiting !== el.chatInput.value && receipts.get(room)?.tail !== el.chatInput.value)) {
        if (waiting && receipts.has(room)) receipts.set(room, withExtraDraft(receipts.get(room), waiting, el.chatInput.value));
        composer.set(room, [waiting, el.chatInput.value].filter(Boolean).join("\n"));
      }
    }
    // 방을 알기 전에 쓴 메모는 다음에 다른 방으로 들어갈 수 있어 남기지 않아요.
    const notes = [...state.noteDrafts].filter(([key]) => !key.endsWith(":"));
    // 도착했는지 모르는 글은 전송 번호도 남겨야 새로고침한 뒤 한 번 더 보내지 않아요.
    const sends = [...receipts].filter(([room, failed]) => failed.uncertain && composer.has(room));
    // 전송 직후 새로고침하면 오류 처리보다 먼저 여기로 와요. 아직 도착을 못 본 글과
    // 입력칸을 비운 사이 새로 쓴 글을 나눠 두고, 나중에 앞 글의 접수만 확인해요.
    const quicks = recentQuickSends().filter(failed => failed.uncertain);
    const waiting = state.pendingSend;
    if (waiting?.room && waiting.quick && !waiting.seen) {
      quicks.push({
        room: waiting.room, id: waiting.id, text: waiting.text, uncertain: true, at: Date.now(),
        target: waiting.target, attach: waiting.attach, after: waiting.after, boot: waiting.boot,
      });
    } else if (waiting?.room && waiting.raw && !waiting.seen) {
      const next = composer.get(waiting.room) || "";
      const restored = next ? waiting.raw + "\n" + next : waiting.raw;
      composer.set(waiting.room, restored);
      sends.push([waiting.room, {
        id: waiting.id, text: waiting.text, raw: waiting.raw, restored,
        tail: next, uncertain: true,
        target: waiting.target, attach: waiting.attach, after: waiting.after, boot: waiting.boot,
      }]);
    }
    try {
      if (composer.size || notes.length || quicks.length) {
        window.sessionStorage.setItem(DRAFTS_KEY, JSON.stringify({ composer: [...composer], notes, sends, quicks }));
      } else window.sessionStorage.removeItem(DRAFTS_KEY);
    } catch {
      // 저장이 막혀 있으면 지금처럼 화면이 열려 있는 동안만 기억해요.
    }
  }

  function restoreDrafts() {
    try {
      const kept = JSON.parse(window.sessionStorage.getItem(DRAFTS_KEY) || "{}");
      window.sessionStorage.removeItem(DRAFTS_KEY);
      state.composerDrafts = new Map(kept.composer || []);
      state.noteDrafts = new Map(kept.notes || []);
      state.failedSends = new Map((kept.sends || []).map(([room, failed]) => [room, { ...failed, until: 0 }]));
      state.quickSends = (kept.quicks || []).map(failed => ({ ...failed, until: 0 }));
    } catch {
      // 읽지 못하면 빈 칸으로 시작해요.
    }
  }

  window.addEventListener("pagehide", keepDrafts);

  /* ---------- Theater / Dock Mode ---------- */

  function readPickedHwnd() {
    try {
      return window.sessionStorage.getItem(PICKED_HWND_KEY);
    } catch {
      return null;
    }
  }

  function setPickedHwnd(value) {
    state.pickedHwnd = value;
    try {
      if (value === null) window.sessionStorage.removeItem(PICKED_HWND_KEY);
      else window.sessionStorage.setItem(PICKED_HWND_KEY, value);
    } catch {
      // 저장이 막혀 있으면 이 화면이 열려 있는 동안만 기억해요.
    }
  }

  // 감시나 대리 플레이가 도는 동안에는 서버가 보는 창이 곧 대상이에요. 여기서 바꾸면 보이는 창과 보내는 창이 달라져요.
  function pilotIsActive() {
    const p = state.pilot || {};
    return Boolean(p.auto_running || p.pending_action || p.has_deferred_action || p.resume_auto_after_pending);
  }

  function isTargetLocked() {
    return state.running || pilotIsActive();
  }

  function syncWindowSelection() {
    const sel = el.windowSelect;
    if (!sel) return;
    const locked = isTargetLocked();
    sel.disabled = locked;
    sel.title = locked ? "보기나 대리 플레이를 멈추면 다른 창을 고를 수 있어요" : "";
    const known = state.targetHwnd ? String(state.targetHwnd) : "";
    if (locked && state.pickedHwnd !== null) setPickedHwnd(null);
    // 고른 창이 목록에서 사라졌으면 지난 게임으로 돌아가지 않고 빈칸으로 둬요.
    const want = locked || state.pickedHwnd === null ? known : state.pickedHwnd;
    const listed = Array.from(sel.options).some((opt) => opt.value === want);
    if (sel.value !== (listed ? want : "")) {
      sel.value = listed ? want : "";
      renderOnboarding();
    }
    if (locked && known && !listed && state.missingTargetAsked !== known) {
      state.missingTargetAsked = known; // 다른 탭에서 새로 연 창을 감시하면 이 탭 목록에는 없어요.
      loadWindows(true);
    }
  }

  function getValidTargetHwnd() {
    const fromState = Number(state.targetHwnd);
    const fromSelect = el.windowSelect ? Number(el.windowSelect.value) : 0;
    const okState = Number.isInteger(fromState) && fromState > 0 ? fromState : 0;
    const okSelect = Number.isInteger(fromSelect) && fromSelect > 0 ? fromSelect : 0;
    if (isTargetLocked()) return okState || okSelect;
    return state.pickedHwnd === null ? (okSelect || okState) : okSelect;
  }

  function setStageGuide(text) {
    if (el.stageGuide) el.stageGuide.textContent = String(text || STAGE_GUIDE_DEFAULT);
  }

  // 같은 탭의 창 요청을 순서대로 처리해요. 느린 도킹이 나가기보다 늦게 도착하지 않게 해요.
  let dockWork = Promise.resolve();
  function postDock(url, body) {
    const work = dockWork.then(() => apiFetch(url, { method: "POST", body }));
    dockWork = work.catch(() => {});
    return work;
  }

  function cancelDockRetry() {
    state.dockRetrySeq += 1;
    if (state.dockRetryTimer) {
      window.clearTimeout(state.dockRetryTimer);
      state.dockRetryTimer = null;
      state.dockRetryCancel?.();
      state.dockRetryCancel = null;
    }
  }

  function getStageRect() {
    const target = el.stageFrame || el.gameStage;
    if (!target || typeof target.getBoundingClientRect !== "function") return null;
    const r = target.getBoundingClientRect();
    const rawLeft = Number(r.left);
    const rawTop = Number(r.top);
    const rawRight = Number(r.right);
    const rawBottom = Number(r.bottom);
    if (![rawLeft, rawTop, rawRight, rawBottom].every(Number.isFinite)) return null;
    const inset = target === el.stageFrame ? 1 : 0;
    let left = Math.max(0, Math.ceil(rawLeft + inset));
    let top = Math.max(0, Math.ceil(rawTop + inset));
    let right = Math.floor(rawRight - inset);
    let bottom = Math.floor(rawBottom - inset);
    const toolbar = el.gameStage ? el.gameStage.querySelector(".stage-toolbar, .theater-header") : null;
    if (toolbar && !toolbar.hidden && typeof toolbar.getBoundingClientRect === "function") {
      const tb = toolbar.getBoundingClientRect();
      if (Number.isFinite(tb.bottom) && tb.height > 0) {
        top = Math.max(top, Math.ceil(tb.bottom) + 1);
      }
    }
    const topbar = document.querySelector(".topbar");
    if (topbar && typeof topbar.getBoundingClientRect === "function") {
      const hb = topbar.getBoundingClientRect();
      if (Number.isFinite(hb.bottom) && hb.height > 0) {
        top = Math.max(top, Math.ceil(hb.bottom));
      }
    }
    if (el.gameStage && typeof el.gameStage.getBoundingClientRect === "function") {
      const gs = el.gameStage.getBoundingClientRect();
      if (Number.isFinite(gs.bottom) && gs.height > 0) {
        bottom = Math.min(bottom, Math.floor(gs.bottom) - 1);
      }
    }
    if (el.stageResizer && !el.stageResizer.hidden && typeof el.stageResizer.getBoundingClientRect === "function") {
      const sr = el.stageResizer.getBoundingClientRect();
      if (Number.isFinite(sr.top) && sr.height > 0) {
        bottom = Math.min(bottom, Math.floor(sr.top));
      }
    }
    const rw = right - left;
    const rh = bottom - top;
    if (rw <= 0 || rh <= 0) return null;
    return { left, top, width: rw, height: rh };
  }

  function getCurrentDpr() {
    const d = Number(window.devicePixelRatio);
    if (!Number.isFinite(d) || d <= 0) return 1;
    return Math.max(0.5, Math.min(4.0, d));
  }

  // 배율이 다른 모니터로 옮기면 CSS 크기가 그대로라 resize 가 오지 않을 수 있어 값을 직접 견줘요.
  function checkDprChange() {
    const dpr = getCurrentDpr();
    if (dpr === state.lastDpr) return;
    state.lastDpr = dpr;
    syncThemeChrome(state.theme, { refresh: true });
    scheduleDockUpdate(DOCK_UPDATE_DEBOUNCE_MS);
  }

  // 감시하지 않는 게임이 꺼지면 상태 알림이 오지 않아서, 도킹해 둔 동안만 가볍게 물어봐요.
  async function checkDockAlive() {
    if (state.layoutMode !== "theater" || !state.dockActive || state.running || document.hidden) return;
    try {
      const res = await apiFetch("/api/dock/status");
      if (res && res.active === false && state.dockActive && state.layoutMode === "theater") {
        state.dockActive = false;
        setStageGuide(STAGE_GUIDE_NO_WINDOW);
      }
    } catch {
      // 다음 차례에 다시 물어봐요.
    }
  }

  function cancelScheduledDockUpdate() {
    if (state.dockUpdateTimer) {
      window.clearTimeout(state.dockUpdateTimer);
      state.dockUpdateTimer = null;
    }
  }

  function scheduleDockUpdate(delayMs = DOCK_UPDATE_DEBOUNCE_MS) {
    if (state.layoutMode !== "theater" || !state.dockActive || state.resizingStage) return;
    cancelScheduledDockUpdate();
    state.dockUpdateTimer = window.setTimeout(() => {
      state.dockUpdateTimer = null;
      updateDockNow();
    }, delayMs);
  }

  async function enableDock(hwnd, opts = {}) {
    if (!hwnd) return false;
    const rect = getStageRect();
    if (!rect || rect.width < 64 || rect.height < 64) {
      await releaseSmallStage();
      return false;
    }
    state.dockUnloadSent = false;
    const seq = state.dockRetrySeq;
    try {
      const res = await postDock("/api/dock/enable", {
        hwnd, rect,
        dpr: getCurrentDpr(),
        aspect: state.dockAspect || "native",
        maximize_app: opts.maximizeApp !== false,
        app_title: (document.title || BRAND.short).trim() || BRAND.short,
        client_id: PAGE_CLIENT_ID,
      });
      if (seq !== state.dockRetrySeq) return false;
      if (res && res.ok === false) {
        throw new Error(res.error || "게임 창을 프레임에 올리지 못했어요.");
      }
      if (state.layoutMode !== "theater") {
        await disableDock({ silent: true }); // 켜지는 사이에 극장을 나갔어요.
        return false;
      }
      state.dockActive = true;
      setStageGuide(STAGE_GUIDE_DEFAULT);
      if (opts.maximizeApp !== false) {
        scheduleDockUpdate(350);
      }
      return true;
    } catch (err) {
      if (seq !== state.dockRetrySeq) return false;
      state.dockActive = false;
      setStageGuide(STAGE_GUIDE_FAILED);
      if (!opts.silent) showToast(`극장 도킹 실패: ${formatError(err)}`, "err");
      return false;
    }
  }

  function enableDockWithRetry(hwnd, opts = {}) {
    if (!hwnd) {
      setStageGuide(STAGE_GUIDE_NO_WINDOW);
      return Promise.resolve(false);
    }
    cancelDockRetry();
    const seq = state.dockRetrySeq;
    let attempt = 0;
    return new Promise((resolve) => {
      const step = async () => {
        state.dockRetryTimer = null;
        state.dockRetryCancel = null;
        if (seq !== state.dockRetrySeq || state.layoutMode !== "theater") {
          resolve(false);
          return;
        }
        const rect = getStageRect();
        if (!rect || rect.width < 64 || rect.height < 64) {
          if (attempt < DOCK_RETRY_MAX) {
            attempt += 1;
            state.dockRetryCancel = () => resolve(false);
            state.dockRetryTimer = window.setTimeout(step, DOCK_RETRY_MS);
            return;
          }
          await releaseSmallStage();
          resolve(false);
          return;
        }
        const ok = await enableDock(hwnd, opts);
        resolve(ok);
      };
      step();
    });
  }

  async function updateDockNow() {
    if (state.layoutMode !== "theater" || !state.dockActive) return;
    const rect = getStageRect();
    if (!rect || rect.width < 64 || rect.height < 64) {
      await releaseSmallStage();
      return;
    }
    try {
      const seq = state.dockRetrySeq;
      const res = await postDock("/api/dock/update", {
        rect,
        dpr: getCurrentDpr(),
        aspect: state.dockAspect || "native",
        client_id: PAGE_CLIENT_ID,
      });
      if (seq !== state.dockRetrySeq) return;
      if (res?.ignored) {
        state.dockActive = false;
        setStageGuide("다른 탭에서 게임 창을 보고 있어요.");
        return;
      }
      if (res && (res.ok === false || res.active === false)) {
        state.dockActive = false;
        setStageGuide(STAGE_GUIDE_NO_WINDOW);
      }
    } catch {
      // 일시 오류는 다음 리사이즈 또는 다시 맞추기에서 재시도
    }
  }

  // 서버가 받지 못할 정도로 작아지면 게임이 예전 자리에 남아 조작줄을 가리지 않게 해요.
  // 앱은 사용자가 방금 고른 크기로 두고 게임 창만 원래 자리에 돌려놔요.
  async function releaseSmallStage() {
    setStageGuide(STAGE_GUIDE_SMALL);
    if (state.dockActive) await disableDock({ keepApp: true });
  }

  async function disableDock(opts = {}) {
    cancelDockRetry();
    cancelScheduledDockUpdate();
    const seq = state.dockRetrySeq;
    try {
      const res = await postDock("/api/dock/disable", { client_id: PAGE_CLIENT_ID, restore_app: !opts.keepApp });
      if (seq !== state.dockRetrySeq) return false;
      if (res?.ok === false) throw new Error(res.error || "게임 창을 원래 자리로 돌리지 못했어요.");
      state.dockActive = false;
      if (res?.ignored) {
        setStageGuide("다른 탭에서 게임 창을 보고 있어요.");
        if (!opts.silent && !opts.keepApp) showToast("극장 모드를 켠 다른 탭에서 꺼 주세요.", "info");
        return false;
      }
      return true;
    } catch (err) {
      if (!opts.silent) showToast(`창을 되돌리지 못했어요. 다시 시도해 주세요. ${formatError(err)}`, "err");
      return false;
    }
  }

  function nextFrame(fn) {
    if (typeof window.requestAnimationFrame === "function") {
      window.requestAnimationFrame(fn);
    } else {
      window.setTimeout(fn, 16);
    }
  }

  async function enterTheaterMode() {
    updateDisplayPref({ layout_mode: "theater" });
    nextFrame(async () => {
      if (state.layoutMode !== "theater") return;
      const hwnd = getValidTargetHwnd();
      if (!hwnd) {
        state.dockActive = false;
        setStageGuide(STAGE_GUIDE_NO_WINDOW);
        showToast("먼저 설정의 보기 탭에서 게임 창을 고른 뒤 '다시 맞추기'를 누르세요.", "warn");
        return;
      }
      await enableDockWithRetry(hwnd, { maximizeApp: true });
    });
  }

  async function exitTheaterMode() {
    if (!await disableDock()) return;
    await updateDisplayPref({ layout_mode: "split" });
  }

  function toggleTheaterMode() {
    if (state.layoutMode === "theater") exitTheaterMode();
    else enterTheaterMode();
  }

  async function fitDockNow() {
    const hwnd = getValidTargetHwnd();
    if (!hwnd) {
      showToast("먼저 설정의 보기 탭에서 게임 창을 고른 뒤 '다시 맞추기'를 누르세요.", "warn");
      return;
    }
    const ok = await enableDock(hwnd, { maximizeApp: false });
    if (ok) showToast("게임 창 위치를 프레임에 맞췄어요.", "ok");
  }

  function sendDockDisableKeepalive() {
    if (state.layoutMode !== "theater" && !state.dockActive) return;
    if (state.dockUnloadSent) return;
    state.dockUnloadSent = true;
    try {
      fetch("/api/dock/disable", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: PAGE_CLIENT_ID }),
        keepalive: true,
      }).catch(() => {});
    } catch {
      // 페이지 종료 중 오류 무시
    }
  }

  function sendPilotStopKeepalive() {
    const p = state.pilot;
    if (!p || (!p.auto_running && !p.has_deferred_action && !p.resume_auto_after_pending)) return;
    if (state.pilotStopUnloadSent) return;
    state.pilotStopUnloadSent = true;
    try {
      fetch("/api/pilot/stop", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
        keepalive: true,
      }).catch(() => {});
    } catch {
      // 페이지 종료 중 오류 무시
    }
  }

  function initStageResizer() {
    if (!el.stageResizer || !el.mainPane) return;
    let activePointerId = null;

    const applyClientY = (clientY) => {
      const rect = el.mainPane.getBoundingClientRect();
      if (!rect || rect.height <= 0) return;
      const pct = Math.round(((clientY - rect.top) / rect.height) * 100);
      const clamped = clampTheaterRatio(pct);
      state.theaterRatio = clamped;
      document.documentElement.style.setProperty("--theater-ratio", `${clamped}%`);
      el.stageResizer.setAttribute("aria-valuenow", String(clamped));
    };

    const finishDrag = async () => {
      if (!state.resizingStage) return;
      state.resizingStage = false;
      activePointerId = null;
      el.stageResizer.classList.remove("is-dragging");
      if (el.app) el.app.classList.remove("is-resizing-stage");
      writeStorage(LS_KEYS.theaterRatio, String(state.theaterRatio));
      try {
        await postDisplayPrefs({ theater_ratio: state.theaterRatio });
      } catch {
        // 다음 저장 시 반영
      }
      if (state.dockActive) await updateDockNow();
    };

    el.stageResizer.addEventListener("pointerdown", (ev) => {
      if (ev.button !== undefined && ev.button !== 0) return;
      ev.preventDefault();
      state.resizingStage = true;
      activePointerId = ev.pointerId ?? null;
      cancelScheduledDockUpdate();
      el.stageResizer.classList.add("is-dragging");
      if (el.app) el.app.classList.add("is-resizing-stage");
      if (typeof el.stageResizer.setPointerCapture === "function" && activePointerId !== null) {
        try { el.stageResizer.setPointerCapture(activePointerId); } catch {}
      }
      applyClientY(ev.clientY);
    });

    const onMove = (ev) => {
      if (!state.resizingStage) return;
      if (activePointerId !== null && ev.pointerId !== undefined && ev.pointerId !== activePointerId) return;
      applyClientY(ev.clientY);
    };
    const onUp = (ev) => {
      if (!state.resizingStage) return;
      if (activePointerId !== null && ev.pointerId !== undefined && ev.pointerId !== activePointerId) return;
      finishDrag();
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);

    el.stageResizer.addEventListener("keydown", async (ev) => {
      if (ev.key !== "ArrowUp" && ev.key !== "ArrowDown") return;
      ev.preventDefault();
      const delta = ev.key === "ArrowUp" ? -2 : 2;
      const next = clampTheaterRatio(state.theaterRatio + delta);
      if (next === state.theaterRatio) return;
      await updateDisplayPref({ theater_ratio: next });
      if (state.dockActive) scheduleDockUpdate(80);
    });

    if (typeof ResizeObserver === "function" && el.gameStage) {
      state.stageObserver = new ResizeObserver(() => {
        scheduleDockUpdate(DOCK_UPDATE_DEBOUNCE_MS);
      });
      state.stageObserver.observe(el.gameStage);
    }
  }

  /* ---------- Status & Controls ---------- */

  function updatePauseButton() {
    const pauseLabel = state.paused ? "재개" : "일시정지";
    if (el.btnPause.textContent !== pauseLabel) el.btnPause.textContent = pauseLabel;
    el.btnPause.setAttribute("aria-label", pauseLabel);
    const pauseKey = hotkeyName("pause");
    el.btnPause.title = pauseKey ? `${pauseLabel} (${pauseKey})` : pauseLabel;
    el.btnPause.setAttribute("aria-pressed", state.paused ? "true" : "false");
    el.btnPause.classList.toggle("btn-warn-active", Boolean(state.paused));
    el.btnPause.dataset.icon = state.paused ? "play" : "pause";
    el.btnPause.disabled = !state.running;
  }

  function updateDiffMeter(diffVal) {
    const diff = Math.max(0, Number(diffVal) || 0);
    const threshold = Math.max(0.1, Number(el.diffThreshold.value) || 4.5);
    const pct = Math.min(100, (diff / DIFF_METER_MAX) * 100);
    const markPct = Math.min(100, (threshold / DIFF_METER_MAX) * 100);
    el.diffValue.textContent = diff.toFixed(1);
    el.diffFill.style.width = `${pct.toFixed(1)}%`;
    el.diffFill.classList.toggle("is-over", diff >= threshold);
    el.diffMark.style.left = `${markPct.toFixed(1)}%`;
  }

  function normalizeStatus(raw) {
    if (state.busy) return "busy";
    if (state.paused) return "paused";
    const s = String(raw || "").toLowerCase();
    if (["watching", "running", "active", "cooldown", "settling", "paused", "busy", "error", "disconnected", "idle"].includes(s)) {
      return s;
    }
    return state.running ? "watching" : "idle";
  }

  function syncComposerStackHeight() {
    let h = 0;
    if (el.composerForm && !el.composerForm.hidden && typeof el.composerForm.getBoundingClientRect === "function") {
      h += Math.max(0, el.composerForm.getBoundingClientRect().height || 0);
    }
    if (el.pilotConfirmBanner && !el.pilotConfirmBanner.hidden && typeof el.pilotConfirmBanner.getBoundingClientRect === "function") {
      h += Math.max(0, el.pilotConfirmBanner.getBoundingClientRect().height || 0);
    }
    const px = Math.max(64, Math.ceil(h));
    document.documentElement.style.setProperty("--composer-stack-h", `${px}px`);
    // 좁은 폭에서는 화자 줄이 두 줄이라, 극장 화면이 그만큼 더 비켜야 마지막 글이 안 덮여요.
    const bar = el.speakerBar?.getBoundingClientRect?.().height || 0;
    document.documentElement.style.setProperty("--speaker-bar-h", `${Math.ceil(bar)}px`);
  }

  function initComposerStackObserver() {
    syncComposerStackHeight();
    if (typeof ResizeObserver !== "function") return;
    if (state.composerStackObserver) state.composerStackObserver.disconnect();
    state.composerStackObserver = new ResizeObserver(() => {
      syncComposerStackHeight();
    });
    if (el.composerForm) state.composerStackObserver.observe(el.composerForm);
    if (el.pilotConfirmBanner) state.composerStackObserver.observe(el.pilotConfirmBanner);
    if (el.speakerBar) state.composerStackObserver.observe(el.speakerBar);
  }

  function syncTopStatusPill() {
    syncBrandLiveState();
    if (!el.statusPill || !el.statusText) return;
    el.statusPill.title = "";
    if (el.statusTarget) {
      const target = state.running && !state.quitting && !state.sseDisconnected ? state.targetTitle || "" : "";
      if (el.statusTarget.textContent !== target) el.statusTarget.textContent = target;
      el.statusTarget.hidden = !target;
    }
    if (state.quitting) {
      el.statusPill.dataset.status = "idle";
      el.statusText.textContent = "종료했어요";
      return;
    }
    if (state.sseDisconnected) {
      el.statusPill.dataset.status = "disconnected";
      el.statusText.textContent = state.serverGone ? "꺼졌어요 — run.bat 을 다시 실행해 주세요" : "서버 재연결 중...";
      if (state.serverGone) el.statusPill.title = SERVER_GONE_TEXT;
      return;
    }
    const p = state.pilot || {};
    const phase = String(p.phase || "");
    const hasPending = Boolean(p.pending_action) || phase === "pending_confirm";
    const isTyping = phase === "waiting_typing" || Boolean(state.lastPilotTyping && state.pilotEnabled);
    const isTts = Boolean(state.ttsPlaying) || phase === "waiting_tts";
    if (state.busy) {
      el.statusPill.dataset.status = "busy";
      el.statusText.textContent = state.statusText || "응답 생성 중...";
    } else if (state.paused) {
      el.statusPill.dataset.status = "paused";
      el.statusText.textContent = state.statusText || "일시정지";
    } else if (hasPending) {
      el.statusPill.dataset.status = "cooldown";
      el.statusText.textContent = "확인 대기";
    } else if (isTyping) {
      el.statusPill.dataset.status = "cooldown";
      el.statusText.textContent = "입력 대기 중";
    } else if (isTts) {
      el.statusPill.dataset.status = "watching";
      el.statusText.textContent = "음성 재생 중";
    } else if (state.status === "limit") {
      el.statusPill.dataset.status = "paused";
      el.statusText.textContent = state.statusText || "전송 상한에 닿았어요 — 횟수 초기화";
      el.statusPill.title = el.statusText.textContent;
    } else if (!state.running && p.auto_running) {
      el.statusPill.dataset.status = "running";
      el.statusText.textContent = "자동 진행 중";
    } else if (state.running && state.cooldownRemainingSec > 0) {
      el.statusPill.dataset.status = "cooldown";
      el.statusText.textContent = `쿨다운 대기 (${Math.ceil(state.cooldownRemainingSec)}s)`;
    } else {
      el.statusPill.dataset.status = normalizeStatus(state.status);
      el.statusText.textContent = state.statusText || (state.running ? "보는 중" : "대기 중");
    }
  }

  function syncWindowTitleOption() {
    if (!el.windowSelect || !state.targetTitle || !isTargetLocked()) return; // 멈춘 동안은 목록에서 새로 읽은 제목이 맞아요.
    if (state.targetHwnd === null || state.targetHwnd === undefined) return;
    const want = String(state.targetHwnd);
    for (const opt of el.windowSelect.options) {
      if (opt.value === want) {
        const suffix = (opt.dataset && opt.dataset.metaSuffix) || "";
        const nextLabel = `${state.targetTitle}${suffix}`;
        if (opt.textContent !== nextLabel) opt.textContent = nextLabel;
        break;
      }
    }
  }

  // 서버는 붙을 때 상태를 통째로 한 번 주고, 뒤로는 판 번호와 함께 바뀐 덩이만 줘요.
  // 여기서 다시 온전한 상태로 맞춰, 아래 applyState 는 늘 통째로 받은 것처럼 그려요.
  const known = { boot: "", rev: 0, all: null };
  const METER_FIELDS = new Set(["state_boot", "state_rev", "state_delta", "last_diff", "cooldown_left", "cooldown_remaining_sec"]);

  function mergeState(data) {
    if (data.state_rev === undefined) return data;
    const { config: _config, state_boot: boot, state_rev: rev, state_delta: isDelta, sessions_changed: rooms, sessions_order: order, ...parts } = data;
    const sameServer = known.all !== null && boot === known.boot;
    if (!isDelta) {
      if (sameServer && rev < known.rev) return null; // 늦게 온 답이에요. 더 새 상태를 이미 받았어요.
      Object.assign(known, { boot, rev, all: parts });
      return known.all;
    }
    if (!sameServer) {
      syncState(); // 바탕이 없으면 바뀐 덩이만으로는 못 그려요.
      return null;
    }
    // 바탕에 없는 칸은 기능이 한 번만 얹어 보낸 것이라 기억하지 않고 이번에만 써요.
    const once = {};
    const fresh = rev >= known.rev;
    for (const [key, val] of Object.entries(parts)) {
      if (!(key in known.all)) once[key] = val;
      else if (fresh && key !== "features") known.all[key] = val;
    }
    if (fresh) {
      if (parts.features) {
        const features = { ...known.all.features, ...parts.features };
        for (const name of Object.keys(features)) if (features[name] === null) delete features[name];
        known.all.features = features;
      }
      if (rooms || order) {
        const byId = new Map([...known.all.sessions, ...(rooms || [])].map((room) => [room.id, room]));
        known.all.sessions = (order || known.all.sessions.map((room) => room.id)).map((id) => byId.get(id));
      }
      known.rev = rev;
    } else if (!Object.keys(once).length) return null;
    return { ...known.all, ...once };
  }

  function applyState(received) {
    if (!received || typeof received !== "object") return;
    noteServerBack();
    const data = mergeState(received);
    if (!data) return;
    // 보던 장면이 얼마나 달라졌는지만 알려 줄 때 설정과 대화까지 다시 그리지 않아요.
    if (received.state_delta && Object.keys(received).every(key =>
      METER_FIELDS.has(key) || (key === "busy" && data.busy === state.busy)
    )) {
      if (received.last_diff !== undefined) {
        state.lastDiff = Number(data.last_diff) || 0;
        updateDiffMeter(state.lastDiff);
      }
      const remaining = received.cooldown_remaining_sec ?? received.cooldown_left;
      if (remaining !== undefined) {
        const previous = state.cooldownRemainingSec;
        state.cooldownRemainingSec = Math.max(0, Number(remaining) || 0);
        if (Math.ceil(previous) !== Math.ceil(state.cooldownRemainingSec)) syncTopStatusPill();
      }
      tellFeatures(featureHooks.state, data);
      return;
    }
    const wasRunning = state.running;
    if (typeof data.running === "boolean") state.running = data.running;
    if (wasRunning && !state.running) scheduleDockUpdate(500); // 게임이 꺼져 멈춘 것이면 극장 안내도 맞춰요
    if (typeof data.paused === "boolean") state.paused = data.paused;
    if (typeof data.busy === "boolean") state.busy = data.busy;
    if (data.status !== undefined) state.status = String(data.status || "idle");
    if (data.status_text !== undefined) state.statusText = String(data.status_text || "");
    if (data.target_hwnd !== undefined) {
      // 서버의 대상이 바뀌었으면(다른 탭 · 대리 플레이 시작) 앞서 고른 것보다 그쪽이 최신이에요.
      if (state.targetHwnd !== null && state.targetHwnd !== data.target_hwnd) setPickedHwnd(null);
      state.targetHwnd = data.target_hwnd;
    }
    if (typeof data.target_title === "string") state.targetTitle = data.target_title.trim();
    const rawCd = data.cooldown_remaining_sec !== undefined ? data.cooldown_remaining_sec : data.cooldown_left;
    if (rawCd !== undefined) state.cooldownRemainingSec = Math.max(0, Number(rawCd) || 0);
    if (typeof data.config_warning === "string") {
      const warn = data.config_warning.trim();
      state.configWarning = warn;
      if (warn && warn !== state.lastConfigWarningShown) {
        state.lastConfigWarningShown = warn;
        showToast(warn, "warn");
      }
    }
    if (data.can_undo_clear !== undefined) {
      state.canUndoClear = Boolean(data.can_undo_clear);
      syncClearButton();
    }
    if (data.last_diff !== undefined) state.lastDiff = Number(data.last_diff) || 0;
    if (data.sent_count !== undefined) state.sentCount = Number(data.sent_count) || 0;
    if (data.max_calls !== undefined && Number(data.max_calls) > 0) state.maxCalls = Number(data.max_calls);
    if (data.hotkeys && typeof data.hotkeys === "object") {
      state.hotkeys = { f8: Boolean(data.hotkeys.f8), f9: Boolean(data.hotkeys.f9) };
    }

    syncTopStatusPill();

    el.counterBadge.textContent = `전송 ${state.sentCount} / ${state.maxCalls}`;
    if (el.counterBadge.style?.setProperty) {
      const share = state.maxCalls > 0 ? Math.min(1, Math.max(0, state.sentCount / state.maxCalls)) : 0;
      el.counterBadge.style.setProperty("--used", `${share * 100}%`);
    }
    el.counterBadge.classList.toggle("is-limit", state.maxCalls > 0 && state.sentCount >= state.maxCalls);
    syncBrandLiveState();
    el.btnStart.disabled = state.running;
    el.btnStop.disabled = !state.running;
    renderOnboarding();
    el.btnCaptureNow.disabled = state.busy;
    el.btnCaptureNow.setAttribute("aria-busy", data.busy_screen ? "true" : "false"); // 화면을 읽는 동안 눈동자가 훑어요
    updatePauseButton();
    updateDiffMeter(state.lastDiff);

    syncWindowSelection();
    syncWindowTitleOption();

    const wasBusyHidden = el.typingRow.hidden;
    el.typingRow.hidden = !state.busy;
    if (el.typingText) {
      el.typingText.textContent = data.busy_screen ? "화면 보는 중" : "답 쓰는 중";
    }
    if (data.speed_options) state.speedOptions = data.speed_options;
    state.speedWaiting = data.speed_waiting || {};
    if (el.speedOverNote) {
      el.speedOverNote.textContent = data.speed_over_note || "";
      el.speedOverNote.hidden = !data.speed_over_note;
    }
    renderSpeed();
    if (!state.busy) {
      state.cancellingGen = false;
    }
    if (el.btnCancelGen) {
      el.btnCancelGen.disabled = !state.busy || state.cancellingGen;
      el.btnCancelGen.textContent = state.cancellingGen ? "취소 중..." : "취소";
    }
    if (wasBusyHidden && state.busy && state.autoFollow) {
      scrollToBottom(false);
    }

    if ("card" in data) {
      renderCard(data.card, { isSummaryOnly: true });
    }

    if (!state.pendingDisplay && Object.entries(buildDisplayPrefBody()).some(
      ([key, value]) => data[key] !== undefined && data[key] !== value
    )) {
      applyDisplayPrefs(data, { persistLocal: true });
    }
    if (data.emoji_mode !== undefined && VALID_EMOJI_MODES.has(String(data.emoji_mode))) {
      state.emojiMode = String(data.emoji_mode);
      setRadioValue("emojiMode", state.emojiMode);
    }
    if (data.speaker_avatars && typeof data.speaker_avatars === "object" && !Array.isArray(data.speaker_avatars)) {
      const prevSig = serializeStringMap(state.speakerAvatars);
      const nextMap = { ...data.speaker_avatars };
      state.speakerAvatars = nextMap;
      if (serializeStringMap(nextMap) !== prevSig) {
        refreshAllAvatars();
      } else {
        renderAvatarPanel();
      }
    }
    syncSpeakerColors(data.speaker_colors);
    if (data.sticker_mode !== undefined && VALID_STICKER_MODES.has(String(data.sticker_mode))) {
      state.stickerMode = String(data.sticker_mode);
      setRadioValue("stickerMode", state.stickerMode);
    }
    if (Array.isArray(data.stickers) && state.stickers !== data.stickers &&
        JSON.stringify(state.stickers) !== JSON.stringify(data.stickers)) {
      state.stickers = data.stickers;
      renderStickerPanel();
      renderStickerPopover();
      refreshAllMessageStickers();
    }
    const prevSessionId = state.activeSessionId;
    if (Array.isArray(data.sessions)) {
      state.sessions = data.sessions;
    }
    if (typeof data.active_session_id === "string") {
      state.activeSessionId = data.active_session_id;
    }
    if (Array.isArray(data.sessions) || typeof data.active_session_id === "string") {
      renderSessions();
    }
    const visibleRoom = state.messagesSessionId || prevSessionId;
    if (visibleRoom && state.activeSessionId && visibleRoom !== state.activeSessionId) {
      stopTts();
      beginChatRoom(state.activeSessionId, visibleRoom);
      if (!state.sessionBusy) loadMessages();
    }
    syncNoteRoom(data);
    if (typeof data.memory_summarizing === "boolean" && data.memory_summarizing !== state.memorySummarizing) {
      state.memorySummarizing = data.memory_summarizing;
      syncMemoryButtons();
    }
    if (data.notify_sound !== undefined || data.notify_volume !== undefined) {
      applyNotifyPrefs(data.notify_sound, data.notify_volume);
    }
    if (received.tts_enabled !== undefined || received.tts_auto_play !== undefined) {
      if (received.state_rev !== undefined) {
        for (const [key, local] of [["tts_enabled", state.ttsEnabled], ["tts_auto_play", state.ttsAutoPlay]]) {
          if (received[key] !== undefined && ttsSwitchWrites.has(key) && local !== data[key]) checkSwitches.add(key);
        }
      }
      syncTtsSwitches(data);
    }
    if (data.tts_voice_rev !== undefined) syncVoiceMapRevision(data.tts_voice_rev);
    if (data.feature_cfg_rev !== undefined) syncFeatureConfig(data.feature_cfg_rev);
    if (data.preview_shield !== undefined && data.preview_shield !== state.previewShield) {
      applyPreviewShield(data.preview_shield, { persistLocal: true });
    }
    let watchModeTouched = false;
    if (data.watch_mode !== undefined && VALID_WATCH_MODES.has(String(data.watch_mode))) {
      state.watchMode = String(data.watch_mode);
      watchModeTouched = true;
    }
    if (data.detected_watch_mode !== undefined && VALID_DETECTED_WATCH_MODES.has(String(data.detected_watch_mode || ""))) {
      state.detectedWatchMode = String(data.detected_watch_mode || "");
      watchModeTouched = true;
    }
    if (watchModeTouched) renderWatchModeUi();
    if (typeof data.session_context_mismatch === "boolean") {
      state.sessionContextMismatch = data.session_context_mismatch;
    }
    if (typeof data.session_source_mode === "string") {
      state.sessionSourceMode = data.session_source_mode.trim();
    }
    renderSessionMismatchBanner();
    if (data.pilot && typeof data.pilot === "object") {
      applyPilotState(data.pilot);
    } else if (typeof data.busy === "boolean" || data.max_calls !== undefined) {
      renderPilotUi();
    }

    if (typeof data.busy === "boolean") syncRegenerateButtons();

    syncPreviewPolling();
    noteKeyVault(data.features && data.features.keyvault);
    tellFeatures(featureHooks.state, data);
  }

  function renderWatchModeUi(forceSelect = false) {
    const mode = VALID_WATCH_MODES.has(state.watchMode) ? state.watchMode : "auto";
    const det = VALID_DETECTED_WATCH_MODES.has(state.detectedWatchMode) ? state.detectedWatchMode : "";
    setControlValueIfIdle(el.watchModeSelect, mode, forceSelect);
    if (el.watchModeBadge) {
      if (mode === "auto") {
        el.watchModeBadge.textContent = det && WATCH_MODE_SHORT[det]
          ? `자동: ${WATCH_MODE_SHORT[det]}`
          : "자동: 창 선택 대기";
      } else {
        el.watchModeBadge.textContent = `고정: ${WATCH_MODE_SHORT[mode] || "일반 화면"}`;
      }
      el.watchModeBadge.dataset.mode = (mode === "auto" ? det : mode) || "idle";
    }
    if (el.watchModeVideoHint) {
      el.watchModeVideoHint.hidden = !(mode === "video" || (mode === "auto" && det === "video"));
    }
    renderQuickChips();
  }

  /* ---------- Preview Polling ---------- */

  function clearPreviewImage(message) {
    el.previewImg.hidden = true;
    el.previewImg.removeAttribute("src");
    if (state.previewUrl) {
      URL.revokeObjectURL(state.previewUrl);
      state.previewUrl = null;
    }
    el.previewEmpty.hidden = false;
    if (message) el.previewEmpty.textContent = message;
    renderPilotTargetDot();
  }

  function shouldPollPreview() {
    if (!el.chkPreview || !el.chkPreview.checked) return false;
    if (state.running) return true;
    const p = state.pilot;
    return Boolean(
      state.pilotEnabled &&
        getValidTargetHwnd() > 0 &&
        p &&
        (p.auto_running || p.pending_action || p.last_action)
    );
  }

  async function refreshPreviewOnce(opts = {}) {
    if (state.previewInFlight || !el.chkPreview.checked || document.hidden || (!opts.force && !shouldPollPreview())) return;
    state.previewInFlight = true;
    try {
      const res = await fetch(`/api/preview.jpg?t=${Date.now()}`, { cache: "no-store" });
      if (res.status === 204 || !res.ok) {
        clearPreviewImage("표시할 미리보기 화면이 아직 없습니다.");
        return;
      }
      const blob = await res.blob();
      if (!el.chkPreview.checked || (!opts.force && !shouldPollPreview())) {
        return;
      }
      if (!blob || blob.size === 0) {
        clearPreviewImage("표시할 미리보기 화면이 아직 없습니다.");
        return;
      }
      const nextUrl = URL.createObjectURL(blob);
      el.previewImg.src = nextUrl;
      el.previewImg.hidden = false;
      el.previewEmpty.hidden = true;
      if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
      state.previewUrl = nextUrl;
    } catch {
      // 일시 네트워크 오류는 다음 주기에 재시도
    } finally {
      state.previewInFlight = false;
    }
  }

  function syncPreviewPolling() {
    const shouldPoll = shouldPollPreview();
    if (el.previewHint) el.previewHint.hidden = !shouldPoll;
    if (!shouldPoll) {
      if (state.previewTimer) {
        window.clearInterval(state.previewTimer);
        state.previewTimer = null;
      }
      clearPreviewImage(
        el.chkPreview.checked
          ? "보기를 시작하면 화면 미리보기가 보여요."
          : "미리보기 표시가 꺼져 있습니다."
      );
      return;
    }
    if (!state.previewTimer) {
      refreshPreviewOnce();
      state.previewTimer = window.setInterval(refreshPreviewOnce, PREVIEW_INTERVAL_MS);
    }
  }

  /* ---------- Windows List ---------- */

  async function loadWindows(silent = false) {
    el.btnRefreshWindows.setAttribute("aria-busy", "true");
    try {
      const data = await apiFetch("/api/windows");
      const list = (data && Array.isArray(data.windows)) ? data.windows : [];
      clearChildren(el.windowSelect);

      if (list.length === 0) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "감지된 창이 없습니다";
        el.windowSelect.appendChild(opt);
        return;
      }

      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = "게임 창을 선택하세요";
      el.windowSelect.appendChild(placeholder);

      for (const win of list) {
        const opt = document.createElement("option");
        opt.value = String(win.hwnd);
        const title = String(win.title || "(제목 없음)");
        const dims = win.width && win.height ? ` (${win.width}x${win.height})` : "";
        const minTag = win.minimized ? " [최소화]" : "";
        const suffix = `${dims}${minTag}`;
        opt.dataset.metaSuffix = suffix;
        opt.textContent = `${title}${suffix}`;
        el.windowSelect.appendChild(opt);
      }

      syncWindowSelection();
      syncWindowTitleOption();
    } catch (err) {
      if (!silent) showToast(`창 목록 불러오기 실패: ${formatError(err)}`, "err");
    } finally {
      el.btnRefreshWindows.setAttribute("aria-busy", "false");
      // 갱신 결과가 비었을 때도 보낼 창의 실제 선택 상태를 따라가요.
      renderOnboarding();
    }
  }

  /* ---------- Config ---------- */

  function syncProviderView() {
    const provider = getRadioValue("provider", "openai_compat");
    if (el.btnClearKey.dataset.provider !== provider) cancelConfirm(el.btnClearKey); // 같은 단추가 다른 키를 지우게 돼요.
    el.btnClearKey.dataset.provider = provider;
    el.providerOpenai.hidden = provider !== "openai_compat";
    el.providerGemini.hidden = provider !== "gemini_native";
    el.providerVertex.hidden = provider !== "vertex_sa";
    el.clearKeyRow.hidden = provider === "vertex_sa";
  }

  // 서버가 바뀐 주소의 키는 보관만 하고 보내지 않아요. 처음 그렇게 됐을 때 한 번 알려요.
  function noteHeldKeys(list) {
    if (!Array.isArray(list)) return;
    const fresh = state.heldKeys !== null && list.some((slot) => !state.heldKeys.includes(slot));
    state.heldKeys = list.map(String);
    if (fresh) {
      showToast("주소가 다른 서버로 바뀌어 저장된 키는 보내지 않아요. 키가 필요한 서버면 새 키를 넣어 주세요. 원래 주소로 돌리면 전 키를 다시 써요.", "warn");
    }
  }

  // 키 보관함에서 받은 키가 있는 칸. 이름표와 고르기는 features/keyvault.js 가 그려요.
  function noteKeyVault(info) {
    if (!info || !info.slots || typeof info.slots !== "object") return;
    const ready = info.chat_ready === true;
    if (ready === state.chatReady && JSON.stringify(info.slots) === JSON.stringify(state.vaultSlots)) return;
    state.chatReady = ready;
    state.vaultSlots = info.slots;
    updateSecretHints();
    updateTtsSecretHints();
    renderOnboarding();
  }

  const fromVault = (slot) => Boolean(state.vaultSlots[slot] && state.vaultSlots[slot].used);

  function secretPlaceholder(slot, has, hint, empty) {
    if (fromVault(slot)) return "직접 넣을 때만 입력";
    if (has) return `저장됨 (${hint || "등록됨"}) — 바꿀 때만 입력`;
    return (state.heldKeys || []).includes(slot) ? "주소가 바뀌었어요 — 새 주소의 키를 입력하세요" : empty;
  }

  function updateSecretHints() {
    el.openaiApiKey.placeholder = secretPlaceholder("openai", state.hasOpenaiKey, state.openaiKeyHint, "키를 입력하세요");
    el.geminiApiKey.placeholder = secretPlaceholder("gemini", state.hasGeminiKey, state.geminiKeyHint, "키를 입력하세요");
    el.vertexProxyKey.placeholder = secretPlaceholder("vertex_proxy", state.hasVertexProxyKey, state.vertexProxyKeyHint, "필요할 때만 입력");

    if (state.pendingVertexSaJson) {
      el.vertexSaStatus.className = "hint mono is-warn";
      el.vertexSaStatus.textContent = `선택됨: ${state.pendingVertexSaName || "JSON"} — 설정 저장을 눌러 적용하세요`;
    } else if (state.hasVertexSa) {
      el.vertexSaStatus.className = "hint mono is-ok";
      el.vertexSaStatus.textContent = state.vertexSaEmailHint
        ? `저장됨 (${state.vertexSaEmailHint})`
        : "저장됨 (서비스 계정 JSON 등록됨)";
    } else {
      el.vertexSaStatus.className = "hint mono";
      el.vertexSaStatus.textContent = (state.heldKeys || []).includes("vertex_sa")
        ? "주소가 바뀌어 저장된 JSON을 쓰지 않아요 — 다시 넣어 주세요"
        : "등록된 JSON 없음";
    }
    el.vertexSaStatus.hidden = fromVault("vertex") && !state.pendingVertexSaJson;
  }

  function syncRangeLabels() {
    el.cooldownVal.textContent = `${el.cooldownSec.value}초`;
    el.diffThresholdVal.textContent = Number(el.diffThreshold.value).toFixed(1);
    el.settleVal.textContent = `${Number(el.settleSec.value).toFixed(1)}초`;
    el.historyTurnsVal.textContent = `${el.historyTurns.value}턴`;
    updateDiffMeter(state.lastDiff);
  }

  function applyConfig(cfg, opts = {}) {
    if (!cfg || typeof cfg !== "object") return;
    const force = Boolean(opts.forceControls);
    const onlyPatched = Boolean(opts.onlyPatched);
    if (!onlyPatched) noteConfig(cfg);

    if (typeof cfg.provider === "string") {
      if (cfg.provider === "gemini_native" || cfg.provider === "vertex_sa" || cfg.provider === "openai_compat") {
        setRadioValue("provider", cfg.provider);
      } else {
        setRadioValue("provider", "openai_compat");
      }
      syncProviderView();
    } else if (!onlyPatched) {
      syncProviderView();
    }

    if (cfg.openai_base_url !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.openaiBaseUrl, cfg.openai_base_url ?? OPENAI_PRESETS.openai.baseUrl, force);
    }
    if (cfg.openai_model !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.openaiModel, cfg.openai_model ?? OPENAI_PRESETS.openai.model, force);
    }
    if (cfg.openai_detail !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.openaiDetail, cfg.openai_detail === "low" ? "low" : "auto", force);
    }

    if (cfg.gemini_base_url !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.geminiBaseUrl, cfg.gemini_base_url ?? DEFAULT_GEMINI_BASE, force);
    }
    if (cfg.gemini_model !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.geminiModel, cfg.gemini_model ?? DEFAULT_GEMINI_MODEL, force);
    }

    if (cfg.vertex_project_id !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.vertexProjectId, cfg.vertex_project_id ?? "", force);
    }
    if (cfg.vertex_region !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.vertexRegion, cfg.vertex_region ?? DEFAULT_VERTEX_REGION, force);
    }
    if (cfg.vertex_model !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.vertexModel, cfg.vertex_model ?? DEFAULT_VERTEX_MODEL, force);
    }
    if (cfg.vertex_base_url !== undefined || !onlyPatched) {
      setControlValueIfIdle(el.vertexBaseUrl, cfg.vertex_base_url ?? "", force);
    }
    if (!onlyPatched || cfg.provider !== undefined || cfg.openai_model !== undefined || cfg.gemini_model !== undefined || cfg.vertex_model !== undefined) {
      MODEL_PROVIDERS.forEach(syncModelControls);
    }

    if (Array.isArray(cfg.openai_tts_models)) {
      fillModelChips("openai_tts", cfg.openai_tts_models, {}, (id) => {
        if (el.openaiTtsModel) el.openaiTtsModel.value = id;
      });
    }
    showEndedModels(cfg.ended_models);

    noteHeldKeys(cfg.held_keys);
    noteKeyVault(cfg.key_vault_info);
    if (cfg.has_openai_key !== undefined) state.hasOpenaiKey = Boolean(cfg.has_openai_key);
    if (cfg.openai_key_hint !== undefined) state.openaiKeyHint = String(cfg.openai_key_hint || "");
    if (cfg.has_gemini_key !== undefined) state.hasGeminiKey = Boolean(cfg.has_gemini_key);
    if (cfg.gemini_key_hint !== undefined) state.geminiKeyHint = String(cfg.gemini_key_hint || "");
    if (cfg.has_vertex_sa !== undefined) state.hasVertexSa = Boolean(cfg.has_vertex_sa);
    if (cfg.vertex_sa_email_hint !== undefined) state.vertexSaEmailHint = String(cfg.vertex_sa_email_hint || "");
    if (cfg.has_vertex_proxy_key !== undefined) state.hasVertexProxyKey = Boolean(cfg.has_vertex_proxy_key);
    if (cfg.vertex_proxy_key_hint !== undefined) state.vertexProxyKeyHint = String(cfg.vertex_proxy_key_hint || "");
    if (!onlyPatched && opts.clearSecretInputs !== false) {
      if (force || document.activeElement !== el.openaiApiKey) el.openaiApiKey.value = "";
      if (force || document.activeElement !== el.geminiApiKey) el.geminiApiKey.value = "";
      if (force || document.activeElement !== el.vertexProxyKey) el.vertexProxyKey.value = "";
    }
    if (
      !onlyPatched ||
      cfg.has_openai_key !== undefined ||
      cfg.has_gemini_key !== undefined ||
      cfg.has_vertex_sa !== undefined ||
      cfg.has_vertex_proxy_key !== undefined
    ) {
      updateSecretHints();
    }

    if (cfg.prompt_mode === "full" || cfg.prompt_mode === "compact") {
      setRadioValue("promptMode", cfg.prompt_mode);
    }

    if (cfg.output_lang !== undefined && (force || !isFocusInside(el.outputLanguage))) {
      const lang = String(cfg.output_lang);
      for (const opt of el.outputLanguage.options) {
        if (opt.value === lang || opt.textContent === lang) {
          el.outputLanguage.value = opt.value;
          break;
        }
      }
    }
    if (cfg.user_note !== undefined) {
      state.savedUserNote = String(cfg.user_note || "");
      setControlValueIfIdle(el.extraInstruction, state.savedUserNote, force);
    }
    if (cfg.emoji_mode !== undefined && VALID_EMOJI_MODES.has(String(cfg.emoji_mode))) {
      state.emojiMode = String(cfg.emoji_mode);
      setRadioValue("emojiMode", state.emojiMode);
    }
    if (cfg.sticker_mode !== undefined && VALID_STICKER_MODES.has(String(cfg.sticker_mode))) {
      state.stickerMode = String(cfg.sticker_mode);
      setRadioValue("stickerMode", state.stickerMode);
    }
    const typingPersona = !opts.syncPersona && (document.activeElement === el.personaName || document.activeElement === el.personaDesc);
    if (!typingPersona && (cfg.persona_name !== undefined || cfg.persona_desc !== undefined)) {
      if (cfg.persona_name !== undefined && el.personaName) {
        el.personaName.value = String(cfg.persona_name || "");
      }
      if (cfg.persona_desc !== undefined && el.personaDesc) {
        el.personaDesc.value = String(cfg.persona_desc || "");
      }
      updatePersonaCount();
    }
    if (cfg.author_note !== undefined && (opts.noteRevision === undefined || opts.noteRevision === state.globalNoteRevision)) {
      if (cfg.author_note !== state.globalAuthorNote && state.authorNoteScope === "global") resetNoteActions();
      state.globalAuthorNote = String(cfg.author_note || "");
      state.globalNoteReady = true;
      syncAuthorNoteUi();
    }
    if (cfg.cooldown_sec !== undefined) setControlValueIfIdle(el.cooldownSec, String(cfg.cooldown_sec), force);
    if (cfg.threshold !== undefined) setControlValueIfIdle(el.diffThreshold, String(cfg.threshold), force);
    if (cfg.stability_sec !== undefined) setControlValueIfIdle(el.settleSec, String(cfg.stability_sec), force);
    if (cfg.max_width !== undefined && (force || !isFocusInside(el.sendWidth))) {
      const mw = String(cfg.max_width);
      for (const opt of el.sendWidth.options) {
        if (opt.value === mw) {
          el.sendWidth.value = mw;
          break;
        }
      }
    }
    if (cfg.max_calls !== undefined) {
      setControlValueIfIdle(el.maxCalls, String(cfg.max_calls), force);
      const mc = Number(cfg.max_calls);
      if (Number.isFinite(mc) && mc > 0) state.maxCalls = mc;
    }
    if (cfg.skip_flat !== undefined) setCheckboxIfIdle(el.skipFlat, Boolean(cfg.skip_flat), force);
    if (cfg.stream_enabled !== undefined) {
      state.streamEnabled = Boolean(cfg.stream_enabled);
      setCheckboxIfIdle(el.chkStreamEnabled, state.streamEnabled, force);
    }
    if (cfg.speed_chat !== undefined || cfg.speed_memory !== undefined) {
      if (cfg.speed_chat !== undefined && cfg.speed_chat !== state.speedChat) {
        state.speedChat = String(cfg.speed_chat);
        state.flexOnce = null;
      }
      if (cfg.speed_memory !== undefined) state.speedMemory = String(cfg.speed_memory);
      renderSpeed();
    }
    if (cfg.speed_wait_min !== undefined) setControlValueIfIdle(el.speedWait, String(cfg.speed_wait_min), force);
    if (cfg.speed_over !== undefined) setControlValueIfIdle(el.speedOver, String(cfg.speed_over), force);
    if (cfg.max_history !== undefined) setControlValueIfIdle(el.historyTurns, String(cfg.max_history), force);
    if (cfg.max_tokens !== undefined && el.maxTokens) setControlValueIfIdle(el.maxTokens, String(cfg.max_tokens), force);
    if (cfg.temperature !== undefined && el.tempRange && el.tempInput) {
      const t = clampTemperature(cfg.temperature);
      if (force || document.activeElement !== el.tempInput) el.tempInput.value = String(t);
      setControlValueIfIdle(el.tempRange, String(t), force);
    }
    if (cfg.top_p !== undefined && el.topPInput && (force || document.activeElement !== el.topPInput)) {
      const tp = parseTopP(cfg.top_p);
      el.topPInput.value = tp === null ? "" : String(tp);
    }
    if (cfg.reasoning_effort !== undefined && el.reasoningEffort) {
      const re = String(cfg.reasoning_effort || "");
      setControlValueIfIdle(el.reasoningEffort, VALID_REASONING_EFFORTS.has(re) ? re : "", force);
    }
    if (cfg.notify_sound !== undefined || cfg.notify_volume !== undefined) {
      applyNotifyPrefs(cfg.notify_sound, cfg.notify_volume, { forceControls: force });
    }
    if (cfg.memory_enabled !== undefined && el.chkMemoryEnabled) {
      setCheckboxIfIdle(el.chkMemoryEnabled, Boolean(cfg.memory_enabled), force);
    }
    if (cfg.memory_interval !== undefined && el.memoryInterval && (force || document.activeElement !== el.memoryInterval)) {
      el.memoryInterval.value = String(clampMemoryInterval(cfg.memory_interval));
    }
    // 방은 상태 알림에서 받아요. 늦게 끝난 설정 조회로 이미 연 방을 되돌리지 않아요.
    if (!state.activeSessionId && typeof cfg.active_session_id === "string") {
      state.activeSessionId = cfg.active_session_id;
      renderSessions();
    }
    const hasTtsKey = !onlyPatched || Object.keys(cfg).some((k) => k.startsWith("tts_") || k.startsWith("elevenlabs_") || k.startsWith("openai_tts_") || k.startsWith("voicevox_") || k === "has_elevenlabs_key" || k === "has_openai_tts_key");
    if (hasTtsKey) applyTtsConfig(cfg, opts);
    if (cfg.preview_enabled !== undefined) {
      setCheckboxIfIdle(el.chkPreview, Boolean(cfg.preview_enabled), force);
      syncPreviewPolling();
    }
    if (cfg.cards_dir !== undefined) {
      state.cardsDir = String(cfg.cards_dir || "");
      setControlValueIfIdle(el.cardsDirInput, state.cardsDir, force);
    }
    if (
      !state.pendingDisplay &&
      (cfg.theme !== undefined ||
        cfg.font_size !== undefined ||
        cfg.chat_density !== undefined ||
        cfg.icon_motion !== undefined ||
        cfg.chat_style !== undefined ||
        cfg.font_family !== undefined ||
        cfg.custom_font !== undefined ||
        cfg.line_height !== undefined ||
        cfg.letter_spacing !== undefined ||
        cfg.bubble_radius !== undefined ||
        cfg.layout_mode !== undefined ||
        cfg.theater_ratio !== undefined ||
        cfg.dock_aspect !== undefined)
    ) {
      applyDisplayPrefs(cfg, { persistLocal: true, forceControls: force, syncCustomFont: Boolean(opts.syncCustomFont) });
    }
    if (Array.isArray(cfg.api_profiles)) {
      state.apiProfiles = cfg.api_profiles;
    }
    if (typeof cfg.active_profile_id === "string") {
      state.activeProfileId = cfg.active_profile_id;
    }
    if (Array.isArray(cfg.api_profiles) || typeof cfg.active_profile_id === "string" || opts.syncProfileName) {
      renderProfiles({ syncName: Boolean(opts.syncProfileName) });
    }
    if (cfg.speaker_avatars && typeof cfg.speaker_avatars === "object" && !Array.isArray(cfg.speaker_avatars)) {
      const prevSig = serializeStringMap(state.speakerAvatars);
      const nextMap = { ...cfg.speaker_avatars };
      state.speakerAvatars = nextMap;
      if (serializeStringMap(nextMap) !== prevSig) {
        refreshAllAvatars();
      } else {
        renderAvatarPanel();
      }
    } else if (cfg.persona_name !== undefined) {
      refreshAllAvatars(SELF_AVATAR_KEY);
    }
    if (cfg.speaker_colors !== undefined) syncSpeakerColors(cfg.speaker_colors);
    if (cfg.watch_mode !== undefined && VALID_WATCH_MODES.has(String(cfg.watch_mode))) {
      state.watchMode = String(cfg.watch_mode);
    }
    if (!onlyPatched || cfg.watch_mode !== undefined) {
      renderWatchModeUi(force);
    }
    const hasPilotKey = !onlyPatched || cfg.preview_shield !== undefined || Object.keys(cfg).some((k) => k.startsWith("pilot_"));
    if (hasPilotKey) applyPilotConfig(cfg, opts);
    if (Array.isArray(cfg.stickers)) {
      state.stickers = cfg.stickers;
      renderStickerPanel();
      renderStickerPopover();
      refreshAllMessageStickers();
    }
    if (!onlyPatched && !didAutoCollapseApi) {
      didAutoCollapseApi = true;
      // 연결 탭은 패널이 하나라 늘 펼쳐 둬요. 키가 없을 때만 첫 탭을 연결로 맞춰요.
      if (!state.chatReady && !readStorage(LS_KEYS.settingsTab)) {
        setSettingsTab("link", { persist: false });
      }
    }
    if (!onlyPatched || cfg.cooldown_sec !== undefined || cfg.threshold !== undefined || cfg.stability_sec !== undefined || cfg.max_history !== undefined) {
      syncRangeLabels();
    }
  }

  async function loadConfig(opts = {}) {
    try {
      const noteRevision = state.globalNoteRevision;
      const cfg = await apiFetch("/api/config");
      applyConfig(cfg, { ...opts, noteRevision });
    } catch (err) {
      showToast(`설정 불러오기 실패: ${formatError(err)}`, "err");
    }
  }

  const ADJUST_LABELS = {
    max_calls: "전송 상한",
    max_tokens: "최대 출력 토큰",
    max_history: "기억할 대화 수",
    max_width: "전송 가로 크기",
    cooldown_sec: "쿨다운",
    threshold: "변화 감도",
    stability_sec: "안정 시간",
    temperature: "온도",
    top_p: "Top P",
    memory_interval: "요약 주기",
    pilot_interval_sec: "대리 플레이 간격",
    pilot_max_actions: "대리 플레이 최대 횟수",
    openai_base_url: "OpenAI 호환 주소",
    gemini_base_url: "Gemini 주소",
    vertex_base_url: "Vertex 중계 주소",
    openai_tts_base_url: "OpenAI TTS 주소",
    voicevox_base_url: "VOICEVOX 주소",
  };

  // 서버가 넣은 값과 다르게 저장했으면 말없이 바꾸지 않고 알려요.
  function showAdjusted(res) {
    const list = res && Array.isArray(res.adjusted) ? res.adjusted : [];
    const parts = [];
    for (const item of list) {
      const label = ADJUST_LABELS[item && item.field];
      if (!label) continue;
      if (String(item.field).endsWith("_url")) parts.push(`${label}는 주소 모양이 아니라 그대로 뒀어요`);
      else parts.push(`${label}: ${item.requested} → ${item.applied}`);
    }
    if (parts.length > 0) showToast(`넣은 값 일부를 쓸 수 있는 범위로 맞췄어요. ${parts.join(" · ")}`, "warn");
  }

  // 화면에서 먼저 맞춘 값도 서버 알림과 같은 말로 알려요.
  function noteClamped(field, typed, applied) {
    const text = String(typed ?? "").trim();
    if (!text || (applied !== null && Math.abs(Number(text) - Number(applied)) < 0.0051)) return; // 소수 둘째 자리 반올림은 넘겨요.
    showAdjusted({ adjusted: [{ field, requested: text, applied: applied === null ? "비움" : applied }] });
  }

  function intOr(raw, fallback) {
    const n = parseInt(raw, 10);
    return Number.isNaN(n) ? fallback : n;
  }

  function buildConfigPayload(extra = {}) {
    const provider = getRadioValue("provider", "openai_compat");
    const maxCallsNum = intOr(el.maxCalls.value, 60); // 범위는 서버가 맞추고 알려 줘요.
    const maxTokensNum = intOr(el.maxTokens.value, 4096);
    const reasoningVal = el.reasoningEffort ? String(el.reasoningEffort.value || "") : "";
    const payload = {
      provider,
      openai_base_url: el.openaiBaseUrl.value.trim(),
      openai_model: el.openaiModel.value.trim(),
      openai_detail: el.openaiDetail.value,
      gemini_base_url: el.geminiBaseUrl.value.trim(),
      gemini_model: el.geminiModel.value.trim(),
      vertex_project_id: el.vertexProjectId.value.trim(),
      vertex_region: el.vertexRegion.value.trim() || DEFAULT_VERTEX_REGION,
      vertex_model: el.vertexModel.value.trim() || DEFAULT_VERTEX_MODEL,
      vertex_base_url: el.vertexBaseUrl.value.trim(),
      output_lang: el.outputLanguage.value,
      emoji_mode: getRadioValue("emojiMode", state.emojiMode || "auto"),
      sticker_mode: getRadioValue("stickerMode", state.stickerMode || "auto"),
      user_note: el.extraInstruction.value.trim(),
      persona_name: el.personaName ? el.personaName.value.trim() : "",
      persona_desc: el.personaDesc ? el.personaDesc.value.trim() : "",
      // 전체 설정을 저장해도 작가 노트 초안은 전용 저장 단추를 누를 때까지 보내지 않아요.
      cooldown_sec: Number(el.cooldownSec.value),
      threshold: Number(el.diffThreshold.value),
      stability_sec: Number(el.settleSec.value),
      max_width: Number(el.sendWidth.value),
      max_calls: maxCallsNum,
      skip_flat: Boolean(el.skipFlat.checked),
      stream_enabled: Boolean(state.streamEnabled),
      max_history: Number(el.historyTurns.value),
      max_tokens: maxTokensNum,
      temperature: clampTemperature(el.tempInput ? el.tempInput.value : 0.85),
      top_p: parseTopP(el.topPInput ? el.topPInput.value.trim() : ""),
      reasoning_effort: VALID_REASONING_EFFORTS.has(reasoningVal) ? reasoningVal : "",
      notify_sound: state.notifySound,
      notify_volume: state.notifyVolume,
      memory_enabled: el.chkMemoryEnabled ? Boolean(el.chkMemoryEnabled.checked) : true,
      memory_interval: clampMemoryInterval(el.memoryInterval ? el.memoryInterval.value : 20),
      ...buildTtsConfigBody(false),
      preview_enabled: Boolean(el.chkPreview.checked),
      watch_mode: state.watchMode,
      preview_shield: state.previewShield,
      pilot_enabled: Boolean(state.pilotEnabled),
      pilot_speaker: state.pilotSpeaker,
      pilot_cohost_mode: state.pilotCohostMode,
      pilot_cohosts: state.pilotCohosts.slice(),
      pilot_read_mode: state.pilotReadMode,
      pilot_reasoning_effort: state.pilotReasoningEffort,
      pilot_wait_tts: Boolean(state.pilotWaitTts),
      pilot_interval_sec: state.pilotIntervalSec,
      pilot_max_actions: state.pilotMaxActions,
      pilot_confirm_choices: Boolean(state.pilotConfirmChoices),
      pilot_grid_overlay: Boolean(state.pilotGridOverlay),
      pilot_pause_on_mouse: Boolean(state.pilotPauseOnMouse),
      theme: state.theme,
      font_size: state.fontSize,
      chat_density: state.chatDensity,
      icon_motion: state.iconMotion,
      chat_style: state.chatStyle,
      font_family: state.fontFamily,
      custom_font: state.customFont,
      line_height: state.lineHeight,
      letter_spacing: state.letterSpacing,
      bubble_radius: state.bubbleRadius,
      layout_mode: state.layoutMode,
      theater_ratio: state.theaterRatio,
      dock_aspect: state.dockAspect,
      cards_dir: el.cardsDirInput.value.trim(),
      ...extra,
    };
    const oKey = el.openaiApiKey.value.trim();
    const gKey = el.geminiApiKey.value.trim();
    const vpKey = el.vertexProxyKey.value.trim();
    if (oKey && !extra.clear_openai_key) payload.openai_api_key = oKey;
    if (gKey && !extra.clear_gemini_key) payload.gemini_api_key = gKey;
    if (vpKey && !extra.clear_vertex_proxy_key) payload.vertex_proxy_key = vpKey;
    if (state.pendingVertexSaJson && !extra.clear_vertex_sa) {
      payload.vertex_sa_json = state.pendingVertexSaJson;
    }
    return payload;
  }

  async function saveConfig(extra = {}, toastMsg = "설정을 저장했습니다.") {
    try {
      const noteRevision = state.globalNoteRevision;
      const updated = await apiFetch("/api/config", {
        method: "POST",
        body: buildConfigPayload(extra),
      });
      if (state.pendingVertexSaJson && !extra.clear_vertex_sa) {
        state.pendingVertexSaJson = "";
        state.pendingVertexSaName = "";
        el.vertexSaFile.value = "";
      }
      if (updated && typeof updated === "object") applyConfig(updated, { noteRevision });
      else updateSecretHints();
      if (toastMsg) showToast(toastMsg, "ok");
      showAdjusted(updated);
      return true;
    } catch (err) {
      showToast(`설정 저장 실패: ${formatError(err)}`, "err");
      return false;
    }
  }

  async function clearActiveKey() {
    const provider = getRadioValue("provider", "openai_compat");
    if (provider === "vertex_sa" || !confirmTwice(el.btnClearKey, "한 번 더 누르면 지워져요")) return;
    const isGemini = provider === "gemini_native";
    const extra = isGemini ? { clear_gemini_key: true } : { clear_openai_key: true };
    const label = isGemini ? "Gemini 공식" : "OpenAI 호환";
    const ok = await savePartialConfig(extra, `${label} API 키를 삭제했습니다.`);
    if (ok) {
      if (isGemini) {
        state.hasGeminiKey = false;
        state.geminiKeyHint = "";
        el.geminiApiKey.value = "";
      } else {
        state.hasOpenaiKey = false;
        state.openaiKeyHint = "";
        el.openaiApiKey.value = "";
      }
      updateSecretHints();
      el.testResult.hidden = true;
    }
  }

  function handleVertexSaFile(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const raw = String(reader.result || "").trim();
      let parsed = null;
      try {
        parsed = JSON.parse(raw);
      } catch {
        el.vertexSaFile.value = "";
        showToast("올바른 JSON 파일이 아닙니다.", "err");
        return;
      }
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        el.vertexSaFile.value = "";
        showToast("서비스 계정 JSON은 객체 형식이어야 합니다.", "err");
        return;
      }
      state.pendingVertexSaJson = raw;
      state.pendingVertexSaName = file.name;
      if (typeof parsed.project_id === "string" && parsed.project_id.trim()) {
        el.vertexProjectId.value = parsed.project_id.trim();
      }
      updateSecretHints();
      showToast("서비스 계정 JSON을 불러왔습니다. 설정 저장을 눌러 적용하세요.", "ok");
    };
    reader.onerror = () => {
      el.vertexSaFile.value = "";
      showToast("JSON 파일을 읽을 수 없습니다.", "err");
    };
    reader.readAsText(file, "utf-8");
  }

  async function clearVertexSa() {
    if (!confirmTwice(el.btnClearVertexSa, "한 번 더 누르면 지워져요")) return;
    state.pendingVertexSaJson = "";
    state.pendingVertexSaName = "";
    el.vertexSaFile.value = "";
    const ok = await savePartialConfig({ clear_vertex_sa: true }, "서비스 계정 JSON을 삭제했습니다.");
    if (ok) {
      state.hasVertexSa = false;
      state.vertexSaEmailHint = "";
      updateSecretHints();
      el.testResult.hidden = true;
    }
  }

  async function clearVertexProxyKey() {
    if (!confirmTwice(el.btnClearVertexProxyKey, "한 번 더 누르면 지워져요")) return;
    el.vertexProxyKey.value = "";
    const ok = await savePartialConfig({ clear_vertex_proxy_key: true }, "중계 추가 키를 삭제했습니다.");
    if (ok) {
      state.hasVertexProxyKey = false;
      state.vertexProxyKeyHint = "";
      updateSecretHints();
    }
  }

  /* ---------- Model Picker ---------- */

  function getModelUi(provider) {
    if (provider === "openai_compat") {
      return {
        modelInput: el.openaiModel,
        baseUrlInput: el.openaiBaseUrl,
        apiKeyInput: el.openaiApiKey,
        fetchBtn: el.btnFetchOpenaiModels,
        picker: el.openaiModelPicker,
        filterInput: el.openaiModelFilter,
        select: el.openaiModelSelect,
        meta: el.openaiModelMeta,
        warning: el.openaiModelWarning,
        error: el.openaiModelError,
      };
    }
    if (provider === "gemini_native") {
      return {
        modelInput: el.geminiModel,
        baseUrlInput: el.geminiBaseUrl,
        apiKeyInput: el.geminiApiKey,
        fetchBtn: el.btnFetchGeminiModels,
        picker: el.geminiModelPicker,
        filterInput: el.geminiModelFilter,
        select: el.geminiModelSelect,
        meta: el.geminiModelMeta,
        warning: el.geminiModelWarning,
        error: el.geminiModelError,
      };
    }
    if (provider === "vertex_sa") {
      return {
        modelInput: el.vertexModel,
        baseUrlInput: el.vertexBaseUrl,
        apiKeyInput: el.vertexProxyKey,
        fetchBtn: el.btnFetchVertexModels,
        picker: el.vertexModelPicker,
        filterInput: el.vertexModelFilter,
        select: el.vertexModelSelect,
        meta: el.vertexModelMeta,
        warning: el.vertexModelWarning,
        error: el.vertexModelError,
      };
    }
    return null;
  }

  function normalizeModelList(raw) {
    if (!Array.isArray(raw)) return [];
    const out = [];
    const seen = new Set();
    for (const entry of raw) {
      let id = "";
      let label = "";
      let vision = null;
      if (typeof entry === "string") {
        id = entry.trim();
        label = id;
      } else if (entry && typeof entry === "object") {
        id = String(entry.id || "").trim();
        label = String(entry.label || id).trim() || id;
        vision = entry.vision === true ? true : (entry.vision === false ? false : null);
      }
      if (!id || seen.has(id)) continue;
      seen.add(id);
      out.push({ id, label, vision });
    }
    return out;
  }

  function formatModelOptionLabel(item) {
    if (item.vision === true) return `${item.label} [이미지]`;
    if (item.vision === false) return `${item.label} [텍스트 전용]`;
    return item.label;
  }

  // 화면에서는 긴 이름만 줄여요. 고른 값과 읽기 도구에 전달하는 글은 온전히 남겨요.
  function setChoiceName(button, name) {
    const text = document.createElement("span");
    text.className = "choice-name";
    text.textContent = name;
    button.appendChild(text);
    button.title = text.textContent;
  }

  function fillModelChips(provider, ids, notes, onPick) {
    const row = document.querySelector(`[data-model-chips="${provider}"]`);
    if (!row) return;
    clearChildren(row);
    row.hidden = ids.length === 0;
    for (const id of ids) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pill-btn model-chip";
      setChoiceName(btn, notes[id] ? `${id} (${notes[id]})` : id);
      btn.dataset.modelProvider = provider;
      btn.dataset.modelId = id;
      btn.addEventListener("click", () => onPick(id));
      row.appendChild(btn);
    }
  }

  function buildModelChips() {
    for (const [provider, table] of [["openai_compat", CHAT.openai], ["gemini_native", CHAT.gemini], ["vertex_sa", CHAT.gemini]]) {
      const ui = getModelUi(provider);
      if (ui && ui.modelInput) ui.modelInput.placeholder = table.standard;
      fillModelChips(provider, table.suggest, { [table.standard]: "추천", [table.cheap]: "가성비" }, (id) => {
        selectModelForProvider(provider, id);
      });
    }
  }

  // 끝난 모델을 골라 둔 채면 알려요. 요금이 달라질 수 있어 대신 바꾸지는 않아요.
  const endedModelsShown = new Set();
  function showEndedModels(list) {
    const inputs = { openai_model: el.openaiModel, gemini_model: el.geminiModel, vertex_model: el.vertexModel, openai_tts_model: el.openaiTtsModel };
    for (const item of Array.isArray(list) ? list : []) {
      const key = `${item.field}:${item.model}`;
      if (!inputs[item.field] || endedModelsShown.has(key)) continue;
      endedModelsShown.add(key);
      const next = item.suggest ? `「${item.suggest}」 같은 새 모델로 바꿔 주세요.` : "다른 음성 서비스를 골라 주세요.";
      showToast(`고른 모델 「${item.model}」은 서비스가 끝났어요. 설정에서 ${next}`, "warn");
    }
  }

  function syncModelControls(provider) {
    const ui = getModelUi(provider);
    const ms = state.modelsByProvider[provider];
    if (!ui || !ms || !ui.modelInput) return;
    const current = ui.modelInput.value.trim();

    document.querySelectorAll(`.model-chip[data-model-provider="${CSS.escape(provider)}"]`).forEach((btn) => {
      btn.setAttribute("aria-pressed", btn.dataset.modelId === current ? "true" : "false");
    });

    if (ms.loaded && ui.select) {
      let matchedIdx = -1;
      if (current) {
        for (let i = 0; i < ui.select.options.length; i += 1) {
          const opt = ui.select.options[i];
          if (!opt.disabled && opt.value === current) {
            matchedIdx = i;
            break;
          }
        }
      }
      if (matchedIdx >= 0) {
        ui.select.selectedIndex = matchedIdx;
        ui.select.value = current;
      } else {
        ui.select.selectedIndex = -1;
        ui.select.value = "";
      }
    }
  }

  function resetModelPicker(provider) {
    const ui = getModelUi(provider);
    const ms = state.modelsByProvider[provider];
    if (!ui || !ms) return;
    ms.loaded = false;
    ms.items = [];
    ms.source = "";
    ms.warning = "";
    ms.keyMode = "";
    ms.requestSeq += 1;
    if (ui.filterInput) {
      ui.filterInput.value = "";
      ui.filterInput.hidden = true;
    }
    if (ui.select) clearChildren(ui.select);
    if (ui.picker) ui.picker.hidden = true;
    if (ui.warning) {
      ui.warning.textContent = "";
      ui.warning.hidden = true;
    }
    if (ui.error) {
      ui.error.textContent = "";
      ui.error.hidden = true;
    }
    if (ms.loading) {
      ms.loading = false;
      ui.fetchBtn.disabled = false;
      ui.fetchBtn.textContent = "목록 불러오기";
      ui.fetchBtn.removeAttribute("aria-busy");
    }
  }

  function selectModelForProvider(provider, modelId) {
    const ui = getModelUi(provider);
    const clean = String(modelId || "").trim();
    if (!ui || !ui.modelInput || !clean) return;
    ui.modelInput.value = clean;
    syncModelControls(provider);
    showToast(`모델을 선택했어요: ${clean} (저장 버튼을 눌러 적용하세요)`);
  }

  function renderModelPicker(provider) {
    const ui = getModelUi(provider);
    const ms = state.modelsByProvider[provider];
    if (!ui || !ms) return;

    const total = ms.items.length;
    const showFilter = total >= MODEL_FILTER_MIN_COUNT;
    ui.filterInput.hidden = !showFilter;
    if (!showFilter) ui.filterInput.value = "";

    const query = showFilter ? ui.filterInput.value.trim().toLowerCase() : "";
    const filtered = query
      ? ms.items.filter((m) => m.id.toLowerCase().includes(query) || m.label.toLowerCase().includes(query))
      : ms.items;

    clearChildren(ui.select);
    ui.select.disabled = false;

    const count = filtered.length;
    if (count === 0) {
      ui.select.size = 2;
      const opt = document.createElement("option");
      opt.value = "";
      opt.disabled = true;
      opt.textContent = "일치하는 모델이 없어요";
      ui.select.appendChild(opt);
    } else {
      ui.select.size = Math.min(8, Math.max(2, count));
      const frag = document.createDocumentFragment();
      for (const item of filtered) {
        const opt = document.createElement("option");
        opt.value = item.id;
        opt.textContent = formatModelOptionLabel(item);
        frag.appendChild(opt);
      }
      ui.select.appendChild(frag);
    }

    const totalStr = total.toLocaleString("ko-KR");
    const countText = query
      ? `검색 ${filtered.length.toLocaleString("ko-KR")} / 총 ${totalStr}개 모델`
      : `총 ${totalStr}개 모델`;
    let sourceText = "";
    if (ms.source === "preset") sourceText = "추천 기본 목록";
    else if (ms.keyMode === "input") sourceText = "입력한 키 사용";
    else if (ms.keyMode === "vault") sourceText = "보관함 키 사용";
    else if (ms.keyMode === "saved") sourceText = "저장된 키 사용";
    else if (ms.keyMode === "saved_sa") sourceText = "저장된 서비스 계정 사용";
    else if (ms.source === "remote") sourceText = "원격 목록";
    ui.meta.textContent = sourceText ? `${countText} · ${sourceText}` : countText;

    if (ms.warning) {
      ui.warning.textContent = ms.warning;
      ui.warning.hidden = false;
    } else {
      ui.warning.textContent = "";
      ui.warning.hidden = true;
    }

    syncModelControls(provider);
  }

  function detectModelKeyMode(provider, apiKey) {
    if (apiKey) return "input";
    if (fromVault({ openai_compat: "openai", gemini_native: "gemini", vertex_sa: "vertex" }[provider])) return "vault";
    if (provider === "openai_compat" && state.hasOpenaiKey) return "saved";
    if (provider === "gemini_native" && state.hasGeminiKey) return "saved";
    if (provider === "vertex_sa" && state.hasVertexSa) return "saved_sa";
    if (provider === "vertex_sa" && state.hasVertexProxyKey) return "saved";
    return "none";
  }

  async function fetchProviderModels(provider) {
    const ui = getModelUi(provider);
    const ms = state.modelsByProvider[provider];
    if (!ui || !ms || ms.loading) return;

    const baseUrl = ui.baseUrlInput ? ui.baseUrlInput.value.trim() : "";
    const apiKey = ui.apiKeyInput ? ui.apiKeyInput.value.trim() : "";
    const keyMode = detectModelKeyMode(provider, apiKey);

    ms.loading = true;
    ms.requestSeq += 1;
    const seq = ms.requestSeq;
    ui.fetchBtn.disabled = true;
    ui.fetchBtn.textContent = "불러오는 중...";
    ui.fetchBtn.setAttribute("aria-busy", "true");
    ui.error.hidden = true;
    ui.error.textContent = "";

    try {
      const res = await apiFetch("/api/models", {
        method: "POST",
        body: {
          provider,
          base_url: baseUrl,
          api_key: apiKey,
        },
      });
      if (seq !== ms.requestSeq) return;
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "모델 목록을 불러오지 못했어요.");
      }
      const items = normalizeModelList(res.models);
      ms.loaded = true;
      ms.items = items;
      ms.source = typeof res.source === "string" ? res.source : "";
      ms.warning = typeof res.warning === "string" ? res.warning.trim() : "";
      ms.keyMode = keyMode === "saved" && res.key_sent === false ? "none" : keyMode;
      ui.filterInput.value = "";
      ui.picker.hidden = false;
      renderModelPicker(provider);

      if (items.length === 0) {
        showToast("불러온 모델이 없어요.", "warn");
      } else if (ms.warning) {
        showToast(`모델 ${items.length.toLocaleString("ko-KR")}개를 불러왔어요. ${ms.warning}`, "warn");
      } else {
        showToast(`모델 ${items.length.toLocaleString("ko-KR")}개를 불러왔어요.`, "ok");
      }
    } catch (err) {
      if (seq !== ms.requestSeq) return;
      const msg = formatError(err);
      ms.loaded = false;
      ms.items = [];
      ui.picker.hidden = true;
      ui.error.textContent = `목록 불러오기 실패: ${msg}`;
      ui.error.hidden = false;
      showToast(`모델 목록 불러오기 실패: ${msg}`, "err");
    } finally {
      if (seq === ms.requestSeq) {
        ms.loading = false;
        ui.fetchBtn.disabled = false;
        ui.fetchBtn.textContent = "목록 불러오기";
        ui.fetchBtn.removeAttribute("aria-busy");
      }
    }
  }

  /* ---------- API Profiles ---------- */

  function formatProviderShort(provider) {
    if (provider === "openai_compat") return "OpenAI 호환";
    if (provider === "gemini_native") return "Gemini";
    if (provider === "vertex_sa") return "Vertex";
    return String(provider || "");
  }

  function formatProfileKeyStatus(profile) {
    if (!profile || typeof profile !== "object") return "";
    if (profile.provider === "vertex_sa") {
      if (profile.has_sa_json && profile.has_proxy_key) return "JSON+키 저장";
      if (profile.has_sa_json) return "JSON 저장";
      if (profile.has_proxy_key) return "중계키 저장";
      return "JSON 없음";
    }
    if (profile.has_api_key) {
      const hint = String(profile.api_key_hint || "").trim();
      return hint || "키 저장됨";
    }
    return "키 없음";
  }

  function resetProfileDeleteConfirm() {
    if (state.profileDeleteConfirmTimer) {
      window.clearTimeout(state.profileDeleteConfirmTimer);
      state.profileDeleteConfirmTimer = null;
    }
    state.profileDeleteConfirmId = "";
    if (el.btnDeleteProfile) {
      el.btnDeleteProfile.textContent = "삭제";
      el.btnDeleteProfile.classList.remove("is-confirming");
    }
  }

  function setProfileBusy(busy) {
    state.profileBusy = Boolean(busy);
    if (el.profileSelect) el.profileSelect.disabled = state.profileBusy;
    if (el.btnSaveProfile) el.btnSaveProfile.disabled = state.profileBusy;
    if (el.btnSaveProfileAs) el.btnSaveProfileAs.disabled = state.profileBusy;
    if (el.btnDeleteProfile) {
      el.btnDeleteProfile.disabled = state.profileBusy || !el.profileSelect || !el.profileSelect.value;
    }
  }

  function renderProfiles(opts = {}) {
    if (!el.profileSelect || !el.profileName || !el.btnDeleteProfile || !el.profileEmptyHint) return;
    const list = Array.isArray(state.apiProfiles) ? state.apiProfiles : [];
    const typing = !opts.syncName && document.activeElement === el.profileName;
    const prevSelected = el.profileSelect.value;

    clearChildren(el.profileSelect);
    const defOpt = document.createElement("option");
    defOpt.value = "";
    defOpt.textContent = "프로필 선택 (새로 만들기)";
    el.profileSelect.appendChild(defOpt);

    for (const p of list) {
      if (!p || !p.id) continue;
      const opt = document.createElement("option");
      opt.value = String(p.id);
      const parts = [
        String(p.name || "이름 없음").trim(),
        formatProviderShort(p.provider),
        String(p.model || "").trim(),
        formatProfileKeyStatus(p),
      ].filter(Boolean);
      opt.textContent = parts.join(" · ");
      el.profileSelect.appendChild(opt);
    }

    const hasId = (id) => Boolean(id) && list.some((p) => p && String(p.id) === String(id));
    let targetId = "";
    if (typing) {
      targetId = prevSelected && hasId(prevSelected) ? prevSelected : "";
    } else if (hasId(state.activeProfileId)) {
      targetId = String(state.activeProfileId);
    }

    el.profileSelect.value = targetId;
    const selectedProfile = targetId ? list.find((p) => p && String(p.id) === targetId) : null;

    if (!typing) {
      el.profileName.value = selectedProfile ? String(selectedProfile.name || "") : "";
    }
    if (!selectedProfile || state.profileDeleteConfirmId !== targetId) {
      resetProfileDeleteConfirm();
    }
    el.btnDeleteProfile.disabled = state.profileBusy || !selectedProfile;
    el.profileEmptyHint.hidden = list.length > 0;
  }

  function buildProfilePayload(id, name) {
    const provider = getRadioValue("provider", "openai_compat");
    if (provider === "gemini_native") {
      return {
        id,
        name,
        provider,
        base_url: el.geminiBaseUrl.value.trim(),
        model: el.geminiModel.value.trim(),
        region: "",
        project_id: "",
        api_key: el.geminiApiKey.value.trim(),
        proxy_key: "",
        sa_json: "",
        activate: true,
      };
    }
    if (provider === "vertex_sa") {
      return {
        id,
        name,
        provider,
        base_url: el.vertexBaseUrl.value.trim(),
        model: el.vertexModel.value.trim() || DEFAULT_VERTEX_MODEL,
        region: el.vertexRegion.value.trim() || DEFAULT_VERTEX_REGION,
        project_id: el.vertexProjectId.value.trim(),
        api_key: "",
        proxy_key: el.vertexProxyKey.value.trim(),
        sa_json: state.pendingVertexSaJson || "",
        activate: true,
      };
    }
    return {
      id,
      name,
      provider: "openai_compat",
      base_url: el.openaiBaseUrl.value.trim(),
      model: el.openaiModel.value.trim(),
      region: "",
      project_id: "",
      api_key: el.openaiApiKey.value.trim(),
      proxy_key: "",
      sa_json: "",
      activate: true,
    };
  }

  async function saveProfile(forceNew = false) {
    if (state.profileBusy) return;
    const name = el.profileName.value.trim();
    if (!name) {
      showToast("프로필 이름을 입력하세요.", "warn");
      el.profileName.focus();
      return;
    }
    resetProfileDeleteConfirm();
    const selectedId = el.profileSelect.value;
    const id = forceNew ? "" : selectedId;
    const payload = buildProfilePayload(id, name);

    setProfileBusy(true);
    try {
      const res = await apiFetch("/api/profiles/save", {
        method: "POST",
        body: payload,
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "프로필을 저장하지 못했어요.");
      }
      if (payload.provider === "vertex_sa" && state.pendingVertexSaJson) {
        state.pendingVertexSaJson = "";
        state.pendingVertexSaName = "";
        el.vertexSaFile.value = "";
      }
      el.openaiApiKey.value = "";
      el.geminiApiKey.value = "";
      el.vertexProxyKey.value = "";

      if (res.config && typeof res.config === "object") {
        applyConfig(res.config, { syncProfileName: true });
      } else {
        await loadConfig();
        renderProfiles({ syncName: true });
      }
      const savedName = (res.profile && res.profile.name) || name;
      showToast(id ? `연결 프로필을 저장했어요: ${savedName}` : `새 연결 프로필을 저장했어요: ${savedName}`, "ok");
    } catch (err) {
      showToast(`프로필 저장 실패: ${formatError(err)}`, "err");
    } finally {
      setProfileBusy(false);
    }
  }

  async function activateProfile(profileId) {
    if (state.profileBusy || !profileId) return;
    resetProfileDeleteConfirm();
    const prevActiveId = state.activeProfileId;

    setProfileBusy(true);
    try {
      const res = await apiFetch("/api/profiles/activate", {
        method: "POST",
        body: { id: profileId },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "프로필을 전환하지 못했어요.");
      }
      state.pendingVertexSaJson = "";
      state.pendingVertexSaName = "";
      el.vertexSaFile.value = "";
      el.openaiApiKey.value = "";
      el.geminiApiKey.value = "";
      el.vertexProxyKey.value = "";
      el.testResult.hidden = true;
      MODEL_PROVIDERS.forEach(resetModelPicker);

      if (res.config && typeof res.config === "object") {
        applyConfig(res.config, { syncProfileName: true });
      } else {
        state.activeProfileId = profileId;
        await loadConfig();
        renderProfiles({ syncName: true });
      }
      const matched = state.apiProfiles.find((p) => p && String(p.id) === String(profileId));
      const label = (matched && matched.name) || profileId;
      showToast(`연결 프로필을 전환했어요: ${label}`, "ok");
    } catch (err) {
      state.activeProfileId = prevActiveId;
      renderProfiles({ syncName: true });
      showToast(`프로필 전환 실패: ${formatError(err)}`, "err");
    } finally {
      setProfileBusy(false);
    }
  }

  async function deleteProfile() {
    if (state.profileBusy) return;
    const id = el.profileSelect.value;
    if (!id) return;
    if (state.profileDeleteConfirmId !== id) {
      resetProfileDeleteConfirm();
      state.profileDeleteConfirmId = id;
      el.btnDeleteProfile.textContent = "삭제 확인";
      el.btnDeleteProfile.classList.add("is-confirming");
      showToast("삭제하려면 2초 안에 한 번 더 누르세요.", "warn");
      state.profileDeleteConfirmTimer = window.setTimeout(resetProfileDeleteConfirm, PROFILE_DELETE_CONFIRM_MS);
      return;
    }

    resetProfileDeleteConfirm();
    setProfileBusy(true);
    try {
      const res = await apiFetch("/api/profiles/delete", {
        method: "POST",
        body: { id },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "프로필을 삭제하지 못했어요.");
      }
      if (res.config && typeof res.config === "object") {
        applyConfig(res.config, { syncProfileName: true });
      } else {
        state.apiProfiles = state.apiProfiles.filter((p) => p && String(p.id) !== String(id));
        if (state.activeProfileId === id) state.activeProfileId = "";
        renderProfiles({ syncName: true });
      }
      showToast("연결 프로필을 삭제했어요.", "ok");
    } catch (err) {
      showToast(`프로필 삭제 실패: ${formatError(err)}`, "err");
    } finally {
      setProfileBusy(false);
    }
  }

  /* ---------- Persona ---------- */

  function updatePersonaCount() {
    if (!el.personaDesc || !el.personaCount) return;
    const len = String(el.personaDesc.value || "").length;
    el.personaCount.textContent = `${len.toLocaleString("ko-KR")} / ${PERSONA_DESC_MAX.toLocaleString("ko-KR")}자`;
  }

  async function savePersona() {
    if (!el.btnSavePersona || !el.personaName || !el.personaDesc) return;
    el.btnSavePersona.disabled = true;
    try {
      const sentName = el.personaName.value;
      const sentDesc = el.personaDesc.value;
      const personaName = sentName.trim();
      const personaDesc = sentDesc.trim();
      const updated = await apiFetch("/api/config", {
        method: "POST",
        body: {
          persona_name: personaName,
          persona_desc: personaDesc,
        },
      });
      if (updated && typeof updated === "object") {
        if (updated.persona_name !== undefined && el.personaName.value === sentName) {
          el.personaName.value = String(updated.persona_name || "");
        }
        if (updated.persona_desc !== undefined && el.personaDesc.value === sentDesc) {
          el.personaDesc.value = String(updated.persona_desc || "");
        }
        updatePersonaCount();
      }
      refreshAllAvatars(SELF_AVATAR_KEY);
      showToast("페르소나를 저장했어요.", "ok");
    } catch (err) {
      showToast(`페르소나 저장 실패: ${formatError(err)}`, "err");
    } finally {
      el.btnSavePersona.disabled = false;
    }
  }

  /* ---------- Author Note ---------- */

  function updateAuthorNoteCount() {
    if (!el.authorNoteInput || !el.authorNoteCount) return;
    const len = String(el.authorNoteInput.value || "").length;
    el.authorNoteCount.textContent = `${len.toLocaleString("ko-KR")} / ${AUTHOR_NOTE_MAX.toLocaleString("ko-KR")}자`;
  }

  function resetAuthorNotePresetConfirm() {
    if (state.authorNotePresetConfirmTimer) {
      window.clearTimeout(state.authorNotePresetConfirmTimer);
      state.authorNotePresetConfirmTimer = null;
    }
    state.authorNotePresetConfirmKey = "";
  }

  async function applyAuthorNotePreset(key) {
    const presetText = Object.prototype.hasOwnProperty.call(AUTHOR_NOTE_PRESETS, key)
      ? AUTHOR_NOTE_PRESETS[key]
      : "";
    if (!presetText || !el.authorNoteInput || noteBlocked()) return;
    const cur = String(el.authorNoteInput.value || "").trim();
    if (cur.length > 0 && state.authorNotePresetConfirmKey !== key) {
      resetAuthorNotePresetConfirm();
      state.authorNotePresetConfirmKey = key;
      showToast("다시 누르면 기존 메모를 덮어써요.", "warn");
      state.authorNotePresetConfirmTimer = window.setTimeout(resetAuthorNotePresetConfirm, 4000);
      return;
    }
    resetAuthorNotePresetConfirm();
    await saveAuthorNote(presetText);
  }

  // 초안은 이 탭에만 두고 방과 범위별로 나눠요. 빈 글도 지우는 중인 초안이에요.
  function noteKey(scope = state.authorNoteScope) {
    return scope === "global" ? scope : `${scope}:${state.noteRoom}`;
  }

  function noteBlocked(scope = state.authorNoteScope) {
    if (state.noteRequests.has(noteKey(scope))) return true;
    if (scope === "global") return !state.globalNoteReady;
    if (!state.noteRoom || state.noteRoom !== state.activeSessionId) return true;
    return scope === "memory" ? !state.memoryReady || state.memorySummarizing : !state.sessionNoteReady;
  }

  function noteReady(scope) {
    return scope === "global" ? state.globalNoteReady : scope === "memory" ? state.memoryReady : state.sessionNoteReady;
  }

  function rememberNote(scope, value) {
    const key = noteKey(scope);
    const saved = scope === "memory" ? state.memoryText : scope === "session" ? state.sessionAuthorNote : state.globalAuthorNote;
    const saving = state.noteRequests.get(key) === "save";
    const ready = noteReady(scope);
    if (!saving && ready && value === saved) state.noteDrafts.delete(key);
    else state.noteDrafts.set(key, { value, base: state.noteDrafts.get(key)?.base ?? saved });
    if (ready) showNoteConflict(scope === "memory" ? el.memorySummary : el.authorNoteInput, key, saved);
  }

  // 자동 요약이나 다른 창에서 새 글이 오면 초안 바로 아래에 둘 다 보여 줘요.
  function showNoteConflict(input, key, saved) {
    const draft = state.noteDrafts.get(key);
    const memory = input === el.memorySummary;
    const save = memory ? el.btnMemorySave : el.btnSaveAuthorNote;
    const id = input.id + "Latest";
    const previous = document.getElementById(id);
    const changed = draft && draft.base !== saved && draft.value !== saved;
    const text = saved || "저장된 글이 비어 있어요.";
    if (changed && previous?.dataset.key === key && previous.textContent === text) return;
    if (previous) previous.parentNode.remove();
    cancelConfirm(save);
    if (save && (previous || changed)) save.textContent = changed ? "내 초안 저장" : "저장";
    if (!changed) return;
    const box = document.createElement("div");
    box.className = "field msg-edit-other";
    const label = document.createElement("strong");
    label.id = id + "Label";
    label.textContent = memory ? "새로 저장된 기억" : "새로 저장된 메모";
    const latest = document.createElement("p");
    latest.id = id;
    latest.dataset.key = key;
    latest.tabIndex = 0;
    latest.setAttribute("aria-labelledby", label.id);
    latest.textContent = text;
    const use = document.createElement("button");
    use.type = "button";
    use.className = "btn btn-sm";
    use.id = input.id + "UseLatest";
    use.textContent = "내 초안 버리고 이 글 유지";
    guardDeleteButton(use, () => cancelConfirm(use));
    use.addEventListener("click", () => {
      if (!box.isConnected || !confirmTwice(use, "내 초안을 지울까요?")) return;
      state.noteDrafts.delete(key);
      showNote(input, key, saved, memory ? updateMemoryCount : updateAuthorNoteCount);
      input.focus();
    });
    box.append(label, latest, use);
    input.after(box);
  }

  function finishNoteSave(key, sentDraft, saved) {
    const draft = state.noteDrafts.get(key);
    if (!draft) return;
    if (draft === sentDraft || draft.value === saved) state.noteDrafts.delete(key);
    else draft.base = saved;
  }

  function showNote(input, key, saved, updateCount) {
    if (!input) return;
    const kept = state.noteDrafts.get(key);
    if (kept && !noteReady(key.split(":")[0])) {
      // 저장된 글이 오기 전의 빈칸과 견주면 모두 지운 초안을 잃어요.
      $(input.id + "Latest")?.parentNode.remove();
      if (input.value !== kept.value) input.value = kept.value;
      updateCount();
      return;
    }
    if (state.noteRequests.get(key) !== "save" && state.noteDrafts.get(key)?.value === saved) {
      state.noteDrafts.delete(key);
    }
    const next = state.noteDrafts.get(key)?.value ?? saved;
    if (input.value !== next) {
      input.value = next;
      updateCount();
    }
    showNoteConflict(input, key, saved);
  }

  function resetNoteActions() {
    resetAuthorNotePresetConfirm();
    cancelConfirm(el.btnClearAuthorNote);
    cancelConfirm(el.btnSaveAuthorNote);
  }

  function syncNoteRoom(data) {
    const room = state.activeSessionId || "";
    const changed = state.noteRoom !== room;
    if (changed) {
      resetNoteActions();
      resetMemoryClearConfirm();
      cancelConfirm(el.btnMemorySave);
      if (!state.noteRoom) {
        // 처음 방 이름을 받기 전에 타이핑을 시작한 경우예요.
        for (const scope of ["memory", "session"]) {
          const draft = state.noteDrafts.get(noteKey(scope));
          if (draft) {
            state.noteDrafts.delete(noteKey(scope));
            state.noteDrafts.set(`${scope}:${room}`, draft);
          }
        }
      }
      state.noteRoom = room;
      state.sessionNoteReady = false;
      state.memoryReady = false;
      state.memorySummarizing = false;
    }
    if (changed || (typeof data.session_author_note === "string" &&
        (data.session_author_note !== state.sessionAuthorNote || !state.sessionNoteReady))) {
      const note = data.session_author_note || "";
      if (note !== state.sessionAuthorNote) resetNoteActions();
      state.sessionAuthorNote = note;
      const autoPickScope = changed || !state.sessionNoteReady;
      state.sessionNoteReady = typeof data.session_author_note === "string";
      syncAuthorNoteUi({ autoPickScope });
    }
    if (changed || (data.memory_summary !== undefined && (data.memory_summary !== state.memoryText || !state.memoryReady))) {
      const summary = String(data.memory_summary || "");
      if (summary !== state.memoryText) resetMemoryClearConfirm();
      state.memoryText = summary;
      state.memoryReady = data.memory_summary !== undefined;
      showNote(el.memorySummary, noteKey("memory"), summary, updateMemoryCount);
      syncMemoryButtons();
    }
  }

  function syncAuthorNoteUi(opts = {}) {
    const autoPick = Boolean(opts && opts.autoPickScope);
    const hasSessionNote = String(state.sessionAuthorNote || "").trim().length > 0;
    if (autoPick) {
      state.authorNoteScope = !state.sessionNoteReady || hasSessionNote || state.noteDrafts.has(noteKey("session")) ? "session" : "global";
    }
    const isSession = state.authorNoteScope === "session";
    const blocked = noteBlocked();
    if (el.btnSaveAuthorNote) el.btnSaveAuthorNote.disabled = blocked;
    if (el.btnClearAuthorNote) el.btnClearAuthorNote.disabled = blocked;
    document.querySelectorAll("[data-note-preset]").forEach(btn => { btn.disabled = blocked; });
    if (el.btnNoteScopeSession) {
      el.btnNoteScopeSession.classList.toggle("is-active", isSession);
      el.btnNoteScopeSession.setAttribute("aria-pressed", isSession ? "true" : "false");
    }
    if (el.btnNoteScopeGlobal) {
      el.btnNoteScopeGlobal.classList.toggle("is-active", !isSession);
      el.btnNoteScopeGlobal.setAttribute("aria-pressed", !isSession ? "true" : "false");
    }
    if (el.authorNoteScopeBadge) {
      el.authorNoteScopeBadge.hidden = !hasSessionNote;
    }
    if (!opts.skipInput) showNote(el.authorNoteInput, noteKey(), isSession ? state.sessionAuthorNote : state.globalAuthorNote, updateAuthorNoteCount);
  }

  function setAuthorNoteScope(scope) {
    const next = scope === "session" ? "session" : "global";
    if (state.authorNoteScope === next) return;
    resetNoteActions();
    state.authorNoteScope = next;
    syncAuthorNoteUi();
  }

  async function saveAuthorNote(explicitValue) {
    if (!el.authorNoteInput || noteBlocked()) return false;
    if (explicitValue === undefined && $("authorNoteInputLatest") && !confirmTwice(el.btnSaveAuthorNote, "내 글로 덮을까요?")) return false;
    const room = state.noteRoom;
    const key = noteKey();
    const draft = state.noteDrafts.get(key);
    state.noteRequests.set(key, "save");
    resetNoteActions();
    syncAuthorNoteUi({ skipInput: true });
    const sentValue = String(el.authorNoteInput.value || "");
    const raw = explicitValue !== undefined ? String(explicitValue) : sentValue;
    const authorNote = raw.trim().slice(0, AUTHOR_NOTE_MAX);
    const scope = state.authorNoteScope === "session" ? "session" : "global";
    const before = scope === "session" ? state.sessionAuthorNote : state.globalAuthorNote;
    try {
      const body = { author_note: authorNote };
      if (scope === "session") body.id = room;
      const updated = await apiFetch(scope === "session" ? "/api/sessions/author-note" : "/api/config", { method: "POST", body });
      if (!updated || updated.ok === false) throw new Error(updated?.error || "작가 노트를 저장하지 못했어요.");
      if (scope === "session" && updated.id && updated.id !== room) throw new Error("대화방이 바뀌었어요.");
      const saved = String(updated.author_note ?? authorNote);
      // 저장을 누르고 더 쓴 문장은 다음 초안으로 남겨요.
      finishNoteSave(key, draft, saved);
      if (scope === "session") {
        if (room !== state.noteRoom) return true;
        if (state.sessionAuthorNote === before) state.sessionAuthorNote = saved;
      } else {
        state.globalNoteRevision += 1;
        if (state.globalAuthorNote === before) state.globalAuthorNote = saved;
      }
      syncAuthorNoteUi();
      showToast(
        explicitValue === ""
          ? (scope === "session" ? "이 대화방 작가 노트를 비웠어요." : "작가 노트를 비웠어요.")
          : (scope === "session" ? "이 대화방 작가 노트를 저장했어요." : "작가 노트를 저장했어요."),
        "ok"
      );
      return true;
    } catch (err) {
      showToast(`작가 노트 저장 실패: ${formatError(err)}`, "err");
      return false;
    } finally {
      state.noteRequests.delete(key);
      syncAuthorNoteUi({ skipInput: true });
    }
  }

  /* ---------- Speaker Avatars ---------- */

  function getUserDisplayLabel() {
    const typed = el.personaName ? el.personaName.value.trim() : "";
    return typed || "나";
  }

  function findAvatarKey(speaker) {
    const map = state.speakerAvatars;
    if (!map || typeof map !== "object") return "";
    const raw = String(speaker || "").trim();
    if (!raw) return "";
    if (typeof map[raw] === "string" && map[raw].trim()) return raw;
    const norm = normalizeSpeakerName(raw);
    if (!norm) return "";
    if (typeof map[norm] === "string" && map[norm].trim()) return norm;
    for (const k of Object.keys(map)) {
      if (typeof map[k] === "string" && map[k].trim() && normalizeSpeakerName(k) === norm) return k;
    }
    return "";
  }

  function hasSpeakerAvatar(speaker) {
    return Boolean(findAvatarKey(speaker));
  }

  function getAvatarUrl(speaker) {
    const key = findAvatarKey(speaker);
    if (!key) return "";
    const file = String(state.speakerAvatars[key]).trim();
    const suffix = state.avatarVersion > 0 ? `?v=${state.avatarVersion}` : "";
    return `/api/avatars/${encodeURIComponent(file)}${suffix}`;
  }

  function renderAvatarContent(node, speaker, displayLabel) {
    if (!node) return;
    const label = String(displayLabel || (speaker === SELF_AVATAR_KEY ? getUserDisplayLabel() : speaker) || "AI");
    clearChildren(node);
    const url = getAvatarUrl(speaker);
    if (!url) {
      node.classList.remove("has-avatar-img");
      node.textContent = pickInitial(label);
      return;
    }
    const img = document.createElement("img");
    img.className = "avatar-img";
    img.src = url;
    img.alt = `${label} 프로필 사진`;
    img.decoding = "async";
    img.loading = "lazy";
    img.addEventListener("error", () => {
      if (img.parentNode !== node) return;
      clearChildren(node);
      node.classList.remove("has-avatar-img");
      node.textContent = pickInitial(label);
    });
    node.classList.add("has-avatar-img");
    node.appendChild(img);
  }

  function collectAvatarSpeakers() {
    const out = [];
    const seen = new Set();
    const add = (key, label, initialLabel) => {
      const clean = key === SELF_AVATAR_KEY ? SELF_AVATAR_KEY : normalizeSpeakerName(key);
      if (!clean || seen.has(clean)) return;
      seen.add(clean);
      out.push({ key: clean, label: label || clean, initialLabel: initialLabel || label || clean });
    };

    const userLabel = getUserDisplayLabel();
    add(SELF_AVATAR_KEY, "나 (페르소나)", userLabel);

    const selectedSet = new Set(Array.isArray(state.selectedEntries) ? state.selectedEntries.map(String) : []);
    if (Array.isArray(state.cardEntries)) {
      state.cardEntries.forEach((entry, idx) => {
        if (!entry || !isCharacterEntry(entry)) return;
        if (!selectedSet.has(getEntryId(entry, idx))) return;
        const name = getEntrySpeakerName(entry);
        if (name) add(name, name, name);
      });
    }

    if (Array.isArray(state.speakers)) {
      for (const sp of state.speakers) {
        const clean = normalizeSpeakerName(sp);
        if (clean) add(clean, clean, clean);
      }
    }

    if (state.speakerAvatars && typeof state.speakerAvatars === "object") {
      for (const key of Object.keys(state.speakerAvatars)) {
        if (key !== SELF_AVATAR_KEY && hasSpeakerAvatar(key)) {
          const clean = normalizeSpeakerName(key);
          if (clean) add(clean, clean, clean);
        }
      }
    }

    if (state.speakerColors && typeof state.speakerColors === "object") {
      for (const key of Object.keys(state.speakerColors)) {
        if (key !== SELF_AVATAR_KEY && normalizeHexColor(state.speakerColors[key])) {
          const clean = normalizeSpeakerName(key);
          if (clean) add(clean, clean, clean);
        }
      }
    }
    return out;
  }

  async function setSpeakerColor(speaker, rawColor) {
    const norm = normalizeSpeakerName(speaker);
    const color = normalizeHexColor(rawColor);
    if (!norm || norm === SELF_AVATAR_KEY || !color) return false;
    try {
      const res = await apiFetch("/api/colors/set", {
        method: "POST",
        body: { speaker: norm, color },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "이름표 색상을 저장하지 못했어요.");
      }
      if (res.speaker_colors && typeof res.speaker_colors === "object" && !Array.isArray(res.speaker_colors)) {
        syncSpeakerColors(res.speaker_colors);
      } else {
        state.speakerColors = { ...state.speakerColors, [norm]: color };
        refreshAllSpeakerColors();
        renderAvatarPanel();
      }
      showToast(`이름표 색상을 저장했어요: ${norm}`, "ok");
      return true;
    } catch (err) {
      showToast(`이름표 색상 저장 실패: ${formatError(err)}`, "err");
      renderAvatarPanel();
      return false;
    }
  }

  async function deleteSpeakerColor(speaker) {
    const norm = normalizeSpeakerName(speaker);
    if (!norm || norm === SELF_AVATAR_KEY || !findSpeakerColorKey(norm)) return false;
    const keysToDelete = [];
    if (state.speakerColors && typeof state.speakerColors === "object") {
      for (const k of Object.keys(state.speakerColors)) {
        if ((k === speaker || normalizeSpeakerName(k) === norm) && normalizeHexColor(state.speakerColors[k])) {
          keysToDelete.push(k);
        }
      }
    }
    try {
      for (const key of keysToDelete) {
        const res = await apiFetch("/api/colors/delete", {
          method: "POST",
          body: { speaker: key },
        });
        if (!res || typeof res !== "object" || res.ok === false) {
          throw new Error((res && res.error) || "이름표 색상을 초기화하지 못했어요.");
        }
        if (res.speaker_colors && typeof res.speaker_colors === "object" && !Array.isArray(res.speaker_colors)) {
          const nextMap = {};
          for (const k of Object.keys(res.speaker_colors)) {
            const hex = normalizeHexColor(res.speaker_colors[k]);
            if (hex) nextMap[k] = hex;
          }
          state.speakerColors = nextMap;
        } else {
          delete state.speakerColors[key];
        }
      }
      refreshAllSpeakerColors();
      renderAvatarPanel({ force: true });
      showToast(`이름표 색상을 기본값으로 되돌렸어요: ${norm}`, "ok");
      return true;
    } catch (err) {
      showToast(`이름표 색상 초기화 실패: ${formatError(err)}`, "err");
      renderAvatarPanel({ force: true });
      return false;
    }
  }

  function renderAvatarPanel(opts = {}) {
    if (!el.avatarList) {
      renderTtsVoiceMap();
      return;
    }
    const list = collectAvatarSpeakers();
    const sig = JSON.stringify({
      uploading: state.avatarUploading,
      light: isLightTheme(state.theme),
      ver: state.avatarVersion,
      colors: serializeStringMap(state.speakerColors),
      items: list.map((it) => [it.key, it.label, it.initialLabel, getAvatarUrl(it.key), findSpeakerColor(it.key)]),
    });
    if (!opts.force && sig === state.avatarListSig) {
      state.pendingAvatarListRender = false;
      renderTtsVoiceMap();
      return;
    }
    if (!opts.force && isFocusInside(el.avatarList)) {
      state.pendingAvatarListRender = true;
      renderTtsVoiceMap();
      return;
    }
    const prevScroll = Number(el.avatarList.scrollTop) || 0;
    clearChildren(el.avatarList);
    const frag = document.createDocumentFragment();

    for (const item of list) {
      const row = document.createElement("div");
      row.className = "avatar-row";
      const isUser = item.key === SELF_AVATAR_KEY;
      const hasImg = hasSpeakerAvatar(item.key);

      const thumb = document.createElement("span");
      thumb.className = isUser ? "avatar-thumb is-user" : "avatar-thumb";
      thumb.dataset.avatarSpeaker = item.key;
      if (!isUser) applySpeakerColorVars(thumb, item.key, "");
      renderAvatarContent(thumb, item.key, item.initialLabel);

      const nameSpan = document.createElement("span");
      nameSpan.className = "avatar-name";
      nameSpan.textContent = item.label;
      nameSpan.title = item.label;

      const actions = document.createElement("div");
      actions.className = "avatar-row-actions";

      if (!isUser) {
        const customColor = findSpeakerColor(item.key);
        const colorInput = document.createElement("input");
        colorInput.type = "color";
        colorInput.className = customColor ? "speaker-color-input is-custom" : "speaker-color-input";
        colorInput.value = customColor || cssColorToHex(pickSpeakerTheme(item.key).color);
        colorInput.setAttribute("aria-label", `${item.label} 이름표 색상`);
        colorInput.title = customColor ? `이름표 색상 (${customColor})` : "이름표 색상";
        applySpeakerColorVars(colorInput, item.key);

        const btnResetColor = document.createElement("button");
        btnResetColor.type = "button";
        btnResetColor.className = "btn btn-xs speaker-color-reset";
        btnResetColor.textContent = "기본";
        btnResetColor.title = "이름표 색상 초기화";
        btnResetColor.setAttribute("aria-label", `${item.label} 이름표 색상 초기화`);
        btnResetColor.disabled = !customColor;

        colorInput.addEventListener("change", async () => {
          const ok = await setSpeakerColor(item.key, colorInput.value);
          if (ok) {
            const saved = findSpeakerColor(item.key);
            colorInput.classList.toggle("is-custom", Boolean(saved));
            applySpeakerColorVars(colorInput, item.key);
            colorInput.title = saved ? `이름표 색상 (${saved})` : "이름표 색상";
            btnResetColor.disabled = !saved;
          } else {
            colorInput.value = findSpeakerColor(item.key) || cssColorToHex(pickSpeakerTheme(item.key).color);
          }
        });
        btnResetColor.addEventListener("click", async () => {
          btnResetColor.disabled = true;
          const ok = await deleteSpeakerColor(item.key);
          if (!ok && findSpeakerColor(item.key)) btnResetColor.disabled = false;
        });

        actions.appendChild(colorInput);
        actions.appendChild(btnResetColor);
      }

      const btnPick = document.createElement("button");
      btnPick.type = "button";
      btnPick.className = "btn btn-xs";
      btnPick.textContent = "사진";
      btnPick.disabled = state.avatarUploading;
      btnPick.addEventListener("click", () => openAvatarPicker(item.key));

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn btn-xs btn-danger";
      btnDel.textContent = "지우기";
      btnDel.disabled = !hasImg || state.avatarUploading;
      btnDel.addEventListener("click", () => deleteAvatar(item.key));

      actions.appendChild(btnPick);
      actions.appendChild(btnDel);

      row.appendChild(thumb);
      row.appendChild(nameSpan);
      row.appendChild(actions);
      frag.appendChild(row);
    }

    el.avatarList.appendChild(frag);
    el.avatarList.scrollTop = prevScroll;
    state.avatarListSig = sig;
    state.pendingAvatarListRender = false;
    renderTtsVoiceMap();
  }

  function refreshAllAvatars(targetSpeaker = "", opts = {}) {
    if (el.chatList) {
      const userLabel = getUserDisplayLabel();
      const targetNorm = targetSpeaker ? normalizeSpeakerName(targetSpeaker) : "";
      el.chatList.querySelectorAll(".msg-avatar").forEach((btn) => {
        const sp = btn.dataset.avatarSpeaker || "";
        if (!sp) return;
        if (targetNorm && normalizeSpeakerName(sp) !== targetNorm) return;
        const label = sp === SELF_AVATAR_KEY ? (btn.dataset.avatarLabel || userLabel) : (btn.dataset.avatarLabel || normalizeSpeakerName(sp) || sp);
        renderAvatarContent(btn, sp, sp === SELF_AVATAR_KEY ? userLabel : label);
      });
    }
    renderAvatarPanel(opts);
  }

  function normalizeAvatarSpeaker(raw) {
    const clean = String(raw || "").trim();
    if (!clean) return "";
    if (clean === SELF_AVATAR_KEY || clean === "나") return SELF_AVATAR_KEY;
    const norm = normalizeSpeakerName(clean);
    if (norm === "나") return SELF_AVATAR_KEY;
    const persona = el.personaName ? el.personaName.value.trim() : "";
    if (persona && (clean === persona || norm === persona)) return SELF_AVATAR_KEY;
    return norm || clean;
  }

  function openAvatarPicker(speaker) {
    if (state.avatarUploading || !el.avatarFileInput) return;
    const clean = normalizeAvatarSpeaker(speaker);
    if (!clean) {
      showToast("화자 이름을 먼저 입력하세요.", "warn");
      if (el.avatarSpeakerInput) el.avatarSpeakerInput.focus();
      return;
    }
    state.pendingAvatarSpeaker = clean;
    el.avatarFileInput.value = "";
    el.avatarFileInput.click();
  }

  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("이미지 파일을 읽을 수 없어요."));
      reader.readAsDataURL(file);
    });
  }

  async function uploadAvatarFile(speaker, file) {
    const target = normalizeAvatarSpeaker(speaker);
    if (!target || !file || state.avatarUploading) return;
    state.avatarUploading = true;
    renderAvatarPanel();
    try {
      const dataUrl = await readFileAsDataUrl(file);
      const res = await apiFetch("/api/avatars/upload", {
        method: "POST",
        body: {
          speaker: target,
          data_base64: dataUrl,
        },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "프로필 사진을 올리지 못했어요.");
      }
      if (res.speaker_avatars && typeof res.speaker_avatars === "object" && !Array.isArray(res.speaker_avatars)) {
        state.speakerAvatars = { ...res.speaker_avatars };
      } else if (typeof res.url === "string" && res.url.includes("/")) {
        state.speakerAvatars[target] = decodeURIComponent(res.url.split("/").pop().split("?")[0]);
      }
      state.avatarVersion += 1;
      if (el.avatarSpeakerInput && normalizeAvatarSpeaker(el.avatarSpeakerInput.value) === target) {
        el.avatarSpeakerInput.value = "";
      }
      const label = target === SELF_AVATAR_KEY ? "나 (페르소나)" : target;
      showToast(`프로필 사진을 저장했어요: ${label}`, "ok");
    } catch (err) {
      showToast(`프로필 사진 업로드 실패: ${formatError(err)}`, "err");
    } finally {
      state.avatarUploading = false;
      state.pendingAvatarSpeaker = "";
      if (el.avatarFileInput) el.avatarFileInput.value = "";
      refreshAllAvatars(target, { force: true });
    }
  }

  async function deleteAvatar(speaker) {
    if (!speaker || state.avatarUploading || !hasSpeakerAvatar(speaker)) return;
    const norm = normalizeAvatarSpeaker(speaker);
    const keysToDelete = [];
    if (state.speakerAvatars && typeof state.speakerAvatars === "object") {
      for (const k of Object.keys(state.speakerAvatars)) {
        if ((k === speaker || normalizeAvatarSpeaker(k) === norm) && typeof state.speakerAvatars[k] === "string" && state.speakerAvatars[k].trim()) {
          keysToDelete.push(k);
        }
      }
    }
    if (keysToDelete.length === 0) keysToDelete.push(norm || speaker);
    state.avatarUploading = true;
    renderAvatarPanel({ force: true });
    try {
      for (const key of keysToDelete) {
        const res = await apiFetch("/api/avatars/delete", {
          method: "POST",
          body: { speaker: key },
        });
        if (!res || typeof res !== "object" || res.ok === false) {
          throw new Error((res && res.error) || "프로필 사진을 지우지 못했어요.");
        }
        if (res.speaker_avatars && typeof res.speaker_avatars === "object" && !Array.isArray(res.speaker_avatars)) {
          state.speakerAvatars = { ...res.speaker_avatars };
        } else {
          delete state.speakerAvatars[key];
        }
      }
      showToast("프로필 사진을 지웠어요.", "ok");
    } catch (err) {
      showToast(`프로필 사진 삭제 실패: ${formatError(err)}`, "err");
    } finally {
      state.avatarUploading = false;
      refreshAllAvatars(norm || speaker, { force: true });
    }
  }

  /* ---------- Custom Stickers ---------- */

  function findStickerById(id) {
    if (!id || !Array.isArray(state.stickers)) return null;
    for (const st of state.stickers) {
      if (st && st.id === id) return st;
    }
    return null;
  }

  function getStickerUrl(filename) {
    const clean = String(filename || "").trim();
    if (!clean) return "";
    return `/api/stickers/${encodeURIComponent(clean)}`;
  }

  function isEditingSticker() {
    const ae = document.activeElement;
    return ae && (ae === el.stickerEditName || ae === el.stickerEditSpeaker || ae === el.stickerEditHint);
  }

  function resetStickerDeleteConfirm() {
    if (state.stickerDeleteConfirmTimer) {
      window.clearTimeout(state.stickerDeleteConfirmTimer);
      state.stickerDeleteConfirmTimer = null;
    }
    state.stickerDeleteConfirmId = "";
    if (el.btnStickerDelete) {
      el.btnStickerDelete.textContent = "삭제";
      el.btnStickerDelete.classList.remove("is-confirming");
    }
  }

  function createStickerTile(st, onClick, isSelected = false) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sticker-tile";
    btn.dataset.stickerId = String(st.id || "");
    btn.title = st.speaker ? `${st.name || st.id} (${st.speaker})` : String(st.name || st.id || "");
    if (isSelected !== null) btn.setAttribute("aria-pressed", isSelected ? "true" : "false");

    const img = document.createElement("img");
    img.className = "sticker-thumb";
    img.src = getStickerUrl(st.filename);
    img.alt = String(st.name || "스티커");
    img.decoding = "async";
    img.loading = "lazy";

    const label = document.createElement("span");
    label.className = "sticker-tile-name";
    label.textContent = String(st.name || st.id || "");

    btn.appendChild(img);
    btn.appendChild(label);
    btn.addEventListener("click", onClick);
    return btn;
  }

  function syncStickerEditor(opts = {}) {
    if (!el.stickerEditor) return;
    const selected = findStickerById(state.selectedStickerId);
    if (!selected) {
      state.selectedStickerId = "";
      el.stickerEditor.hidden = true;
      resetStickerDeleteConfirm();
      return;
    }
    el.stickerEditor.hidden = false;
    if (opts.syncEditor || !isEditingSticker()) {
      el.stickerEditName.value = String(selected.name || "");
      el.stickerEditSpeaker.value = String(selected.speaker || "");
      el.stickerEditHint.value = String(selected.hint || "");
    }
    if (state.stickerDeleteConfirmId !== selected.id) {
      resetStickerDeleteConfirm();
    }
    el.btnStickerSave.disabled = state.stickerBusy;
    el.btnStickerDelete.disabled = state.stickerBusy;
  }

  function renderStickerPanel(opts = {}) {
    if (!el.stickerGrid || !el.stickerStatus) return;
    const list = Array.isArray(state.stickers) ? state.stickers : [];
    if (!state.stickerUploading) {
      el.stickerStatus.textContent = `총 ${list.length.toLocaleString("ko-KR")}개 스티커`;
    }
    clearChildren(el.stickerGrid);
    el.stickerGrid.hidden = list.length === 0;
    if (list.length > 0) {
      const frag = document.createDocumentFragment();
      for (const st of list) {
        if (!st || !st.id) continue;
        const selected = st.id === state.selectedStickerId;
        frag.appendChild(
          createStickerTile(
            st,
            () => {
              state.selectedStickerId = state.selectedStickerId === st.id ? "" : st.id;
              resetStickerDeleteConfirm();
              renderStickerPanel({ syncEditor: true });
            },
            selected
          )
        );
      }
      el.stickerGrid.appendChild(frag);
    }
    syncStickerEditor(opts);
  }

  function closeStickerPopover() {
    if (el.stickerPopover) el.stickerPopover.hidden = true;
    if (el.btnStickerPicker) el.btnStickerPicker.setAttribute("aria-expanded", "false");
  }

  function renderStickerPopover() {
    if (!el.stickerPopover || !el.stickerPopoverEmpty || !el.stickerPopoverBody || !el.stickerPopoverGrid) return;
    const list = Array.isArray(state.stickers) ? state.stickers : [];
    if (list.length === 0) {
      el.stickerPopoverEmpty.hidden = false;
      el.stickerPopoverBody.hidden = true;
      clearChildren(el.stickerPopoverGrid);
      return;
    }
    el.stickerPopoverEmpty.hidden = true;
    el.stickerPopoverBody.hidden = false;

    const showFilter = list.length >= STICKER_FILTER_MIN_COUNT;
    el.stickerPickerFilter.hidden = !showFilter;
    if (!showFilter) el.stickerPickerFilter.value = "";
    const query = showFilter ? el.stickerPickerFilter.value.trim().toLowerCase() : "";
    const filtered = query
      ? list.filter((st) => {
          const hay = `${st.name || ""} ${st.speaker || ""} ${st.hint || ""}`.toLowerCase();
          return hay.includes(query);
        })
      : list;

    clearChildren(el.stickerPopoverGrid);
    if (filtered.length === 0) {
      const empty = document.createElement("span");
      empty.className = "hint";
      empty.style.gridColumn = "1 / -1";
      empty.style.textAlign = "center";
      empty.style.padding = "8px 0";
      empty.textContent = "일치하는 스티커가 없어요.";
      el.stickerPopoverGrid.appendChild(empty);
      return;
    }
    const frag = document.createDocumentFragment();
    for (const st of filtered) {
      if (!st || !st.id) continue;
      frag.appendChild(
        createStickerTile(
          st,
          () => {
            closeStickerPopover();
            sendSticker(st.id);
          },
          null
        )
      );
    }
    el.stickerPopoverGrid.appendChild(frag);
  }

  function toggleStickerPopover() {
    if (!el.stickerPopover || !el.btnStickerPicker) return;
    const willOpen = el.stickerPopover.hidden;
    if (!willOpen) {
      closeStickerPopover();
      return;
    }
    if (el.stickerPickerFilter) el.stickerPickerFilter.value = "";
    renderStickerPopover();
    el.stickerPopover.hidden = false;
    el.btnStickerPicker.setAttribute("aria-expanded", "true");
    if (el.stickerPickerFilter && !el.stickerPickerFilter.hidden) {
      el.stickerPickerFilter.focus();
    }
  }

  async function uploadStickerFiles(fileList) {
    if (state.stickerUploading) return;
    const rawFiles = Array.from(fileList || []);
    const files = rawFiles.filter((f) => f && (STICKER_EXT_RE.test(f.name || "") || String(f.type || "").startsWith("image/")));
    if (files.length === 0) {
      if (rawFiles.length > 0) showToast("PNG, JPG, WebP, GIF 이미지만 올릴 수 있어요.", "warn");
      return;
    }

    const total = files.length;
    let done = 0;
    let addedCount = 0;
    let errorCount = 0;
    let firstError = "";
    state.stickerUploading = true;
    el.stickerStatus.textContent = `올리는 중... 0 / ${total}`;

    try {
      for (let i = 0; i < total; i += STICKER_BATCH_SIZE) {
        const batch = files.slice(i, i + STICKER_BATCH_SIZE);
        const items = [];
        for (const file of batch) {
          try {
            const dataUrl = await readFileAsDataUrl(file);
            const baseName = String(file.name || "스티커").replace(/\.[^.]+$/, "").trim().slice(0, 32) || "스티커";
            items.push({ name: baseName, speaker: "", hint: "", data_base64: dataUrl });
          } catch (err) {
            errorCount += 1;
            if (!firstError) firstError = formatError(err);
          }
        }
        if (items.length > 0) {
          try {
            const res = await apiFetch("/api/stickers/upload", {
              method: "POST",
              body: { items },
            });
            if (!res || typeof res !== "object" || res.ok === false) {
              errorCount += items.length;
              if (!firstError) firstError = String((res && res.error) || "업로드에 실패했어요.");
            } else {
              addedCount += Array.isArray(res.added) ? res.added.length : items.length;
              if (Array.isArray(res.errors) && res.errors.length > 0) {
                errorCount += res.errors.length;
                if (!firstError) {
                  const e0 = res.errors[0];
                  firstError = typeof e0 === "string"
                    ? e0
                    : String((e0 && (e0.error || e0.message)) || "업로드에 실패했어요.");
                }
              }
              if (Array.isArray(res.stickers)) state.stickers = res.stickers;
            }
          } catch (err) {
            errorCount += items.length;
            if (!firstError) firstError = formatError(err);
          }
        }
        done += batch.length;
        el.stickerStatus.textContent = `올리는 중... ${done} / ${total}`;
        renderStickerPanel();
        renderStickerPopover();
      }
    } finally {
      state.stickerUploading = false;
      if (el.stickerFileInput) el.stickerFileInput.value = "";
      renderStickerPanel();
      renderStickerPopover();
      refreshAllMessageStickers();
    }

    if (errorCount === 0) {
      showToast(`스티커 ${addedCount}개를 올렸어요.`, "ok");
    } else if (addedCount > 0) {
      showToast(`스티커 ${addedCount}개 등록, ${errorCount}개 실패했어요.${firstError ? ` (${firstError})` : ""}`, "warn");
    } else {
      showToast(`스티커 업로드 실패: ${firstError || "다시 시도해 주세요."}`, "err");
    }
  }

  async function saveStickerMeta() {
    if (state.stickerBusy || !state.selectedStickerId) return;
    const name = el.stickerEditName.value.trim().slice(0, 32);
    if (!name) {
      showToast("스티커 이름을 입력하세요.", "warn");
      el.stickerEditName.focus();
      return;
    }
    const speaker = el.stickerEditSpeaker.value.trim().slice(0, 40);
    const hint = el.stickerEditHint.value.trim().slice(0, 80);
    resetStickerDeleteConfirm();
    state.stickerBusy = true;
    syncStickerEditor();
    try {
      const res = await apiFetch("/api/stickers/update", {
        method: "POST",
        body: { id: state.selectedStickerId, name, speaker, hint },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "스티커 정보를 저장하지 못했어요.");
      }
      if (Array.isArray(res.stickers)) state.stickers = res.stickers;
      renderStickerPanel({ syncEditor: true });
      renderStickerPopover();
      refreshAllMessageStickers();
      showToast("스티커 정보를 저장했어요.", "ok");
    } catch (err) {
      showToast(`스티커 저장 실패: ${formatError(err)}`, "err");
    } finally {
      state.stickerBusy = false;
      syncStickerEditor();
    }
  }

  async function deleteSticker() {
    if (state.stickerBusy || !state.selectedStickerId) return;
    const id = state.selectedStickerId;
    if (state.stickerDeleteConfirmId !== id) {
      resetStickerDeleteConfirm();
      state.stickerDeleteConfirmId = id;
      el.btnStickerDelete.textContent = "삭제 확인";
      el.btnStickerDelete.classList.add("is-confirming");
      showToast("삭제하려면 2초 안에 한 번 더 누르세요.", "warn");
      state.stickerDeleteConfirmTimer = window.setTimeout(resetStickerDeleteConfirm, STICKER_DELETE_CONFIRM_MS);
      return;
    }
    resetStickerDeleteConfirm();
    state.stickerBusy = true;
    syncStickerEditor();
    try {
      const res = await apiFetch("/api/stickers/delete", {
        method: "POST",
        body: { id },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "스티커를 지우지 못했어요.");
      }
      state.selectedStickerId = "";
      if (Array.isArray(res.stickers)) state.stickers = res.stickers;
      else state.stickers = state.stickers.filter((st) => st && st.id !== id);
      renderStickerPanel({ syncEditor: true });
      renderStickerPopover();
      refreshAllMessageStickers();
      showToast("스티커를 지웠어요.", "ok");
    } catch (err) {
      showToast(`스티커 삭제 실패: ${formatError(err)}`, "err");
    } finally {
      state.stickerBusy = false;
      syncStickerEditor();
    }
  }

  function parseMessageStickers(rawText) {
    const src = String(rawText || "");
    const stickerIds = [];
    const textParts = [];
    let lastIdx = 0;
    STICKER_TOKEN_RE.lastIndex = 0;
    let m;
    while ((m = STICKER_TOKEN_RE.exec(src)) !== null) {
      if (m.index > lastIdx) textParts.push(src.slice(lastIdx, m.index));
      stickerIds.push(m[1]);
      lastIdx = m.index + m[0].length;
    }
    if (lastIdx < src.length) textParts.push(src.slice(lastIdx));
    const cleanText = textParts.join("").replace(/[ \t]{2,}/g, " ").trim();
    return { cleanText, stickerIds };
  }

  function createMissingStickerBadge() {
    const badge = document.createElement("span");
    badge.className = "msg-sticker-missing";
    badge.textContent = "[스티커]";
    return badge;
  }

  function buildMessageStickerNode(id, extraClass) {
    const st = findStickerById(id);
    if (!st || !st.filename) return createMissingStickerBadge();
    const img = document.createElement("img");
    img.className = extraClass ? `msg-sticker-img ${extraClass}` : "msg-sticker-img";
    img.src = getStickerUrl(st.filename);
    img.alt = String(st.name || "스티커");
    img.title = String(st.name || "스티커");
    img.decoding = "async";
    img.loading = "lazy";
    img.addEventListener("load", () => {
      if (state.autoFollow) scrollToBottom(false);
    }, { once: true });
    img.addEventListener("error", () => {
      if (!img.parentNode) return;
      const parent = img.parentNode;
      const badge = createMissingStickerBadge();
      if (typeof parent.replaceChild === "function") parent.replaceChild(badge, img);
      else {
        parent.removeChild(img);
        parent.appendChild(badge);
      }
    });
    return img;
  }

  function renderMessageContent(body, bubble, rawText) {
    const src = String(rawText || "");
    body.dataset.rawText = src;
    const oldRows = Array.from(body.children).filter((c) => c.classList && c.classList.contains("msg-stickers"));
    for (const old of oldRows) body.removeChild(old);

    bubble.classList.remove("msg-sticker-only");
    clearChildren(bubble);

    const { cleanText, stickerIds } = parseMessageStickers(src);
    if (stickerIds.length === 0) {
      bubble.textContent = src;
      return;
    }

    const hasValid = stickerIds.some((id) => {
      const st = findStickerById(id);
      return Boolean(st && st.filename);
    });

    if (cleanText === "" && hasValid) {
      bubble.classList.add("msg-sticker-only");
      for (const id of stickerIds) {
        bubble.appendChild(buildMessageStickerNode(id, "is-solo"));
      }
      return;
    }

    if (cleanText === "") {
      stickerIds.forEach((id, idx) => {
        if (idx > 0) bubble.appendChild(document.createTextNode(" "));
        bubble.appendChild(buildMessageStickerNode(id, ""));
      });
      return;
    }

    bubble.textContent = cleanText;
    const stickerRow = document.createElement("div");
    stickerRow.className = "msg-stickers";
    for (const id of stickerIds) {
      stickerRow.appendChild(buildMessageStickerNode(id, "is-attached"));
    }
    body.appendChild(stickerRow);
  }

  function refreshAllMessageStickers() {
    if (!el.chatList) return;
    el.chatList.querySelectorAll(".msg-body").forEach((body) => {
      const raw = body.dataset.rawText || "";
      if (!raw.includes("[sticker:")) return;
      const bubble = Array.from(body.children).find((c) => c.classList && c.classList.contains("msg-bubble"));
      if (bubble) renderMessageContent(body, bubble, raw);
    });
  }

  /* ---------- TTS (Multi-provider & FIFO Queue) ---------- */

  function clampTtsSpeed(raw) {
    const n = Number(raw);
    if (!Number.isFinite(n)) return 1.0;
    return Math.max(0.5, Math.min(2.0, Math.round(n * 100) / 100));
  }

  function clampUnit(raw, fallback) {
    const n = Number(raw);
    if (!Number.isFinite(n)) return fallback;
    return Math.max(0, Math.min(1, Math.round(n * 100) / 100));
  }

  function isSafeHttpsUrl(raw) {
    return typeof raw === "string" && /^https:\/\//i.test(raw.trim());
  }

  function stripForTts(raw) {
    return String(raw || "")
      .replace(/\[sticker:st_[a-zA-Z0-9_-]{4,24}\]/g, " ")
      .replace(/\p{Extended_Pictographic}/gu, " ")
      .replace(/[\uFE0E\uFE0F\u200D]/g, "")
      .replace(/\([^)]*\)/g, " ")
      .replace(/（[^）]*）/g, " ")
      .replace(/[*`#]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function mapBcp47(lang) {
    if (lang === "ja") return "ja-JP";
    if (lang === "ko") return "ko-KR";
    if (lang === "en") return "en-US";
    return "";
  }

  function getActiveTtsVoices() {
    const list = state.ttsVoicesByProvider[state.ttsProvider];
    return Array.isArray(list) ? list : [];
  }

  function updateTtsSecretHints() {
    if (el.elevenKeyStatus) {
      if (state.hasElevenKey) {
        el.elevenKeyStatus.className = "hint mono is-ok";
        el.elevenKeyStatus.textContent = state.elevenKeyHint ? `저장됨 (${state.elevenKeyHint})` : "저장됨";
      } else {
        el.elevenKeyStatus.className = "hint mono";
        el.elevenKeyStatus.textContent = "등록된 키 없음";
      }
    }
    if (el.elevenKeyStatus) el.elevenKeyStatus.hidden = fromVault("elevenlabs");
    if (el.elevenApiKey) {
      el.elevenApiKey.placeholder = secretPlaceholder("elevenlabs", state.hasElevenKey, state.elevenKeyHint, "키를 입력하세요");
    }
    if (el.openaiTtsApiKey) {
      el.openaiTtsApiKey.placeholder = secretPlaceholder("openai_tts", state.hasOpenaiTtsKey, state.openaiTtsKeyHint, "키를 입력하세요");
    }
  }

  function syncTtsSpeedClampHint() {
    if (!el.ttsSpeedClampHint) return;
    el.ttsSpeedClampHint.hidden = !(state.ttsProvider === "elevenlabs" && state.ttsSpeed > 1.2);
  }

  function getDefaultEffectiveTtsSpeed(provider, desiredSpeed) {
    const s = clampTtsSpeed(desiredSpeed);
    if (provider === "elevenlabs") return Math.max(0.7, Math.min(1.2, s));
    return s;
  }

  function computeAudioPlaybackRate(provider, desiredSpeed, effectiveSpeed) {
    const want = clampTtsSpeed(desiredSpeed);
    const effRaw = Number(effectiveSpeed);
    const eff = Number.isFinite(effRaw) && effRaw > 0 ? effRaw : getDefaultEffectiveTtsSpeed(provider, want);
    const ratio = want / eff;
    if (!Number.isFinite(ratio)) return 1.0;
    const clamped = Math.max(0.5, Math.min(2.0, Math.round(ratio * 1000) / 1000));
    return Math.abs(clamped - 1.0) < 0.005 ? 1.0 : clamped;
  }

  function syncTtsRangeLabels() {
    if (el.ttsVolumeVal) el.ttsVolumeVal.textContent = `${Math.round(state.ttsVolume * 100)}%`;
    if (el.ttsSpeedVal) el.ttsSpeedVal.textContent = `${state.ttsSpeed.toFixed(2)}x`;
    syncTtsSpeedClampHint();
    if (el.elevenStability && el.elevenStabilityVal) {
      el.elevenStabilityVal.textContent = clampUnit(el.elevenStability.value, 1.0).toFixed(2);
    }
    if (el.elevenSimilarity && el.elevenSimilarityVal) {
      el.elevenSimilarityVal.textContent = clampUnit(el.elevenSimilarity.value, 1.0).toFixed(2);
    }
    if (el.elevenStyle && el.elevenStyleVal) {
      el.elevenStyleVal.textContent = clampUnit(el.elevenStyle.value, 0.0).toFixed(2);
    }
  }

  function syncTtsProviderView() {
    const p = state.ttsProvider;
    if (el.ttsGroupEleven) el.ttsGroupEleven.hidden = p !== "elevenlabs";
    if (el.ttsGroupOpenai) el.ttsGroupOpenai.hidden = p !== "openai_tts";
    if (el.ttsGroupVoicevox) el.ttsGroupVoicevox.hidden = p !== "voicevox";
    if (el.ttsGroupBrowser) el.ttsGroupBrowser.hidden = p !== "browser";
    if (el.openaiTtsKeyWrap && el.chkOpenaiTtsReuse) {
      el.openaiTtsKeyWrap.hidden = Boolean(el.chkOpenaiTtsReuse.checked);
    }
    if (el.btnTtsToggle) {
      el.btnTtsToggle.dataset.icon = state.ttsEnabled ? "sound" : "mute";
      el.btnTtsToggle.setAttribute("aria-pressed", state.ttsEnabled ? "true" : "false");
    }
    if (el.ttsVoicesMeta) {
      const voices = getActiveTtsVoices();
      const loaded = Boolean(state.ttsVoicesLoaded[p]);
      el.ttsVoicesMeta.textContent = loaded ? `총 ${voices.length.toLocaleString("ko-KR")}개 목소리` : "무료 조회";
    }
    if (p === "browser" && !state.ttsVoicesLoaded.browser) {
      loadBrowserVoices(false);
    }
    syncTtsSpeedClampHint();
    renderTtsDefaultVoice();
    renderTtsVoiceMap();
  }

  // 늦게 온 상태가 방금 끈 스위치를 되돌리지 않게, 같은 항목의 저장이 끝날 때까지 기다려요.
  const ttsSwitchWrites = new Map();
  const checkSwitches = new Set();
  const ttsSwitchEdits = { enabled: 0, auto: 0, voices: 0 };
  function syncTtsSwitches(cfg, refreshView = true) {
    const enabled = ttsSwitchWrites.has("tts_enabled") || cfg.tts_enabled === undefined
      ? state.ttsEnabled : Boolean(cfg.tts_enabled);
    const auto = ttsSwitchWrites.has("tts_auto_play") || cfg.tts_auto_play === undefined
      ? state.ttsAutoPlay : Boolean(cfg.tts_auto_play);
    if (state.ttsEnabled === enabled && state.ttsAutoPlay === auto) return;
    const turningOff = state.ttsEnabled && !enabled;
    if (state.ttsEnabled !== enabled) ttsSwitchEdits.enabled++;
    if (state.ttsAutoPlay !== auto) ttsSwitchEdits.auto++;
    state.ttsEnabled = enabled;
    state.ttsAutoPlay = auto;
    if (el.chkTtsEnabled) el.chkTtsEnabled.checked = enabled;
    if (el.chkTtsAutoPlay) el.chkTtsAutoPlay.checked = auto;
    if (turningOff) stopTts();
    else if (!auto) cancelDisabledAutoRead();
    if (refreshView) syncTtsProviderView();
  }

  function applyTtsConfig(cfg, opts = {}) {
    if (!cfg || typeof cfg !== "object") return;
    const force = Boolean(opts.forceControls);
    const onlyPatched = Boolean(opts.onlyPatched);
    const fk = (k) => (onlyPatched ? force && cfg[k] !== undefined : force);
    syncTtsSwitches(cfg, false);
    if (cfg.tts_provider !== undefined && VALID_TTS_PROVIDERS.has(String(cfg.tts_provider))) {
      state.ttsProvider = String(cfg.tts_provider);
    }
    if (cfg.tts_lang !== undefined && VALID_TTS_LANGS.has(String(cfg.tts_lang))) {
      state.ttsLang = String(cfg.tts_lang);
    }
    if (cfg.tts_volume !== undefined && (force || document.activeElement !== el.ttsVolume)) {
      state.ttsVolume = clampUnit(cfg.tts_volume, 0.85);
    }
    if (cfg.tts_speed !== undefined && (force || document.activeElement !== el.ttsSpeed)) {
      state.ttsSpeed = clampTtsSpeed(cfg.tts_speed);
    }
    if (cfg.tts_default_voice !== undefined) state.ttsDefaultVoice = String(cfg.tts_default_voice || "");
    if (cfg.tts_voice_map && typeof cfg.tts_voice_map === "object" && !Array.isArray(cfg.tts_voice_map)) {
      state.ttsVoiceMap = { ...cfg.tts_voice_map };
      cancelDisabledAutoRead();
    }
    noteHeldKeys(cfg.held_keys);
    if (cfg.has_elevenlabs_key !== undefined) state.hasElevenKey = Boolean(cfg.has_elevenlabs_key);
    if (cfg.elevenlabs_key_hint !== undefined) state.elevenKeyHint = String(cfg.elevenlabs_key_hint || "");
    if (cfg.has_openai_tts_key !== undefined) state.hasOpenaiTtsKey = Boolean(cfg.has_openai_tts_key);
    if (cfg.openai_tts_key_hint !== undefined) state.openaiTtsKeyHint = String(cfg.openai_tts_key_hint || "");

    setCheckboxIfIdle(el.chkTtsEnabled, state.ttsEnabled, fk("tts_enabled"));
    setCheckboxIfIdle(el.chkTtsAutoPlay, state.ttsAutoPlay, fk("tts_auto_play"));
    if (!onlyPatched || cfg.tts_provider !== undefined) setRadioValue("ttsProvider", state.ttsProvider);
    setControlValueIfIdle(el.ttsLang, state.ttsLang, fk("tts_lang"));
    setControlValueIfIdle(el.ttsVolume, Math.round(state.ttsVolume * 100), fk("tts_volume"));
    setControlValueIfIdle(el.ttsSpeed, state.ttsSpeed, fk("tts_speed"));

    if (cfg.elevenlabs_model !== undefined) setControlValueIfIdle(el.elevenModel, String(cfg.elevenlabs_model || DEFAULT_ELEVEN_MODEL), force);
    if (cfg.elevenlabs_stability !== undefined) setControlValueIfIdle(el.elevenStability, clampUnit(cfg.elevenlabs_stability, 1.0), force);
    if (cfg.elevenlabs_similarity !== undefined) setControlValueIfIdle(el.elevenSimilarity, clampUnit(cfg.elevenlabs_similarity, 1.0), force);
    if (cfg.elevenlabs_style !== undefined) setControlValueIfIdle(el.elevenStyle, clampUnit(cfg.elevenlabs_style, 0.0), force);
    if (cfg.elevenlabs_speaker_boost !== undefined) setCheckboxIfIdle(el.chkElevenBoost, Boolean(cfg.elevenlabs_speaker_boost), force);
    if (cfg.elevenlabs_text_norm !== undefined) {
      const n = String(cfg.elevenlabs_text_norm || "auto");
      setControlValueIfIdle(el.elevenTextNorm, VALID_ELEVEN_NORMS.has(n) ? n : "auto", force);
    }

    if (cfg.openai_tts_base_url !== undefined) {
      setControlValueIfIdle(el.openaiTtsBaseUrl, String(cfg.openai_tts_base_url || "https://api.openai.com/v1"), force);
    }
    if (cfg.openai_tts_reuse_key !== undefined) {
      setCheckboxIfIdle(el.chkOpenaiTtsReuse, Boolean(cfg.openai_tts_reuse_key), force);
    }
    if (cfg.openai_tts_model !== undefined) {
      setControlValueIfIdle(el.openaiTtsModel, String(cfg.openai_tts_model || ""), force);
    }
    if (cfg.voicevox_base_url !== undefined) {
      setControlValueIfIdle(el.voicevoxBaseUrl, String(cfg.voicevox_base_url || "http://127.0.0.1:50021"), force);
    }

    updateTtsSecretHints();
    syncTtsRangeLabels();
    syncTtsProviderView();
  }

  function buildTtsConfigBody(includePlainKeys = false) {
    const normVal = el.elevenTextNorm ? String(el.elevenTextNorm.value || "auto") : "auto";
    const body = {
      tts_enabled: Boolean(state.ttsEnabled),
      tts_auto_play: Boolean(state.ttsAutoPlay),
      tts_provider: state.ttsProvider,
      tts_lang: state.ttsLang,
      tts_volume: state.ttsVolume,
      tts_speed: state.ttsSpeed,
      tts_default_voice: state.ttsDefaultVoice,
      elevenlabs_model: el.elevenModel ? (el.elevenModel.value.trim() || DEFAULT_ELEVEN_MODEL) : DEFAULT_ELEVEN_MODEL,
      elevenlabs_stability: clampUnit(el.elevenStability ? el.elevenStability.value : 1.0, 1.0),
      elevenlabs_similarity: clampUnit(el.elevenSimilarity ? el.elevenSimilarity.value : 1.0, 1.0),
      elevenlabs_style: clampUnit(el.elevenStyle ? el.elevenStyle.value : 0.0, 0.0),
      elevenlabs_speaker_boost: el.chkElevenBoost ? Boolean(el.chkElevenBoost.checked) : true,
      elevenlabs_text_norm: VALID_ELEVEN_NORMS.has(normVal) ? normVal : "auto",
      openai_tts_base_url: el.openaiTtsBaseUrl ? (el.openaiTtsBaseUrl.value.trim() || "https://api.openai.com/v1") : "https://api.openai.com/v1",
      openai_tts_reuse_key: el.chkOpenaiTtsReuse ? Boolean(el.chkOpenaiTtsReuse.checked) : true,
      openai_tts_model: el.openaiTtsModel ? el.openaiTtsModel.value.trim() : "",
      voicevox_base_url: el.voicevoxBaseUrl ? (el.voicevoxBaseUrl.value.trim() || "http://127.0.0.1:50021") : "http://127.0.0.1:50021",
    };
    if (includePlainKeys) {
      const ek = el.elevenApiKey ? el.elevenApiKey.value.trim() : "";
      const ok = el.openaiTtsApiKey ? el.openaiTtsApiKey.value.trim() : "";
      if (ek) body.elevenlabs_api_key = ek;
      if (ok) body.openai_tts_api_key = ok;
    }
    return body;
  }

  function getTtsProviderCredentials(provider) {
    if (provider === "elevenlabs") {
      return { api_key: el.elevenApiKey ? el.elevenApiKey.value.trim() : "", base_url: "" };
    }
    if (provider === "openai_tts") {
      return {
        api_key: el.openaiTtsApiKey ? el.openaiTtsApiKey.value.trim() : "",
        base_url: el.openaiTtsBaseUrl ? el.openaiTtsBaseUrl.value.trim() : "",
        reuse_key: el.chkOpenaiTtsReuse ? Boolean(el.chkOpenaiTtsReuse.checked) : true,
      };
    }
    if (provider === "voicevox") {
      return { api_key: "", base_url: el.voicevoxBaseUrl ? el.voicevoxBaseUrl.value.trim() : "" };
    }
    return { api_key: "", base_url: "" };
  }

  async function saveTtsConfig(extra = {}, toastMsg = "TTS 설정을 저장했어요.") {
    if (state.ttsSaving) return false;
    const hadElevenKey = Boolean(el.elevenApiKey && el.elevenApiKey.value.trim()) && !extra.clear_elevenlabs_key;
    const hadOpenaiTtsKey = Boolean(el.openaiTtsApiKey && el.openaiTtsApiKey.value.trim()) && !extra.clear_openai_tts_key;
    const payload = { ...buildTtsConfigBody(true), ...extra };
    if (extra.clear_elevenlabs_key) delete payload.elevenlabs_api_key;
    if (extra.clear_openai_tts_key) delete payload.openai_tts_api_key;

    state.ttsSaving = true;
    if (el.btnSaveTts) el.btnSaveTts.disabled = true;
    if (el.btnSaveElevenKey) el.btnSaveElevenKey.disabled = true;
    try {
      const updated = await writeTtsSwitches(payload, signal => apiFetch("/api/config", {
        method: "POST",
        body: payload, signal,
      }));
      if (el.elevenApiKey) el.elevenApiKey.value = "";
      if (el.openaiTtsApiKey) el.openaiTtsApiKey.value = "";
      if (updated && typeof updated === "object") applyTtsConfig(updated);
      if (toastMsg) showToast(toastMsg, "ok");
      showAdjusted(updated);
    } catch (err) {
      if (err.name !== "AbortError") showToast(`TTS 설정 저장 실패: ${formatError(err)}`, "err");
      return false;
    } finally {
      state.ttsSaving = false;
      if (el.btnSaveTts) el.btnSaveTts.disabled = false;
      if (el.btnSaveElevenKey) el.btnSaveElevenKey.disabled = false;
    }

    if (hadElevenKey) {
      await Promise.all([fetchTtsModels("elevenlabs", true), fetchTtsVoices("elevenlabs", true)]);
    }
    if (hadOpenaiTtsKey) {
      await Promise.all([fetchTtsModels("openai_tts", true), fetchTtsVoices("openai_tts", true)]);
    }
    return true;
  }

  function loadBrowserVoices(notify = false) {
    try {
      const synth = window.speechSynthesis;
      const raw = synth && typeof synth.getVoices === "function" ? synth.getVoices() : [];
      const list = raw.map((v) => ({
        id: String(v.voiceURI || v.name || ""),
        name: String(v.name || v.voiceURI || ""),
        category: String(v.lang || ""),
        preview_url: "",
        lang: String(v.lang || "").slice(0, 2).toLowerCase(),
      })).filter((v) => v.id);
      state.ttsVoicesByProvider.browser = list;
      state.ttsVoicesLoaded.browser = true;
      if (state.ttsProvider === "browser") syncTtsProviderView();
      if (notify) showToast(`브라우저 음성 ${list.length}개를 불러왔어요.`, "ok");
    } catch {
      state.ttsVoicesByProvider.browser = [];
      state.ttsVoicesLoaded.browser = true;
    }
  }

  async function fetchTtsModels(provider, silent = false) {
    const p = provider || state.ttsProvider;
    const isEleven = p === "elevenlabs";
    const btn = isEleven ? el.btnFetchElevenModels : el.btnFetchOpenaiTtsModels;
    const sel = isEleven ? el.elevenModelSelect : el.openaiTtsModelSelect;
    const input = isEleven ? el.elevenModel : el.openaiTtsModel;
    if (!sel || !input) return;
    const origLabel = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "불러오는 중...";
    }
    try {
      const creds = getTtsProviderCredentials(p);
      const res = await apiFetch("/api/tts/models", {
        method: "POST",
        body: { provider: p, ...creds },
      });
      if (!res || res.ok === false) {
        throw new Error((res && res.error) || "TTS 모델 목록을 불러오지 못했어요.");
      }
      const models = Array.isArray(res.models) ? res.models : [];
      clearChildren(sel);
      if (models.length === 0) {
        sel.hidden = true;
        if (!silent) showToast("불러온 TTS 모델이 없어요.", "warn");
        return;
      }
      const frag = document.createDocumentFragment();
      const ph = document.createElement("option");
      ph.value = "";
      ph.textContent = `모델 선택 (${models.length}개)`;
      frag.appendChild(ph);
      for (const m of models) {
        const id = String((m && m.id) || "").trim();
        if (!id) continue;
        const opt = document.createElement("option");
        opt.value = id;
        const name = String((m && m.name) || id).trim();
        opt.textContent = name !== id ? `${name} (${id})` : id;
        frag.appendChild(opt);
      }
      sel.appendChild(frag);
      sel.hidden = false;
      const cur = input.value.trim();
      sel.value = Array.from(sel.options).some((o) => o.value === cur) ? cur : "";
      if (!silent) showToast(`TTS 모델 ${models.length}개를 불러왔어요.`, "ok");
    } catch (err) {
      if (!silent) showToast(`TTS 모델 불러오기 실패: ${formatError(err)}`, "err");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = origLabel;
      }
    }
  }

  async function fetchTtsVoices(provider, silent = false) {
    const p = provider || state.ttsProvider;
    if (p === "browser") {
      loadBrowserVoices(!silent);
      return;
    }
    const btn = el.btnFetchTtsVoices;
    if (btn) {
      btn.disabled = true;
      btn.textContent = "불러오는 중...";
    }
    try {
      const creds = getTtsProviderCredentials(p);
      const res = await apiFetch("/api/tts/voices", {
        method: "POST",
        body: { provider: p, ...creds },
      });
      if (!res || res.ok === false) {
        throw new Error((res && res.error) || "목소리 목록을 불러오지 못했어요.");
      }
      const raw = Array.isArray(res.voices) ? res.voices : [];
      const voices = raw.map((v) => ({
        id: String((v && v.id) || "").trim(),
        name: String((v && v.name) || (v && v.id) || "").trim(),
        category: String((v && v.category) || "").trim(),
        preview_url: isSafeHttpsUrl(v && v.preview_url) ? String(v.preview_url).trim() : "",
        lang: String((v && v.lang) || "").trim(),
      })).filter((v) => v.id);
      state.ttsVoicesByProvider[p] = voices;
      state.ttsVoicesLoaded[p] = true;
      if (el.ttsVoiceFilter) el.ttsVoiceFilter.value = "";
      if (state.ttsProvider === p) syncTtsProviderView();
      if (!silent) showToast(`목소리 ${voices.length}개를 불러왔어요.`, "ok");
    } catch (err) {
      if (!silent) showToast(`목소리 불러오기 실패: ${formatError(err)}`, "err");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "목소리 불러오기";
      }
    }
  }

  function getFilteredTtsVoices() {
    const all = getActiveTtsVoices();
    const showFilter = all.length >= TTS_VOICE_FILTER_MIN;
    if (el.ttsVoiceFilter) el.ttsVoiceFilter.hidden = !showFilter;
    const q = showFilter && el.ttsVoiceFilter ? el.ttsVoiceFilter.value.trim().toLowerCase() : "";
    if (!q) return all;
    return all.filter((v) => `${v.name} ${v.id} ${v.category} ${v.lang}`.toLowerCase().includes(q));
  }

  function populateVoiceSelect(selectEl, voices, selectedId, emptyLabel) {
    clearChildren(selectEl);
    const frag = document.createDocumentFragment();
    const def = document.createElement("option");
    def.value = "";
    def.textContent = emptyLabel;
    frag.appendChild(def);
    let found = !selectedId;
    for (const v of voices) {
      const opt = document.createElement("option");
      opt.value = v.id;
      opt.textContent = v.category ? `${v.name} (${v.category})` : v.name;
      if (v.id === selectedId) found = true;
      frag.appendChild(opt);
    }
    if (selectedId && !found) {
      const keep = document.createElement("option");
      keep.value = selectedId;
      keep.textContent = `저장된 ID: ${selectedId}`;
      frag.appendChild(keep);
    }
    selectEl.appendChild(frag);
    selectEl.value = selectedId || "";
  }

  function renderTtsDefaultVoice(opts = {}) {
    if (!el.ttsDefaultVoice) return;
    const voices = getFilteredTtsVoices();
    const filterVal = el.ttsVoiceFilter ? el.ttsVoiceFilter.value : "";
    const sig = JSON.stringify({
      provider: state.ttsProvider,
      filter: filterVal,
      selected: state.ttsDefaultVoice,
      voices: voices.map((v) => [v.id, v.name, v.category]),
    });
    if (!opts.force && sig === state.defaultVoiceSig) {
      state.pendingDefaultVoiceRender = false;
      return;
    }
    if (!opts.force && isFocusInside(el.ttsDefaultVoice)) {
      state.pendingDefaultVoiceRender = true;
      return;
    }
    populateVoiceSelect(el.ttsDefaultVoice, voices, state.ttsDefaultVoice, "선택 안 함");
    state.defaultVoiceSig = sig;
    state.pendingDefaultVoiceRender = false;
  }

  function findVoiceMapKey(speaker) {
    const map = state.ttsVoiceMap;
    if (!map || typeof map !== "object") return "";
    const raw = String(speaker || "").trim();
    if (!raw) return "";
    if (Object.prototype.hasOwnProperty.call(map, raw)) return raw;
    const norm = normalizeSpeakerName(raw);
    if (!norm) return "";
    if (Object.prototype.hasOwnProperty.call(map, norm)) return norm;
    for (const k of Object.keys(map)) {
      if (normalizeSpeakerName(k) === norm) return k;
    }
    return "";
  }

  function findVoiceMapEntry(speaker) {
    const key = findVoiceMapKey(speaker);
    return key ? (state.ttsVoiceMap[key] || {}) : {};
  }

  function collectTtsSpeakers() {
    const out = [];
    const seen = new Set();
    const add = (name) => {
      const clean = normalizeSpeakerName(name);
      if (!clean || clean === SELF_AVATAR_KEY || seen.has(clean)) return;
      seen.add(clean);
      out.push(clean);
    };
    const selectedSet = new Set(Array.isArray(state.selectedEntries) ? state.selectedEntries.map(String) : []);
    if (Array.isArray(state.cardEntries)) {
      state.cardEntries.forEach((entry, idx) => {
        if (!entry || !isCharacterEntry(entry)) return;
        if (!selectedSet.has(getEntryId(entry, idx))) return;
        add(getEntrySpeakerName(entry));
      });
    }
    if (Array.isArray(state.speakers)) state.speakers.forEach(add);
    if (state.ttsVoiceMap && typeof state.ttsVoiceMap === "object") Object.keys(state.ttsVoiceMap).forEach(add);
    if (Array.isArray(state.ttsExtraSpeakers)) state.ttsExtraSpeakers.forEach(add);
    return out;
  }

  function findVoiceLabel(voiceId) {
    if (!voiceId) return "";
    const hit = getActiveTtsVoices().find((v) => v.id === voiceId);
    return hit ? hit.name : "";
  }

  // 화자 설정은 응답마다 전체 표가 돌아와요. 저장 순서는 지키되 묵음은 누른 순간부터 적용해요.
  const pendingMutes = new Map();
  let voiceChange = Promise.resolve();
  let voiceWriteCount = 0;
  let voiceRevision = "";
  let needVoiceMap = false;
  let readingVoiceMap = false;
  function syncVoiceMapRevision(rev) {
    const next = known.boot + "." + rev;
    if (voiceRevision === next) return;
    const first = !voiceRevision;
    voiceRevision = next;
    if (first) return;
    needVoiceMap = true;
    refreshVoiceMap();
  }

  // 저장을 기다리는 동안 다른 창에서 묵음을 바꿀 수도 있어요. 마지막에 한 번만 다시 읽어요.
  async function refreshVoiceMap() {
    if (!needVoiceMap || readingVoiceMap || voiceWriteCount) return;
    needVoiceMap = false;
    readingVoiceMap = true;
    const edits = ttsSwitchEdits.voices;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 4000);
    try {
      const cfg = await apiFetch("/api/config", { signal: controller.signal });
      if (needVoiceMap || edits !== ttsSwitchEdits.voices || !cfg?.tts_voice_map) return;
      state.ttsVoiceMap = { ...cfg.tts_voice_map };
      cancelDisabledAutoRead();
      renderTtsVoiceMap();
    } catch {
      if (!needVoiceMap) voiceRevision = "retry";
    } finally {
      window.clearTimeout(timer);
      readingVoiceMap = false;
      if (edits !== ttsSwitchEdits.voices) needVoiceMap = true;
      if (needVoiceMap) refreshVoiceMap();
    }
  }

  // 방송 자막 · 채팅처럼 기능 파일이 그리는 설정이에요. 다른 창에서 바꾸면 이 창의 스위치와 자막 주소도 따라가요.
  let featureRevision = "";
  let needFeatureConfig = false;
  let readingFeatureConfig = false;
  async function syncFeatureConfig(rev) {
    const next = known.boot + "." + rev;
    if (featureRevision === next) return;
    const first = !featureRevision;
    featureRevision = next;
    if (first) return;
    needFeatureConfig = true;
    if (readingFeatureConfig) return;
    readingFeatureConfig = true;
    while (needFeatureConfig) {
      // 막대를 끄는 동안 바뀐 것은 잠깐 모아 한 번에 읽어요.
      await new Promise(done => window.setTimeout(done, 250));
      needFeatureConfig = false;
      const controller = new AbortController();
      const timer = window.setTimeout(() => controller.abort(), 4000);
      const previous = featureHooks.config.last;
      try {
        await apiFetch("/api/config", {
          signal: controller.signal,
          // 읽는 사이 이 창에서 저장했으면 덮지 않고 한 번 더 읽어요.
          configStillCurrent: () => featureHooks.config.last === previous || !(needFeatureConfig = true),
        });
      } catch {
        if (!needFeatureConfig) featureRevision = "retry"; // 다음 상태를 받을 때 다시 읽어요.
      } finally {
        window.clearTimeout(timer);
      }
    }
    readingFeatureConfig = false;
  }

  function queueVoiceChange(speaker, mute, write) {
    const norm = normalizeSpeakerName(speaker) || String(speaker || "").trim();
    const job = voiceChange.then(async () => {
      const controller = new AbortController();
      const timer = window.setTimeout(() => controller.abort(), 12000);
      try {
        await write(controller.signal);
      } finally {
        window.clearTimeout(timer);
        if (pendingMutes.get(norm) === job) pendingMutes.delete(norm);
        voiceWriteCount--;
        ttsSwitchEdits.voices++;
        if (needVoiceMap) refreshVoiceMap();
      }
    });
    voiceChange = job.catch(() => {});
    voiceWriteCount++;
    ttsSwitchEdits.voices++;
    if (mute) {
      pendingMutes.set(norm, job);
      cancelDisabledAutoRead();
    }
    return job;
  }

  function setSpeakerVoiceMap(speaker, patch) {
    return queueVoiceChange(speaker, patch.muted, signal => writeSpeakerVoiceMap(speaker, patch, signal));
  }

  async function writeSpeakerVoiceMap(speaker, patch, signal) {
    const norm = normalizeSpeakerName(speaker) || String(speaker || "").trim();
    const prev = findVoiceMapEntry(norm);
    const voiceId = patch.voice_id !== undefined ? String(patch.voice_id || "").trim() : String(prev.voice_id || "");
    const label = patch.label !== undefined ? String(patch.label || "") : (findVoiceLabel(voiceId) || String(prev.label || ""));
    const langRaw = patch.lang !== undefined ? String(patch.lang || "") : String(prev.lang || "");
    const lang = VALID_TTS_SPEAKER_LANGS.has(langRaw) ? langRaw : "";
    const muted = patch.muted !== undefined ? Boolean(patch.muted) : Boolean(prev.muted);
    try {
      const res = await apiFetch("/api/tts/voice-map/set", {
        method: "POST",
        signal,
        body: { speaker: norm, voice_id: voiceId, label, lang, muted },
      });
      if (!res || res.ok === false) {
        throw new Error((res && res.error) || "목소리 매핑 저장에 실패했어요.");
      }
      if (res.tts_voice_map && typeof res.tts_voice_map === "object") {
        state.ttsVoiceMap = { ...res.tts_voice_map };
      } else {
        state.ttsVoiceMap[norm] = { voice_id: voiceId, label, lang, muted };
      }
      state.ttsExtraSpeakers = state.ttsExtraSpeakers.filter((s) => normalizeSpeakerName(s) !== norm);
      cancelDisabledAutoRead();
      renderTtsVoiceMap();
      showToast(`목소리 설정을 저장했어요: ${norm}`, "ok");
    } catch (err) {
      showToast(`목소리 저장 실패: ${formatError(err)}`, "err");
      renderTtsVoiceMap({ force: true });
    }
  }

  function deleteSpeakerVoiceMap(speaker) {
    return queueVoiceChange(speaker, false, signal => removeSpeakerVoiceMap(speaker, signal));
  }

  async function removeSpeakerVoiceMap(speaker, signal) {
    const norm = normalizeSpeakerName(speaker) || String(speaker || "").trim();
    const keysToDelete = [];
    if (state.ttsVoiceMap && typeof state.ttsVoiceMap === "object") {
      for (const k of Object.keys(state.ttsVoiceMap)) {
        if (k === speaker || normalizeSpeakerName(k) === norm) keysToDelete.push(k);
      }
    }
    try {
      for (const key of keysToDelete) {
        const res = await apiFetch("/api/tts/voice-map/delete", {
          method: "POST",
          signal,
          body: { speaker: key },
        });
        if (!res || res.ok === false) {
          throw new Error((res && res.error) || "목소리 매핑 삭제에 실패했어요.");
        }
        if (res.tts_voice_map && typeof res.tts_voice_map === "object") {
          state.ttsVoiceMap = { ...res.tts_voice_map };
        } else {
          delete state.ttsVoiceMap[key];
        }
      }
      state.ttsExtraSpeakers = state.ttsExtraSpeakers.filter((s) => normalizeSpeakerName(s) !== norm);
      state.ttsOpenIdInputs.delete(norm);
      state.ttsOpenIdInputs.delete(speaker);
      renderTtsVoiceMap({ force: true });
      showToast(`목소리 매핑을 지웠어요: ${norm}`, "ok");
    } catch (err) {
      showToast(`목소리 삭제 실패: ${formatError(err)}`, "err");
    }
  }

  function computeVoiceMapSignature(speakers, voices) {
    const filterVal = el.ttsVoiceFilter ? el.ttsVoiceFilter.value : "";
    const mapSnap = speakers.map((sp) => {
      const entry = findVoiceMapEntry(sp);
      const hasSaved = Boolean(findVoiceMapKey(sp));
      const isExtra = state.ttsExtraSpeakers.some((s) => normalizeSpeakerName(s) === sp);
      return [sp, String(entry.voice_id || ""), String(entry.label || ""), String(entry.lang || ""), Boolean(entry.muted), hasSaved, isExtra];
    });
    return JSON.stringify({
      provider: state.ttsProvider,
      filter: filterVal,
      speakers,
      voices: voices.map((v) => [v.id, v.name, v.category]),
      map: mapSnap,
      openIds: Array.from(state.ttsOpenIdInputs).sort(),
    });
  }

  function renderTtsVoiceMap(opts = {}) {
    const speakers = collectTtsSpeakers();
    renderPilotSpeakerSelect({ speakers });
    if (!el.ttsVoiceMapList) return;
    const voices = getFilteredTtsVoices();
    const sig = computeVoiceMapSignature(speakers, voices);
    if (!opts.force && sig === state.voiceMapSig) {
      state.pendingVoiceMapRender = false;
      return;
    }
    if (!opts.force && isFocusInside(el.ttsVoiceMapList)) {
      state.pendingVoiceMapRender = true;
      return;
    }
    const prevScroll = Number(el.ttsVoiceMapList.scrollTop) || 0;
    clearChildren(el.ttsVoiceMapList);
    if (speakers.length === 0) {
      const hint = document.createElement("span");
      hint.className = "hint";
      hint.textContent = "대화가 시작되거나 카드를 불러오면 화자 목록이 표시돼요.";
      el.ttsVoiceMapList.appendChild(hint);
      state.voiceMapSig = sig;
      state.pendingVoiceMapRender = false;
      return;
    }
    const frag = document.createDocumentFragment();
    for (const sp of speakers) {
      const entry = findVoiceMapEntry(sp);
      const hasSaved = Boolean(findVoiceMapKey(sp));
      const voiceId = String(entry.voice_id || "");
      const lang = VALID_TTS_SPEAKER_LANGS.has(String(entry.lang || "")) ? String(entry.lang || "") : "";
      const muted = Boolean(entry.muted);

      const card = document.createElement("div");
      card.className = "voice-map-item";

      const top = document.createElement("div");
      top.className = "voice-map-top";

      const nameSpan = document.createElement("span");
      nameSpan.className = "voice-map-name";
      nameSpan.textContent = sp;
      nameSpan.title = sp;

      const muteLabel = document.createElement("label");
      muteLabel.className = "voice-mute-check";
      const muteCb = document.createElement("input");
      muteCb.type = "checkbox";
      muteCb.checked = muted;
      muteCb.addEventListener("change", () => setSpeakerVoiceMap(sp, { muted: muteCb.checked }));
      const muteTxt = document.createElement("span");
      muteTxt.textContent = "묵음";
      muteLabel.appendChild(muteCb);
      muteLabel.appendChild(muteTxt);

      const btnPrev = document.createElement("button");
      btnPrev.type = "button";
      btnPrev.className = "btn btn-xs";
      btnPrev.textContent = "미리듣기";
      btnPrev.addEventListener("click", () => previewSpeakerVoice(sp));

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn btn-xs btn-danger";
      btnDel.textContent = "지우기";
      btnDel.disabled = !hasSaved && !state.ttsExtraSpeakers.some((s) => normalizeSpeakerName(s) === sp);
      btnDel.addEventListener("click", () => deleteSpeakerVoiceMap(sp));

      top.appendChild(nameSpan);
      top.appendChild(muteLabel);
      top.appendChild(btnPrev);
      top.appendChild(btnDel);

      const bottom = document.createElement("div");
      bottom.className = "voice-map-bottom";

      const sel = document.createElement("select");
      sel.className = "control control-compact voice-select";
      sel.setAttribute("aria-label", `${sp} 목소리 선택`);
      populateVoiceSelect(sel, voices, voiceId, "기본 목소리");
      sel.addEventListener("change", () => setSpeakerVoiceMap(sp, { voice_id: sel.value, label: findVoiceLabel(sel.value) }));

      const idOpen = state.ttsOpenIdInputs.has(sp);
      const btnId = document.createElement("button");
      btnId.type = "button";
      btnId.className = "btn btn-xs voice-id-toggle";
      btnId.textContent = "ID";
      btnId.title = "voice_id 직접 입력";
      btnId.setAttribute("aria-pressed", idOpen ? "true" : "false");

      const langSel = document.createElement("select");
      langSel.className = "control control-compact voice-lang-select";
      langSel.setAttribute("aria-label", `${sp} 언어`);
      for (const [val, txt] of [["", "공통"], ["ja", "ja"], ["ko", "ko"], ["en", "en"]]) {
        const o = document.createElement("option");
        o.value = val;
        o.textContent = txt;
        langSel.appendChild(o);
      }
      langSel.value = lang;
      langSel.addEventListener("change", () => setSpeakerVoiceMap(sp, { lang: langSel.value }));

      bottom.appendChild(sel);
      bottom.appendChild(btnId);
      bottom.appendChild(langSel);

      const idInput = document.createElement("input");
      idInput.type = "text";
      idInput.className = "control control-compact mono voice-id-input";
      idInput.placeholder = "voice_id 직접 입력 후 Enter";
      idInput.value = voiceId;
      idInput.hidden = !idOpen;
      idInput.setAttribute("aria-label", `${sp} 목소리 ID 직접 입력`);
      idInput.addEventListener("change", () => setSpeakerVoiceMap(sp, { voice_id: idInput.value.trim() }));
      idInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" && !ev.isComposing) {
          ev.preventDefault();
          setSpeakerVoiceMap(sp, { voice_id: idInput.value.trim() });
        }
      });

      btnId.addEventListener("click", () => {
        const next = idInput.hidden;
        idInput.hidden = !next;
        btnId.setAttribute("aria-pressed", next ? "true" : "false");
        if (next) {
          state.ttsOpenIdInputs.add(sp);
          state.voiceMapSig = computeVoiceMapSignature(collectTtsSpeakers(), getFilteredTtsVoices());
          idInput.focus();
        } else {
          state.ttsOpenIdInputs.delete(sp);
          state.voiceMapSig = computeVoiceMapSignature(collectTtsSpeakers(), getFilteredTtsVoices());
        }
      });

      card.appendChild(top);
      card.appendChild(bottom);
      card.appendChild(idInput);
      frag.appendChild(card);
    }
    el.ttsVoiceMapList.appendChild(frag);
    el.ttsVoiceMapList.scrollTop = prevScroll;
    state.voiceMapSig = sig;
    state.pendingVoiceMapRender = false;
  }

  function putTtsBlobUrlCache(key, url) {
    if (state.ttsBlobCache.has(key)) {
      const existing = state.ttsBlobCache.get(key);
      if (existing !== url) {
        try { URL.revokeObjectURL(url); } catch {}
      }
      state.ttsBlobCache.delete(key);
      state.ttsBlobCache.set(key, existing);
      return existing;
    }
    state.ttsBlobCache.set(key, url);
    while (state.ttsBlobCache.size > TTS_BLOB_CACHE_MAX) {
      const oldestKey = state.ttsBlobCache.keys().next().value;
      const oldestUrl = state.ttsBlobCache.get(oldestKey);
      state.ttsBlobCache.delete(oldestKey);
      state.ttsBlobEffectiveSpeed.delete(oldestKey);
      try { URL.revokeObjectURL(oldestUrl); } catch {}
    }
    return url;
  }

  // 다 받은 음성만 다시 틀 수 있게 둬요. 흘려 받은 것은 서버가 저장해 둬서 다시 불러도 값이 안 들어요.
  function keepTtsSource(key, source) {
    if (source && !source.stream) {
      source.url = putTtsBlobUrlCache(key, source.url);
      if (source.effectiveSpeed > 0) state.ttsBlobEffectiveSpeed.set(key, source.effectiveSpeed);
    }
    return source;
  }

  function getTtsBlobCache(key) {
    if (!state.ttsBlobCache.has(key)) return "";
    const url = state.ttsBlobCache.get(key);
    state.ttsBlobCache.delete(key);
    state.ttsBlobCache.set(key, url);
    return url;
  }

  function paintTtsButton(btn, playing) {
    if (!btn) return;
    const label = playing ? "음성 재생 정지" : "음성으로 듣기";
    btn.textContent = playing ? "정지" : "듣기";
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.dataset.icon = playing ? "stop" : "sound";
    btn.classList.toggle("is-playing", playing);
  }

  function syncTtsPlayButtons() {
    const active = state.ttsPlaying || state.ttsQueue.length > 0;
    const queued = Array.isArray(state.ttsQueue) ? state.ttsQueue.length : 0;
    if (el.btnTtsSkip) {
      el.btnTtsSkip.hidden = !(state.ttsPlaying && queued > 0);
      el.btnTtsSkip.title = queued > 0 ? `다음 대사로 건너뛰기 (대기 ${queued}줄)` : "다음 대사로 건너뛰기";
    }
    if (el.btnTtsStop) {
      el.btnTtsStop.hidden = !active;
      el.btnTtsStop.title = queued > 0 ? `음성 재생 정지 (대기 ${queued}줄 포함)` : "음성 재생 정지";
    }
    if (el.chatList) {
      // 재생이 바뀐 두 줄만 그려요. 목록을 새로 받았다면 같은 번호의 새 단추를 찾아요.
      const previous = state.ttsPlayButton;
      const key = state.ttsPlaying && state.ttsCurrentKey;
      let current = null;
      if (key) {
        current = previous?.dataset.msgKey === key && el.chatList.contains(previous)
          ? previous : el.chatList.querySelector(`.btn-msg-tts[data-msg-key="${CSS.escape(key)}"]`);
      }
      if (current !== previous) {
        if (previous && el.chatList.contains(previous)) paintTtsButton(previous, false);
        paintTtsButton(current, true);
        state.ttsPlayButton = current;
      }
    }
    syncTopStatusPill();
  }

  async function flushPilotClientState() {
    if (state.pilotClientInFlight) return;
    state.pilotClientInFlight = true;
    try {
      while (state.pilotClientPendingPatch) {
        const payload = state.pilotClientPendingPatch;
        state.pilotClientPendingPatch = null;
        const seq = (state.pilotClientSeq += 1);
        const body = { ...payload, seq, client: state.pilotClientId };
        let sent = false;
        for (let attempt = 0; attempt < 2; attempt += 1) {
          try {
            await apiFetch("/api/pilot/client-state", { method: "POST", body });
            sent = true;
            break;
          } catch {
            if (state.pilotClientPendingPatch) break;
            if (attempt === 0) {
              await new Promise((resolve) => window.setTimeout(resolve, 250));
            }
          }
        }
        if (!sent && !state.pilotClientPendingPatch) {
          if ("tts_playing" in payload || "tts_pending" in payload) {
            state.lastPilotTtsPlaying = null;
            state.lastPilotTtsPending = -1;
            state.lastPilotTtsTurnId = null;
            state.lastPilotTtsIsLead = null;
          }
        }
      }
    } finally {
      state.pilotClientInFlight = false;
    }
  }

  function postPilotClientState(patch, opts = {}) {
    if (!patch || typeof patch !== "object") return;
    state.pilotClientPendingPatch = { ...(state.pilotClientPendingPatch || {}), ...patch };
    if (opts && opts.keepalive) {
      const payload = state.pilotClientPendingPatch;
      state.pilotClientPendingPatch = null;
      const seq = (state.pilotClientSeq += 1);
      try {
        fetch("/api/pilot/client-state", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...payload, seq, client: state.pilotClientId }),
          keepalive: true,
        }).catch(() => {});
      } catch {
        // 페이지 종료 중 오류 무시
      }
      return;
    }
    flushPilotClientState();
  }

  function startPilotTtsHeartbeat() {
    if (state.pilotTtsHeartbeatTimer) return;
    state.pilotTtsHeartbeatTimer = window.setInterval(() => {
      if (state.ttsPlaying) {
        reportPilotTtsState({ force: true });
      } else {
        stopPilotTtsHeartbeat();
      }
    }, PILOT_TTS_HEARTBEAT_MS);
  }

  function stopPilotTtsHeartbeat() {
    if (state.pilotTtsHeartbeatTimer) {
      window.clearInterval(state.pilotTtsHeartbeatTimer);
      state.pilotTtsHeartbeatTimer = null;
    }
  }

  function reportPilotTtsState(opts = {}) {
    const playing = Boolean(state.ttsPlaying);
    const pending = Array.isArray(state.ttsQueue) ? state.ttsQueue.length : 0;
    const turnId = playing ? String(state.ttsCurrentTurnId || "").slice(0, 64) : "";
    const isLead = playing ? Boolean(state.ttsCurrentIsLead) : false;
    const force = Boolean(opts && opts.force);
    const keepalive = Boolean(opts && opts.keepalive);
    if (
      !force &&
      !keepalive &&
      state.lastPilotTtsPlaying === playing &&
      state.lastPilotTtsPending === pending &&
      state.lastPilotTtsTurnId === turnId &&
      state.lastPilotTtsIsLead === isLead
    ) {
      return;
    }
    state.lastPilotTtsPlaying = playing;
    state.lastPilotTtsPending = pending;
    state.lastPilotTtsTurnId = turnId;
    state.lastPilotTtsIsLead = isLead;
    postPilotClientState(
      { tts_playing: playing, tts_pending: pending, turn_id: turnId, is_lead: isLead },
      { keepalive }
    );
  }

  function clearTtsPrefetchTimer() {
    if (state.ttsPrefetchTimer) {
      window.clearTimeout(state.ttsPrefetchTimer);
      state.ttsPrefetchTimer = null;
    }
  }

  function cancelTtsPrefetch(expectedCacheKey = "") {
    if (!expectedCacheKey) clearTtsPrefetchTimer();
    const entry = state.ttsPrefetch;
    if (!entry) return;
    if (expectedCacheKey && entry.key !== expectedCacheKey) return;
    state.ttsPrefetch = null;
    entry.aborted = true;
    if (entry.controller) {
      try { entry.controller.abort(); } catch {}
    }
    dropTtsSource(entry.source);
    entry.source = null;
  }

  function dropTtsSource(source) {
    if (source && !source.stream) {
      try { URL.revokeObjectURL(source.url); } catch {}
    } else if (source?.stream && source.url.startsWith("/api/tts/stream?ticket=")) {
      const ticket = source.url.split("ticket=")[1];
      fetch("/api/tts/stream/discard", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticket }),
      }).catch(() => {}); // 창이 이미 닫혀도 표는 자동 만료돼요.
    }
  }

  function releaseAudio(audio) {
    if (audio._feed) {
      audio._feed.controller.abort();
      URL.revokeObjectURL(audio._feed.url);
    }
    try {
      audio.onended = null;
      audio.onerror = null;
      audio.onabort = null;
      audio.onloadedmetadata = null;
      audio.ontimeupdate = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load(); // 흘려 받던 연결을 바로 놓아요. 안 놓으면 다음 요청이 밀려요.
    } catch {}
  }

  // <audio> 에 주소만 주면 엣지가 MP3 를 끝까지 받은 뒤에야 틀어서, 받는 조각을 직접 넣어 줘요.
  function feedAudio(audio, url) {
    const media = new MediaSource();
    const feed = { controller: new AbortController(), url: URL.createObjectURL(media), cut: false, status: 0, error: "", fed: false };
    audio._feed = feed;
    media.addEventListener("sourceopen", async () => {
      let fed = false;
      try {
        const buffer = media.addSourceBuffer("audio/mpeg");
        const res = await fetch(url, { signal: feed.controller.signal });
        feed.status = Number(res.status) || 0;
        if (!res.ok) {
          const errObj = await res.json().catch(() => null);
          feed.error = (errObj && errObj.error) || `HTTP ${res.status}`;
          throw new Error(feed.error);
        }
        const reader = res.body.getReader();
        for (let part = await reader.read(); !part.done; part = await reader.read()) {
          const added = new Promise((resolve) => buffer.addEventListener("updateend", resolve, { once: true }));
          buffer.appendBuffer(part.value);
          await added;
          fed = true;
          feed.fed = true;
        }
      } catch {
        feed.cut = true; // 받은 데까지는 들려주고 끝내요.
        feed.controller.abort();
      }
      if (media.readyState === "open") media.endOfStream(fed ? undefined : "network");
    }, { once: true });
    audio.src = feed.url;
  }

  // 조각을 넣을 수 없는 브라우저에 표 주소를 바로 주면, 끊겼을 때 그 주소를 다시 불러 소리도 못 내고 값만 또 나가요. 그래서 옛 길로 가요.
  function canStreamTts(provider) {
    if (!window.MediaSource || !MediaSource.isTypeSupported("audio/mpeg")) return false;
    return TTS_STREAM_PROVIDERS.has(provider) && (featureHooks.config.last || {}).tts_stream !== false;
  }

  async function requestTts(path, item, controller) {
    // 켜자마자 받은 첫 대사는 설정 저장 후에 보내요. 그사이 음소거하거나 방을 옮기면 보내지 않아요.
    if (item.automatic) {
      while (ttsSwitchWrites.size && !controller?.signal.aborted) {
        await Promise.allSettled(ttsSwitchWrites.values());
      }
      if (controller?.signal.aborted || !state.ttsEnabled || !state.ttsAutoPlay || isAutoMuted(item.speaker)) {
        throw new DOMException("자동 낭독이 취소됐어요.", "AbortError");
      }
    }
    const provider = item.provider || state.ttsProvider;
    const speakBody = {
      text: item.text,
      ...(item.automatic ? { auto_read: true } : {}),
      ...(item.cacheOnly ? { cache_only: true } : {}),
      speaker: item.speaker || "",
      voice_id: item.voiceId || "",
      lang: item.lang || "",
      provider,
    };
    if (provider === "openai_tts") {
      speakBody.reuse_key = el.chkOpenaiTtsReuse ? Boolean(el.chkOpenaiTtsReuse.checked) : true;
    }
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(speakBody),
      signal: controller ? controller.signal : undefined,
    });
    if (!res.ok) {
      const errObj = await res.json().catch(() => null);
      const err = new Error((errObj && errObj.error) || `HTTP ${res.status}`);
      err.status = res.status;
      throw err;
    }
    if (res.headers?.get?.("X-TTS-Cut") === "1") noteShortVoice(item);
    return res;
  }

  function noteShortVoice(item) {
    if (item.cutNotice) return;
    item.cutNotice = true;
    showToast("대사가 길어 앞부분만 읽어요. 전체 내용은 대화창에 남아 있어요.", "info");
  }

  // 틀 수 있는 주소를 돌려줘요. stream 이면 한 번만 틀 수 있는 표이고, 아니면 다 받은 음성이에요.
  // 이어 틀 수 없는 형식도 같은 합성 건에서 끝까지 받아요.
  async function openTtsStream(item, controller) {
    let got;
    try {
      got = await (await requestTts("/api/tts/stream", item, controller)).json();
    } catch (err) {
      if (controller?.signal.aborted) throw err;
      if (![404, 405].includes(err.status)) err.synthesized = true;
      throw err;
    }
    if (got?.cut) noteShortVoice(item);
    if (got?.whole_url) {
      try {
        if (!String(got.whole_url).startsWith("/api/tts/stream?ticket=")) throw new Error();
        const res = await fetch(got.whole_url, { signal: controller ? controller.signal : undefined });
        if (!res.ok) throw new Error();
        const blob = await res.blob();
        if (!blob.size) throw new Error();
        return { url: URL.createObjectURL(blob), effectiveSpeed: Number(got.speed) || 0, stream: false };
      } catch (errRead) {
        if (controller?.signal.aborted) throw errRead;
        // 이미 합성한 건이라, 표가 만료됐거나 다 받지 못해도 추가 비용이 드는 요청을 하지 않아요.
        const err = new Error("이미 만든 음성을 읽지 못했어요. 한 번 더 재생하면 요금이 들 수 있어요.");
        err.synthesized = true;
        throw err;
      }
    }
    if (!got?.url) {
      const err = new Error("음성 재생 주소를 받지 못했어요. 자동으로 다시 요청하지 않았어요.");
      err.synthesized = true;
      throw err;
    }
    return { url: String(got.url), effectiveSpeed: Number(got.speed) || 0, stream: true };
  }

  async function openTtsWhole(item, controller) {
    const res = await requestTts("/api/tts/speak", item, controller);
    const effectiveSpeed = Number(res.headers.get("X-TTS-Effective-Speed")) || 0;
    return { url: URL.createObjectURL(await res.blob()), effectiveSpeed, stream: false };
  }

  async function openTtsAudio(item, controller) {
    if (item._prefetchKey && item._prefetchKey !== buildTtsCacheKey(item.provider || state.ttsProvider, item.text, item.voiceId || "", item.lang || "", item.speaker)) {
      item._prefetchFailed = false;
      item._prefetchError = null;
      item._prefetchKey = "";
    }
    if (item._prefetchError) {
      throw item._prefetchError;
    }
    if (canStreamTts(item.provider || state.ttsProvider) && !item._prefetchFailed) {
      try {
        const source = await openTtsStream(item, controller);
        if (source) return source;
      } catch (err) {
        if ((controller && controller.signal.aborted) || err.synthesized || TTS_NO_RETRY_STATUS.has(err.status)) throw err;
      }
    }
    return openTtsWhole(item, controller);
  }

  function prefetchNextTtsItem(runId) {
    clearTtsPrefetchTimer();
    if (runId !== state.ttsRunId) return;
    const next = state.ttsQueue[0];
    if (!next || next.previewUrl) {
      cancelTtsPrefetch();
      return;
    }
    const provider = next.provider || state.ttsProvider;
    if (provider === "browser") {
      cancelTtsPrefetch();
      return;
    }
    const nextKey = buildTtsCacheKey(provider, next.text, next.voiceId || "", next.lang || "", next.speaker);
    if (next._prefetchFailed && next._prefetchKey === nextKey) return;
    next._prefetchFailed = false;
    next._prefetchError = null;
    next._prefetchKey = nextKey;
    if (state.ttsBlobCache.has(nextKey)) {
      if (state.ttsPrefetch && state.ttsPrefetch.key !== nextKey) cancelTtsPrefetch();
      return;
    }
    if (state.ttsPrefetch && state.ttsPrefetch.key === nextKey) return;
    cancelTtsPrefetch();
    const controller = typeof AbortController === "function" ? new AbortController() : null;
    const entry = { key: nextKey, controller, source: null, aborted: false, promise: null };
    state.ttsPrefetch = entry;
    // 미리 받기가 실패하면 그 대사 차례에 옛 길로 한 번만 더 해요(키 · 잔액 · 한도 · 시간 초과는 빼요).
    entry.promise = (canStreamTts(provider) ? openTtsStream(next, controller) : Promise.resolve(null))
      .then((source) => source || openTtsWhole(next, controller))
      .then((source) => {
        if (!entry.aborted && runId === state.ttsRunId && (state.ttsPrefetch === entry || entry.claimed)) entry.source = source;
        else dropTtsSource(source);
      })
      .catch((err) => {
        if (!entry.aborted && !controller?.signal.aborted && runId === state.ttsRunId && next._prefetchKey === nextKey) {
          next._prefetchFailed = true;
          next._prefetchError = err || new Error("미리 받은 음성을 읽지 못했어요.");
        }
        if (state.ttsPrefetch === entry) state.ttsPrefetch = null;
      });
  }

  function schedulePrefetchNextTtsItem(runId, delayMs = TTS_PREFETCH_DEBOUNCE_MS) {
    clearTtsPrefetchTimer();
    if (runId !== state.ttsRunId) return;
    state.ttsPrefetchTimer = window.setTimeout(() => {
      state.ttsPrefetchTimer = null;
      prefetchNextTtsItem(runId);
    }, delayMs);
  }

  function cleanupDroppedTtsItem(dropped) {
    if (!dropped || typeof dropped !== "object") return;
    if (dropped.blobUrl) {
      try { URL.revokeObjectURL(dropped.blobUrl); } catch {}
      dropped.blobUrl = "";
    }
    if (!dropped.previewUrl) {
      const p = dropped.provider || state.ttsProvider;
      if (p !== "browser") {
        const k = buildTtsCacheKey(p, dropped.text, dropped.voiceId || "", dropped.lang || "", dropped.speaker);
        cancelTtsPrefetch(k);
      }
    }
  }

  function enqueueTtsItem(item) {
    state.ttsQueue.push(item);
    while (state.ttsQueue.length > TTS_QUEUE_MAX) {
      const dropped = state.ttsQueue.shift();
      cleanupDroppedTtsItem(dropped);
    }
    if (state.ttsPlaying) {
      if (state.ttsQueue.length >= 1) schedulePrefetchNextTtsItem(state.ttsRunId, TTS_PREFETCH_DEBOUNCE_MS);
      reportPilotTtsState();
    }
  }

  // 직접 고른 대사와 다른 사람의 대기는 지켜요. 건너뛰기 전에 이미 받은 다음 줄도 살펴요.
  function cancelDisabledAutoRead() {
    const blocked = speaker => !state.ttsEnabled || !state.ttsAutoPlay || isAutoMuted(speaker);
    if (state.ttsQueue.length) {
      const before = state.ttsQueue;
      state.ttsQueue = before.filter(item => {
        if (!item.automatic || !blocked(item.speaker)) return true;
        cleanupDroppedTtsItem(item);
        return false;
      });
      if (before.length !== state.ttsQueue.length) {
        syncTtsPlayButtons();
        reportPilotTtsState();
      }
    }
    if (state.ttsAutoSpeaker && blocked(state.ttsAutoSpeaker)) skipCurrentTts();
  }

  function stopTts(opts = {}) {
    const isOpts = Boolean(opts && typeof opts === "object");
    const silentReport = isOpts && Boolean(opts.silentReport);
    const keepalive = isOpts && Boolean(opts.keepalive);
    state.ttsRunId += 1;
    stopPilotTtsHeartbeat();
    clearTtsPrefetchTimer();
    const prevQueue = state.ttsQueue;
    state.ttsQueue = [];
    for (const dropped of prevQueue) cleanupDroppedTtsItem(dropped);
    if (state.ttsPrefetch) state.ttsPrefetch.aborted = true;
    cancelTtsPrefetch();
    if (state.ttsAbort) {
      try { state.ttsAbort.abort(); } catch {}
      state.ttsAbort = null;
    }
    if (state.ttsAudio) {
      releaseAudio(state.ttsAudio);
      state.ttsAudio = null;
    }
    if (state.ttsUtterance) {
      try {
        state.ttsUtterance.onend = null;
        state.ttsUtterance.onerror = null;
      } catch {}
      state.ttsUtterance = null;
    }
    try {
      if (window.speechSynthesis && typeof window.speechSynthesis.cancel === "function") {
        window.speechSynthesis.cancel();
      }
    } catch {}
    if (state.ttsWaitResolve) {
      const resolveFn = state.ttsWaitResolve;
      state.ttsWaitResolve = null;
      try { resolveFn(); } catch {}
    }
    state.ttsPlaying = false;
    state.ttsSkipRequested = false;
    state.ttsCurrentKey = "";
    state.ttsAutoSpeaker = "";
    state.ttsCurrentTurnId = "";
    state.ttsCurrentIsLead = false;
    state.ttsCurrentProvider = "";
    state.ttsCurrentEffectiveSpeed = 0;
    syncTtsPlayButtons();
    if (!silentReport) {
      reportPilotTtsState({ keepalive });
    }
  }

  function skipCurrentTts() {
    if (!state.ttsPlaying) return;
    if (!Array.isArray(state.ttsQueue) || state.ttsQueue.length === 0) {
      stopTts();
      return;
    }
    state.ttsSkipRequested = true;
    if (state.ttsAbort) {
      try { state.ttsAbort.abort(); } catch {}
      state.ttsAbort = null;
    }
    if (state.ttsAudio) {
      releaseAudio(state.ttsAudio);
      state.ttsAudio = null;
    }
    if (state.ttsUtterance) {
      try {
        state.ttsUtterance.onend = null;
        state.ttsUtterance.onerror = null;
      } catch {}
      state.ttsUtterance = null;
    }
    try {
      if (window.speechSynthesis && typeof window.speechSynthesis.cancel === "function") {
        window.speechSynthesis.cancel();
      }
    } catch {}
    if (state.ttsWaitResolve) {
      const resolveFn = state.ttsWaitResolve;
      state.ttsWaitResolve = null;
      try { resolveFn(); } catch {}
    }
    syncTtsPlayButtons();
  }

  function handlePageUnloadClientState() {
    stopTts({ silentReport: true });
    clearPilotTypingTimer();
    state.pilotComposing = false;
    state.lastPilotTyping = false;
    state.lastPilotTtsPlaying = false;
    state.lastPilotTtsPending = 0;
    state.lastPilotTtsTurnId = "";
    state.lastPilotTtsIsLead = false;
    if (state.pilotClientUnloadSent) return;
    state.pilotClientUnloadSent = true;
    postPilotClientState(
      { tts_playing: false, tts_pending: 0, turn_id: "", is_lead: false, typing: false },
      { keepalive: true }
    );
  }

  // 스스로 못 튼 까닭만 돌려줘요: "failed"(소리가 나기 전) · "cut"(듣던 중). 다 들었거나 사람이 멈췄으면 빈 값이에요.
  function playAudioUrl(url, runId, playbackRate = 1.0, stream = false) {
    return new Promise((resolve) => {
      if (runId !== state.ttsRunId) { resolve(); return; }
      const AudioCtor = window.Audio;
      if (typeof AudioCtor !== "function") { resolve(); return; }
      const audio = new AudioCtor();
      if (stream) feedAudio(audio, url);
      else audio.src = url;
      audio.volume = state.ttsVolume;
      const rateNum = Number(playbackRate);
      const rate = Number.isFinite(rateNum) ? Math.max(0.5, Math.min(2.0, rateNum)) : 1.0;
      try {
        audio.preservesPitch = true;
      } catch {}
      audio.playbackRate = rate;
      state.ttsAudio = audio;
      let settled = false;
      let timer = null;
      const done = (result) => {
        if (settled) return;
        settled = true;
        if (timer) {
          window.clearTimeout(timer);
          timer = null;
        }
        releaseAudio(audio);
        if (state.ttsAudio === audio) state.ttsAudio = null;
        if (state.ttsWaitResolve === done) state.ttsWaitResolve = null;
        resolve(result);
      };
      const broken = (timedOut = false) => {
        const feed = audio._feed;
        if (audio.currentTime > 0 || (feed && (feed.fed || (feed.status === 200 && feed.cut)))) {
          done({ kind: "cut" });
          return;
        }
        if (timedOut) {
          done({ kind: "no_retry", status: 504, error: "음성 재생 시간이 초과됐어요." });
          return;
        }
        if (feed && TTS_NO_RETRY_STATUS.has(feed.status)) {
          done({ kind: "no_retry", status: feed.status, error: feed.error || `HTTP ${feed.status}` });
          return;
        }
        done({ kind: "failed", status: (feed && feed.status) || 0, error: (feed && feed.error) || "" });
      };
      const armTimeout = (ms) => {
        if (timer) window.clearTimeout(timer);
        timer = window.setTimeout(() => broken(true), ms);
      };
      armTimeout(stream ? TTS_STREAM_STALL_MS : 45000);
      // 흘려 받는 동안은 길이를 몰라요. 소리가 나아가고 있으면 계속 기다려요.
      if (stream) audio.ontimeupdate = () => armTimeout(TTS_STREAM_STALL_MS);
      else audio.onloadedmetadata = () => {
        if (Number.isFinite(audio.duration) && audio.duration > 0) {
          // 느린 배속에서는 실제 재생 시간이 길어지므로 배속으로 나눠 잘림을 막아요.
          armTimeout(Math.max(20000, Math.min(360000, Math.ceil((audio.duration * 1000) / rate) + 10000)));
        }
      };
      state.ttsWaitResolve = done;
      audio.onended = () => (audio._feed && audio._feed.cut ? broken(false) : done());
      audio.onerror = () => broken(false);
      audio.onabort = () => done();
      try {
        const p = audio.play();
        if (p && typeof p.catch === "function") {
          p.catch((err) => {
            if (settled) return; // 그 사이 건너뛰었으면 다음 대사를 멈추지 않아요.
            const isNotAllowed = Boolean(err && (err.name === "NotAllowedError" || /notallowed/i.test(String(err.message || ""))));
            if (isNotAllowed) done();
            else broken(false);
            if (isNotAllowed && runId === state.ttsRunId) {
              if (!state.ttsAutoplayWarned) {
                state.ttsAutoplayWarned = true;
                showToast("화면을 한 번 클릭하면 음성이 재생돼요.", "warn");
              }
              stopTts();
            }
          });
        }
      } catch (err) {
        const isNotAllowed = Boolean(err && (err.name === "NotAllowedError" || /notallowed/i.test(String(err.message || ""))));
        done();
        if (isNotAllowed && runId === state.ttsRunId) {
          if (!state.ttsAutoplayWarned) {
            state.ttsAutoplayWarned = true;
            showToast("화면을 한 번 클릭하면 음성이 재생돼요.", "warn");
          }
          stopTts();
        }
      }
    });
  }

  function playBrowserTts(text, voiceId, lang, runId) {
    return new Promise((resolve) => {
      if (runId !== state.ttsRunId) { resolve(); return; }
      let done = resolve;
      try {
        const synth = window.speechSynthesis;
        const Utt = window.SpeechSynthesisUtterance;
        if (!synth || typeof synth.speak !== "function" || typeof Utt !== "function") {
          resolve();
          return;
        }
        const utt = new Utt(text);
        utt.rate = state.ttsSpeed;
        utt.volume = state.ttsVolume;
        const bcp = mapBcp47(lang);
        if (bcp) utt.lang = bcp;
        if (voiceId && typeof synth.getVoices === "function") {
          const match = synth.getVoices().find((v) => v && (v.voiceURI === voiceId || v.name === voiceId));
          if (match) utt.voice = match;
        }
        let settled = false;
        const timeoutMs = Math.max(15000, String(text || "").length * 450);
        const timer = window.setTimeout(() => {
          try {
            if (typeof synth.cancel === "function") synth.cancel();
          } catch {}
          done();
        }, timeoutMs);
        done = () => {
          if (settled) return;
          settled = true;
          window.clearTimeout(timer);
          try {
            utt.onend = null;
            utt.onerror = null;
          } catch {}
          if (state.ttsUtterance === utt) state.ttsUtterance = null;
          if (state.ttsWaitResolve === done) state.ttsWaitResolve = null;
          resolve();
        };
        state.ttsUtterance = utt;
        state.ttsWaitResolve = done;
        utt.onend = done;
        utt.onerror = done;
        synth.speak(utt);
      } catch {
        done();
      }
    });
  }

  function buildTtsCacheKey(provider, text, voiceId, lang, speaker = "") {
    const speed = clampTtsSpeed(state.ttsSpeed);
    const normLang = lang === "same" || !VALID_TTS_SPEAKER_LANGS.has(lang) ? "" : lang;
    const spec = { provider, text, speed, lang: normLang, speaker };
    if (provider === "elevenlabs") {
      const normVal = el.elevenTextNorm ? String(el.elevenTextNorm.value || "auto").trim().toLowerCase() : "auto";
      spec.voice = voiceId;
      spec.model = el.elevenModel ? (el.elevenModel.value.trim() || DEFAULT_ELEVEN_MODEL) : DEFAULT_ELEVEN_MODEL;
      spec.stability = clampUnit(el.elevenStability ? el.elevenStability.value : 1.0, 1.0);
      spec.similarity = clampUnit(el.elevenSimilarity ? el.elevenSimilarity.value : 1.0, 1.0);
      spec.style = clampUnit(el.elevenStyle ? el.elevenStyle.value : 0.0, 0.0);
      spec.boost = el.chkElevenBoost ? Boolean(el.chkElevenBoost.checked) : true;
      spec.norm = VALID_ELEVEN_NORMS.has(normVal) ? normVal : "auto";
    } else if (provider === "openai_tts") {
      const rawBase = el.openaiTtsBaseUrl ? el.openaiTtsBaseUrl.value.trim() : "";
      spec.base = (rawBase || "https://api.openai.com/v1").replace(/\/+$/, "");
      spec.voice = voiceId || "alloy";
      spec.model = el.openaiTtsModel ? el.openaiTtsModel.value.trim() : "";
    } else if (provider === "voicevox") {
      const rawBase = el.voicevoxBaseUrl ? el.voicevoxBaseUrl.value.trim() : "";
      spec.base = (rawBase || "http://127.0.0.1:50021").replace(/\/+$/, "");
      spec.voice = voiceId || "1";
    }
    return JSON.stringify(spec);
  }

  async function playSingleTtsItem(item, runId) {
    if (runId !== state.ttsRunId) return;
    state.ttsSkipRequested = false;
    if (item.previewUrl) {
      prefetchNextTtsItem(runId);
      await playAudioUrl(item.previewUrl, runId);
      return;
    }
    const provider = item.provider || state.ttsProvider;
    const text = item.text;
    const voiceId = item.voiceId || "";
    const lang = item.lang || "";

    if (provider === "browser") {
      prefetchNextTtsItem(runId);
      await playBrowserTts(text, voiceId, lang, runId);
      return;
    }

    const cacheKey = buildTtsCacheKey(provider, text, voiceId, lang, item.speaker);
    const stopped = () => runId !== state.ttsRunId || state.ttsSkipRequested;
    let source = null;
    const cachedUrl = getTtsBlobCache(cacheKey);
    if (cachedUrl) {
      source = { url: cachedUrl, effectiveSpeed: state.ttsBlobEffectiveSpeed.get(cacheKey) || 0, stream: false };
    } else if (state.ttsPrefetch && state.ttsPrefetch.key === cacheKey) {
      const entry = state.ttsPrefetch;
      state.ttsPrefetch = null;
      entry.claimed = true;
      state.ttsAbort = entry.controller || null;
      await entry.promise;
      if (state.ttsAbort === entry.controller) state.ttsAbort = null;
      if (stopped()) {
        dropTtsSource(entry.source);
        return;
      }
      source = keepTtsSource(cacheKey, entry.source);
    } else if (state.ttsPrefetch) {
      const next = state.ttsQueue[0];
      const nextKey = next && !next.previewUrl && (next.provider || state.ttsProvider) !== "browser"
        ? buildTtsCacheKey(next.provider || state.ttsProvider, next.text, next.voiceId || "", next.lang || "", next.speaker)
        : "";
      if (!nextKey || state.ttsPrefetch.key !== nextKey) cancelTtsPrefetch();
    }

    const open = async (how) => {
      const controller = typeof AbortController === "function" ? new AbortController() : null;
      state.ttsAbort = controller;
      try {
        const got = await how(item, controller);
        if (!stopped()) return keepTtsSource(cacheKey, got);
        dropTtsSource(got);
      } catch (err) {
        if (!stopped()) showToast(`음성 재생 실패: ${formatError(err)}`, "err");
      } finally {
        if (state.ttsAbort === controller) state.ttsAbort = null;
      }
      return null;
    };
    const play = (src) => {
      const resolvedEff = src.effectiveSpeed > 0 ? src.effectiveSpeed : getDefaultEffectiveTtsSpeed(provider, state.ttsSpeed);
      state.ttsCurrentProvider = provider;
      state.ttsCurrentEffectiveSpeed = resolvedEff;
      prefetchNextTtsItem(runId);
      return playAudioUrl(src.url, runId, computeAudioPlaybackRate(provider, state.ttsSpeed, resolvedEff), src.stream);
    };

    if (!source) source = await open(openTtsAudio);
    if (!source || stopped()) return;
    const result = await play(source);
    if (!source.stream || !result || stopped()) return;
    if (result.kind === "cut") {
      // 듣던 대사를 처음부터 다시 틀면 같은 말이 겹치고 값도 또 나가요.
      showToast("음성이 중간에 끊겼어요.", "warn");
      return;
    }
    if (result.kind === "no_retry") {
      showToast(`음성 재생 실패: ${result.error || `HTTP ${result.status}`}`, "err");
      return;
    }
    // 표를 받은 뒤의 실패는 이미 값이 나간 건일 수 있어요. 저장해 둔 소리만 찾아요.
    source = await open((line, control) => openTtsWhole({ ...line, cacheOnly: true }, control));
    if (source && !stopped()) await play(source);
  }

  async function drainTtsQueue() {
    if (state.ttsPlaying) return;
    state.ttsPlaying = true;
    const runId = state.ttsRunId;
    startPilotTtsHeartbeat();
    try {
      while (state.ttsQueue.length > 0 && runId === state.ttsRunId) {
        const item = state.ttsQueue.shift();
        if (!item) continue;
        state.ttsCurrentKey = item.key || "";
        state.ttsAutoSpeaker = item.automatic ? item.speaker : "";
        state.ttsCurrentTurnId = String(item.turnId || "").slice(0, 64);
        state.ttsCurrentIsLead = Boolean(item.isLead);
        syncTtsPlayButtons();
        reportPilotTtsState();
        await playSingleTtsItem(item, runId);
      }
    } catch {
      // 예상치 못한 재생 오류는 finally에서 상태를 정리해 고착 방지
    } finally {
      if (runId === state.ttsRunId) {
        stopPilotTtsHeartbeat();
        state.ttsPlaying = false;
        state.ttsCurrentKey = "";
        state.ttsAutoSpeaker = "";
        state.ttsCurrentTurnId = "";
        state.ttsCurrentIsLead = false;
        state.ttsCurrentProvider = "";
        state.ttsCurrentEffectiveSpeed = 0;
        syncTtsPlayButtons();
        reportPilotTtsState();
      }
    }
  }

  function formatTtsLangName(lang) {
    if (lang === "ja") return "일본어";
    if (lang === "ko") return "한국어";
    if (lang === "en") return "영어";
    return "";
  }

  function notifyMissingTtsLang(hasMsgTts, targetLang) {
    if (hasMsgTts || state.ttsLang === "same") return;
    const want = targetLang || state.ttsLang;
    const langName = formatTtsLangName(want);
    if (langName) {
      showToast(`이 메시지는 ${langName} 음성 대사가 없어 원문으로 읽어요.`, "info");
    }
  }

  function isAutoMuted(speaker, entry = findVoiceMapEntry(speaker)) {
    return entry.muted || pendingMutes.has(normalizeSpeakerName(speaker));
  }

  function resolveTtsTarget(speaker, ignoreMute = false) {
    const entry = findVoiceMapEntry(speaker);
    if (!ignoreMute && isAutoMuted(speaker, entry)) return { allowed: false, reason: "muted" };
    const voiceId = String(entry.voice_id || state.ttsDefaultVoice || "").trim();
    const lang = String(entry.lang || (state.ttsLang === "same" ? "" : state.ttsLang) || "").trim();
    if (state.ttsProvider === "elevenlabs" && !voiceId) return { allowed: false, reason: "no_voice" };
    return { allowed: true, voiceId, lang };
  }

  function tryAutoEnqueueTts(msg, msgKey) {
    if (!state.ttsEnabled || !state.ttsAutoPlay || !msg) return false;
    const speaker = normalizeSpeakerName(msg.speaker || "동행") || "동행";
    const hasMsgTts = typeof msg.tts === "string" && msg.tts.trim().length > 0;
    const clean = stripForTts(hasMsgTts ? msg.tts : (msg.text || ""));
    if (!clean) return false;
    const target = resolveTtsTarget(speaker, false);
    if (!target.allowed) return false;
    notifyMissingTtsLang(hasMsgTts, target.lang);
    const turnId = typeof msg.pilot_turn_id === "string" ? msg.pilot_turn_id.trim().slice(0, 64) : "";
    const msgIdx = typeof msg.pilot_msg_idx === "number" && Number.isInteger(msg.pilot_msg_idx) ? msg.pilot_msg_idx : -1;
    enqueueTtsItem({
      automatic: true,
      key: msgKey || "",
      speaker,
      text: clean,
      voiceId: target.voiceId,
      lang: target.lang,
      provider: state.ttsProvider,
      turnId,
      isLead: Boolean(turnId) && msgIdx === 0,
    });
    syncTtsPlayButtons();
    drainTtsQueue();
    return true;
  }

  function speakMessageManually(msgKey, speaker, rawText, hasMsgTts = false) {
    if (state.ttsPlaying && state.ttsCurrentKey === msgKey) {
      stopTts();
      return;
    }
    const clean = stripForTts(rawText);
    if (!clean) {
      showToast("읽을 대사가 없어요.", "info");
      return;
    }
    const normSpeaker = normalizeSpeakerName(speaker || "동행") || "동행";
    const target = resolveTtsTarget(normSpeaker, true);
    if (!target.allowed) {
      showToast("음성 (TTS) 패널에서 기본 또는 화자별 목소리를 먼저 고르세요.", "warn");
      return;
    }
    notifyMissingTtsLang(hasMsgTts, target.lang);
    stopTts({ silentReport: true });
    enqueueTtsItem({
      key: msgKey,
      speaker: normSpeaker,
      text: clean,
      voiceId: target.voiceId,
      lang: target.lang,
      provider: state.ttsProvider,
      turnId: "",
      isLead: false,
    });
    syncTtsPlayButtons();
    drainTtsQueue();
  }

  function previewSpeakerVoice(speaker) {
    const normSpeaker = normalizeSpeakerName(speaker || "동행") || "동행";
    const entry = findVoiceMapEntry(normSpeaker);
    const voiceId = String(entry.voice_id || state.ttsDefaultVoice || "").trim();
    const lang = String(entry.lang || (state.ttsLang === "same" ? "" : state.ttsLang) || "").trim();
    const sample = lang === "ja" ? "テスト" : (lang === "en" ? "Test" : "테스트");

    if (state.ttsProvider === "browser") {
      stopTts({ silentReport: true });
      enqueueTtsItem({ key: "", speaker: normSpeaker, text: sample, voiceId, lang, provider: "browser" });
      drainTtsQueue();
      return;
    }
    const hit = getActiveTtsVoices().find((v) => v.id === voiceId);
    if (hit && isSafeHttpsUrl(hit.preview_url)) {
      stopTts({ silentReport: true });
      enqueueTtsItem({ key: "", speaker: normSpeaker, text: "", previewUrl: hit.preview_url.trim(), provider: state.ttsProvider });
      drainTtsQueue();
      return;
    }
    if (state.ttsProvider === "elevenlabs" && !voiceId) {
      showToast("먼저 목소리를 고르거나 ID를 입력하세요.", "warn");
      return;
    }
    showToast("무료 미리듣기 URL이 없어 짧은 샘플 1회를 합성해요.", "info");
    stopTts({ silentReport: true });
    enqueueTtsItem({ key: "", speaker: normSpeaker, text: sample, voiceId, lang, provider: state.ttsProvider });
    drainTtsQueue();
  }

  /* ---------- Pilot Mode & Preview Shield ---------- */

  function clampPilotInt(raw, min, max, fallback) {
    const n = parseInt(String(raw ?? ""), 10);
    if (Number.isNaN(n)) return fallback;
    return Math.max(min, Math.min(max, n));
  }

  function applyPreviewShield(raw, opts = {}) {
    const val = String(raw || "").trim();
    if (!VALID_PREVIEW_SHIELDS.has(val)) return;
    state.previewShield = val;
    if (el.previewBox) el.previewBox.dataset.shield = val;
    if (el.previewShieldSelect && opts.from !== "preview") {
      if (opts.forceSync) {
        if (el.previewShieldSelect.value !== val) el.previewShieldSelect.value = val;
      } else {
        setControlValueIfIdle(el.previewShieldSelect, val);
      }
    }
    if (el.pilotShieldSelect && opts.from !== "pilot") {
      if (opts.forceSync) {
        if (el.pilotShieldSelect.value !== val) el.pilotShieldSelect.value = val;
      } else {
        setControlValueIfIdle(el.pilotShieldSelect, val);
      }
    }
    if (el.btnQuickShield) {
      const active = val === "blur" || val === "hide";
      el.btnQuickShield.classList.toggle("active", active);
      el.btnQuickShield.setAttribute("aria-pressed", active ? "true" : "false");
      el.btnQuickShield.dataset.icon = { blur: "blur", hide: "hide" }[val] || "safe";
      el.btnQuickShield.setAttribute(
        "aria-label",
        val === "hide" ? "미리보기 가림: 완전 가리기" : (val === "blur" ? "미리보기 가림: 흐리게" : "미리보기 가림: 그대로")
      );
      el.btnQuickShield.title = val === "hide"
        ? "안심 미리보기: 완전 가리기 (클릭: 그대로)"
        : (val === "blur" ? "안심 미리보기: 흐리게 (클릭: 완전 가리기)" : "안심 미리보기: 그대로 (클릭: 흐리게)");
    }
    if (opts.persistLocal !== false) {
      writeStorage(LS_KEYS.previewShield, val);
    }
    syncPreviewPointModeUi();
  }

  function parsePilotActionTs(tsOrAction) {
    let ts = tsOrAction;
    if (tsOrAction && typeof tsOrAction === "object") {
      if (tsOrAction.ts_ms !== null && tsOrAction.ts_ms !== undefined && tsOrAction.ts_ms !== "") {
        const ms = Number(tsOrAction.ts_ms);
        if (Number.isFinite(ms)) return ms;
      }
      ts = tsOrAction.ts;
    }
    if (typeof ts === "number" && Number.isFinite(ts)) {
      return ts > 1e12 ? ts : ts * 1000;
    }
    if (typeof ts !== "string") return null;
    const s = ts.trim();
    if (!s) return null;
    if (/^\d+(?:\.\d+)?$/.test(s)) {
      const n = Number(s);
      return Number.isFinite(n) ? (n > 1e12 ? n : n * 1000) : null;
    }
    const hm = s.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
    if (hm) {
      const now = new Date();
      const d = new Date(now.getFullYear(), now.getMonth(), now.getDate(), Number(hm[1]), Number(hm[2]), Number(hm[3] || 0));
      let ms = d.getTime();
      if (ms - now.getTime() > 60000) ms -= 24 * 60 * 60 * 1000;
      return ms;
    }
    const parsed = Date.parse(s);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function getPilotClickCoords(action) {
    if (!action || typeof action !== "object") return null;
    if (!PILOT_CLICK_TYPES.has(String(action.type || "").toLowerCase())) return null;
    if (action.x === null || action.x === undefined || action.x === "") return null;
    if (action.y === null || action.y === undefined || action.y === "") return null;
    const nx = Number(action.x);
    const ny = Number(action.y);
    if (!Number.isFinite(nx) || !Number.isFinite(ny)) return null;
    return {
      x: Math.max(0, Math.min(1, nx)),
      y: Math.max(0, Math.min(1, ny)),
    };
  }

  function getPreviewImageRenderRect() {
    const img = el.previewImg;
    const box = el.previewBox;
    if (!img || img.hidden || !box || !img.complete || !(img.naturalWidth > 0) || !(img.naturalHeight > 0)) {
      return null;
    }
    const imgRect = img.getBoundingClientRect();
    const boxRect = box.getBoundingClientRect();
    if (!(imgRect.width > 0) || !(imgRect.height > 0)) {
      return null;
    }
    const nw = img.naturalWidth;
    const nh = img.naturalHeight;
    const scale = Math.min(imgRect.width / nw, imgRect.height / nh);
    const rw = nw * scale;
    const rh = nh * scale;
    const padX = (imgRect.width - rw) / 2;
    const padY = (imgRect.height - rh) / 2;
    const ox = (imgRect.left - boxRect.left) - (box.clientLeft || 0) + padX;
    const oy = (imgRect.top - boxRect.top) - (box.clientTop || 0) + padY;
    const left = boxRect.left + (box.clientLeft || 0) + ox;
    const top = boxRect.top + (box.clientTop || 0) + oy;
    return { left, top, ox, oy, rw, rh };
  }

  function syncPreviewPointModeUi() {
    const enabled = Boolean(state.pilotEnabled);
    if (!enabled && state.previewPointMode) {
      state.previewPointMode = false;
    }
    const active = enabled && Boolean(state.previewPointMode);
    if (el.previewPointRow) el.previewPointRow.hidden = !enabled;
    if (el.btnPreviewPointMode) {
      el.btnPreviewPointMode.hidden = !enabled;
      el.btnPreviewPointMode.disabled = !enabled || Boolean(state.pilotBusy || state.busy);
      el.btnPreviewPointMode.classList.toggle("active", active);
      el.btnPreviewPointMode.setAttribute("aria-pressed", active ? "true" : "false");
    }
    if (el.previewBox) {
      el.previewBox.classList.toggle("is-point-mode", active && state.previewShield !== "hide");
    }
  }

  function handlePreviewImgClick(ev) {
    if (!ev || !(ev.shiftKey || state.previewPointMode)) return;
    if (!state.pilotEnabled || state.previewShield === "hide") return;
    if (state.pilotBusy || state.busy) return;
    if (typeof ev.clientX !== "number" || typeof ev.clientY !== "number") return;
    const rect = getPreviewImageRenderRect();
    if (!rect || !(rect.rw > 0) || !(rect.rh > 0)) return;
    const nx = (ev.clientX - rect.left) / rect.rw;
    const ny = (ev.clientY - rect.top) / rect.rh;
    if (!Number.isFinite(nx) || !Number.isFinite(ny) || nx < 0 || nx > 1 || ny < 0 || ny > 1) return;
    if (typeof ev.preventDefault === "function") ev.preventDefault();
    const hx = Math.max(0, Math.min(1, Number(nx.toFixed(4))));
    const hy = Math.max(0, Math.min(1, Number(ny.toFixed(4))));
    state.pilotPointDot = { x: hx, y: hy, ts: Date.now() };
    renderPilotTargetDot();
    postPilotAction(
      "/api/pilot/step",
      buildPilotHwndBody({ user_text: "여기 눌러줘", hint_x: hx, hint_y: hy }),
      null
    );
  }

  function renderPilotTargetDot() {
    if (state.pilotDotTimer) {
      window.clearTimeout(state.pilotDotTimer);
      state.pilotDotTimer = null;
    }
    const dot = el.pilotTargetDot;
    if (!dot) return;
    const hideDot = () => {
      dot.hidden = true;
      dot.className = "pilot-target-dot";
    };
    const placeDot = (coords, cls) => {
      const rect = getPreviewImageRenderRect();
      if (!rect) {
        hideDot();
        return;
      }
      dot.className = cls;
      dot.style.left = `${(rect.ox + coords.x * rect.rw).toFixed(2)}px`;
      dot.style.top = `${(rect.oy + coords.y * rect.rh).toFixed(2)}px`;
      dot.hidden = false;
    };
    const pending = state.pilot && state.pilot.pending_action;
    const pendingCoords = getPilotClickCoords(pending);
    if (pendingCoords) {
      state.pilotPointDot = null;
      placeDot(pendingCoords, "pilot-target-dot is-pending");
      return;
    }
    const last = state.pilot && state.pilot.last_action;
    const lastDone = Boolean(last && typeof last === "object" && String(last.status || "").toLowerCase() === "done");
    const lastCoords = lastDone ? getPilotClickCoords(last) : null;
    const lastTsMs = lastCoords ? parsePilotActionTs(last) : null;
    if (state.pilotPointDot) {
      const pAge = Date.now() - state.pilotPointDot.ts;
      const superseded = lastTsMs !== null && lastTsMs >= state.pilotPointDot.ts;
      if (!state.pilotEnabled || superseded || pAge < -30000 || pAge > PILOT_DOT_TTL_MS) {
        state.pilotPointDot = null;
      } else {
        placeDot(state.pilotPointDot, "pilot-target-dot is-pending");
        const remain = Math.max(50, PILOT_DOT_TTL_MS - Math.max(0, pAge) + 50);
        state.pilotDotTimer = window.setTimeout(() => {
          state.pilotDotTimer = null;
          renderPilotTargetDot();
        }, remain);
        return;
      }
    }
    if (lastCoords) {
      if (lastTsMs !== null) {
        const age = Date.now() - lastTsMs;
        if (age >= -30000 && age <= PILOT_DOT_TTL_MS) {
          placeDot(lastCoords, "pilot-target-dot is-done");
          const remain = Math.max(50, PILOT_DOT_TTL_MS - Math.max(0, age) + 50);
          state.pilotDotTimer = window.setTimeout(() => {
            state.pilotDotTimer = null;
            renderPilotTargetDot();
          }, remain);
          return;
        }
      }
    }
    hideDot();
  }

  function sanitizePilotCohosts(rawList, streamer) {
    const exclude = normalizeSpeakerName(streamer) || "";
    const out = [];
    const seen = new Set();
    if (!Array.isArray(rawList)) return out;
    for (const item of rawList) {
      const clean = normalizeSpeakerName(item);
      if (!clean || clean === SELF_AVATAR_KEY || clean === exclude || seen.has(clean)) continue;
      seen.add(clean);
      out.push(clean);
      if (out.length >= PILOT_COHOSTS_MAX) break;
    }
    return out;
  }

  function renderSessionMismatchBanner() {
    const banner = el.sessionMismatchBanner;
    if (!banner || !el.sessionMismatchText) return;
    const det = String(state.detectedWatchMode || "").trim();
    const key = `${state.activeSessionId || ""}|${det}`;
    const show = Boolean(state.sessionContextMismatch && det && !state.dismissedMismatchKeys.has(key));
    if (!show) {
      banner.hidden = true;
      return;
    }
    const modeLabel = WATCH_MODE_SHORT[det] || det;
    el.sessionMismatchText.textContent = `다른 화면(${modeLabel})으로 바뀌었어요. 대화가 섞이지 않게 새 방으로 열까요?`;
    banner.hidden = false;
  }

  function renderPilotCohosts(opts = {}) {
    const box = el.pilotCohostsBox;
    if (!box) return;
    const isSolo = state.pilotCohostMode === "solo";
    box.classList.toggle("is-disabled", isSolo);
    box.setAttribute("aria-disabled", isSolo ? "true" : "false");
    const streamer = normalizeSpeakerName(state.pilotSpeaker) || "";
    const base = Array.isArray(opts.speakers) ? opts.speakers : collectTtsSpeakers();
    const candidates = [];
    const seen = new Set();
    const pushCand = (name) => {
      const clean = normalizeSpeakerName(name);
      if (!clean || clean === SELF_AVATAR_KEY || clean === streamer || seen.has(clean)) return;
      seen.add(clean);
      candidates.push(clean);
    };
    base.forEach(pushCand);
    state.pilotCohosts.forEach(pushCand);
    const selectedSet = new Set(state.pilotCohosts);
    if (el.pilotCohostsHint) {
      if (isSolo) {
        el.pilotCohostsHint.textContent = "혼자 진행 모드라 합방 멤버가 반응하지 않아요.";
        el.pilotCohostsHint.hidden = false;
      } else {
        el.pilotCohostsHint.textContent = "선택하지 않으면 다른 활성 캐릭터가 자동으로 함께 반응해요.";
        el.pilotCohostsHint.hidden = state.pilotCohosts.length > 0;
      }
    }
    const sig = JSON.stringify({ streamer, mode: state.pilotCohostMode, candidates, selected: state.pilotCohosts });
    if (!opts.force && sig === state.pilotCohostsSig) {
      state.pendingPilotCohostsRender = false;
      return;
    }
    if (!opts.force && isFocusInside(box)) {
      state.pendingPilotCohostsRender = true;
      return;
    }
    clearChildren(box);
    if (candidates.length === 0) {
      const empty = document.createElement("span");
      empty.className = "hint";
      empty.textContent = "선택할 다른 화자가 없어요.";
      box.appendChild(empty);
      state.pilotCohostsSig = sig;
      state.pendingPilotCohostsRender = false;
      return;
    }
    const frag = document.createDocumentFragment();
    for (const sp of candidates) {
      const isSelected = selectedSet.has(sp);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = isSelected ? "speaker-chip pilot-cohost-chip active" : "speaker-chip pilot-cohost-chip";
      btn.dataset.cohost = sp;
      btn.disabled = isSolo;
      btn.setAttribute("aria-pressed", isSelected ? "true" : "false");
      setChoiceName(btn, sp);
      btn.addEventListener("click", () => {
        if (state.pilotCohostMode === "solo") return;
        const cur = new Set(state.pilotCohosts);
        if (cur.has(sp)) {
          cur.delete(sp);
        } else if (cur.size < PILOT_COHOSTS_MAX) {
          cur.add(sp);
        } else {
          showToast(`합방 멤버는 최대 ${PILOT_COHOSTS_MAX}명까지 선택할 수 있어요.`, "warn");
          return;
        }
        state.pilotCohosts = sanitizePilotCohosts(Array.from(cur), state.pilotSpeaker);
        const patch = { pilot_cohosts: state.pilotCohosts.slice() };
        if (state.pilotCohosts.length > 0 && state.pilotCohostMode === "auto") {
          state.pilotCohostMode = "selected";
          patch.pilot_cohost_mode = "selected";
          if (el.pilotCohostModeSelect) el.pilotCohostModeSelect.value = "selected";
        } else if (state.pilotCohosts.length === 0 && state.pilotCohostMode === "selected") {
          state.pilotCohostMode = "auto";
          patch.pilot_cohost_mode = "auto";
          if (el.pilotCohostModeSelect) el.pilotCohostModeSelect.value = "auto";
        }
        renderPilotCohosts({ force: true });
        const nextBtn = Array.from(box.querySelectorAll(".pilot-cohost-chip")).find((b) => b.dataset.cohost === sp);
        if (nextBtn && typeof nextBtn.focus === "function") nextBtn.focus();
        savePartialConfig(patch, null);
      });
      frag.appendChild(btn);
    }
    box.appendChild(frag);
    state.pilotCohostsSig = sig;
    state.pendingPilotCohostsRender = false;
  }

  function renderPilotSpeakerSelect(opts = {}) {
    const base = Array.isArray(opts.speakers) ? opts.speakers : collectTtsSpeakers();
    const saved = normalizeSpeakerName(state.pilotSpeaker) || "";
    const items = [];
    const seen = new Set();
    for (const sp of base) {
      const clean = normalizeSpeakerName(sp);
      if (!clean || clean === SELF_AVATAR_KEY || seen.has(clean)) continue;
      seen.add(clean);
      items.push(clean);
    }
    if (saved && saved !== SELF_AVATAR_KEY && !seen.has(saved)) {
      items.push(saved);
    }
    renderPilotCohosts({ speakers: items, force: opts.force });
    const sel = el.pilotSpeakerSelect;
    if (!sel) return;
    const sig = JSON.stringify({ saved, items });
    if (!opts.force && sig === state.pilotSpeakerSig) {
      state.pendingPilotSpeakerRender = false;
      return;
    }
    if (!opts.force && isFocusInside(sel)) {
      state.pendingPilotSpeakerRender = true;
      return;
    }
    clearChildren(sel);
    const frag = document.createDocumentFragment();
    const autoOpt = document.createElement("option");
    autoOpt.value = "";
    autoOpt.textContent = "자동 (다 같이)";
    frag.appendChild(autoOpt);
    for (const sp of items) {
      const opt = document.createElement("option");
      opt.value = sp;
      opt.textContent = sp;
      frag.appendChild(opt);
    }
    sel.appendChild(frag);
    sel.value = saved && saved !== SELF_AVATAR_KEY ? saved : "";
    state.pilotSpeakerSig = sig;
    state.pendingPilotSpeakerRender = false;
  }

  function formatPilotActionDetail(action) {
    if (!action || typeof action !== "object") return "";
    const t = String(action.type || "").toLowerCase();
    const coords = getPilotClickCoords(action);
    const parts = [];
    if (t === "scroll") {
      const dir = String(action.direction || "down").toLowerCase() === "up" ? "위" : "아래";
      const amt = Math.max(1, Number(action.amount) || 3);
      parts.push(`스크롤 ${dir} ${amt}칸`);
      if (coords) parts.push(`${Math.round(coords.x * 100)}%, ${Math.round(coords.y * 100)}%`);
    } else if (coords) {
      const verb = t === "right_click" ? "우클릭" : (t === "double_click" ? "더블클릭" : "클릭");
      parts.push(`${verb} ${Math.round(coords.x * 100)}%, ${Math.round(coords.y * 100)}%`);
    }
    const key = String(action.key || "").trim();
    if (key) parts.push(`키 ${key}`);
    return parts.length > 0 ? `(${parts.join(" · ")})` : "";
  }

  function resolvePilotPhase(p, enabled, autoRunning, pending) {
    const raw = p && p.phase !== undefined && p.phase !== null ? String(p.phase).trim() : "";
    if (raw && Object.prototype.hasOwnProperty.call(PILOT_PHASE_LABELS, raw)) {
      if (raw === "off" && (autoRunning || pending)) {
        return pending ? "pending_confirm" : "running";
      }
      if (raw === "off" && enabled && !autoRunning && !pending) return "idle";
      return raw;
    }
    if (pending) return "pending_confirm";
    if (autoRunning) return "running";
    return enabled ? "idle" : "off";
  }

  function clearPilotTypingTimer() {
    if (state.pilotTypingTimer) {
      window.clearTimeout(state.pilotTypingTimer);
      state.pilotTypingTimer = null;
    }
  }

  function reportPilotTyping(isTyping, immediate = false) {
    if (!isTyping) {
      clearPilotTypingTimer();
      if (!state.lastPilotTyping) return;
      state.lastPilotTyping = false;
      syncTopStatusPill();
      postPilotClientState({ typing: false });
      return;
    }
    const p = state.pilot;
    const pilotRelevant = Boolean(
      state.pilotEnabled || (p && (p.auto_running || p.has_deferred_action || p.resume_auto_after_pending))
    );
    if (!pilotRelevant) return;
    clearPilotTypingTimer();
    state.pilotTypingTimer = window.setTimeout(() => {
      state.pilotTypingTimer = null;
      reportPilotTyping(false, true);
    }, PILOT_TYPING_IDLE_MS);
    const now = Date.now();
    if (!state.lastPilotTyping || immediate || now - state.lastPilotTypingSentAt >= PILOT_TYPING_THROTTLE_MS) {
      state.lastPilotTyping = true;
      state.lastPilotTypingSentAt = now;
      syncTopStatusPill();
      postPilotClientState({ typing: true });
    }
  }

  function renderPilotUi() {
    const enabled = Boolean(state.pilotEnabled);
    const busy = Boolean(state.pilotBusy);
    const p = state.pilot || {};
    const autoRunning = Boolean(p.auto_running);
    const count = Math.max(0, Number(p.action_count) || 0);
    const maxAct = clampPilotInt(p.max_actions, 1, 200, state.pilotMaxActions || 30);
    const pending = p.pending_action && typeof p.pending_action === "object" ? p.pending_action : null;
    const last = p.last_action && typeof p.last_action === "object" ? p.last_action : null;
    const lastErr = String(p.last_error || "").trim();
    const resumePending = Boolean(p.resume_auto_after_pending && pending);
    const autoActive = autoRunning || resumePending;
    const phase = resolvePilotPhase(p, enabled, autoRunning, pending);

    if (el.pilotCountBadge) {
      el.pilotCountBadge.textContent = `${count} / ${maxAct}`;
    }
    if (el.pilotCallLimitHint) {
      const inputMaxCalls = el.maxCalls ? parseInt(String(el.maxCalls.value || ""), 10) : NaN;
      const maxCalls = Number.isFinite(inputMaxCalls) && inputMaxCalls > 0
        ? inputMaxCalls
        : Math.max(1, Number(state.maxCalls) || 60);
      if (maxCalls < maxAct) {
        el.pilotCallLimitHint.textContent = `총 전송 한도(${maxCalls})가 최대 연속 클릭(${maxAct})보다 작아 먼저 멈출 수 있어요.`;
        el.pilotCallLimitHint.hidden = false;
      } else {
        el.pilotCallLimitHint.hidden = true;
      }
    }
    const aiBusy = busy || Boolean(state.busy);
    if (el.btnPilotStep) el.btnPilotStep.disabled = !enabled || aiBusy;
    if (el.btnPilotAdvance) el.btnPilotAdvance.disabled = !enabled || busy;
    if (el.btnPilotStart) el.btnPilotStart.disabled = !enabled || aiBusy || autoActive;
    if (el.btnPilotStop) {
      el.btnPilotStop.disabled = !autoActive;
      el.btnPilotStop.classList.toggle("is-running", autoActive);
    }
    if (el.btnPilotReset) el.btnPilotReset.disabled = busy;

    if (el.pilotQuickActions) el.pilotQuickActions.hidden = !enabled && !autoActive;
    if (el.btnQuickPilotStep) {
      el.btnQuickPilotStep.hidden = !enabled;
      el.btnQuickPilotStep.disabled = !enabled || aiBusy;
    }
    if (el.btnQuickPilotStart) {
      el.btnQuickPilotStart.hidden = !enabled || autoActive;
      el.btnQuickPilotStart.disabled = !enabled || aiBusy || autoActive;
    }
    if (el.btnQuickPilotStop) el.btnQuickPilotStop.hidden = !autoActive;
    if (el.btnQuickPilotAdvance) {
      el.btnQuickPilotAdvance.hidden = !enabled;
      el.btnQuickPilotAdvance.disabled = !enabled || busy;
    }
    if (el.pilotQuickStatus) {
      const showStatus = enabled || autoActive;
      const pipelineActive = Boolean(p.pipeline_active);
      const keepPhase =
        phase === "thinking" ||
        phase === "waiting_tts" ||
        phase === "waiting_typing" ||
        phase === "pending_confirm" ||
        phase === "paused";
      const label = (pipelineActive && !keepPhase) ? "다음 화면 준비 중" : (PILOT_PHASE_LABELS[phase] || "");
      el.pilotQuickStatus.hidden = !showStatus || !label;
      el.pilotQuickStatus.textContent = label;
      el.pilotQuickStatus.dataset.phase = (pipelineActive && !keepPhase) ? "thinking" : phase;
    }

    if (el.pilotConfirmBanner && el.pilotConfirmText) {
      if (pending) {
        const who = normalizeSpeakerName(pending.speaker) || String(pending.speaker || "").trim() || "AI";
        const desc = String(pending.reason || pending.type || "").trim() || "다음 동작";
        const detail = formatPilotActionDetail(pending);
        const isAskUser = String(pending.type || "").toLowerCase() === "ask_user";
        el.pilotConfirmText.textContent = `${who}이(가) 이 동작을 진행할까요? — ${desc}${detail ? ` ${detail}` : ""}`;
        if (el.btnPilotApprove) {
          el.btnPilotApprove.hidden = isAskUser;
          el.btnPilotApprove.disabled = busy;
        }
        if (el.btnPilotReject) {
          el.btnPilotReject.textContent = isAskUser ? "확인 (직접 진행)" : "건너뛰기";
          el.btnPilotReject.disabled = busy;
        }
        el.pilotConfirmBanner.hidden = false;
      } else {
        el.pilotConfirmBanner.hidden = true;
      }
    }

    if (el.pilotStatusText) {
      const isWaitPhase = phase === "thinking" || phase === "waiting_tts" || phase === "waiting_typing";
      if (lastErr && !isWaitPhase) {
        el.pilotStatusText.className = "inline-result pilot-status is-err";
        el.pilotStatusText.textContent = `오류: ${lastErr}`;
      } else if (pending || phase === "pending_confirm") {
        el.pilotStatusText.className = "inline-result pilot-status is-warn";
        const reason = pending ? (String(pending.reason || pending.type || "").trim() || "동작 승인 필요") : "동작 승인 필요";
        el.pilotStatusText.textContent = `확인 대기: ${reason}`;
      } else if (isWaitPhase) {
        el.pilotStatusText.className = "inline-result pilot-status is-ok";
        el.pilotStatusText.textContent = lastErr ? `${PILOT_PHASE_LABELS[phase]} · 오류: ${lastErr}` : PILOT_PHASE_LABELS[phase];
      } else if (autoRunning || phase === "running") {
        el.pilotStatusText.className = "inline-result pilot-status is-ok";
        const nextSec = p.next_in_sec !== null && p.next_in_sec !== undefined ? Number(p.next_in_sec) : NaN;
        el.pilotStatusText.textContent = Number.isFinite(nextSec) && nextSec > 0
          ? `자동 진행 중 (약 ${Math.ceil(nextSec)}초 뒤)`
          : "자동 진행 중";
      } else if (phase === "paused") {
        el.pilotStatusText.className = "inline-result pilot-status is-warn";
        el.pilotStatusText.textContent = "일시정지";
      } else if (!enabled || phase === "off") {
        el.pilotStatusText.className = "inline-result pilot-status";
        el.pilotStatusText.textContent = "꺼짐";
      } else if (last) {
        el.pilotStatusText.className = "inline-result pilot-status";
        const reason = String(last.reason || last.type || "").trim();
        el.pilotStatusText.textContent = reason ? `대기 중 · 최근: ${reason}` : "대기 중";
      } else {
        el.pilotStatusText.className = "inline-result pilot-status";
        el.pilotStatusText.textContent = "대기 중";
      }
    }

    if (el.pilotLastAction) {
      const summary = String(p.last_action_summary || "").trim();
      const lat = formatPilotLatencyBreakdown(p.last_latency_breakdown);
      let baseText = summary;
      if (!baseText && last) {
        const t = String(last.type || "").trim();
        const detail = formatPilotActionDetail(last);
        const st = String(last.status || "").trim();
        baseText = [t, detail, st].filter(Boolean).join(" ");
      }
      const line = baseText ? (lat ? `${baseText} (${lat})` : baseText) : (lat ? `지연: ${lat}` : "최근 동작 없음");
      el.pilotLastAction.textContent = line;
      el.pilotLastAction.title = line;
    }

    if (el.chatInput) {
      el.chatInput.placeholder = pending ? CHAT_INPUT_PLACEHOLDER_PENDING : CHAT_INPUT_PLACEHOLDER_DEFAULT;
    }

    syncPreviewPointModeUi();
    renderPilotTargetDot();
    syncBrandLiveState();
    syncStudioControls();
    syncTopStatusPill();
    syncComposerStackHeight();
  }

  function applyPilotConfig(cfg, opts = {}) {
    if (!cfg || typeof cfg !== "object") return;
    const force = Boolean(opts.forceControls);
    const onlyPatched = Boolean(opts.onlyPatched);
    const fk = (k) => (onlyPatched ? force && cfg[k] !== undefined : force);
    if (cfg.pilot_enabled !== undefined) state.pilotEnabled = Boolean(cfg.pilot_enabled);
    if (cfg.pilot_speaker !== undefined) state.pilotSpeaker = normalizeSpeakerName(cfg.pilot_speaker) || "";
    if (cfg.pilot_cohost_mode !== undefined && VALID_PILOT_COHOST_MODES.has(String(cfg.pilot_cohost_mode))) {
      state.pilotCohostMode = String(cfg.pilot_cohost_mode);
    }
    if (Array.isArray(cfg.pilot_cohosts)) {
      state.pilotCohosts = sanitizePilotCohosts(cfg.pilot_cohosts, state.pilotSpeaker);
    } else if (cfg.pilot_speaker !== undefined) {
      state.pilotCohosts = sanitizePilotCohosts(state.pilotCohosts, state.pilotSpeaker);
    }
    if (cfg.pilot_read_mode !== undefined && VALID_PILOT_READ_MODES.has(String(cfg.pilot_read_mode))) {
      state.pilotReadMode = String(cfg.pilot_read_mode);
    }
    if (cfg.pilot_reasoning_effort !== undefined) {
      const re = String(cfg.pilot_reasoning_effort || "");
      state.pilotReasoningEffort = VALID_PILOT_REASONING_EFFORTS.has(re) ? re : "";
    }
    if (cfg.pilot_wait_tts !== undefined) state.pilotWaitTts = Boolean(cfg.pilot_wait_tts);
    if (cfg.pilot_interval_sec !== undefined && (force || document.activeElement !== el.pilotInterval)) {
      state.pilotIntervalSec = clampPilotInt(cfg.pilot_interval_sec, 3, 30, 5);
    }
    if (cfg.pilot_max_actions !== undefined && (force || document.activeElement !== el.pilotMaxActions)) {
      state.pilotMaxActions = clampPilotInt(cfg.pilot_max_actions, 1, 200, 30);
      if (state.pilot && !state.pilot.auto_running) {
        state.pilot.max_actions = state.pilotMaxActions;
      }
    }
    if (cfg.pilot_confirm_choices !== undefined) state.pilotConfirmChoices = Boolean(cfg.pilot_confirm_choices);
    if (cfg.pilot_grid_overlay !== undefined) state.pilotGridOverlay = Boolean(cfg.pilot_grid_overlay);
    if (cfg.pilot_pause_on_mouse !== undefined) state.pilotPauseOnMouse = Boolean(cfg.pilot_pause_on_mouse);
    if (cfg.preview_shield !== undefined) applyPreviewShield(cfg.preview_shield, { persistLocal: true, forceSync: force });

    setCheckboxIfIdle(el.chkPilotEnabled, state.pilotEnabled, fk("pilot_enabled"));
    setControlValueIfIdle(el.pilotCohostModeSelect, state.pilotCohostMode, fk("pilot_cohost_mode"));
    setControlValueIfIdle(el.pilotReadModeSelect, state.pilotReadMode, fk("pilot_read_mode"));
    setControlValueIfIdle(el.pilotReasoningSelect, state.pilotReasoningEffort, fk("pilot_reasoning_effort"));
    setCheckboxIfIdle(el.pilotWaitTtsCheck, state.pilotWaitTts, fk("pilot_wait_tts"));
    setControlValueIfIdle(el.pilotInterval, state.pilotIntervalSec, fk("pilot_interval_sec"));
    setControlValueIfIdle(el.pilotMaxActions, state.pilotMaxActions, fk("pilot_max_actions"));
    setCheckboxIfIdle(el.chkPilotConfirmChoices, state.pilotConfirmChoices, fk("pilot_confirm_choices"));
    setCheckboxIfIdle(el.chkPilotGrid, state.pilotGridOverlay, fk("pilot_grid_overlay"));
    setCheckboxIfIdle(el.chkPilotPauseMouse, state.pilotPauseOnMouse, fk("pilot_pause_on_mouse"));
    if (!onlyPatched || cfg.pilot_speaker !== undefined || cfg.pilot_cohosts !== undefined || cfg.pilot_cohost_mode !== undefined) {
      renderPilotSpeakerSelect({ force: fk("pilot_speaker") || fk("pilot_cohosts") || fk("pilot_cohost_mode") });
    }
    renderPilotUi();
    syncPreviewPolling();
  }

  function applyPilotState(pilot) {
    if (!pilot || typeof pilot !== "object") return;
    const autoRunning = Boolean(pilot.auto_running);
    const hasDeferred = Boolean(pilot.has_deferred_action);
    const resumePending = Boolean(pilot.resume_auto_after_pending);
    if (autoRunning || hasDeferred || resumePending) state.pilotStopUnloadSent = false;
    const rawPhase = pilot.phase !== undefined && pilot.phase !== null ? String(pilot.phase).trim() : "";
    state.pilot = {
      auto_running: autoRunning,
      action_count: Math.max(0, Number(pilot.action_count) || 0),
      max_actions: clampPilotInt(pilot.max_actions, 1, 200, state.pilotMaxActions || 30),
      pending_action: pilot.pending_action && typeof pilot.pending_action === "object" ? pilot.pending_action : null,
      last_action: pilot.last_action && typeof pilot.last_action === "object" ? pilot.last_action : null,
      last_error: String(pilot.last_error || ""),
      next_in_sec: pilot.next_in_sec !== undefined ? pilot.next_in_sec : null,
      phase: Object.prototype.hasOwnProperty.call(PILOT_PHASE_LABELS, rawPhase) ? rawPhase : "",
      turn_id: typeof pilot.turn_id === "string" ? pilot.turn_id.slice(0, 64) : "",
      has_deferred_action: hasDeferred,
      resume_auto_after_pending: resumePending,
      pause_on_mouse: pilot.pause_on_mouse !== undefined ? Boolean(pilot.pause_on_mouse) : state.pilotPauseOnMouse,
      last_action_summary: typeof pilot.last_action_summary === "string" ? pilot.last_action_summary.trim() : "",
      last_latency_breakdown: pilot.last_latency_breakdown && typeof pilot.last_latency_breakdown === "object"
        ? { ...pilot.last_latency_breakdown }
        : null,
      pipeline_active: Boolean(pilot.pipeline_active),
    };
    renderPilotUi();
    syncWindowSelection();
    syncPreviewPolling();
  }

  function buildPilotHwndBody(extra = {}) {
    // 고른 창이 없으면 0 을 보내 서버가 지난 창을 대신 쓰지 않고 다시 고르라고 답하게 해요.
    return { hwnd: getValidTargetHwnd(), ...extra };
  }

  async function postPilotAction(path, body, okMsg, opts = {}) {
    if (state.pilotBusy && !opts.allowWhileBusy) return false;
    const manageBusy = !opts.allowWhileBusy;
    if (manageBusy) {
      state.pilotBusy = true;
      renderPilotUi();
    }
    try {
      const request = path === "/api/pilot/step" ? { ...body, session_id: chatRoomId() } : body;
      const res = await apiFetch(path, { method: "POST", body: request });
      if (res && typeof res === "object" && res.ok === false) {
        throw new Error(res.error || "대리 플레이 요청에 실패했어요.");
      }
      if (res && res.state && typeof res.state === "object") applyState(res.state);
      if (res && res.pilot && typeof res.pilot === "object") applyPilotState(res.pilot);
      if (res && typeof res === "object" && res.accepted === false) {
        showToast(res.reason || res.error || "요청이 처리되지 않았어요.", "info");
        return false;
      }
      if (path === "/api/pilot/start") state.pilotStopUnloadSent = false;
      if (path === "/api/pilot/step" || path === "/api/pilot/advance" || path === "/api/pilot/confirm") {
        if (el.chkPreview && el.chkPreview.checked) refreshPreviewOnce({ force: true });
      }
      syncPreviewPolling();
      if (okMsg) showToast(okMsg, "ok");
      return true;
    } catch (err) {
      showToast(`대리 플레이 오류: ${formatError(err)}`, "err");
      return false;
    } finally {
      if (manageBusy) {
        state.pilotBusy = false;
        renderPilotUi();
      }
    }
  }

  function formatPilotLatencyBreakdown(b) {
    if (!b || typeof b !== "object") return "";
    const parts = [];
    const pushMs = (label, val) => {
      if (val === null || val === undefined || val === "") return;
      const n = Number(val);
      if (Number.isFinite(n) && n >= 0) parts.push(`${label} ${Math.round(n)}ms`);
    };
    pushMs("TTFT", b.ttft_ms);
    pushMs("LLM", b.llm_ms);
    pushMs("보정", b.tts_repair_ms);
    pushMs("음성", b.tts_wait_ms);
    pushMs("안정", b.settle_ms);
    return parts.join(" · ");
  }

  function formatPilotLogEntry(entry) {
    if (!entry || typeof entry !== "object") return "";
    const rawTs = String(entry.ts || "").trim();
    const tsShort = rawTs.includes("T") ? rawTs.split("T")[1].slice(0, 8) : rawTs;
    const rawType = String(entry.type || "-").trim() || "-";
    let type = rawType;
    if (rawType.toLowerCase() === "scroll") {
      const dir = String(entry.direction || "").trim().toLowerCase();
      const amtNum = Number(entry.amount);
      const amtStr = Number.isFinite(amtNum) && amtNum !== 0 ? ` ×${Math.abs(Math.round(amtNum))}` : "";
      type = dir ? `scroll ${dir}${amtStr}` : `scroll${amtStr}`;
    }
    const detail = formatPilotActionDetail(entry);
    const status = String(entry.status || "-").trim() || "-";
    const meta = [];
    const pushMs = (label, val) => {
      if (val === null || val === undefined || val === "") return;
      const n = Number(val);
      if (Number.isFinite(n) && n >= 0) meta.push(`${label} ${Math.round(n)}ms`);
    };
    pushMs("ttft", entry.ttft_ms);
    pushMs("llm", entry.llm_ms);
    pushMs("repair", entry.tts_repair_ms);
    pushMs("tts", entry.tts_wait_ms);
    pushMs("settle", entry.settle_ms);
    if (entry.latency_ms !== null && entry.latency_ms !== undefined && entry.llm_ms === undefined) {
      pushMs("total", entry.latency_ms);
    }
    if (entry.mean_diff !== null && entry.mean_diff !== undefined) {
      const md = Number(entry.mean_diff);
      if (Number.isFinite(md)) meta.push(`diff ${md.toFixed(1)}`);
    }
    const err = String(entry.error || "").trim();
    const head = tsShort ? `[${tsShort}]` : "[-]";
    const body = [head, type, detail, status].filter(Boolean).join(" ");
    const tail = meta.length ? ` · ${meta.join(", ")}` : "";
    return err ? `${body}${tail} · ${err}` : `${body}${tail}`;
  }

  async function loadPilotLog() {
    if (!el.pilotLogList || state.pilotLogLoading) return;
    state.pilotLogLoading = true;
    if (el.btnPilotLogRefresh) el.btnPilotLogRefresh.disabled = true;
    clearChildren(el.pilotLogList);
    const loading = document.createElement("div");
    loading.className = "hint";
    loading.textContent = "로그를 불러오는 중...";
    el.pilotLogList.appendChild(loading);
    try {
      const res = await apiFetch("/api/pilot/log?limit=30");
      if (res && res.ok === false) {
        throw new Error(res.error || "로그를 불러오지 못했어요.");
      }
      const entries = res && Array.isArray(res.entries) ? res.entries : [];
      const total = res && Number.isFinite(Number(res.total)) ? Number(res.total) : entries.length;
      if (el.pilotLogMeta) {
        el.pilotLogMeta.textContent = `최근 ${entries.length}건 / 전체 ${total.toLocaleString("ko-KR")}건`;
      }
      clearChildren(el.pilotLogList);
      if (entries.length === 0) {
        state.pilotLogLastText = "";
        const empty = document.createElement("div");
        empty.className = "hint";
        empty.textContent = "기록된 대리 플레이 로그가 없어요.";
        el.pilotLogList.appendChild(empty);
        return;
      }
      const lines = [];
      const frag = document.createDocumentFragment();
      for (const entry of entries) {
        const line = formatPilotLogEntry(entry);
        if (!line) continue;
        lines.push(line);
        const row = document.createElement("div");
        const st = String((entry && entry.status) || "").toLowerCase();
        row.className = st === "error" || st === "failed"
          ? "pilot-log-row is-err"
          : (st === "cancelled" || st === "blocked" ? "pilot-log-row is-warn" : "pilot-log-row");
        row.textContent = line;
        frag.appendChild(row);
      }
      state.pilotLogLastText = lines.join("\n");
      el.pilotLogList.appendChild(frag);
    } catch (err) {
      state.pilotLogLastText = "";
      clearChildren(el.pilotLogList);
      const errNode = document.createElement("div");
      errNode.className = "hint is-err";
      errNode.textContent = `로그 불러오기 실패: ${formatError(err)}`;
      el.pilotLogList.appendChild(errNode);
    } finally {
      state.pilotLogLoading = false;
      if (el.btnPilotLogRefresh) el.btnPilotLogRefresh.disabled = false;
    }
  }

  function openPilotLogModal() {
    if (!el.pilotLogModal) return;
    state.pilotLogPrevFocus = document.activeElement;
    el.pilotLogModal.hidden = false;
    syncNoticeSlot();
    if (el.btnPilotLogClose && typeof el.btnPilotLogClose.focus === "function") {
      el.btnPilotLogClose.focus();
    }
    loadPilotLog();
  }

  function closePilotLogModal() {
    if (!el.pilotLogModal || el.pilotLogModal.hidden) return;
    el.pilotLogModal.hidden = true;
    syncNoticeSlot();
    const prev = state.pilotLogPrevFocus;
    state.pilotLogPrevFocus = null;
    if (prev && typeof prev.focus === "function") prev.focus();
  }

  function openShortcutsModal() {
    if (!el.shortcutsModal) return;
    state.shortcutsPrevFocus = document.activeElement;
    el.shortcutsModal.hidden = false;
    syncNoticeSlot();
    const list = el.shortcutsModal.querySelector(".shortcuts-list");
    if (list) list.scrollTop = 0;
    if (el.btnShortcutsClose && typeof el.btnShortcutsClose.focus === "function") {
      el.btnShortcutsClose.focus();
    }
  }

  function closeShortcutsModal() {
    if (!el.shortcutsModal || el.shortcutsModal.hidden) return;
    el.shortcutsModal.hidden = true;
    syncNoticeSlot();
    const prev = state.shortcutsPrevFocus;
    state.shortcutsPrevFocus = null;
    if (prev && typeof prev.focus === "function") prev.focus();
  }

  function getOpenModal() {
    return document.querySelector(".modal-backdrop:not([hidden])");
  }

  function canCaptureKey(ev) {
    return !ev.isComposing && !isEditableTarget(ev.target) && !getOpenModal();
  }

  function trapModalTab(ev) {
    const modal = getOpenModal();
    if (!modal || ev.key !== "Tab") return false;
    const items = Array.from(
      modal.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")
    ).filter((n) => !n.disabled && !n.hidden && n.offsetParent !== null);
    if (items.length === 0) {
      ev.preventDefault();
      return true;
    }
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (!modal.contains(active)) {
      ev.preventDefault();
      first.focus();
    } else if (ev.shiftKey && active === first) {
      ev.preventDefault();
      last.focus();
    } else if (!ev.shiftKey && active === last) {
      ev.preventDefault();
      first.focus();
    }
    return true;
  }

  function isEditableTarget(target) {
    const node = target || document.activeElement;
    if (!node || !node.tagName) return false;
    const tag = String(node.tagName).toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "OPTION") return true;
    return Boolean(node.isContentEditable);
  }

  function stopPilot() {
    return postPilotAction("/api/pilot/stop", {}, "자동 진행을 멈췄어요.", { allowWhileBusy: true });
  }

  function bindPilotEvents() {
    if (el.previewShieldSelect) {
      el.previewShieldSelect.addEventListener("change", () => {
        const val = el.previewShieldSelect.value;
        if (!VALID_PREVIEW_SHIELDS.has(val)) return;
        applyPreviewShield(val, { from: "preview", forceSync: true, persistLocal: true });
        savePartialConfig({ preview_shield: val }, null);
      });
    }
    if (el.pilotShieldSelect) {
      el.pilotShieldSelect.addEventListener("change", () => {
        const val = el.pilotShieldSelect.value;
        if (!VALID_PREVIEW_SHIELDS.has(val)) return;
        applyPreviewShield(val, { from: "pilot", forceSync: true, persistLocal: true });
        savePartialConfig({ preview_shield: val }, null);
      });
    }
    if (el.chkPilotEnabled) {
      el.chkPilotEnabled.addEventListener("change", () => {
        state.pilotEnabled = Boolean(el.chkPilotEnabled.checked);
        if (!state.pilotEnabled && state.pilot && state.pilot.auto_running) {
          stopPilot();
        }
        renderPilotUi();
        syncPreviewPolling();
        savePartialConfig({ pilot_enabled: state.pilotEnabled }, state.pilotEnabled ? "대리 플레이를 켰어요." : "대리 플레이를 껐어요.");
      });
    }
    if (el.pilotSpeakerSelect) {
      el.pilotSpeakerSelect.addEventListener("change", () => {
        state.pilotSpeaker = normalizeSpeakerName(el.pilotSpeakerSelect.value) || "";
        const prevCohosts = JSON.stringify(state.pilotCohosts);
        state.pilotCohosts = sanitizePilotCohosts(state.pilotCohosts, state.pilotSpeaker);
        renderPilotCohosts({ force: true });
        const patch = { pilot_speaker: state.pilotSpeaker };
        if (JSON.stringify(state.pilotCohosts) !== prevCohosts) {
          patch.pilot_cohosts = state.pilotCohosts.slice();
        }
        savePartialConfig(patch, null);
      });
    }
    if (el.pilotCohostModeSelect) {
      el.pilotCohostModeSelect.addEventListener("change", () => {
        const val = String(el.pilotCohostModeSelect.value || "");
        if (!VALID_PILOT_COHOST_MODES.has(val)) return;
        state.pilotCohostMode = val;
        const patch = { pilot_cohost_mode: val };
        if (val === "auto" && state.pilotCohosts.length > 0) {
          state.pilotCohosts = [];
          patch.pilot_cohosts = [];
        }
        renderPilotCohosts({ force: true });
        savePartialConfig(patch, null);
      });
    }
    if (el.pilotReadModeSelect) {
      el.pilotReadModeSelect.addEventListener("change", () => {
        const val = String(el.pilotReadModeSelect.value || "");
        if (!VALID_PILOT_READ_MODES.has(val)) return;
        state.pilotReadMode = val;
        savePartialConfig({ pilot_read_mode: val }, null);
      });
    }
    if (el.pilotReasoningSelect) {
      el.pilotReasoningSelect.addEventListener("change", () => {
        const val = String(el.pilotReasoningSelect.value || "");
        if (!VALID_PILOT_REASONING_EFFORTS.has(val)) return;
        state.pilotReasoningEffort = val;
        savePartialConfig({ pilot_reasoning_effort: val }, null);
      });
    }
    if (el.pilotWaitTtsCheck) {
      el.pilotWaitTtsCheck.addEventListener("change", () => {
        state.pilotWaitTts = Boolean(el.pilotWaitTtsCheck.checked);
        savePartialConfig({ pilot_wait_tts: state.pilotWaitTts }, null);
      });
    }
    if (el.pilotInterval) {
      el.pilotInterval.addEventListener("change", () => {
        state.pilotIntervalSec = clampPilotInt(el.pilotInterval.value, 3, 30, 5);
        noteClamped("pilot_interval_sec", el.pilotInterval.value, state.pilotIntervalSec);
        el.pilotInterval.value = String(state.pilotIntervalSec);
        savePartialConfig({ pilot_interval_sec: state.pilotIntervalSec }, null);
      });
    }
    if (el.pilotMaxActions) {
      el.pilotMaxActions.addEventListener("change", () => {
        state.pilotMaxActions = clampPilotInt(el.pilotMaxActions.value, 1, 200, 30);
        noteClamped("pilot_max_actions", el.pilotMaxActions.value, state.pilotMaxActions);
        el.pilotMaxActions.value = String(state.pilotMaxActions);
        if (state.pilot) state.pilot.max_actions = state.pilotMaxActions;
        renderPilotUi();
        savePartialConfig({ pilot_max_actions: state.pilotMaxActions }, null);
      });
    }
    if (el.chkPilotConfirmChoices) {
      el.chkPilotConfirmChoices.addEventListener("change", () => {
        state.pilotConfirmChoices = Boolean(el.chkPilotConfirmChoices.checked);
        savePartialConfig({ pilot_confirm_choices: state.pilotConfirmChoices }, null);
      });
    }
    if (el.chkPilotGrid) {
      el.chkPilotGrid.addEventListener("change", () => {
        state.pilotGridOverlay = Boolean(el.chkPilotGrid.checked);
        savePartialConfig({ pilot_grid_overlay: state.pilotGridOverlay }, null);
      });
    }
    if (el.chkPilotPauseMouse) {
      el.chkPilotPauseMouse.addEventListener("change", () => {
        state.pilotPauseOnMouse = Boolean(el.chkPilotPauseMouse.checked);
        savePartialConfig({ pilot_pause_on_mouse: state.pilotPauseOnMouse }, null);
      });
    }
    if (el.btnPilotStep) el.btnPilotStep.addEventListener("click", () => postPilotAction("/api/pilot/step", buildPilotHwndBody(), null));
    if (el.btnQuickPilotStep) {
      el.btnQuickPilotStep.addEventListener("click", async () => {
        if (state.sendingChat || state.regeneratingChat || state.sessionBusy || state.pilotBusy) return;
        const room = chatRoomId();
        const draft = el.chatInput ? el.chatInput.value : "";
        const txt = draft.trim();
        if (el.chatInput) {
          el.chatInput.value = "";
          autoResizeInput();
        }
        state.pilotComposing = false;
        reportPilotTyping(false, true);
        const body = txt ? buildPilotHwndBody({ user_text: txt }) : buildPilotHwndBody();
        const ok = await postPilotAction("/api/pilot/step", body, null);
        if (!ok && draft && el.chatInput) restoreFailedDraft(draft, room);
      });
    }
    if (el.btnPilotAdvance) el.btnPilotAdvance.addEventListener("click", () => postPilotAction("/api/pilot/advance", buildPilotHwndBody({ method: "click" }), null));
    if (el.btnQuickPilotAdvance) el.btnQuickPilotAdvance.addEventListener("click", () => postPilotAction("/api/pilot/advance", buildPilotHwndBody({ method: "click" }), null));
    if (el.btnPilotStart) el.btnPilotStart.addEventListener("click", () => postPilotAction("/api/pilot/start", buildPilotHwndBody(), null));
    if (el.btnQuickPilotStart) el.btnQuickPilotStart.addEventListener("click", () => postPilotAction("/api/pilot/start", buildPilotHwndBody(), null));
    if (el.btnPilotStop) el.btnPilotStop.addEventListener("click", () => stopPilot());
    if (el.btnQuickPilotStop) el.btnQuickPilotStop.addEventListener("click", () => stopPilot());
    if (el.btnPilotReset) el.btnPilotReset.addEventListener("click", () => postPilotAction("/api/pilot/reset", {}, "누적 실행 횟수를 초기화했어요."));
    if (el.btnPilotApprove) el.btnPilotApprove.addEventListener("click", () => postPilotAction("/api/pilot/confirm", { approve: true }, null));
    if (el.btnPilotReject) el.btnPilotReject.addEventListener("click", () => postPilotAction("/api/pilot/confirm", { approve: false }, null));
    if (el.btnPilotLog) el.btnPilotLog.addEventListener("click", openPilotLogModal);
    if (el.btnPilotLogRefresh) el.btnPilotLogRefresh.addEventListener("click", loadPilotLog);
    if (el.btnPilotLogCopy) {
      el.btnPilotLogCopy.addEventListener("click", () => {
        if (!state.pilotLogLastText) {
          showToast("복사할 로그가 없어요.", "info");
          return;
        }
        copyTextToClipboard(state.pilotLogLastText, el.btnPilotLogCopy);
      });
    }
    if (el.btnPilotLogClose) el.btnPilotLogClose.addEventListener("click", closePilotLogModal);
    if (el.pilotLogModal) {
      el.pilotLogModal.addEventListener("click", (ev) => {
        if (ev.target === el.pilotLogModal) closePilotLogModal();
      });
    }
    if (el.btnPreviewPointMode) {
      el.btnPreviewPointMode.addEventListener("click", () => {
        if (!state.pilotEnabled) return;
        state.previewPointMode = !state.previewPointMode;
        syncPreviewPointModeUi();
      });
    }
    if (el.previewImg) {
      el.previewImg.addEventListener("load", () => renderPilotTargetDot());
      el.previewImg.addEventListener("error", () => renderPilotTargetDot());
      el.previewImg.addEventListener("click", handlePreviewImgClick);
    }
    if (typeof ResizeObserver === "function" && el.previewBox) {
      if (state.previewBoxObserver) state.previewBoxObserver.disconnect();
      state.previewBoxObserver = new ResizeObserver(() => renderPilotTargetDot());
      state.previewBoxObserver.observe(el.previewBox);
    }
  }

  /* ---------- Sessions, Memory, Notify & Generation ---------- */

  function clampTemperature(raw) {
    const n = Number(raw);
    if (!Number.isFinite(n)) return 0.85;
    return Math.max(0, Math.min(2, Math.round(n * 100) / 100));
  }

  function parseTopP(raw) {
    if (raw === "" || raw === null || raw === undefined) return null;
    const n = Number(raw);
    if (!Number.isFinite(n)) return null;
    return Math.max(0, Math.min(1, Math.round(n * 100) / 100));
  }

  function clampMemoryInterval(raw) {
    const n = parseInt(String(raw ?? ""), 10);
    if (Number.isNaN(n)) return 20;
    return Math.max(8, Math.min(60, n));
  }

  function clampNotifyVolume(raw) {
    const n = Number(raw);
    if (!Number.isFinite(n)) return 0.5;
    return Math.max(0, Math.min(1, Math.round(n * 100) / 100));
  }

  function applyNotifyPrefs(sound, volume, opts = {}) {
    const force = Boolean(opts && opts.forceControls);
    if (sound !== undefined && VALID_NOTIFY_SOUNDS.has(String(sound))) {
      state.notifySound = String(sound);
      setRadioValue("notifySound", state.notifySound);
    }
    if (volume !== undefined) {
      state.notifyVolume = clampNotifyVolume(volume);
      const pct = Math.round(state.notifyVolume * 100);
      if (el.notifyVolume && (force || document.activeElement !== el.notifyVolume)) {
        el.notifyVolume.value = String(pct);
      }
      if (el.notifyVolumeVal && (force || document.activeElement !== el.notifyVolume)) {
        el.notifyVolumeVal.textContent = `${pct}%`;
      }
    }
  }

  function markAudioUnlocked() {
    state.audioUnlocked = true;
    state.ttsAutoplayWarned = false;
    try {
      if (state.audioCtx && state.audioCtx.state === "suspended") {
        state.audioCtx.resume().catch(() => {});
      }
    } catch {
      // 오디오 잠금 해제 오류 무시
    }
  }

  function playNotifySound(mode, volume, opts = {}) {
    try {
      if (mode === "off") return;
      const vol = clampNotifyVolume(volume);
      if (vol <= 0) return;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (typeof AudioCtx !== "function") return;
      if (!opts.fromUserGesture && !state.audioUnlocked) return;
      if (!state.audioCtx) state.audioCtx = new AudioCtx();
      const ctx = state.audioCtx;
      if (ctx.state === "suspended") {
        if (opts.fromUserGesture && typeof ctx.resume === "function") {
          ctx.resume().then(() => synthesizeNotifyTone(ctx, mode, vol)).catch(() => {});
        }
        return;
      }
      synthesizeNotifyTone(ctx, mode, vol);
    } catch {
      // Web Audio 미지원/차단 환경 무시
    }
  }

  function synthesizeNotifyTone(ctx, mode, vol) {
    const now = ctx.currentTime;
    const peak = Math.min(0.24, vol * 0.22);
    if (mode === "pop") {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(660, now);
      osc.frequency.exponentialRampToValueAtTime(980, now + 0.07);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(peak, now + 0.008);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.075);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.08);
      return;
    }
    const notes = [
      { freq: 523.25, start: now, dur: 0.09 },
      { freq: 659.25, start: now + 0.085, dur: 0.09 },
    ];
    for (const note of notes) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(note.freq, note.start);
      gain.gain.setValueAtTime(0.0001, note.start);
      gain.gain.linearRampToValueAtTime(peak * 0.85, note.start + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.0001, note.start + note.dur + 0.02);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(note.start);
      osc.stop(note.start + note.dur + 0.025);
    }
  }

  function scheduleNotifySound() {
    if (state.notifySound === "off" || state.notifyVolume <= 0) return;
    const now = Date.now();
    if (now - state.notifyLastPlayedAt < NOTIFY_DEBOUNCE_MS) return;
    state.notifyLastPlayedAt = now;
    playNotifySound(state.notifySound, state.notifyVolume, { fromUserGesture: false });
  }

  // 누르고 있는 키나 한 번의 더블클릭으로 두 번째 확인까지 넘어가지 않게 해요.
  function guardDeleteButton(btn, reset) {
    let confirmAfter = 0;
    btn.addEventListener("keydown", (ev) => {
      if (ev.repeat && (ev.key === "Enter" || ev.key === " ")) ev.preventDefault();
      if (ev.key !== "Escape" || ev.isComposing || !btn.classList.contains("is-confirming")) return;
      ev.preventDefault();
      ev.stopPropagation();
      reset();
    });
    btn.addEventListener("blur", reset);
    btn.addEventListener("click", (ev) => {
      if (!btn.classList.contains("is-confirming")) {
        confirmAfter = performance.now() + DELETE_CONFIRM_GAP_MS;
      } else if (ev.detail > 1 || performance.now() < confirmAfter) {
        ev.preventDefault();
        ev.stopImmediatePropagation();
      }
    }, true);
  }

  function resetSessionDeleteConfirm() {
    if (state.sessionDeleteConfirmTimer) {
      window.clearTimeout(state.sessionDeleteConfirmTimer);
      state.sessionDeleteConfirmTimer = null;
    }
    state.sessionDeleteConfirmId = "";
    if (el.btnSessionDelete) {
      el.btnSessionDelete.textContent = "삭제";
      el.btnSessionDelete.classList.remove("is-confirming");
    }
  }

  function closeSessionRename() {
    const inside = el.sessionRenameRow?.contains?.(document.activeElement);
    state.sessionRenameId = "";
    if (el.sessionRenameRow) el.sessionRenameRow.hidden = true;
    if (el.sessionRenameInput) el.sessionRenameInput.value = "";
    if (inside) el.btnSessionRename?.focus?.();
  }

  function setSessionBusy(busy) {
    state.sessionBusy = Boolean(busy);
    if (el.sessionRenameInput) el.sessionRenameInput.readOnly = state.sessionBusy;
    renderSessions();
    if (!busy && state.noteRoom !== state.activeSessionId) {
      syncNoteRoom({});
      syncState();
    }
    if (!busy && state.roomNeedsList && !state.messagesLoad) loadMessages();
  }

  function findActiveSession() {
    const id = state.activeSessionId || (el.sessionSelect ? el.sessionSelect.value : "");
    return state.sessions.find((s) => s && String(s.id) === String(id)) || null;
  }

  function renderChannelName() {
    if (!el.channelName) return;
    const room = findActiveSession();
    const title = String(room?.title || room?.game_title || "기본 대화방").trim() || "대화방";
    if (el.channelName.textContent !== title) el.channelName.textContent = title;
    el.channelName.title = title;
  }

  function renderSessions(opts = {}) {
    if (!el.sessionSelect) return;
    const list = Array.isArray(state.sessions) ? state.sessions : [];
    const sig = JSON.stringify({
      busy: state.sessionBusy,
      active: state.activeSessionId,
      items: list.map((s) => [s && s.id, s && String(s.title || s.game_title || "대화방").trim(), Math.max(0, Number(s && s.message_count) || 0)]),
    });
    if (!opts.force && sig === state.sessionsSig) {
      state.pendingSessionsRender = false;
      return;
    }
    if (!opts.force && isFocusInside(el.sessionSelect)) {
      // 펼친 선택지는 그대로 두고, 현재 대화방 제목은 먼저 맞춰요.
      renderChannelName();
      state.pendingSessionsRender = true;
      return;
    }
    clearChildren(el.sessionSelect);
    if (list.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "기본 대화방 (0)";
      el.sessionSelect.appendChild(opt);
    } else {
      const frag = document.createDocumentFragment();
      for (const s of list) {
        if (!s || !s.id) continue;
        const opt = document.createElement("option");
        opt.value = String(s.id);
        const title = String(s.title || s.game_title || "대화방").trim() || "대화방";
        const cnt = Math.max(0, Number(s.message_count) || 0);
        opt.textContent = `${title} (${cnt})`;
        frag.appendChild(opt);
      }
      el.sessionSelect.appendChild(frag);
      const hasActive = list.some((s) => s && String(s.id) === String(state.activeSessionId));
      if (hasActive) {
        el.sessionSelect.value = String(state.activeSessionId);
      } else if (list[0] && list[0].id) {
        state.activeSessionId = String(list[0].id);
        el.sessionSelect.value = state.activeSessionId;
      }
    }
    renderChannelName();
    const activeId = el.sessionSelect.value;
    if (!activeId || state.sessionDeleteConfirmId !== activeId) {
      resetSessionDeleteConfirm();
    }
    el.sessionSelect.disabled = state.sessionBusy || list.length === 0;
    if (el.btnSessionNew) el.btnSessionNew.disabled = state.sessionBusy;
    if (el.btnSessionRename) el.btnSessionRename.disabled = state.sessionBusy || !activeId;
    if (el.btnDupSession) el.btnDupSession.disabled = state.sessionBusy || !activeId;
    if (el.btnExportSession) el.btnExportSession.disabled = state.sessionBusy || !activeId;
    if (el.sessionExportFormat) el.sessionExportFormat.disabled = state.sessionBusy || !activeId;
    if (el.btnSessionDelete) {
      el.btnSessionDelete.disabled = state.sessionBusy || !activeId || list.length <= 1;
      el.btnSessionDelete.title = list.length <= 1 ? "대화방이 1개뿐이면 지울 수 없어요" : "현재 대화방 삭제";
    }
    if (el.btnSessionRenameSave) el.btnSessionRenameSave.disabled = state.sessionBusy;
    state.sessionsSig = sig;
    state.pendingSessionsRender = false;
  }

  async function createSession() {
    if (state.sessionBusy) return;
    stopTts();
    clearMessageDrafts();
    resetSessionDeleteConfirm();
    closeSessionRename();
    const prevId = state.activeSessionId;
    setSessionBusy(true);
    try {
      const res = await apiFetch("/api/sessions/create", {
        method: "POST",
        body: { title: "" },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "새 대화방을 만들지 못했어요.");
      }
      if (res.state) applyState(res.state);
      else {
        if (Array.isArray(res.sessions)) state.sessions = res.sessions;
        if (res.session && res.session.id) state.activeSessionId = String(res.session.id);
        renderSessions();
      }
      if (isCurrentRoomList(res)) {
        renderMessagesBulk(res.messages);
      } else if (state.activeSessionId !== prevId) {
        await loadMessages();
      }
      showToast("새 대화방을 만들었어요.", "ok");
    } catch (err) {
      showToast(`대화방 생성 실패: ${formatError(err)}`, "err");
    } finally {
      setSessionBusy(false);
    }
  }

  async function switchSession(id) {
    if (state.sessionBusy || !id || String(id) === String(state.activeSessionId)) return;
    stopTts();
    clearMessageDrafts();
    resetSessionDeleteConfirm();
    closeSessionRename();
    setSessionBusy(true);
    try {
      const res = await apiFetch("/api/sessions/switch", {
        method: "POST",
        body: { id: String(id) },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "대화방을 바꾸지 못했어요.");
      }
      if (res.state) applyState(res.state);
      else {
        state.activeSessionId = String(id);
        renderSessions();
      }
      if (isCurrentRoomList(res)) {
        renderMessagesBulk(res.messages);
      } else {
        await loadMessages();
      }
      const cur = findActiveSession();
      const label = (cur && (cur.title || cur.game_title)) || id;
      showToast(`대화방을 바꿨어요: ${label}`, "ok");
    } catch (err) {
      // 기다리는 동안 다른 창이 바꾼 방을 실패한 요청으로 되돌리지 않아요.
      renderSessions();
      showToast(`대화방 전환 실패: ${formatError(err)}`, "err");
    } finally {
      // 거절되거나 응답 전 한 번 더 선택한 경우에도 실제로 열린 방을 가리켜요.
      const selected = el.sessionSelect;
      const active = String(state.activeSessionId || "");
      if (selected && selected.value !== active && Array.from(selected.options).some(o => o.value === active)) {
        selected.value = active;
      }
      setSessionBusy(false);
    }
  }

  function toggleSessionRename() {
    if (!el.sessionRenameRow || !el.sessionRenameInput || state.sessionBusy) return;
    if (!el.sessionRenameRow.hidden) {
      closeSessionRename();
      return;
    }
    const cur = findActiveSession();
    if (!cur) return;
    resetSessionDeleteConfirm();
    state.sessionRenameId = String(cur.id);
    el.sessionRenameInput.value = state.sessionRenameDrafts.get(state.sessionRenameId) ?? String(cur.title || cur.game_title || "");
    state.sessionRenameDrafts.delete(state.sessionRenameId);
    el.sessionRenameRow.hidden = false;
    el.sessionRenameInput.focus();
  }

  async function saveSessionRename() {
    if (state.sessionBusy || !el.sessionRenameInput || el.sessionRenameRow?.hidden) return;
    const id = state.sessionRenameId;
    if (!id || id !== state.activeSessionId || id !== el.sessionSelect?.value) return;
    const title = el.sessionRenameInput.value.trim().slice(0, 60);
    if (!title) {
      showToast("대화방 이름을 입력하세요.", "warn");
      el.sessionRenameInput.focus();
      return;
    }
    setSessionBusy(true);
    try {
      const res = await apiFetch("/api/sessions/rename", {
        method: "POST",
        body: { id, title },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "이름을 바꾸지 못했어요.");
      }
      if (res.state) applyState(res.state);
      else {
        if (Array.isArray(res.sessions)) state.sessions = res.sessions;
        else state.sessions = state.sessions.map((s) => (s && String(s.id) === String(id) ? { ...s, title } : s));
        renderSessions();
      }
      state.sessionRenameDrafts.delete(id);
      closeSessionRename();
      showToast("대화방 이름을 바꿨어요.", "ok");
    } catch (err) {
      showToast(`이름 변경 실패: ${formatError(err)}`, "err");
    } finally {
      setSessionBusy(false);
    }
  }

  async function deleteSession() {
    if (state.sessionBusy || !el.sessionSelect) return;
    const id = el.sessionSelect.value;
    if (!id || state.sessions.length <= 1) return;
    if (state.sessionDeleteConfirmId !== id) {
      resetSessionDeleteConfirm();
      closeSessionRename();
      state.sessionDeleteConfirmId = id;
      el.btnSessionDelete.textContent = el.btnSessionDelete.parentElement.dataset.confirm;
      el.btnSessionDelete.classList.add("is-confirming");
      showToast("삭제하려면 2초 안에 한 번 더 누르세요.", "warn");
      state.sessionDeleteConfirmTimer = window.setTimeout(resetSessionDeleteConfirm, SESSION_DELETE_CONFIRM_MS);
      return;
    }
    resetSessionDeleteConfirm();
    stopTts();
    clearMessageDrafts();
    setSessionBusy(true);
    try {
      const res = await apiFetch("/api/sessions/delete", {
        method: "POST",
        body: { id },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "대화방을 지우지 못했어요.");
      }
      if (res.state) applyState(res.state);
      else {
        state.sessions = state.sessions.filter((s) => s && String(s.id) !== String(id));
        if (state.activeSessionId === id) state.activeSessionId = "";
        renderSessions();
      }
      if (isCurrentRoomList(res)) {
        renderMessagesBulk(res.messages);
      } else {
        await loadMessages();
      }
      showToast("대화방을 지웠어요.", "ok");
    } catch (err) {
      showToast(`대화방 삭제 실패: ${formatError(err)}`, "err");
    } finally {
      setSessionBusy(false);
    }
  }

  function triggerFileDownload(url, fallbackFilename = "") {
    const a = document.createElement("a");
    a.href = url;
    if (fallbackFilename) a.download = fallbackFilename;
    else a.setAttribute("download", "");
    a.hidden = true;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  async function duplicateSession() {
    if (state.sessionBusy) return;
    const sid = (el.sessionSelect && el.sessionSelect.value) || state.activeSessionId || "";
    stopTts();
    clearMessageDrafts();
    resetSessionDeleteConfirm();
    closeSessionRename();
    setSessionBusy(true);
    try {
      const payload = sid ? { id: String(sid), switch: true } : { switch: true };
      const res = await apiFetch("/api/sessions/duplicate", {
        method: "POST",
        body: payload,
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "대화방을 복제하지 못했어요.");
      }
      if (res.state) {
        applyState(res.state);
      } else {
        const nextId = res.id || (res.session && res.session.id) || "";
        if (nextId) state.activeSessionId = String(nextId);
        if (res.session && res.session.id && !state.sessions.some((s) => s && String(s.id) === String(res.session.id))) {
          state.sessions = [...state.sessions, res.session];
        }
        renderSessions({ force: true });
        await syncState();
      }
      if (isCurrentRoomList(res)) {
        renderMessagesBulk(res.messages);
      } else {
        await loadMessages();
      }
      showToast("대화방을 복제했어요.", "ok");
    } catch (err) {
      showToast(`대화방 복제 실패: ${formatError(err)}`, "err");
    } finally {
      setSessionBusy(false);
    }
  }

  function exportSession() {
    const sid = (el.sessionSelect && el.sessionSelect.value) || state.activeSessionId || "";
    if (!sid) {
      showToast("내보낼 대화방이 없어요.", "warn");
      return;
    }
    const rawFmt = el.sessionExportFormat ? String(el.sessionExportFormat.value || "md").toLowerCase() : "md";
    const fmt = rawFmt === "txt" || rawFmt === "json" ? rawFmt : "md";
    triggerFileDownload(
      `/api/sessions/export?id=${encodeURIComponent(String(sid))}&format=${encodeURIComponent(fmt)}`,
      `${BRAND.slug}-chat.${fmt}`
    );
  }

  function updateMemoryCount() {
    if (!el.memorySummary || !el.memoryCount) return;
    const len = String(el.memorySummary.value || "").length;
    el.memoryCount.textContent = `${len.toLocaleString("ko-KR")} / ${MEMORY_SUMMARY_MAX.toLocaleString("ko-KR")}자`;
  }

  function resetMemoryClearConfirm() {
    if (state.memoryClearTimer) {
      window.clearTimeout(state.memoryClearTimer);
      state.memoryClearTimer = null;
    }
    state.memoryClearConfirm = false;
    if (el.btnMemoryClear) {
      el.btnMemoryClear.textContent = "비우기";
      el.btnMemoryClear.classList.remove("is-confirming");
    }
  }

  function syncMemoryButtons() {
    const busy = noteBlocked("memory");
    if (el.btnMemorySave) el.btnMemorySave.disabled = busy;
    if (el.btnMemorySummarize) {
      el.btnMemorySummarize.disabled = busy;
      el.btnMemorySummarize.textContent = state.memorySummarizing ? "요약 중..." : "지금 요약";
    }
    if (el.btnMemoryClear) el.btnMemoryClear.disabled = busy;
  }

  async function saveMemory(summaryOverride) {
    if (noteBlocked("memory") || !el.memorySummary) return;
    if (summaryOverride === undefined && $("memorySummaryLatest") && !confirmTwice(el.btnMemorySave, "내 글로 덮을까요?")) return;
    resetMemoryClearConfirm();
    const room = state.noteRoom;
    const key = noteKey("memory");
    const draft = state.noteDrafts.get(key);
    const before = state.memoryText;
    const summary = String(summaryOverride !== undefined ? summaryOverride : el.memorySummary.value).slice(0, MEMORY_SUMMARY_MAX);
    state.noteRequests.set(key, "save");
    syncMemoryButtons();
    try {
      const res = await apiFetch("/api/memory/update", {
        method: "POST",
        body: { summary, session_id: room },
      });
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "장기 기억을 저장하지 못했어요.");
      }
      const next = String(res.memory_summary ?? res.state?.memory_summary ?? summary);
      finishNoteSave(key, draft, next);
      if (room !== state.noteRoom) return;
      if (state.memoryText === before || state.memoryText === next) {
        if (res.state && (!res.state.active_session_id || res.state.active_session_id === room)) applyState(res.state);
        if (res.state?.memory_summary === undefined && state.memoryText === before) state.memoryText = next;
      }
      showNote(el.memorySummary, key, state.memoryText, updateMemoryCount);
      showToast(next ? "장기 기억을 저장했어요." : "장기 기억을 비웠어요.", "ok");
    } catch (err) {
      showToast(`장기 기억 저장 실패: ${formatError(err)}`, "err");
    } finally {
      state.noteRequests.delete(key);
      syncMemoryButtons();
    }
  }

  async function summarizeMemory() {
    if (noteBlocked("memory")) return;
    const room = state.noteRoom;
    const key = noteKey("memory");
    resetMemoryClearConfirm();
    state.noteRequests.set(key, "summarize");
    syncMemoryButtons();
    try {
      const res = await apiFetch("/api/memory/summarize", {
        method: "POST",
        body: { session_id: room },
      });
      if (room !== state.noteRoom || (res?.state?.active_session_id && res.state.active_session_id !== room)) return;
      if (!res || typeof res !== "object" || res.ok === false) {
        throw new Error((res && res.error) || "요약 요청에 실패했어요.");
      }
      if (res.state && typeof res.state === "object") applyState(res.state);
      if (res.accepted === true) {
        showToast("장기 기억 요약을 시작했어요.", "info");
      } else {
        const reason = typeof res.reason === "string" ? res.reason.trim() : "";
        const msg = reason || "요약을 시작할 수 없어요.";
        const level = !reason || /키|JSON|실패|오류/.test(reason) ? "warn" : "info";
        showToast(msg, level);
      }
    } catch (err) {
      showToast(`요약 실패: ${formatError(err)}`, "err");
    } finally {
      state.noteRequests.delete(key);
      syncMemoryButtons();
    }
  }

  function clearMemory() {
    if (noteBlocked("memory")) return;
    if (!state.memoryClearConfirm) {
      resetMemoryClearConfirm();
      state.memoryClearConfirm = true;
      el.btnMemoryClear.textContent = "비우기 확인";
      el.btnMemoryClear.classList.add("is-confirming");
      showToast("비우려면 2초 안에 한 번 더 누르세요.", "warn");
      state.memoryClearTimer = window.setTimeout(resetMemoryClearConfirm, MEMORY_CLEAR_CONFIRM_MS);
      return;
    }
    saveMemory("");
  }

  // 전체 음성 설정 저장과 빠른 켜기·끄기도 같은 스위치라면 누른 순서대로 처리해요.
  function writeTtsSwitches(patch, write, signal) {
    const keys = ["tts_enabled", "tts_auto_play"].filter(k => patch[k] !== undefined);
    const previous = new Set(keys.map(k => ttsSwitchWrites.get(k)).filter(Boolean));
    const release = () => {
      for (const k of keys) {
        if (ttsSwitchWrites.get(k) !== work) continue;
        ttsSwitchWrites.delete(k);
        checkSwitches.delete(k);
        ttsSwitchEdits[k === "tts_enabled" ? "enabled" : "auto"]++;
      }
    };
    const save = async () => {
      const controller = new AbortController();
      const cancel = () => controller.abort();
      const timer = window.setTimeout(cancel, 12000);
      signal?.addEventListener("abort", cancel, { once: true });
      let result;
      try {
        if (signal?.aborted) return false;
        result = await write(controller.signal, release);
        return result;
      } finally {
        window.clearTimeout(timer);
        signal?.removeEventListener("abort", cancel);
        const checkKeys = keys.filter(k => ttsSwitchWrites.get(k) === work && (controller.signal.aborted || checkSwitches.has(k)));
        if (!signal?.aborted && checkKeys.length) {
          if (controller.signal.aborted) showToast("음성 설정 저장이 늦어졌어요. 설정을 다시 확인해 주세요.", "warn");
          const check = new AbortController();
          const stop = window.setTimeout(() => check.abort(), 4000);
          try {
            const cfg = await apiFetch("/api/config", { signal: check.signal });
            release();
            if (cfg) {
              const latest = {};
              for (const k of checkKeys) if (cfg[k] !== undefined) latest[k] = cfg[k];
              if (result && typeof result === "object") Object.assign(result, latest);
              syncTtsSwitches(latest);
            }
          } catch {
            // 설정을 확인하지 못하면 이후 도착하는 상태에서 다시 맞춰요.
          } finally {
            window.clearTimeout(stop);
          }
        }
        release();
      }
    };
    const work = Promise.allSettled(previous).then(save);
    for (const k of keys) {
      ttsSwitchEdits[k === "tts_enabled" ? "enabled" : "auto"]++;
      ttsSwitchWrites.set(k, work);
    }
    return work;
  }

  function savePartialConfig(patch, okMsg, signal) {
    if (patch.tts_enabled === undefined && patch.tts_auto_play === undefined) {
      return writePartialConfig(patch, okMsg, signal);
    }
    return writeTtsSwitches(patch, (timed, release) =>
      writePartialConfig(patch, okMsg, timed, release), signal);
  }

  async function writePartialConfig(patch, okMsg, signal, allowRollback) {
    try {
      const updated = await apiFetch("/api/config", { method: "POST", body: patch, signal });
      if (signal?.aborted) return false;
      if (okMsg) showToast(okMsg, "ok");
      showAdjusted(updated);
      noteHeldKeys(updated && updated.held_keys);
      noteKeyVault(updated && updated.key_vault_info);
      return true;
    } catch (err) {
      if (signal?.aborted) return false;
      showToast(`설정 저장 실패: ${formatError(err)}`, "err");
      try {
        const cfg = await apiFetch("/api/config", { signal });
        if (cfg && typeof cfg === "object" && patch && typeof patch === "object") {
          allowRollback?.();
          const rollback = {};
          for (const k of Object.keys(patch)) {
            if (Object.prototype.hasOwnProperty.call(cfg, k)) rollback[k] = cfg[k];
            if (k === "clear_openai_key") {
              rollback.has_openai_key = cfg.has_openai_key;
              rollback.openai_key_hint = cfg.openai_key_hint;
            } else if (k === "clear_gemini_key") {
              rollback.has_gemini_key = cfg.has_gemini_key;
              rollback.gemini_key_hint = cfg.gemini_key_hint;
            } else if (k === "clear_vertex_sa") {
              rollback.has_vertex_sa = cfg.has_vertex_sa;
              rollback.vertex_sa_email_hint = cfg.vertex_sa_email_hint;
            } else if (k === "clear_vertex_proxy_key") {
              rollback.has_vertex_proxy_key = cfg.has_vertex_proxy_key;
              rollback.vertex_proxy_key_hint = cfg.vertex_proxy_key_hint;
            }
          }
          if (Object.keys(rollback).length > 0) {
            applyConfig(rollback, {
              forceControls: true,
              syncPersona: true,
              syncCustomFont: true,
              syncProfileName: true,
              onlyPatched: true,
            });
          }
        }
      } catch {
        // 롤백 조회 실패 무시
      }
      await syncState().catch(() => {});
      return false;
    }
  }

  // 칸에 적힌 값 그대로 시험해요. 저장은 「설정 저장」만 해요.
  function buildTestBody() {
    const body = {
      provider: getRadioValue("provider", "openai_compat"),
      openai_base_url: el.openaiBaseUrl.value.trim() || OPENAI_PRESETS.openai.baseUrl,
      openai_model: el.openaiModel.value.trim(),
      gemini_base_url: el.geminiBaseUrl.value.trim() || DEFAULT_GEMINI_BASE,
      gemini_model: el.geminiModel.value.trim(),
      vertex_project_id: el.vertexProjectId.value.trim(),
      vertex_region: el.vertexRegion.value.trim() || DEFAULT_VERTEX_REGION,
      vertex_model: el.vertexModel.value.trim() || DEFAULT_VERTEX_MODEL,
      vertex_base_url: el.vertexBaseUrl.value.trim(),
    };
    if (body.provider === "gemini_native") body.gemini_api_key = el.geminiApiKey.value.trim();
    else if (body.provider === "openai_compat") body.openai_api_key = el.openaiApiKey.value.trim();
    else {
      body.vertex_proxy_key = el.vertexProxyKey.value.trim();
      body.vertex_sa_json = state.pendingVertexSaJson || "";
    }
    return body;
  }

  async function testConnection() {
    el.btnTestConn.disabled = true;
    el.testResult.hidden = false;
    el.testResult.className = "inline-result";
    el.testResult.textContent = "연결을 확인하는 중...";
    try {
      const res = await apiFetch("/api/test-connection", { method: "POST", body: buildTestBody() });
      if (res && res.ok) {
        const ms = res.latency_ms !== undefined ? ` (${Math.round(Number(res.latency_ms))}ms)` : "";
        const reply = res.reply ? ` — ${String(res.reply).slice(0, 80)}` : "";
        el.testResult.className = "inline-result is-ok";
        const unsaved = res.saved === false ? " 아직 저장 전이에요 — 「설정 저장」을 눌러야 적용돼요." : "";
        el.testResult.textContent = `연결 성공${ms}${reply}${unsaved}`;
        showToast(`API 연결 성공${ms}.${unsaved}`, unsaved ? "warn" : "ok");
      } else {
        const msg = (res && res.error) || "응답을 받지 못했습니다.";
        el.testResult.className = "inline-result is-err";
        el.testResult.textContent = `연결 실패: ${msg}`;
        showToast(`연결 실패: ${msg}`, "err");
      }
    } catch (err) {
      const msg = formatError(err);
      el.testResult.className = "inline-result is-err";
      el.testResult.textContent = `연결 실패: ${msg}`;
      showToast(`연결 실패: ${msg}`, "err");
    } finally {
      el.btnTestConn.disabled = false;
    }
  }

  /* ---------- Character Cards ---------- */

  function getEntryId(entry, index) {
    if (entry.id !== undefined && entry.id !== null) return String(entry.id);
    if (entry.key !== undefined && entry.key !== null) return String(entry.key);
    return String(index);
  }

  function isCharacterEntry(entry) {
    if (typeof entry.is_character === "boolean") return entry.is_character;
    if (typeof entry.is_world === "boolean") return !entry.is_world;
    const kind = String(entry.kind || entry.category || entry.type || "").toLowerCase();
    return kind === "character" || kind === "char" || kind === "인물" || kind === "캐릭터";
  }

  function syncEntryCheckboxes(selectedSet) {
    const boxes = el.entryList.querySelectorAll('input[type="checkbox"]');
    for (const box of boxes) {
      box.checked = selectedSet.has(box.value);
    }
  }

  function renderCard(card, opts = {}) {
    if (!card || typeof card !== "object" || (!card.name && !card.filename && !card.loaded)) {
      el.cardName.textContent = "불러온 카드 없음";
      el.cardChars.textContent = "0자";
      if (el.cardMeta) {
        el.cardMeta.textContent = "";
        el.cardMeta.hidden = true;
      }
      el.entriesWrap.hidden = true;
      clearChildren(el.entryList);
      state.cardSignature = "";
      state.cardEntries = [];
      state.selectedEntries = [];
      renderAvatarPanel();
      return;
    }

    const sig = `${card.path || ""}|${card.filename || ""}|${card.name || ""}`;
    const changed = sig !== state.cardSignature;
    state.cardSignature = sig;

    const promptChars = Math.max(0, Number(card.prompt_chars ?? card.chars ?? 0) || 0);
    el.cardName.textContent = String(card.name || "이름 없는 카드");
    el.cardChars.textContent = formatCharsWithTokens(promptChars);

    if (el.cardMeta) {
      const totalCnt = Math.max(
        0,
        Number(card.total_entries ?? (Array.isArray(card.entries) ? card.entries.length : state.cardEntries.length)) || 0
      );
      const selCnt = Math.max(
        0,
        Number(card.selected_count ?? (Array.isArray(card.selected_entries) ? card.selected_entries.length : state.selectedEntries.length)) || 0
      );
      const truncSource = Array.isArray(card.entries) ? card.entries : (!changed ? state.cardEntries : []);
      const truncCnt = card.truncated_count !== undefined
        ? Math.max(0, Number(card.truncated_count) || 0)
        : truncSource.filter((e) => e && e.truncated).length;
      const parts = [`반영 ${formatChars(promptChars)}`];
      if (totalCnt > 0) parts.push(`항목 ${selCnt}/${totalCnt}`);
      if (truncCnt > 0) parts.push(`일부 잘림 ${truncCnt}건`);
      el.cardMeta.textContent = parts.join(" · ");
      el.cardMeta.className = truncCnt > 0 ? "hint card-meta is-warn" : "hint card-meta";
      el.cardMeta.hidden = false;
    }

    if (card.prompt_mode === "full" || card.prompt_mode === "compact") {
      setRadioValue("promptMode", card.prompt_mode);
    }

    const hasEntriesField = Array.isArray(card.entries);
    if (!hasEntriesField) {
      // GET /api/state 요약본(include_entries=False): 기존 체크박스 목록 유지
      if (Array.isArray(card.selected_entries) && state.cardEntries.length > 0) {
        const selSet = new Set(card.selected_entries.map((v) => String(v)));
        state.selectedEntries = Array.from(selSet);
        syncEntryCheckboxes(selSet);
        renderAvatarPanel();
      }
      const total = Number(card.total_entries) || 0;
      if (opts.isSummaryOnly && total > 0 && (changed || state.cardEntries.length === 0)) {
        loadCurrentCard();
      }
      return;
    }

    const entries = card.entries;
    const selectedSet = new Set(
      Array.isArray(card.selected_entries)
        ? card.selected_entries.map((v) => String(v))
        : entries
            .filter((item) => item && item.enabled !== false && item.selected !== false)
            .map((item, idx) => getEntryId(item, idx))
    );

    state.cardEntries = entries;
    state.selectedEntries = Array.from(selectedSet);

    if (entries.length === 0) {
      el.entriesWrap.hidden = true;
      clearChildren(el.entryList);
      renderAvatarPanel();
      return;
    }

    el.entriesWrap.hidden = false;
    clearChildren(el.entryList);

    entries.forEach((entry, idx) => {
      const entryId = getEntryId(entry, idx);
      const title = String(entry.title || entry.display_name || entry.name || `항목 ${idx + 1}`);
      const chars = entry.chars ?? entry.length ?? (typeof entry.content === "string" ? entry.content.length : 0);

      const label = document.createElement("label");
      label.className = "entry-item";
      label.dataset.entrySearch = title.toLowerCase();

      const left = document.createElement("span");
      left.className = "entry-left";

      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.value = entryId;
      cb.checked = selectedSet.has(entryId);
      cb.addEventListener("change", () => {
        state.selectedEntries = collectSelectedEntries();
        renderAvatarPanel();
        scheduleCardSelect(false);
      });

      const titleSpan = document.createElement("span");
      titleSpan.className = "entry-title";
      titleSpan.textContent = title;
      titleSpan.title = title;

      left.appendChild(cb);
      left.appendChild(titleSpan);

      const right = document.createElement("span");
      right.className = "entry-right";
      const isTruncated = Boolean(entry.truncated);
      const includedRaw = entry.included_chars !== undefined && entry.included_chars !== null ? Number(entry.included_chars) : null;
      if (isTruncated) {
        const truncBadge = document.createElement("span");
        truncBadge.className = "entry-trunc-badge";
        truncBadge.textContent = "일부 잘림";
        right.appendChild(truncBadge);
      }

      const charsSpan = document.createElement("span");
      charsSpan.className = "entry-chars mono";
      if (isTruncated && includedRaw !== null && Number.isFinite(includedRaw)) {
        charsSpan.textContent = `${Math.max(0, includedRaw).toLocaleString("ko-KR")}/${formatChars(chars)}`;
        charsSpan.title = `원문 ${formatChars(chars)} 중 ${formatChars(includedRaw)} 반영`;
      } else {
        charsSpan.textContent = formatChars(chars);
      }
      right.appendChild(charsSpan);

      label.appendChild(left);
      label.appendChild(right);
      el.entryList.appendChild(label);
    });
    filterCardEntries();
    renderAvatarPanel();
  }

  function collectSelectedEntries() {
    const out = [];
    const boxes = el.entryList.querySelectorAll('input[type="checkbox"]');
    for (const box of boxes) {
      if (box.checked) out.push(box.value);
    }
    return out;
  }

  function scheduleCardSelect(immediate = false, syncPromptMode = false) {
    if (state.cardSelectTimer) {
      window.clearTimeout(state.cardSelectTimer);
      state.cardSelectTimer = null;
    }
    const run = async () => {
      const promptMode = getRadioValue("promptMode", "compact");
      const selected = collectSelectedEntries();
      try {
        if (syncPromptMode) {
          await apiFetch("/api/config", {
            method: "POST",
            body: { prompt_mode: promptMode },
          });
        }
        const res = await apiFetch("/api/card/select", {
          method: "POST",
          body: { selected_entries: selected, prompt_mode: promptMode },
        });
        if (res && typeof res === "object") {
          if (res.card !== undefined) {
            renderCard(res.card, { isSummaryOnly: true });
          } else if (res.name || res.filename) {
            renderCard(res, { isSummaryOnly: true });
          } else if (res.prompt_chars !== undefined) {
            el.cardChars.textContent = formatCharsWithTokens(res.prompt_chars);
          }
        }
        if (syncPromptMode) {
          await loadCurrentCard();
        }
      } catch (err) {
        showToast(`카드 선택 반영 실패: ${formatError(err)}`, "err");
      }
    };
    if (immediate) run();
    else state.cardSelectTimer = window.setTimeout(run, 240);
  }

  function setEntriesFilter(mode) {
    const boxes = el.entryList.querySelectorAll('input[type="checkbox"]');
    const hasCharFlag = state.cardEntries.some((entry) => isCharacterEntry(entry));
    boxes.forEach((box, idx) => {
      const entry = state.cardEntries[idx];
      if (mode === "all") box.checked = true;
      else if (mode === "none") box.checked = false;
      else if (mode === "char") box.checked = hasCharFlag ? isCharacterEntry(entry) : idx === 0;
    });
    if (mode === "char" && !hasCharFlag && state.cardEntries.length > 0) {
      showToast("인물 구분 정보가 없어 첫 항목만 선택했습니다.", "warn");
    }
    state.selectedEntries = collectSelectedEntries();
    renderAvatarPanel();
    scheduleCardSelect(true);
  }

  function filterCardEntries() {
    if (!el.entryList) return;
    const q = el.cardEntrySearch ? String(el.cardEntrySearch.value || "").trim().toLowerCase() : "";
    for (const row of Array.from(el.entryList.children || [])) {
      if (!row || !row.classList || !row.classList.contains("entry-item")) continue;
      const hay = String((row.dataset && row.dataset.entrySearch) || row.textContent || "").toLowerCase();
      row.hidden = Boolean(q) && !hay.includes(q);
    }
  }

  function setVisibleEntriesChecked(checked) {
    if (!el.entryList) return;
    const next = Boolean(checked);
    for (const row of Array.from(el.entryList.children || [])) {
      if (!row || row.hidden || !row.classList || !row.classList.contains("entry-item")) continue;
      const cb = typeof row.querySelector === "function" ? row.querySelector('input[type="checkbox"]') : null;
      if (cb) cb.checked = next;
    }
    state.selectedEntries = collectSelectedEntries();
    renderAvatarPanel();
    scheduleCardSelect(true);
  }

  async function loadStCards() {
    try {
      const data = await apiFetch("/api/st-cards");
      if (!data || !data.available) {
        el.stCardsWrap.hidden = true;
        return;
      }
      el.stCardsWrap.hidden = false;
      const baseLabel = data.source === "custom"
        ? "지정 폴더 카드"
        : (data.source === "paths" ? "실리태번 카드" : "로컬 카드 목록");
      el.stCardsLabel.textContent = data.dir_label
        ? `${baseLabel} (${data.dir_label})`
        : baseLabel;
      const cards = Array.isArray(data.cards) ? data.cards : [];
      clearChildren(el.stCardSelect);
      if (cards.length === 0) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "카드 파일이 없습니다";
        el.stCardSelect.appendChild(opt);
        el.btnLoadStCard.disabled = true;
        return;
      }
      el.btnLoadStCard.disabled = false;
      for (const c of cards) {
        const opt = document.createElement("option");
        opt.value = String(c.path || c.filename || "");
        opt.dataset.filename = String(c.filename || "");
        const kb = c.size_bytes ? ` (${Math.max(1, Math.round(c.size_bytes / 1024))}KB)` : "";
        opt.textContent = `${c.name || c.filename}${kb}`;
        el.stCardSelect.appendChild(opt);
      }
    } catch {
      el.stCardsWrap.hidden = true;
    }
  }

  async function loadCurrentCard() {
    if (state.loadingCard) return;
    state.loadingCard = true;
    try {
      const data = await apiFetch("/api/card/current");
      renderCard(data && data.card !== undefined ? data.card : data);
    } catch {
      // 카드가 아직 없으면 무시
    } finally {
      state.loadingCard = false;
    }
  }

  async function loadSelectedStCard() {
    const selectedOpt = el.stCardSelect.selectedOptions && el.stCardSelect.selectedOptions[0];
    const cardPath = el.stCardSelect.value;
    const filename = (selectedOpt && selectedOpt.dataset.filename) || "";
    if (!cardPath && !filename) return;
    el.btnLoadStCard.disabled = true;
    try {
      const body = { source: "sillytavern" };
      if (cardPath) body.path = cardPath;
      if (filename) body.st_filename = filename;
      const data = await apiFetch("/api/card/load", {
        method: "POST",
        body,
      });
      renderCard(data && data.card !== undefined ? data.card : data);
      showToast("캐릭터 카드를 불러왔습니다.", "ok");
    } catch (err) {
      showToast(`카드 불러오기 실패: ${formatError(err)}`, "err");
    } finally {
      el.btnLoadStCard.disabled = false;
    }
  }

  async function applyCardsDir(rawDir) {
    const trimmed = String(rawDir || "").trim();
    el.cardsDirInput.value = trimmed;
    const msg = trimmed ? "카드 폴더를 적용했습니다." : "카드 폴더 지정을 초기화했습니다.";
    const ok = await savePartialConfig({ cards_dir: trimmed }, msg);
    if (ok) {
      state.cardsDir = trimmed;
      await loadStCards();
    }
  }

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const raw = String(reader.result || "");
        const comma = raw.indexOf(",");
        resolve(comma >= 0 ? raw.slice(comma + 1) : raw);
      };
      reader.onerror = () => reject(new Error("파일을 읽을 수 없습니다."));
      reader.readAsDataURL(file);
    });
  }

  async function uploadCardFile(file) {
    if (!file) return;
    try {
      const b64 = await readFileAsBase64(file);
      const data = await apiFetch("/api/card/upload", {
        method: "POST",
        body: { filename: file.name, data_base64: b64 },
      });
      renderCard(data && data.card !== undefined ? data.card : data);
      showToast(`카드 올리기 완료: ${file.name}`, "ok");
    } catch (err) {
      showToast(`카드 올리기 실패: ${formatError(err)}`, "err");
    } finally {
      el.cardFileInput.value = "";
    }
  }

  /* ---------- Watcher Actions ---------- */

  async function startWatcher() {
    const fromSetup = el.app.dataset.sourceAtHome === "true";
    const capture = document.querySelector("input[name=captureMethod]:checked");
    if (capture?.disabled) {
      showToast("찍는 방식을 확인하고 있어요. 잠시 뒤에 보기 시작을 눌러 주세요.", "warn");
      return;
    }
    if ($("scopeFallback") && !$("scopeFallback").hidden) {
      const confirm = $("confirmScreenArea");
      if (confirm) {
        confirm.scrollIntoView({ block: "nearest" });
        confirm.focus({ preventScroll: true });
      }
      showToast("창만 찍기로 바꾸지 못했어요. 찍는 범위를 먼저 확인해 주세요.", "warn");
      return;
    }
    const raw = el.windowSelect.value;
    if (!raw) {
      showToast("먼저 볼 게임 창을 선택하세요.", "warn");
      return;
    }
    const hwnd = Number(raw);
    const opt = el.windowSelect.selectedOptions && el.windowSelect.selectedOptions[0];
    const title = opt ? opt.textContent : "";
    el.btnStart.disabled = true;
    try {
      const res = await apiFetch("/api/watcher/start", { method: "POST", body: { hwnd, title } });
      if (res && res.state) applyState(res.state);
      showToast("화면 보기를 시작했어요.", "ok");
      if (fromSetup && isDesktop() && state.running && el.app.dataset.sidebar === "closed") {
        setSidebarOpen(true, { skipFocus: true });
        setSettingsTab("watch");
        el.panelWindow.open = true;
        el.studioStop?.focus({ preventScroll: true });
      }
      if (state.layoutMode === "theater" && Number.isInteger(hwnd) && hwnd > 0) {
        enableDockWithRetry(hwnd, { maximizeApp: false });
      }
    } catch (err) {
      el.btnStart.disabled = state.running;
      showToast(`보기 시작 실패: ${formatError(err)}`, "err");
    }
  }

  async function stopWatcher() {
    el.btnStop.disabled = true;
    syncStudioControls();
    try {
      const res = await apiFetch("/api/watcher/stop", { method: "POST" });
      if (res && res.state) applyState(res.state);
      showToast("화면 보기를 멈췄어요.");
    } catch (err) {
      el.btnStop.disabled = !state.running;
      syncStudioControls();
      showToast(`보기 멈춤 실패: ${formatError(err)}`, "err");
    }
  }

  async function quitApp(btn) {
    if (state.quitting || !confirmTwice(btn, "한 번 더 누르면 꺼져요")) return;
    btn.disabled = true;
    try {
      await apiFetch("/api/app/quit", { method: "POST", body: {} });
    } catch (err) {
      btn.disabled = false;
      showToast(`종료 실패: ${formatError(err)}`, "err");
      return;
    }
    state.quitting = true;
    window.clearTimeout(state.sseRetryTimer);
    state.sseRetryTimer = null;
    if (state.sse) state.sse.close();
    stopTts();
    syncTopStatusPill();
    showToast("투위치를 종료했어요. 이 창은 닫아도 돼요.", "ok");
    window.close();
  }

  async function togglePause() {
    if (!state.running) return;
    try {
      const res = await apiFetch("/api/watcher/pause", { method: "POST", body: { paused: null } });
      if (res && res.state) applyState(res.state);
    } catch (err) {
      showToast(`일시정지 전환 실패: ${formatError(err)}`, "err");
    }
  }

  async function captureNow() {
    if (state.busy) return;
    if (!isTargetLocked()) {
      // 시작 전에는 고른 창이 이 화면에만 있어요.
      showToast(el.windowSelect.value
        ? "보기가 꺼져 있어 화면을 보내지 않아요. 「보기 시작」을 누른 뒤 다시 해 주세요."
        : "볼 게임 창을 먼저 선택해 주세요.", "warn");
      return;
    }
    try {
      const res = await apiFetch("/api/watcher/capture-now", { method: "POST" });
      if (res && res.ok === false) {
        showToast(res.error || "지금 보기에 실패했습니다.", "err");
      }
    } catch (err) {
      showToast(`지금 보기 실패: ${formatError(err)}`, "err");
    }
  }

  async function resetCount() {
    try {
      const res = await apiFetch("/api/watcher/reset-count", { method: "POST" });
      if (res && res.state) applyState(res.state);
      showToast("전송 횟수를 초기화했습니다.", "ok");
    } catch (err) {
      showToast(`횟수 초기화 실패: ${formatError(err)}`, "err");
    }
  }

  /* ---------- Chat Messages (XSS-safe: textContent only) ---------- */

  function setLatestHidden(hidden) {
    // 휠이나 키보드로 맨 아래에 닿아도 사라지는 단추가 초점을 잃지 않게 해요.
    if (hidden && document.activeElement === el.btnScrollBottom) el.chatScroll.focus({ preventScroll: true });
    el.btnScrollBottom.hidden = hidden;
  }

  function isNearBottom() {
    const s = el.chatScroll;
    return s.scrollHeight - s.scrollTop - s.clientHeight <= NEAR_BOTTOM_PX;
  }

  function rememberReadingPosition() {
    const scroller = el.chatScroll;
    if (!scroller?.clientHeight || !el.chatList?.children.length) return null;
    if (state.autoFollow && isNearBottom()) {
      return () => {
        syncComposerStackHeight();
        scrollToBottom(false);
        nextFrame(() => {
          if (state.autoFollow) scrollToBottom(false);
        });
      };
    }
    // 위를 읽던 중이면 대화 모양이 바뀌어도 보이던 첫 글을 그 자리에 둬요.
    const top = scroller.getBoundingClientRect().top;
    for (const row of el.chatList.children) {
      const rect = row.getBoundingClientRect();
      if (!rect.height || rect.bottom <= top + 1) continue;
      const offset = rect.top - top;
      const body = row.querySelector(".msg-bubble");
      const visible = body && body.getBoundingClientRect().bottom > top;
      return () => {
        const next = row.getBoundingClientRect();
        if (!next.height) return;
        // 글을 바꾸지 않고, 제목과 본문 높이가 달라진 만큼만 따라가요.
        let keep = offset < 0 ? offset * next.height / rect.height : offset;
        if (body) {
          const bodyBottom = body.getBoundingClientRect().bottom - next.top;
          keep = visible ? Math.max(keep, 3 - bodyBottom) : Math.min(keep, -bodyBottom);
        }
        const prev = row.previousElementSibling;
        if (prev) keep = Math.min(keep, next.top - prev.getBoundingClientRect().bottom);
        keep = Math.max(2 - next.height, keep);
        scroller.scrollTop += next.top - scroller.getBoundingClientRect().top - keep;
      };
    }
    return null;
  }

  function scrollToBottom(smooth = false) {
    // 글이 없는 방에서는 따라갈 글이 없으니 시작 안내를 읽던 자리에 둬요.
    if (el.emptyBanner.hidden || state.busy) {
      el.chatScroll.scrollTo({
        top: el.chatScroll.scrollHeight,
        behavior: smooth ? "smooth" : "auto",
      });
    }
    state.autoFollow = true;
    state.unreadBelow = 0;
    el.scrollBottomFace.dataset.unread = "0";
    setLatestHidden(true);
  }

  function updateEmptyBanner() {
    const hadMessages = el.emptyBanner.hidden;
    el.emptyBanner.hidden = el.chatList.children.length > 0;
    if (hadMessages && !el.emptyBanner.hidden) el.chatScroll.scrollTop = 0;
    el.app.toggleAttribute("data-welcome", !el.emptyBanner.hidden);
    syncClearButton();
    renderOnboarding();
  }

  async function copyTextToClipboard(text, btn) {
    let ok = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        ok = true;
      }
    } catch {
      ok = false;
    }
    if (!ok) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      ta.style.pointerEvents = "none";
      document.body.appendChild(ta);
      ta.select();
      try {
        ok = document.execCommand("copy");
      } catch {
        ok = false;
      }
      document.body.removeChild(ta);
    }
    if (!ok) {
      showToast("클립보드 복사에 실패했습니다.", "err");
      return;
    }
    if (btn) {
      btn.textContent = "복사됨";
      btn.dataset.icon = "check";
      btn.classList.add("is-copied");
      window.setTimeout(() => {
        btn.textContent = "복사";
        btn.dataset.icon = "copy";
        btn.classList.remove("is-copied");
      }, 1400);
    }
  }

  function registerSpeaker(name) {
    const clean = normalizeSpeakerName(name);
    if (!clean) return false;
    if (state.speakers.includes(clean)) return false;
    state.speakers.push(clean);
    return true;
  }

  function forgetEvictedSpeaker(row) {
    if (!row.classList.contains("msg-ai") || row.classList.contains("msg-draft")) return false;
    const name = normalizeSpeakerName(row.dataset.speaker);
    if (!name) return false;
    for (const other of el.chatList.children) {
      if (other.dataset.speaker && !other.classList.contains("msg-draft") &&
          normalizeSpeakerName(other.dataset.speaker) === name) return false;
    }
    state.speakers = state.speakers.filter(speaker => speaker !== name);
    return true;
  }

  function highlightSearch(focused, query) {
    // 글꼴·스티커·선택한 글을 건드리지 않고, 지금 찾아간 줄의 일치한 낱말만 칠해요.
    const highlights = window.CSS?.highlights;
    if (!highlights || !window.Highlight) return;
    const key = "tw-search";
    highlights.delete(key);
    if (!focused || !query) return;
    const ranges = new Highlight();
    for (const part of focused.querySelectorAll(".msg-speaker, .msg-bubble, .msg-system-pill")) {
      for (const node of part.childNodes) {
        if (node.nodeType !== Node.TEXT_NODE) continue;
        const text = node.textContent.toLowerCase();
        if (text.length !== node.length) continue;
        for (let i = text.indexOf(query); i >= 0 && ranges.size < 128; i = text.indexOf(query, i + query.length)) {
          const range = document.createRange();
          range.setStart(node, i);
          range.setEnd(node, i + query.length);
          ranges.add(range);
        }
      }
    }
    if (ranges.size) highlights.set(key, ranges);
  }

  function syncChatSearchFocus(opts = {}) {
    const q = String(state.chatSearchQuery || "").trim().toLowerCase();
    const matches = Array.isArray(state.chatSearchMatches) ? state.chatSearchMatches : [];
    const previous = state.chatSearchFocus;
    if (!q || matches.length === 0) {
      state.chatSearchIdx = -1;
    } else {
      if (state.chatSearchIdx < 0 || state.chatSearchIdx >= matches.length) {
        state.chatSearchIdx = matches.length - 1;
      }
    }
    const focused = matches[state.chatSearchIdx] || null;
    if (previous !== focused) {
      previous?.classList.remove("is-search-focus");
      focused?.classList.add("is-search-focus");
      state.chatSearchFocus = focused;
    }
    highlightSearch(focused, q);
    if (opts.scroll) focused?.scrollIntoView?.({ block: "center", behavior: "smooth" });
    if (el.chatSearchCount) {
      el.chatSearchCount.hidden = !q;
      if (q) {
        el.chatSearchCount.textContent = matches.length > 0
          ? `${state.chatSearchIdx + 1}/${matches.length}건`
          : "0건";
      }
    }
    const showNav = Boolean(q && matches.length > 0);
    if (el.btnChatSearchPrev) el.btnChatSearchPrev.hidden = !showNav;
    if (el.btnChatSearchNext) el.btnChatSearchNext.hidden = !showNav;
    if (el.btnChatSearchClear) {
      // 앞뒤 공백은 검색에서 빼지만, 공백만 입력했을 때도 전부 지울 수 있어요.
      el.btnChatSearchClear.hidden = !state.chatSearchQuery;
    }
  }

  function stepChatSearchMatch(delta) {
    const matches = Array.isArray(state.chatSearchMatches) ? state.chatSearchMatches : [];
    if (matches.length === 0) return;
    const len = matches.length;
    if (state.chatSearchIdx < 0 || state.chatSearchIdx >= len) {
      state.chatSearchIdx = delta < 0 ? len - 1 : 0;
    } else {
      state.chatSearchIdx = (state.chatSearchIdx + delta + len) % len;
    }
    syncChatSearchFocus({ scroll: true });
  }

  function getRowSearchText(row) {
    if (!row) return "";
    const ds = row.dataset || {};
    if (typeof ds.rawText === "string") {
      const body = ds.rawText.replace(/\[sticker:st_[a-zA-Z0-9_-]{4,24}\]/g, " ");
      const who = typeof row.querySelector === "function" ? row.querySelector(".msg-speaker") : null;
      return `${who ? who.textContent : ""} ${body}`.toLowerCase();
    }
    return String(row.textContent || "").toLowerCase();
  }

  function applySpeakerFilter(keepKey = "") {
    const target = state.activeSpeaker;
    const q = String(state.chatSearchQuery || "").trim().toLowerCase();
    const prevFocused = (
      Array.isArray(state.chatSearchMatches) &&
      state.chatSearchIdx >= 0 &&
      state.chatSearchIdx < state.chatSearchMatches.length
    )
      ? state.chatSearchMatches[state.chatSearchIdx]
      : null;
    const rows = Array.from(el.chatList.children || []);
    const matches = [];
    let shown = false;
    for (const row of rows) {
      const isAi = row.classList && row.classList.contains("msg-ai");
      const isDraft = row.classList && row.classList.contains("msg-draft");
      const speakerHide = isAi && Boolean(target) && normalizeSpeakerName(row.dataset.speaker) !== target;
      if (isDraft) {
        row.hidden = speakerHide;
        continue;
      }
      const searchHide = Boolean(q) && !getRowSearchText(row).includes(q);
      if (row.hidden !== (speakerHide || searchHide)) {
        row.hidden = speakerHide || searchHide;
        shown ||= !row.hidden;
      }
      if (!row.hidden && q) matches.push(row);
    }
    state.chatSearchMatches = matches;
    if (q && matches.length > 0) {
      const keptIdx = keepKey ? matches.findIndex(row => row.dataset.msgKey === keepKey) : matches.indexOf(prevFocused);
      state.chatSearchIdx = keptIdx >= 0 ? keptIdx : matches.length - 1;
    } else {
      state.chatSearchIdx = -1;
    }
    syncChatSearchFocus({ scroll: false });
    // 줄어든 목록에서 맨 끝을 보고 있었으면, 글이 다시 펼쳐져도 맨 위로 튀지 않고 끝에 있어요.
    if (shown && state.autoFollow) scrollToBottom(false);
  }

  function syncChatSearchUi() {
    const open = Boolean(state.chatSearchOpen || state.chatSearchQuery);
    if (el.chatSearchBox) el.chatSearchBox.hidden = !open;
    if (el.btnChatSearchToggle) {
      el.btnChatSearchToggle.setAttribute("aria-expanded", open ? "true" : "false");
      el.btnChatSearchToggle.classList.toggle("active", open);
    }
  }

  function renderSpeakerBar() {
    const hasMessages = Boolean(el.chatList && el.chatList.children.length > 0);
    const hasMultiSpeakers = state.speakers.length >= 2;
    const hasSearch = Boolean(state.chatSearchOpen || state.chatSearchQuery);
    syncChatSearchUi();
    if (!hasMultiSpeakers && !hasSearch && !hasMessages) {
      state.activeSpeaker = "";
      el.speakerBar.hidden = true;
      clearChildren(el.speakerChips);
      return;
    }
    el.speakerBar.hidden = false;
    if (!hasMultiSpeakers) {
      state.activeSpeaker = "";
      if (el.speakerCount) el.speakerCount.hidden = true;
      clearChildren(el.speakerChips);
      return;
    }
    if (el.speakerCount) el.speakerCount.hidden = false;
    if (state.activeSpeaker && !state.speakers.includes(state.activeSpeaker)) {
      state.activeSpeaker = "";
    }
    el.speakerCount.textContent = `화자 ${state.speakers.length}명`;
    clearChildren(el.speakerChips);

    const makeChip = (label, value) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "speaker-chip";
      btn.dataset.speakerVal = value;
      setChoiceName(btn, label);
      btn.setAttribute("aria-pressed", state.activeSpeaker === value ? "true" : "false");
      btn.addEventListener("click", () => {
        state.activeSpeaker = state.activeSpeaker === value ? "" : value;
        renderSpeakerBar();
        applySpeakerFilter();
        const nextBtn = Array.from(el.speakerChips.querySelectorAll(".speaker-chip")).find(
          (b) => b.dataset.speakerVal === value
        );
        if (nextBtn && typeof nextBtn.focus === "function") nextBtn.focus();
      });
      return btn;
    };

    el.speakerChips.appendChild(makeChip("전체", ""));
    for (const sp of state.speakers) {
      el.speakerChips.appendChild(makeChip(sp, sp));
    }
  }

  function findMessageRowByKey(msgKey) {
    if (!msgKey || !el.chatList) return null;
    const key = String(msgKey);
    const rows = el.chatList.children || [];
    for (let i = rows.length - 1; i >= 0; i -= 1) {
      const row = rows[i];
      if (row && row.dataset && row.dataset.msgKey === key) return row;
    }
    return null;
  }

  function syncRegenerateButtons() {
    if (!el.chatList) return;
    // 새 글에는 단추가 감춰져 있어요. 상태가 올 때마다 앞의 수백 줄을 다시 쓸 필요가 없어요.
    let row = el.chatList.lastElementChild;
    while (row?.classList.contains("msg-draft")) {
      row = row.previousElementSibling;
    }
    const current = row?.querySelector(".btn-msg-regen") || null;
    const previous = state.lastRegenButton;
    if (previous !== current) {
      if (previous) previous.hidden = previous.disabled = true;
      if (current) current.hidden = false;
      state.lastRegenButton = current;
    }
    const disabled = Boolean(state.regeneratingChat || state.sendingChat || state.busy);
    if (current && current.disabled !== disabled) current.disabled = disabled;
  }

  function ungroupMessageRowIfNeeded(nextRow, prevRow) {
    if (!nextRow || !nextRow.classList || !nextRow.classList.contains("msg-grouped")) return;
    const nextSpeaker = String((nextRow.dataset && nextRow.dataset.speaker) || "");
    const prevIsSameAi = Boolean(
      prevRow &&
      prevRow.classList &&
      prevRow.classList.contains("msg-ai") &&
      !prevRow.classList.contains("msg-draft") &&
      String((prevRow.dataset && prevRow.dataset.speaker) || "") === nextSpeaker
    );
    if (prevIsSameAi) return;
    nextRow.classList.remove("msg-grouped");
    const avatar = typeof nextRow.querySelector === "function" ? nextRow.querySelector(".msg-avatar") : null;
    if (avatar) {
      const cleanLabel = String((avatar.dataset && avatar.dataset.avatarLabel) || normalizeSpeakerName(nextSpeaker) || nextSpeaker || "동행");
      avatar.tabIndex = 0;
      if (typeof avatar.removeAttribute === "function") avatar.removeAttribute("aria-hidden");
      avatar.title = "클릭해서 프로필 사진 설정";
      avatar.setAttribute("aria-label", `${cleanLabel} 프로필 사진 설정`);
    }
  }

  function removeMessageNodeById(rawId) {
    const id = rawId !== null && rawId !== undefined ? String(rawId) : "";
    if (!id) return false;
    noteMessageChange(id, "delete");
    state.seenMsgIds.delete(id);
    if (state.ttsPlaying && state.ttsCurrentKey === id) {
      skipCurrentTts();
    } else if (Array.isArray(state.ttsQueue) && state.ttsQueue.length > 0) {
      const kept = [];
      let droppedAny = false;
      for (const item of state.ttsQueue) {
        if (item && String(item.key || "") === id) {
          cleanupDroppedTtsItem(item);
          droppedAny = true;
        } else {
          kept.push(item);
        }
      }
      if (droppedAny) {
        state.ttsQueue = kept;
        syncTtsPlayButtons();
        reportPilotTtsState();
      }
    }
    const row = findMessageRowByKey(id);
    if (!row) return false;
    const prevRow = row.previousElementSibling || null;
    const nextRow = row.nextElementSibling || null;
    if (state.activeEditRow === row) state.activeEditRow = null;
    if (row.parentNode === el.chatList) el.chatList.removeChild(row);
    ungroupMessageRowIfNeeded(nextRow, prevRow);
    state.lastRenderedMsg = null;
    const nextSpeakers = [];
    for (const child of Array.from(el.chatList.children || [])) {
      if (child && child.classList && child.classList.contains("msg-ai") && !child.classList.contains("msg-draft")) {
        const clean = normalizeSpeakerName(child.dataset && child.dataset.speaker);
        if (clean && !nextSpeakers.includes(clean)) nextSpeakers.push(clean);
      }
    }
    state.speakers = nextSpeakers;
    renderSpeakerBar();
    applySpeakerFilter();
    syncRegenerateButtons();
    updateEmptyBanner();
    return true;
  }

  function updateMessageTtsById(rawId, nextTts) {
    const id = rawId !== null && rawId !== undefined ? String(rawId) : "";
    if (!id || typeof nextTts !== "string") return false;
    const row = findMessageRowByKey(id);
    const trimmed = nextTts.trim();
    const fallbackRaw = row && row.dataset ? String(row.dataset.rawText || "") : "";
    const effectiveRaw = trimmed.length > 0 ? nextTts : fallbackRaw;
    if (row && row.dataset) {
      row.dataset.ttsText = effectiveRaw;
      row.dataset.hasMsgTts = trimmed.length > 0 ? "1" : "0";
    }
    if (Array.isArray(state.ttsQueue) && state.ttsQueue.length > 0) {
      const clean = stripForTts(effectiveRaw);
      let touchedHead = false;
      const kept = [];
      for (let i = 0; i < state.ttsQueue.length; i += 1) {
        const item = state.ttsQueue[i];
        if (item && String(item.key || "") === id) {
          if (clean && item.text === clean) {
            kept.push(item);
            continue;
          }
          const prov = item.provider || state.ttsProvider;
          if (!item.previewUrl && prov !== "browser") {
            const oldKey = buildTtsCacheKey(prov, item.text, item.voiceId || "", item.lang || "", item.speaker);
            cancelTtsPrefetch(oldKey);
          }
          if (clean) {
            item.text = clean;
            item._prefetchFailed = false;
            item._prefetchError = null;
            item._prefetchKey = "";
            item.cutNotice = false;
            kept.push(item);
          } else {
            cleanupDroppedTtsItem(item);
          }
          if (i === 0) touchedHead = true;
        } else {
          kept.push(item);
        }
      }
      state.ttsQueue = kept;
      if (touchedHead && state.ttsPlaying) {
        if (state.ttsQueue.length > 0) {
          prefetchNextTtsItem(state.ttsRunId);
        } else {
          cancelTtsPrefetch();
        }
      }
      syncTtsPlayButtons();
      reportPilotTtsState();
    }
    return Boolean(row);
  }

  // 작성 중인 말풍선은 항상 목록 맨 끝에 모아요. 글자가 올 때마다 앞의 500줄을 복사하지 않아요.
  function trailingDrafts() {
    const rows = el.chatList.children || [];
    const drafts = [];
    for (let i = rows.length - 1; i >= 0 && rows[i]?.classList?.contains("msg-draft"); i -= 1) {
      drafts.push(rows[i]);
    }
    return drafts.reverse();
  }

  // 한 화면에 여러 조각이 들어와도 높이는 한 번만 재요. 읽던 곳에서 움직였으면 따라가지 않아요.
  let draftScrollPending = false;
  function followDraft() {
    if (draftScrollPending) return;
    draftScrollPending = true;
    nextFrame(() => {
      draftScrollPending = false;
      if (el.chatList.lastElementChild?.classList.contains("msg-draft") && (state.autoFollow || isNearBottom())) scrollToBottom(true);
    });
  }

  function upsertMessageDraft(data) {
    if (!data || typeof data !== "object" || !el.chatList) return null;
    const turnId = data.turn_id !== undefined && data.turn_id !== null ? String(data.turn_id).trim() : "";
    const hasIdx = data.msg_idx !== undefined && data.msg_idx !== null && data.msg_idx !== "";
    if (!turnId || !hasIdx || typeof data.text !== "string") return null;
    const draftKey = `${turnId}:${String(data.msg_idx)}`;
    let row = trailingDrafts().find(child => child.dataset.draftKey === draftKey);
    const rawSpeaker = String(data.speaker || "").trim();
    const displaySpeaker = rawSpeaker || "응답 작성 중...";
    const cleanSpeaker = rawSpeaker ? (normalizeSpeakerName(rawSpeaker) || rawSpeaker) : "";
    if (!row) {
      row = document.createElement("div");
      row.className = "msg msg-ai msg-draft";
      row.dataset.draftKey = draftKey;
      row.dataset.draftTurnId = turnId;
      const body = document.createElement("div");
      body.className = "msg-body";
      const head = document.createElement("div");
      head.className = "msg-head";
      const who = document.createElement("span");
      who.className = "msg-speaker";
      head.appendChild(who);
      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";
      body.appendChild(head);
      body.appendChild(bubble);
      row.appendChild(body);
      el.chatList.appendChild(row);
      updateEmptyBanner();
    }
    if (row.dataset.speaker !== rawSpeaker) {
      row.dataset.speaker = rawSpeaker;
      if (cleanSpeaker) applySpeakerColorVars(row, cleanSpeaker);
      const whoEl = row.querySelector(".msg-speaker");
      if (whoEl) whoEl.textContent = displaySpeaker;
    }
    const hidden = Boolean(state.activeSpeaker && cleanSpeaker && cleanSpeaker !== state.activeSpeaker);
    if (row.hidden !== hidden) row.hidden = hidden;
    const bubbleEl = row.querySelector(".msg-bubble");
    if (bubbleEl && bubbleEl.textContent !== data.text) bubbleEl.textContent = data.text;
    followDraft();
    return row;
  }

  function removeMessageDraft(draftKey) {
    if (!draftKey || !el.chatList) return false;
    const key = String(draftKey);
    let removed = false;
    for (const child of trailingDrafts()) {
      if (child.dataset.draftKey === key) {
        if (child.parentNode === el.chatList) el.chatList.removeChild(child);
        removed = true;
      }
    }
    if (removed) updateEmptyBanner();
    return removed;
  }

  function clearMessageDrafts(turnId = "") {
    if (!el.chatList) return 0;
    const target = turnId !== undefined && turnId !== null ? String(turnId).trim() : "";
    let count = 0;
    for (const child of trailingDrafts()) {
      if (target && (!child.dataset || child.dataset.draftTurnId !== target)) continue;
      if (child.parentNode === el.chatList) el.chatList.removeChild(child);
      count += 1;
    }
    if (count > 0) updateEmptyBanner();
    return count;
  }

  function setMessageEditedBadge(row, edited) {
    if (!row || !edited) return;
    const head = typeof row.querySelector === "function" ? row.querySelector(".msg-head") : null;
    if (!head) return;
    if (typeof head.querySelector === "function" && head.querySelector(".msg-edited")) return;
    const metaBox = (typeof head.querySelector === "function" && head.querySelector(".msg-meta")) || head;
    metaBox.appendChild(createEditedBadge());
  }

  function applyMessageUpdated(data) {
    if (!data || typeof data !== "object") return false;
    const id = data.id !== undefined && data.id !== null ? String(data.id) : "";
    if (!id) return false;
    noteMessageChange(id, "edit", data);
    const row = findMessageRowByKey(id);
    if (row && typeof data.text === "string") {
      row.dataset.rawText = data.text;
      const body = typeof row.querySelector === "function" ? row.querySelector(".msg-body") : null;
      const bubble = body && typeof body.querySelector === "function" ? body.querySelector(".msg-bubble") : null;
      if (body) body.dataset.rawText = data.text;
      if (body && bubble && (!row.classList || !row.classList.contains("is-editing"))) {
        renderMessageContent(body, bubble, data.text);
      }
    }
    if (typeof data.tts === "string") {
      updateMessageTtsById(id, data.tts);
    }
    if (row && data.edited === true) {
      setMessageEditedBadge(row, true);
    }
    if (row && state.chatSearchQuery) applySpeakerFilter();
    return Boolean(row);
  }

  function cancelInlineMessageEdit(row, opts = {}) {
    if (!row) return;
    const body = typeof row.querySelector === "function" ? row.querySelector(".msg-body") : null;
    const inside = !opts.skipRender && body?.contains?.(document.activeElement);
    if (body) {
      for (const child of Array.from(body.children || [])) {
        if (child && child.classList && child.classList.contains("msg-edit-wrap")) {
          body.removeChild(child);
        } else if (child && child.classList && child.classList.contains("msg-stickers")) {
          child.hidden = false;
        }
      }
      const bubble = typeof body.querySelector === "function" ? body.querySelector(".msg-bubble") : null;
      if (bubble) {
        bubble.hidden = false;
        if (!opts.skipRender && row.dataset && typeof row.dataset.rawText === "string") {
          renderMessageContent(body, bubble, row.dataset.rawText);
        }
      }
    }
    if (row.classList) row.classList.remove("is-editing");
    if (state.activeEditRow === row) state.activeEditRow = null;
    if (inside) row.querySelector(".btn-msg-edit")?.focus?.();
  }

  function keepInlineDraft(room, resume = false) {
    const row = state.activeEditRow;
    const input = row?.querySelector(".msg-edit-input");
    if (!input || !room || input.value === input.defaultValue) return;
    const id = row.dataset.msgKey;
    state.editDrafts.set(JSON.stringify([room, id]), {
      original: input.defaultValue, value: input.value, start: input.selectionStart, end: input.selectionEnd,
    });
    if (resume) state.resumeEdit.set(room, id);
  }

  // 편집 중 알림이 늘거나 다른 글이 펼쳐져도 두 단추는 대화 칸 안에 남겨요.
  function editActionsOffset(actions) {
    const box = el.chatScroll.getBoundingClientRect();
    const buttons = actions.getBoundingClientRect();
    if (buttons.bottom > box.bottom) return Math.ceil(buttons.bottom - box.bottom);
    if (buttons.top < box.top) return Math.floor(buttons.top - box.top);
    return 0;
  }

  function revealEditActions(actions) {
    if (el.chatScroll.contains(actions)) el.chatScroll.scrollTop += editActionsOffset(actions);
  }

  function startInlineMessageEdit(row, rawId, focus = true) {
    if (!row || (row.classList && row.classList.contains("is-editing"))) return;
    if (state.activeEditRow && state.activeEditRow !== row) {
      keepInlineDraft(chatRoomId());
      cancelInlineMessageEdit(state.activeEditRow);
    }
    const body = typeof row.querySelector === "function" ? row.querySelector(".msg-body") : null;
    const bubble = body && typeof body.querySelector === "function" ? body.querySelector(".msg-bubble") : null;
    if (!body || !bubble) return;
    row.classList.add("is-editing");
    state.activeEditRow = row;
    bubble.hidden = true;
    for (const child of Array.from(body.children || [])) {
      if (child && child.classList && child.classList.contains("msg-stickers")) {
        child.hidden = true;
      }
    }
    const wrap = document.createElement("div");
    wrap.className = "msg-edit-wrap";
    const ta = document.createElement("textarea");
    ta.className = "control textarea msg-edit-input";
    ta.maxLength = MSG_EDIT_MAX;
    ta.rows = 3;
    const room = chatRoomId();
    const draftKey = JSON.stringify([room, String(rawId)]);
    const draft = state.editDrafts.get(draftKey);
    const original = draft?.original ?? row.dataset.rawText ?? "";
    ta.defaultValue = original;
    if (draft) {
      ta.value = draft.value;
      ta.setSelectionRange(draft.start, draft.end);
      state.editDrafts.delete(draftKey);
    }
    state.resumeEdit.delete(room);
    ta.setAttribute("aria-label", "메시지 편집");
    const actions = document.createElement("div");
    actions.className = "msg-edit-actions";
    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "btn btn-primary btn-xs btn-msg-edit-save";
    saveBtn.textContent = "저장";
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn btn-xs btn-msg-edit-cancel";
    cancelBtn.textContent = "취소";
    let saving = false;
    let reviewed = null;
    const changed = document.createElement("div");
    changed.className = "msg-edit-other";
    changed.hidden = true;
    changed.setAttribute("role", "status");
    const save = async (explicit = false) => {
      if (saving) return;
      if (state.activeEditRow !== row || room !== chatRoomId()) return;
      const next = String(ta.value || "").trim();
      if (!next) {
        showToast("메시지 내용을 입력해 주세요.", "warn");
        return;
      }
      if (next.length > MSG_EDIT_MAX) {
        showToast(`메시지는 ${MSG_EDIT_MAX.toLocaleString("ko-KR")}자까지 입력할 수 있어요.`, "warn");
        return;
      }
      const current = row.dataset.rawText || "";
      if (original !== current && (!explicit || reviewed !== current)) {
        reviewed = current;
        const label = document.createElement("strong");
        label.textContent = "다른 창에서 고친 글";
        const copy = document.createElement("p");
        copy.textContent = current;
        changed.replaceChildren(label, copy);
        changed.hidden = false;
        saveBtn.classList.remove("btn-primary");
        saveBtn.textContent = "내 글로 덮기";
        cancelBtn.textContent = "다른 글 남기기";
        revealEditActions(actions);
        return;
      }
      saving = true;
      ta.disabled = true;
      saveBtn.disabled = true;
      cancelBtn.disabled = true;
      try {
        const res = await apiFetch("/api/chat/edit", {
          method: "POST",
          body: { id: String(rawId), text: next, session_id: room, expected_text: current },
        });
        if (res && res.ok === false) {
          throw new Error(res.error || "메시지를 수정하지 못했어요.");
        }
        if (state.editDrafts.get(draftKey)?.value.trim() === next) {
          state.editDrafts.delete(draftKey);
          if (state.resumeEdit.get(room) === String(rawId)) state.resumeEdit.delete(room);
        }
        if (room !== chatRoomId() || row.parentNode !== el.chatList) return;
        if (row.querySelector(".msg-edit-input") === ta) cancelInlineMessageEdit(row, { skipRender: true });
        applyMessageUpdated({
          id: res && res.id !== undefined ? res.id : rawId,
          text: res && typeof res.text === "string" ? res.text : next,
          tts: res && typeof res.tts === "string" ? res.tts : undefined,
          edited: true,
        });
      } catch (err) {
        showToast(`메시지 수정 실패: ${formatError(err)}`, "err");
        if (err.status === 409 && room === chatRoomId()) loadMessages({ preserveView: true });
        ta.disabled = false;
        saveBtn.disabled = false;
        cancelBtn.disabled = false;
      } finally {
        saving = false;
      }
    };
    saveBtn.addEventListener("click", (ev) => save(ev.detail <= 1));
    saveBtn.addEventListener("keydown", (ev) => {
      if (ev.repeat && (ev.key === "Enter" || ev.key === " ")) ev.preventDefault();
    });
    cancelBtn.addEventListener("click", () => cancelInlineMessageEdit(row));
    ta.addEventListener("keydown", (ev) => {
      if (ev.isComposing || ev.keyCode === 229 || ev.defaultPrevented) return;
      if (ev.key === "Escape" && el.stickerPopover && !el.stickerPopover.hidden) return;
      if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
        if (typeof ev.preventDefault === "function") ev.preventDefault();
        save();
      } else if (ev.key === "Escape") {
        if (typeof ev.preventDefault === "function") ev.preventDefault();
        if (typeof ev.stopPropagation === "function") ev.stopPropagation();
        cancelInlineMessageEdit(row);
      }
    });
    actions.appendChild(saveBtn);
    actions.appendChild(cancelBtn);
    wrap.appendChild(ta);
    wrap.appendChild(changed);
    wrap.appendChild(actions);
    body.appendChild(wrap);
    if (focus) {
      ta.focus();
      revealEditActions(actions);
    }
  }

  function createEditMessageButton(row, rawId, msgKey) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "msg-copy btn-msg-edit";
    btn.dataset.icon = "edit";
    btn.dataset.msgKey = msgKey;
    btn.textContent = "수정";
    btn.title = "수정";
    btn.setAttribute("aria-label", "메시지 수정");
    btn.addEventListener("click", () => startInlineMessageEdit(row, rawId));
    return btn;
  }

  async function regenerateLastTurn(id) {
    if (state.regeneratingChat || state.sendingChat || state.busy || state.sessionBusy || state.pilotBusy) return false;
    if (performance.now() < state.regenRestUntil) return false;
    const room = chatRoomId();
    const way = state.flexOnce;
    state.regeneratingChat = true;
    syncRegenerateButtons();
    try {
      const res = await apiFetch("/api/chat/regenerate", { method: "POST", body: { way: way || "", session_id: room, id } });
      if (res && res.ok === false) {
        throw new Error(res.error || "다시 말하기에 실패했어요.");
      }
      if (state.flexOnce === way) state.flexOnce = null;
      state.regenRestUntil = performance.now() + DELETE_CONFIRM_GAP_MS;
      renderSpeed();
      if (room !== chatRoomId()) return false;
      if (res && Array.isArray(res.removed_ids)) {
        for (const rid of res.removed_ids) removeMessageNodeById(rid);
      }
      return true;
    } catch (err) {
      if (err && err.status === 409) {
        showToast(formatError(err), "warn");
      } else {
        showToast(`다시 말하기 실패: ${formatError(err)}`, "err");
      }
      return false;
    } finally {
      state.regeneratingChat = false;
      syncRegenerateButtons();
    }
  }

  // --- 답 받는 속도 ---
  function flexWhyNot() {
    const opt = (state.speedOptions || []).find((o) => o.id === "flex");
    return opt ? opt.why : "";
  }

  function chatWay() {
    if (flexWhyNot()) return "standard";
    return state.flexOnce || state.speedChat || "standard";
  }

  function renderSpeed() {
    const opts = state.speedOptions || [];
    if (!opts.length || !el.speedChat) return;
    for (const [sel, say, saved] of [
      [el.speedChat, el.speedChatSay, state.speedChat],
      [el.speedMemory, el.speedMemorySay, state.speedMemory],
    ]) {
      const sig = JSON.stringify(opts);
      if (sel.dataset.sig !== sig) {
        sel.dataset.sig = sig;
        sel.replaceChildren(...opts.map((o) => {
          const node = new Option(o.why ? `${o.name} (지금은 안 돼요)` : o.name, o.id);
          node.disabled = Boolean(o.why);
          return node;
        }));
      }
      if (!isFocusInside(sel)) sel.value = saved || "standard";
      const cur = opts.find((o) => o.id === sel.value) || opts[0];
      const off = opts.find((o) => o.why);
      say.textContent = cur.why
        ? `${cur.why} 그래서 보통 값으로 바로 받아요.`
        : cur.say + (off ? ` ${off.name}: ${off.why}` : "");
    }
    const why = flexWhyNot();
    el.chkFlexOnce.checked = chatWay() === "flex";
    el.flexOnceWrap.classList.toggle("is-off", Boolean(why));
    const flex = opts.find((o) => o.id === "flex");
    el.flexOnceWrap.title = why ? `플렉스를 못 써요. ${why}` : `이번 답만 바꿔요. ${flex ? flex.say : ""}`;
    renderSpeedWait();
  }

  function speedWaitText(w) {
    const sec = Math.max(0, Math.floor((Date.now() - w.since_ms) / 1000));
    const took = sec < 60 ? `${sec}초` : `${Math.floor(sec / 60)}분 ${sec % 60}초`;
    if (w.late) return `${took}째예요. 더 기다릴까요?`;
    return `${w.resting ? "붐벼서 잠깐 쉬는 중" : "반값으로 기다리는 중"} · ${took}`;
  }

  function renderSpeedWait() {
    const waits = state.speedWaiting || {};
    if (el.btnAnswerNow) {
      el.btnAnswerNow.hidden = !waits.chat;
      if (waits.chat) el.typingText.textContent = speedWaitText(waits.chat);
    }
    if (el.memoryWait) {
      el.memoryWait.hidden = !waits.memory;
      if (waits.memory) el.memoryWaitText.textContent = speedWaitText(waits.memory);
    }
    const waiting = Boolean(waits.chat || waits.memory);
    if (waiting && !state.speedTimer) state.speedTimer = setInterval(renderSpeedWait, 1000);
    if (!waiting && state.speedTimer) {
      clearInterval(state.speedTimer);
      state.speedTimer = 0;
    }
  }

  async function answerNow(job, btn) {
    const room = chatRoomId(), waitId = state.speedWaiting?.[job]?.wait_id;
    if (!waitId || btn.disabled) return;
    const request = (force) => apiFetch("/api/speed/now", {
      method: "POST", body: { job, force, session_id: room, wait_id: waitId },
    });
    btn.disabled = true;
    try {
      let res = await request(false);
      if (res.confirm) {
        // 확인 창이 늦게 열리거나 늦게 답해도 다음 답의 요금을 바꾸지는 않아요.
        const waiting = () => chatRoomId() === room && state.speedWaiting?.[job]?.wait_id === waitId;
        if (!waiting()) return;
        if (!await askUser({ title: "지금 바로 받을까요?", text: res.confirm, yes: "보통 값으로 받기" })) return;
        if (!waiting()) return void showToast("그사이 기다리던 답이 끝나서 새로 받지 않았어요.", "info");
        res = await request(true);
      }
      if (!res.accepted && res.reason) {
        showToast(res.reason, "info");
      }
    } catch (err) {
      showToast(`바로 받기 실패: ${formatError(err)}`, "err");
    } finally {
      btn.disabled = false;
    }
  }

  async function cancelGeneration() {
    if (!state.busy || state.cancellingGen) return false;
    state.cancellingGen = true;
    if (el.btnCancelGen) {
      el.btnCancelGen.disabled = true;
      el.btnCancelGen.textContent = "취소 중...";
    }
    try {
      const room = chatRoomId();
      const res = await apiFetch("/api/chat/cancel", { method: "POST", body: { session_id: room } });
      if (room !== chatRoomId()) return false;
      clearMessageDrafts();
      if (res && res.state && res.state.busy === false) applyState(res.state);
      return Boolean(res && res.ok !== false);
    } catch (err) {
      state.cancellingGen = false;
      if (el.btnCancelGen) {
        el.btnCancelGen.disabled = !state.busy;
        el.btnCancelGen.textContent = "취소";
      }
      showToast(`응답 취소 실패: ${formatError(err)}`, "err");
      return false;
    }
  }

  function createDeleteMessageButton(rawId, msgKey) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "msg-copy btn-msg-delete";
    btn.dataset.icon = "delete";
    btn.dataset.msgKey = msgKey;
    btn.textContent = "삭제";
    btn.title = "삭제";
    btn.setAttribute("aria-label", "메시지 삭제");
    let confirming = false;
    let timer = null;
    let deleting = false;
    const reset = () => {
      if (timer) {
        window.clearTimeout(timer);
        timer = null;
      }
      confirming = false;
      btn.textContent = "삭제";
      btn.classList.remove("is-confirming");
    };
    guardDeleteButton(btn, reset);
    btn.addEventListener("click", async () => {
      if (deleting) return;
      if (!confirming) {
        confirming = true;
        btn.textContent = "삭제?";
        btn.classList.add("is-confirming");
        timer = window.setTimeout(reset, MSG_DELETE_CONFIRM_MS);
        return;
      }
      reset();
      deleting = true;
      btn.disabled = true;
      const room = chatRoomId();
      try {
        const res = await apiFetch("/api/chat/delete", {
          method: "POST",
          body: { id: String(rawId), session_id: room },
        });
        if (res && res.ok === false) {
          throw new Error(res.error || "메시지를 삭제하지 못했어요.");
        }
        if (room === chatRoomId()) removeMessageNodeById(msgKey);
      } catch (err) {
        showToast(`메시지 삭제 실패: ${formatError(err)}`, "err");
        btn.disabled = false;
      } finally {
        deleting = false;
      }
    });
    return btn;
  }

  function renderQuickChips() {
    const open = Boolean(state.quickChipsOpen);
    if (el.btnQuickChips) {
      el.btnQuickChips.setAttribute("aria-expanded", open ? "true" : "false");
      el.btnQuickChips.classList.toggle("active", open);
    }
    const box = el.chatQuickChips;
    if (!box) return;
    box.hidden = !open;
    if (open) {
      const eff = state.watchMode === "auto" ? state.detectedWatchMode : state.watchMode;
      const isMedia = eff === "video" || eff === "general";
      const list = isMedia ? QUICK_CHIPS_MEDIA : QUICK_CHIPS_GAME;
      const sig = isMedia ? "media" : "game";
      if (sig !== state.quickChipsSig || box.children.length === 0) {
        clearChildren(box);
        const frag = document.createDocumentFragment();
        for (const phrase of list) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "pill-btn";
          setChoiceName(btn, phrase);
          btn.addEventListener("click", () => dispatchChatText(phrase, phrase, false));
          frag.appendChild(btn);
        }
        box.appendChild(frag);
        state.quickChipsSig = sig;
      }
    }
    syncComposerStackHeight();
  }

  function parseMessageTimeMs(msg) {
    if (!msg || typeof msg !== "object") return null;
    if (typeof msg.timestamp === "number" && Number.isFinite(msg.timestamp)) {
      return msg.timestamp < 1e12 ? msg.timestamp * 1000 : msg.timestamp;
    }
    if (typeof msg.created_at === "number" && Number.isFinite(msg.created_at)) {
      return msg.created_at < 1e12 ? msg.created_at * 1000 : msg.created_at;
    }
    const raw = String(msg.created_at || msg.ts || "").trim();
    if (!raw) return null;
    const hm = raw.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/);
    if (hm) {
      const h = parseInt(hm[1], 10);
      const m = parseInt(hm[2], 10);
      const s = hm[3] ? parseInt(hm[3], 10) : 0;
      if (h <= 23 && m <= 59 && s <= 59) return ((h * 60 + m) * 60 + s) * 1000;
    }
    const parsed = Date.parse(raw);
    return Number.isNaN(parsed) ? null : parsed;
  }

  function shouldGroupWithPrev(msg) {
    const role = String(msg.role || "assistant").toLowerCase();
    if (role !== "assistant") return false;
    const prev = state.lastRenderedMsg;
    if (!prev || prev.role !== "assistant") return false;
    const speaker = String(msg.speaker || "동행");
    if (prev.speaker !== speaker) return false;
    const curMs = parseMessageTimeMs(msg);
    if (curMs === null || prev.tsMs === null) {
      const curTs = String(msg.ts || "").trim();
      return Boolean(curTs) && curTs === prev.tsRaw;
    }
    let diff = curMs - prev.tsMs;
    if (diff < -20 * 3600 * 1000) diff += 24 * 3600 * 1000;
    return diff >= 0 && diff <= MSG_GROUP_WINDOW_MS;
  }

  function recordLastRenderedMsg(msg) {
    const role = String(msg.role || "assistant").toLowerCase();
    state.lastRenderedMsg = {
      role,
      speaker: role === "assistant" ? String(msg.speaker || "동행") : "",
      tsMs: parseMessageTimeMs(msg),
      tsRaw: String(msg.ts || "").trim(),
    };
  }

  function createImageBadge() {
    const badge = document.createElement("span");
    badge.className = "img-badge";
    badge.dataset.icon = "picture";
    badge.dataset.iconSize = "tiny";
    badge.textContent = "화면";
    badge.title = "게임 화면을 같이 보냈어요";
    return badge;
  }

  function createEditedBadge() {
    const ed = document.createElement("span");
    ed.className = "msg-edited";
    ed.textContent = "수정됨";
    return ed;
  }

  // 초는 따로 감싸서 좁은 폰에서만 접어요(글 도구가 한 줄에 서게).
  function fillTime(node, ts) {
    const m = /^(\d{1,2}:\d{2})(:\d{2})$/.exec(ts);
    node.textContent = m ? m[1] : ts;
    if (!m) return;
    const sec = document.createElement("span");
    sec.className = "msg-sec";
    sec.textContent = m[2];
    node.title = ts;
    node.appendChild(sec);
  }

  function buildMessageNode(msg, opts = {}) {
    const role = String(msg.role || "assistant").toLowerCase();
    const text = String(msg.text || "");
    const hasMsgTts = typeof msg.tts === "string" && msg.tts.trim().length > 0;
    const ttsRaw = hasMsgTts ? msg.tts : text;
    const msgKey = msg.id !== undefined && msg.id !== null ? String(msg.id) : `local_${(state.ttsMsgSeq += 1)}`;
    const ts = String(msg.ts || "");

    if (role === "system" || role === "error") {
      const row = document.createElement("div");
      row.className = opts.animate ? "msg msg-system is-new" : "msg msg-system";
      row.dataset.msgKey = msgKey;
      const pill = document.createElement("div");
      pill.className = "msg-system-pill";
      const isErr = role === "error" || (msg.meta && msg.meta.error) || (msg.meta && msg.meta.level === "error");
      if (isErr) {
        pill.classList.add("is-error");
        pill.dataset.icon = "alert";
      }
      pill.textContent = ts ? `${text} (${ts})` : text;
      row.appendChild(pill);
      return row;
    }

    const row = document.createElement("div");
    row.className = role === "user" ? "msg msg-user" : "msg msg-ai";
    row.dataset.msgKey = msgKey;
    if (opts.animate) row.classList.add("is-new");
    if (opts.grouped && role !== "user") row.classList.add("msg-grouped");

    if (role !== "user") {
      const speaker = String(msg.speaker || "동행");
      const cleanSpeaker = normalizeSpeakerName(speaker) || speaker;
      row.dataset.speaker = speaker;
      applySpeakerColorVars(row, cleanSpeaker);
      if (state.activeSpeaker && cleanSpeaker !== state.activeSpeaker) {
        row.hidden = true;
      }
      const avatar = document.createElement("button");
      avatar.type = "button";
      avatar.className = "msg-avatar";
      avatar.dataset.avatarSpeaker = speaker;
      avatar.dataset.avatarLabel = cleanSpeaker;
      if (opts.grouped) {
        avatar.tabIndex = -1;
        avatar.setAttribute("aria-hidden", "true");
      } else {
        avatar.title = "클릭해서 프로필 사진 설정";
        avatar.setAttribute("aria-label", `${cleanSpeaker} 프로필 사진 설정`);
      }
      renderAvatarContent(avatar, speaker, cleanSpeaker);
      avatar.addEventListener("click", () => openAvatarPicker(speaker));
      row.appendChild(avatar);
    }

    const body = document.createElement("div");
    body.className = "msg-body";

    const head = document.createElement("div");
    head.className = "msg-head";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "msg-copy";
    copyBtn.dataset.icon = "copy";
    copyBtn.textContent = "복사";
    copyBtn.title = "복사";
    copyBtn.setAttribute("aria-label", "메시지 복사");
    copyBtn.addEventListener("click", () => {
      const latest = row.dataset.rawText !== undefined ? row.dataset.rawText : text;
      copyTextToClipboard(latest, copyBtn);
    });

    const meta = document.createElement("span");
    meta.className = "msg-meta";
    const tools = document.createElement("span");
    tools.className = "msg-tools";

    const hasServerId = msg.id !== undefined && msg.id !== null;
    row.dataset.rawText = text;
    row.dataset.ttsText = ttsRaw;
    row.dataset.hasMsgTts = hasMsgTts ? "1" : "0";
    if (role === "user") {
      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "msg-copy btn-msg-regen";
      retryBtn.dataset.icon = "retry";
      retryBtn.dataset.msgKey = msgKey;
      retryBtn.textContent = "다시 요청";
      retryBtn.title = "마지막 메시지 다시 요청";
      retryBtn.setAttribute("aria-label", "마지막 메시지 다시 요청");
      retryBtn.hidden = retryBtn.disabled = true;
      retryBtn.addEventListener("click", () => regenerateLastTurn(msg.id));
      const who = document.createElement("span");
      who.className = "msg-speaker";
      who.textContent = String(msg.speaker || "나");
      meta.appendChild(who);
      if (ts) {
        const tsSpan = document.createElement("span");
        tsSpan.className = "msg-ts";
        fillTime(tsSpan, ts);
        meta.appendChild(tsSpan);
      }
      if (msg.has_image) meta.appendChild(createImageBadge());
      if (msg.edited === true) meta.appendChild(createEditedBadge());
      tools.appendChild(copyBtn);
      if (hasServerId) tools.appendChild(createEditMessageButton(row, msg.id, msgKey));
      tools.appendChild(retryBtn);
      if (hasServerId) tools.appendChild(createDeleteMessageButton(msg.id, msgKey));
    } else {
      const who = document.createElement("span");
      who.className = "msg-speaker";
      who.textContent = String(msg.speaker || "동행");
      meta.appendChild(who);
      if (ts) {
        const tsSpan = document.createElement("span");
        tsSpan.className = "msg-ts";
        fillTime(tsSpan, ts);
        meta.appendChild(tsSpan);
      }
      if (msg.has_image) meta.appendChild(createImageBadge());
      if (msg.edited === true) meta.appendChild(createEditedBadge());
      const ttsBtn = document.createElement("button");
      ttsBtn.type = "button";
      ttsBtn.className = "msg-copy btn-msg-tts";
      ttsBtn.dataset.icon = "sound";
      ttsBtn.dataset.msgKey = msgKey;
      ttsBtn.textContent = "듣기";
      ttsBtn.title = "음성으로 듣기";
      ttsBtn.setAttribute("aria-label", "음성으로 듣기");
      const aiSpeaker = String(msg.speaker || "동행");
      ttsBtn.addEventListener("click", () => {
        const curTts = row.dataset.ttsText !== undefined ? row.dataset.ttsText : ttsRaw;
        const curHasTts = row.dataset.hasMsgTts === "1";
        speakMessageManually(msgKey, aiSpeaker, curTts, curHasTts);
      });
      const regenBtn = document.createElement("button");
      regenBtn.type = "button";
      regenBtn.className = "msg-copy btn-msg-regen";
      regenBtn.dataset.icon = "retry";
      regenBtn.dataset.msgKey = msgKey;
      regenBtn.textContent = "다시 말하기";
      regenBtn.title = "마지막 응답 다시 말하기";
      regenBtn.setAttribute("aria-label", "마지막 응답 다시 말하기");
      regenBtn.hidden = regenBtn.disabled = true;
      regenBtn.addEventListener("click", () => regenerateLastTurn(msg.id));
      tools.appendChild(ttsBtn);
      tools.appendChild(copyBtn);
      if (hasServerId) tools.appendChild(createEditMessageButton(row, msg.id, msgKey));
      tools.appendChild(regenBtn);
      if (hasServerId) tools.appendChild(createDeleteMessageButton(msg.id, msgKey));
    }
    head.appendChild(meta);
    head.appendChild(tools);

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";

    body.appendChild(head);
    body.appendChild(bubble);
    renderMessageContent(body, bubble, text);
    row.appendChild(body);

    if (role === "user") {
      const userLabel = String(msg.speaker || getUserDisplayLabel());
      const userAvatar = document.createElement("button");
      userAvatar.type = "button";
      userAvatar.className = "msg-avatar msg-avatar-user";
      userAvatar.dataset.avatarSpeaker = SELF_AVATAR_KEY;
      userAvatar.dataset.avatarLabel = userLabel;
      userAvatar.title = "클릭해서 프로필 사진 설정";
      userAvatar.setAttribute("aria-label", `${userLabel} 프로필 사진 설정`);
      renderAvatarContent(userAvatar, SELF_AVATAR_KEY, getUserDisplayLabel());
      userAvatar.addEventListener("click", () => openAvatarPicker(SELF_AVATAR_KEY));
      row.appendChild(userAvatar);
    }

    return row;
  }

  function finishedDraftKey(msg) {
    const draftTurnId = msg.pilot_turn_id !== undefined && msg.pilot_turn_id !== null && msg.pilot_turn_id !== ""
      ? String(msg.pilot_turn_id).trim()
      : (msg.turn_id !== undefined && msg.turn_id !== null && msg.turn_id !== "" ? String(msg.turn_id).trim() : "");
    const draftMsgIdx = msg.pilot_msg_idx !== undefined && msg.pilot_msg_idx !== null && msg.pilot_msg_idx !== ""
      ? msg.pilot_msg_idx
      : (msg.msg_idx !== undefined && msg.msg_idx !== null && msg.msg_idx !== "" ? msg.msg_idx : null);
    return draftTurnId && draftMsgIdx !== null ? `${draftTurnId}:${String(draftMsgIdx)}` : "";
  }

  function appendMessage(msg, shouldScroll = true) {
    if (!msg || typeof msg !== "object") return false;
    const draftKey = finishedDraftKey(msg);
    if (draftKey) removeMessageDraft(draftKey);
    if (msg.id !== undefined && msg.id !== null) {
      const key = String(msg.id);
      noteMessageChange(key, "add", msg);
      if (state.seenMsgIds.has(key)) return false;
      state.seenMsgIds.add(key);
    }
    const follow = state.autoFollow || isNearBottom();
    const role = String(msg.role || "assistant").toLowerCase();
    const previousSpeaker = state.activeSpeaker;
    let speakersChanged = role !== "user" && role !== "system" && role !== "error" &&
      registerSpeaker(msg.speaker || "동행");
    const grouped = shouldGroupWithPrev(msg);
    const node = buildMessageNode(msg, { animate: true, grouped });
    const draft = trailingDrafts()[0];
    if (draft) el.chatList.insertBefore(node, draft);
    else el.chatList.appendChild(node);
    while (el.chatList.children.length > CHAT_DOM_MAX) {
      const first = el.chatList.firstElementChild;
      const removed = first === state.activeEditRow ? first.nextElementSibling : first;
      if (!removed) break;
      const next = removed.nextElementSibling;
      if (removed.dataset && removed.dataset.msgKey) {
        state.seenMsgIds.delete(removed.dataset.msgKey);
      }
      el.chatList.removeChild(removed);
      if (forgetEvictedSpeaker(removed)) speakersChanged = true;
      ungroupMessageRowIfNeeded(next, null);
    }
    recordLastRenderedMsg(msg);
    if (speakersChanged || el.chatList.children.length === 1) renderSpeakerBar();
    if (speakersChanged) renderAvatarPanel();
    if (state.chatSearchQuery || previousSpeaker !== state.activeSpeaker) applySpeakerFilter();
    syncRegenerateButtons();
    updateEmptyBanner();
    if (shouldScroll) {
      if (follow) {
        scrollToBottom(false);
      } else if (!node.hidden) {
        state.unreadBelow += 1;
        el.scrollBottomFace.dataset.unread = String(Math.min(99, state.unreadBelow));
        setLatestHidden(false);
      }
    }
    return node.dataset.msgKey || true;
  }

  function chatRoomId() {
    return state.messagesSessionId || state.activeSessionId || undefined;
  }

  function isCurrentRoomList(res) {
    const room = res.state?.active_session_id;
    // 방 전환 응답에는 전송 확인이 없어요. 보류 중인 글이 있으면 목록에서 번호도 확인해요.
    const current = room || state.activeSessionId;
    return Array.isArray(res.messages) && (!room || room === state.activeSessionId)
      && !state.failedSends.get(current)?.uncertain
      && !recentQuickSends().some(failed => failed.room === current && failed.uncertain);
  }

  function beginChatRoom(room, previous = state.messagesSessionId) {
    if (!room || !previous || room === previous) return;
    // 다른 창에서 방을 바꿔도, 이미 연 편집과 글 메뉴는 원래 방에만 속해요.
    window.TWControls?.roomChanged?.();
    if (state.sessionRenameId && state.sessionRenameId !== room) {
      const id = state.sessionRenameId;
      const old = state.sessions.find(s => String(s?.id) === id);
      const draft = el.sessionRenameInput.value;
      if (old && draft !== String(old.title || old.game_title || "")) {
        state.sessionRenameDrafts.set(id, draft);
        if (!state.sessionBusy) showToast("대화방이 바뀌었어요. 이전 방에서 이름을 다시 누르면 이어서 고칠 수 있어요.", "info");
      }
      closeSessionRename();
    }
    keepInlineDraft(previous, true);
    if (el.chatInput.value) state.composerDrafts.set(previous, el.chatInput.value);
    else state.composerDrafts.delete(previous);
    el.chatInput.value = state.composerDrafts.get(room) || "";
    state.composerDrafts.delete(room);
    autoResizeInput();
    state.messagesSessionId = room;
    state.roomNeedsList = true;
    state.cancellingGen = false;
    if (el.btnCancelGen) {
      el.btnCancelGen.disabled = !state.busy;
      el.btnCancelGen.textContent = "취소";
    }
    clearMessageList();
  }

  function cancelMessageLoad() {
    state.messagesLoad?.controller.abort();
    state.messagesLoad = null;
  }

  // 목록 요청보다 먼저 도착한 새 글과 편집·삭제를 글 번호별로 합쳐요.
  // 화면에 한 번 띄운 글을 다시 알리거나 읽어 주지 않아요.
  function noteMessageChange(id, kind, data) {
    const load = state.messagesLoad;
    if (!load || (load.room && chatRoomId() && load.room !== chatRoomId())) return;
    if (!load.room) load.room = data?._chat_room || chatRoomId();
    const changes = load.changes;
    if (kind === "delete") {
      changes.set(id, null);
      return;
    }
    if (kind === "edit" && changes.get(id) === null) return;
    const change = changes.get(id) || {};
    if (kind === "add") change.add = data;
    else {
      change.edit = { ...change.edit };
      for (const key of ["text", "tts", "edited"]) if (data[key] !== undefined) change.edit[key] = data[key];
    }
    changes.set(id, change);
  }

  function mergeLiveMessages(list, changes) {
    if (!changes.size) return list;
    const merged = [];
    for (const message of list) {
      const key = String(message?.id);
      const change = changes.get(key);
      if (change === null) continue;
      merged.push(change?.edit ? { ...message, ...change.edit } : message);
      changes.delete(key);
    }
    for (const change of changes.values()) {
      if (change?.add) merged.push({ ...change.add, ...change.edit });
    }
    return merged;
  }

  function clearMessageList({ rebuilding = false, editor = null } = {}) {
    cancelMessageLoad();
    cancelConfirm(el.btnClearChat);
    state.activeEditRow = editor;
    if (editor) {
      // 조합 중인 한글과 선택 범위도 살아 있게 편집 칸은 문서에서 떼지 않아요.
      for (const row of Array.from(el.chatList.children)) if (row !== editor) row.remove();
    } else {
      clearChildren(el.chatList);
    }
    state.seenMsgIds.clear();
    state.lastRenderedMsg = null;
    state.speakers = [];
    state.activeSpeaker = "";
    state.chatSearchMatches = [];
    state.chatSearchIdx = -1;
    setLatestHidden(true);
    if (rebuilding) return;
    state.clearEpoch += 1;
    syncChatSearchFocus();
    syncRegenerateButtons();
    renderSpeakerBar();
    renderAvatarPanel();
    updateEmptyBanner();
  }

  function renderMessagesBulk(list, opts = {}) {
    const room = opts.sessionId || state.activeSessionId;
    const sameRoom = !state.messagesSessionId || state.messagesSessionId === room;
    if (!sameRoom) beginChatRoom(room);
    const preserveView = Boolean(opts.preserveView && sameRoom);
    const opening = !state.messagesSessionId;
    state.messagesSessionId = room;
    const waiting = state.failedSends.get(room);
    if (opening && editingRecoveredDraft(waiting, state.composerDrafts.get(room), el.chatInput.value)) {
      state.composerDrafts.delete(room);
    }
    settleReloadedSend(room, Array.isArray(list) ? list : [], opts.sendCheck);
    if (opening && state.composerDrafts.has(room)) {
      const draft = state.composerDrafts.get(room);
      state.composerDrafts.delete(room);
      // 브라우저가 전송 후 쓰던 뒷글을 먼저 되살렸으면, 확인 못 한 앞글만 붙여요.
      if (draft && el.chatInput.value !== draft) {
        const hasTail = waiting?.tail && waiting.tail === el.chatInput.value && waiting.restored === draft;
        if (!hasTail && state.failedSends.has(room)) {
          state.failedSends.set(room, withExtraDraft(waiting, draft, el.chatInput.value));
        }
        restoreFailedDraft(hasTail ? waiting.raw : draft, room);
      }
    }
    if (!preserveView && (state.chatSearchQuery || state.chatSearchOpen)) {
      state.chatSearchQuery = "";
      state.chatSearchOpen = false;
      if (el.chatSearchInput) el.chatSearchInput.value = "";
    }
    const prevSpeaker = preserveView ? state.activeSpeaker : "";
    const keepKey = preserveView ? state.chatSearchFocus?.dataset.msgKey : "";
    const wasFollowing = !preserveView || state.autoFollow || isNearBottom();
    const prevScrollTop = el.chatScroll ? el.chatScroll.scrollTop : 0;
    const rawItems = Array.isArray(list) ? list : [];
    const items = rawItems.length > CHAT_DOM_MAX ? rawItems.slice(-CHAT_DOM_MAX) : rawItems;
    const editing = sameRoom && state.activeEditRow;
    const pinnedKey = editing?.dataset?.msgKey || state.resumeEdit.get(room);
    if (pinnedKey && items !== rawItems && !items.some(msg => String(msg?.id) === pinnedKey)) {
      const pinned = rawItems.find(msg => String(msg?.id) === pinnedKey);
      if (pinned) items[0] = pinned;
    }
    const editor = editing && editing.parentNode === el.chatList &&
      items.some(msg => String(msg?.id) === editing.dataset.msgKey) ? editing : null;
    const drafts = sameRoom ? trailingDrafts() : [];
    if (editing && !editor) keepInlineDraft(room, true);
    clearMessageList({ rebuilding: true, editor });
    const frag = document.createDocumentFragment();
    for (const msg of items) {
      if (!msg || typeof msg !== "object") continue;
      if (msg.id !== undefined && msg.id !== null) state.seenMsgIds.add(String(msg.id));
      const role = String(msg.role || "assistant").toLowerCase();
      if (role !== "user" && role !== "system" && role !== "error") {
        registerSpeaker(msg.speaker || "동행");
      }
      const grouped = shouldGroupWithPrev(msg);
      if (editor && String(msg.id) === editor.dataset.msgKey) {
        el.chatList.insertBefore(frag, editor);
        if (!grouped) ungroupMessageRowIfNeeded(editor, null);
        if (msg.text !== editor.dataset.rawText) applyMessageUpdated(msg);
      } else {
        frag.appendChild(buildMessageNode(msg, { animate: false, grouped }));
      }
      recordLastRenderedMsg(msg);
    }
    if (drafts.length) {
      const finished = new Set(items.filter(Boolean).map(finishedDraftKey));
      for (const draft of drafts) if (!finished.has(draft.dataset.draftKey)) frag.appendChild(draft);
    }
    el.chatList.appendChild(frag);
    state.roomNeedsList = false;
    const resumeKey = state.resumeEdit.get(room);
    if (!editor && resumeKey) {
      const row = findMessageRowByKey(resumeKey);
      if (row) startInlineMessageEdit(row, resumeKey, false);
    }
    if (prevSpeaker && state.speakers.includes(prevSpeaker)) {
      state.activeSpeaker = prevSpeaker;
    }
    renderSpeakerBar();
    renderAvatarPanel();
    applySpeakerFilter(keepKey);
    syncRegenerateButtons();
    updateEmptyBanner();
    syncTtsPlayButtons();
    if (wasFollowing) {
      scrollToBottom(false);
      nextFrame(() => {
        if (state.autoFollow) scrollToBottom(false);
      });
    } else if (el.chatScroll) {
      el.chatScroll.scrollTop = prevScrollTop;
      state.autoFollow = false;
      setLatestHidden(isNearBottom());
    }
  }

  async function loadMessages(opts = {}) {
    cancelMessageLoad();
    const load = { controller: new AbortController(), changes: new Map(), room: chatRoomId() };
    state.messagesLoad = load;
    let rendering = false;
    try {
      const pendingSends = [...recentQuickSends().map(f => [f.room, f]), ...state.failedSends].filter(([room, f]) => (!load.room || room === load.room)
        && f.uncertain && /^[a-z0-9-]{1,64}$/.test(f.id)).slice(-32).map(([, f]) => f.id);
      const data = await apiFetch("/api/chat/messages", { signal: load.controller.signal, pendingSends });
      if (state.messagesLoad !== load) return;
      if (!Array.isArray(data?.messages)) throw new Error("대화 목록을 받지 못했어요.");
      if (data.session_id && state.activeSessionId && data.session_id !== state.activeSessionId) {
        await syncState();
        if (state.messagesLoad === load && !opts.retried) return loadMessages({ ...opts, retried: true });
        return;
      }
      const list = data.session_id && load.room && load.room !== data.session_id
        ? data.messages : mergeLiveMessages(data.messages, load.changes);
      rendering = true;
      renderMessagesBulk(list, { ...opts, sessionId: data.session_id, sendCheck: data.send_check });
    } catch (err) {
      if (!rendering && state.messagesLoad !== load) return;
      showToast(`대화 불러오기 실패: ${formatError(err)}`, "err");
    } finally {
      if (state.messagesLoad === load) state.messagesLoad = null;
    }
  }

  function autoResizeInput() {
    el.chatInput.style.height = "auto";
    el.chatInput.style.height = `${Math.min(120, Math.max(39, el.chatInput.scrollHeight))}px`;
    syncComposerStackHeight();
  }

  function restoreFailedDraft(draft, room) {
    if (room && room !== chatRoomId()) {
      const next = state.composerDrafts.get(room);
      state.composerDrafts.set(room, next ? draft + "\n" + next : draft);
      return;
    }
    const input = el.chatInput;
    const current = input.value;
    const prefix = current ? draft + "\n" : draft;
    const start = input.selectionStart;
    const end = input.selectionEnd;
    input.value = prefix + current;
    if (current) input.setSelectionRange(prefix.length + start, prefix.length + end);
    autoResizeInput();
  }

  function roomDraft(room) {
    return room && room !== chatRoomId() ? state.composerDrafts.get(room) || "" : el.chatInput.value;
  }

  function dismissSendNotice(room, id) {
    for (const item of Array.from(el.toastStack.children)) {
      const receipt = item._sendReceipt;
      if (receipt?.id === id && receipt.room === room) item._dismiss();
    }
  }

  function noteDelivered(msg) {
    if (msg?.role !== "user" || !msg._send_id) return;
    const pending = state.pendingSend;
    const room = msg._chat_room || (pending?.id === msg._send_id ? pending.room : chatRoomId());
    dismissSendNotice(room, msg._send_id);
    if (pending && msg._send_id === pending.id && (!msg._chat_room || msg._chat_room === pending.room)) {
      pending.seen = true;
      pending.wake?.();
      return;
    }
    // 복원한 다음에 도착 알림이 와도 그사이 손으로 바꾼 글은 건드리지 않아요.
    const failed = state.failedSends.get(room);
    if (failed && msg._send_id === failed.id) clearDeliveredDraft(room, failed);
    state.quickSends = state.quickSends.filter(quick => quick.id !== msg._send_id);
  }

  function recentQuickSends() {
    const now = Date.now();
    state.quickSends = state.quickSends.filter(quick => now - quick.at < QUICK_RETRY_MS);
    return state.quickSends;
  }

  function sendArrived(failed, list, check) {
    return (Array.isArray(check?.saved) && check.saved.includes(failed.id))
      || list.some(msg => msg?.role === "user" && msg._send_id === failed.id);
  }

  // 다른 탭에서 같은 글을 쓸 수 있어요. 서버가 전송 번호를 잊었다면 확인 없이 지우지 않아요.
  function sendLooksRepeated(failed, list, check) {
    if (failed.ambiguous || !check?.boot || !failed.boot || failed.after == null) return false;
    if (failed.boot === check.boot && !check.at_limit) return false;
    const before = failed.after ? list.findIndex(msg => String(msg?.id) === failed.after) : -1;
    if (failed.after && before < 0) return false;
    return list.slice(before + 1).some(msg => msg?.role === "user" && !msg._send_id && msg.text === failed.text);
  }

  function settleReloadedSend(room, list, check) {
    state.quickSends = recentQuickSends().filter(quick => {
      if (!quick.room) quick.room = room; // 방을 알기 전에 누른 빠른 말이에요.
      if (quick.room !== room || !quick.uncertain) return true;
      if (sendArrived(quick, list, check)) {
        dismissSendNotice(room, quick.id);
        return false;
      }
      if (sendLooksRepeated(quick, list, check)) quick.ambiguous = true;
      return true;
    });
    const failed = state.failedSends.get(room);
    if (!failed?.uncertain) return;
    if (sendArrived(failed, list, check)) {
      if (clearDeliveredDraft(room, failed)) showToast("앞서 보낸 글은 이미 도착해서 입력칸에서 뺐어요.", "info");
      return;
    }
    if (!sendLooksRepeated(failed, list, check)) return;
    failed.ambiguous = true;
    showToast("대화에 같은 글이 있어요. 다시 보내기 전에 확인해 주세요.", "warn");
  }

  let lastEditedReceipt = null;
  function clearDeliveredDraft(room, failed) {
    let settled = false;
    if (state.composerDrafts.get(room) === failed.restored) {
      if (failed.tail) state.composerDrafts.set(room, failed.tail);
      else state.composerDrafts.delete(room);
      settled = true;
    }
    if (room === chatRoomId() && el.chatInput.value === failed.restored) {
      el.chatInput.value = failed.tail;
      autoResizeInput();
      settled = true;
    }
    dismissSendNotice(room, failed.id);
    // 공백만 고쳤거나 뒷글을 지운 상태라면 다시 눌러도 도착한 번호로 확인해요.
    const current = (state.composerDrafts.get(room) || roomDraft(room)).trim();
    if (!settled && current && current !== failed.text) lastEditedReceipt = { room, text: failed.text };
    if (settled || current !== failed.text) state.failedSends.delete(room);
    return settled;
  }

  // typed 가 false 면 빠른 말이에요. 입력칸에 쓰던 글은 보내기 전에도, 실패한 뒤에도 그대로 둬요.
  async function dispatchChatText(text, restoreOnError, typed = true) {
    if (state.sendingChat || state.sendAsking || state.regeneratingChat || state.sessionBusy || state.pilotBusy || !text) return;
    const room = chatRoomId();
    // 끊긴 직후 되살린 글을 두 번째 누름이 곧바로 다시 보내지 않게 해요.
    const kept = state.failedSends.get(room);
    const quicks = recentQuickSends();
    const unsure = kept?.uncertain || quicks.some(quick => quick.room === room && quick.uncertain);
    if ((!room && (state.failedSends.size || quicks.length)) || (unsure && (!state.messagesSessionId || state.roomNeedsList))) {
      if (!state.messagesLoad) loadMessages({ preserveView: true });
      showToast("앞서 보낸 글을 확인하고 있어요. 대화가 보이면 다시 보내 주세요.", "info");
      return;
    }
    const keptAgain = kept && (kept.text === text ||
      (typed && kept.restored === restoreOnError && text === restoreOnError.trim() && kept.raw));
    const failed = keptAgain ? kept : quicks.find(quick => quick.room === room && quick.text === text);
    const retry = Boolean(failed);
    // 직접 쳐서 실패한 글이 입력칸에 그대로 있으면, 같은 빠른 말을 눌러도 그 글을 다시 보내는 거예요.
    const input = el.chatInput.value;
    const resend = !typed && keptAgain && (input === kept.restored || input.trim() === text);
    if (resend) restoreOnError = input === kept.restored ? kept.raw : input;
    const quick = !typed && !resend;
    if (retry && performance.now() < failed.until) return;
    const undone = lastEditedReceipt?.room === room && lastEditedReceipt?.text === text;
    const sameRequest = retry && failed.uncertain;
    const questions = [
      (undone || (retry && failed.ambiguous)) && {
        title: "한 번 더 보낼까요?", text: "대화에 같은 글이 있어요. 답변 요금이 다시 들 수 있어요.", yes: "한 번 더 보내기",
      },
      sameRequest && text !== failed.text && failed.raw?.trim() !== failed.text && {
        title: "스티커도 함께 보낼까요?", text: "처음 보낸 글에는 스티커가 있어요. 스티커도 함께 다시 보내요.", yes: "함께 보내기",
      },
    ].filter(Boolean);
    let changedInput = null; // 묻는 사이에 입력칸이 바뀌었으면 그 글을 지우지 않아요.
    if (questions.length) {
      state.sendAsking = true;
      try {
        for (const question of questions) if (!await askUser(question)) return;
      } finally {
        state.sendAsking = false;
      }
      if (chatRoomId() !== room) return void showToast("대화방이 바뀌어서 보내지 않았어요.", "info");
      if (state.sendingChat || state.regeneratingChat || state.sessionBusy || state.pilotBusy) {
        return void showToast("다른 답을 받는 중이라 보내지 않았어요. 잠시 뒤 다시 눌러 주세요.", "info");
      }
      if (el.chatInput.value !== input) changedInput = el.chatInput.value;
    }
    if (lastEditedReceipt?.room === room && (typed || undone)) lastEditedReceipt = null;
    // 직접 친 글을 지우고 다른 빠른 말을 쓰면 앞 글은 그만둔 거예요.
    if (!quick || keptAgain || (!input && kept?.raw)) state.failedSends.delete(room);
    state.quickSends = state.quickSends.filter(old => old.room !== room || old.text !== text);
    const id = sameRequest ? failed.id : (crypto.randomUUID?.() || Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-"));
    const tail = quick ? input
      : resend ? (input === kept.restored ? kept.tail : "")
        : sameRequest && text !== failed.text ? failed.tail : "";
    // 같은 번호에는 처음 보냈던 내용만 써요. 기다리며 쓴 뒷글은 계속 입력칸에 둬요.
    if (sameRequest && text !== failed.text) {
      text = failed.text;
      restoreOnError = failed.raw;
    }
    // 이 글보다 먼저 있던 마지막 글이에요. 새로고침한 뒤 그다음에 도착한 글만 견줘요.
    const after = sameRequest ? failed.after : !state.messagesSessionId || state.roomNeedsList ? null
      : Array.from(el.chatList.querySelectorAll('.msg[data-msg-key]:not([data-msg-key^="local_"])')).at(-1)?.dataset.msgKey || "";
    const way = state.flexOnce;
    // 확인하지 못한 글을 다시 눌러도 다른 게임이나 처음 뺀 화면이 붙으면 안 돼요.
    const target = state.targetHwnd || 0;
    const attach = Boolean(el.chkAttachScreen.checked && (!sameRequest || (failed.attach && failed.target === target)));
    const pending = {
      id, room, seen: false, wake: null, text: sameRequest ? failed.text : text, raw: restoreOnError,
      after, target, attach, boot: known.boot, quick,
    };
    state.pendingSend = pending;
    state.pilotComposing = false;
    reportPilotTyping(false, true);

    state.sendingChat = true;
    syncRegenerateButtons();
    el.btnSend.disabled = true;
    if (el.btnStickerPicker) el.btnStickerPicker.disabled = true;
    if (!quick) {
      el.chatInput.value = changedInput ?? tail;
      autoResizeInput();
    }
    state.autoFollow = true;

    let rejected = false;
    try {
      const res = await apiFetch("/api/chat/send", {
        method: "POST",
        body: { text, attach_screen: attach, way: chatWay(), session_id: room, send_id: id, expected_hwnd: target },
      });
      if (!res) throw new Error("전송 결과를 확인하지 못했어요.");
      if (res && res.ok === false) {
        // 첫 요청이 아직 화면을 읽는 중이면 재시도에도 같은 전송 번호를 써요.
        rejected = !res.pending;
        throw new Error(res.error || "메시지를 전송하지 못했습니다.");
      }
      if (sameRequest) dismissSendNotice(room, id);
      if (res.already_saved) {
        showToast(tail && !quick ? "앞 글은 이미 도착해서 새 글만 입력칸에 남겼어요." : "이미 도착한 글이라 다시 보내지 않았어요.", "info");
      }
      if (state.flexOnce === way) state.flexOnce = null;
      renderSpeed();
    } catch (err) {
      // 요청의 답만 끊겼으면 대화 알림이 조금 늦게 오는 경우도 있어요.
      // 다른 창에서 같은 문장을 보낼 수도 있어서, 글 대신 이번 전송 번호를 맞춰요.
      if (!rejected && !err.status && !pending.seen) {
        await new Promise(done => {
          const timer = setTimeout(done, 250);
          pending.wake = () => { clearTimeout(timer); done(); };
        });
      }
      if (pending.seen) {
        if (state.flexOnce === way) state.flexOnce = null;
        renderSpeed();
        showToast("글은 대화에 도착했어요. 답을 받는 중인지 확인해 주세요.", "info");
        return;
      }
      const uncertain = !rejected && (!err.status || err.status >= 500);
      const record = {
        id, text: sameRequest ? failed.text : text, uncertain, target, attach, after, boot: pending.boot,
        until: performance.now() + SEND_REPEAT_MS,
      };
      if (quick) {
        state.quickSends.push({ ...record, room, at: Date.now() });
      } else {
        const nextDraft = roomDraft(room);
        if (restoreOnError) restoreFailedDraft(restoreOnError, room);
        state.failedSends.set(room, { ...record, raw: restoreOnError, restored: roomDraft(room), tail: nextDraft });
      }
      if (err.status === 409 && room === chatRoomId()) syncState();
      showToast(rejected || err.status ? `전송 실패: ${formatError(err)}`
        : "전송 결과를 확인하지 못했어요. 대화에 글이 있는지 먼저 확인해 주세요.", "err", uncertain ? { room, id } : null);
    } finally {
      state.pendingSend = null;
      state.sendingChat = false;
      syncRegenerateButtons();
      el.btnSend.disabled = false;
      if (el.btnStickerPicker) el.btnStickerPicker.disabled = false;
      const pilotAuto = Boolean(state.pilot && state.pilot.auto_running);
      const ae = document.activeElement;
      const shouldRefocus = !ae || ae === document.body || ae === document.documentElement || ae === el.btnSend || ae === el.btnStickerPicker || ae === el.chatInput;
      if (!pilotAuto && shouldRefocus) el.chatInput.focus();
    }
  }

  async function sendChat(event) {
    if (event) event.preventDefault();
    const text = el.chatInput.value.trim();
    if (!text) return;
    await dispatchChatText(text, el.chatInput.value);
  }

  async function sendSticker(stickerId) {
    const cleanId = String(stickerId || "").trim();
    if (!cleanId) return;
    const existing = el.chatInput.value.trim();
    const token = `[sticker:${cleanId}]`;
    const text = existing ? `${existing} ${token}` : token;
    await dispatchChatText(text, el.chatInput.value);
  }

  // 서버가 되돌릴 수 있다고 하는 동안은 새 말을 해도 「되돌리기」를 계속 보여 줘요.
  function syncClearButton() {
    if (!el.btnClearChat || !el.btnUndoClear) return;
    el.btnUndoClear.hidden = !state.canUndoClear;
    el.btnClearChat.hidden = state.canUndoClear && el.chatList.children.length === 0;
  }

  async function undoClearChat() {
    const room = chatRoomId();
    el.btnUndoClear.disabled = true;
    try {
      const res = await apiFetch("/api/chat/undo-clear", { method: "POST", body: { session_id: room } });
      if (room !== chatRoomId()) return;
      state.canUndoClear = false;
      await loadMessages();
      showToast(`대화 ${res.restored}개를 되돌렸어요.`, "ok");
    } catch (err) {
      showToast(`대화 되돌리기 실패: ${formatError(err)}`, "err");
    } finally {
      el.btnUndoClear.disabled = false;
      syncClearButton();
    }
  }

  async function clearChat() {
    if (!confirmTwice(el.btnClearChat, "이 방 대화를 비울까요?")) return;
    const room = chatRoomId(), epoch = state.clearEpoch;
    el.btnClearChat.disabled = true;
    try {
      const cleared = await apiFetch("/api/chat/clear", { method: "POST", body: { session_id: room } });
      if (room !== chatRoomId() || state.clearEpoch !== epoch) return;
      state.canUndoClear = Boolean(cleared && cleared.can_undo_clear);
      stopTts();
      clearMessageList();
      showToast("대화를 비웠어요. 「비운 대화 되돌리기」를 누르면 되돌릴 수 있어요.");
    } catch (err) {
      showToast(`대화 비우기 실패: ${formatError(err)}`, "err");
    } finally {
      el.btnClearChat.disabled = false;
      syncClearButton();
    }
  }

  async function saveChatLog() {
    try {
      const res = await apiFetch("/api/chat/save", { method: "POST", body: { session_id: chatRoomId() } });
      if (res && res.ok === false) {
        showToast(`로그 저장 실패: ${res.error || "저장하지 못했습니다."}`, "err");
        return;
      }
      if (res && res.filename) {
        const cnt = res.count !== undefined ? ` (${res.count}건)` : "";
        showToast(`로그 저장 완료: ${res.filename}${cnt}`, "ok");
      } else {
        showToast("로그를 저장했습니다.", "ok");
      }
    } catch (err) {
      showToast(`로그 저장 실패: ${formatError(err)}`, "err");
    }
  }

  function formatBytes(raw) {
    const n = Math.max(0, Number(raw) || 0);
    if (n === 0) return "0 KB";
    if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    if (n >= 1024) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
    return `${Math.round(n)} B`;
  }

  function resetTtsCacheClearConfirm() {
    if (state.ttsCacheClearTimer) {
      window.clearTimeout(state.ttsCacheClearTimer);
      state.ttsCacheClearTimer = null;
    }
    state.ttsCacheClearConfirm = false;
    if (el.btnClearTtsCache) {
      el.btnClearTtsCache.textContent = "비우기";
      el.btnClearTtsCache.classList.remove("is-confirming");
    }
  }

  async function loadTtsCacheStats() {
    if (!el.ttsCacheInfo) return;
    try {
      const res = await apiFetch("/api/tts/cache");
      if (!res || res.ok === false) return;
      const files = Math.max(0, Number(res.files) || 0);
      const bytes = Math.max(0, Number(res.bytes) || 0);
      el.ttsCacheInfo.textContent = `캐시: ${files}개 (${formatBytes(bytes)})`;
    } catch {
      // ignore transient cache stat lookup failures
    }
  }

  async function clearTtsCache() {
    if (state.ttsCacheBusy || !el.btnClearTtsCache) return;
    if (!state.ttsCacheClearConfirm) {
      resetTtsCacheClearConfirm();
      state.ttsCacheClearConfirm = true;
      el.btnClearTtsCache.textContent = "비울까요?";
      el.btnClearTtsCache.classList.add("is-confirming");
      state.ttsCacheClearTimer = window.setTimeout(resetTtsCacheClearConfirm, TTS_CACHE_CLEAR_CONFIRM_MS);
      return;
    }
    resetTtsCacheClearConfirm();
    state.ttsCacheBusy = true;
    el.btnClearTtsCache.disabled = true;
    try {
      const res = await apiFetch("/api/tts/cache/clear", { method: "POST", body: {} });
      if (res && res.ok === false) {
        throw new Error(res.error || "TTS 캐시를 비우지 못했어요.");
      }
      const removed = Math.max(0, Number(res && res.removed_files) || 0);
      const freed = Math.max(0, Number(res && res.freed_bytes) || 0);
      showToast(`TTS 캐시 ${removed}개(${formatBytes(freed)})를 비웠어요.`, "ok");
      await loadTtsCacheStats();
    } catch (err) {
      showToast(`TTS 캐시 비우기 실패: ${formatError(err)}`, "err");
    } finally {
      state.ttsCacheBusy = false;
      if (el.btnClearTtsCache) el.btnClearTtsCache.disabled = false;
    }
  }

  async function importConfigFile(file) {
    if (!file) return;
    if (typeof file.size === "number" && file.size > CONFIG_IMPORT_MAX_BYTES) {
      showToast("설정 파일은 256 KB 이하만 불러올 수 있어요.", "warn");
      return;
    }
    try {
      const rawText = typeof file.text === "function"
        ? await file.text()
        : await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result || ""));
            reader.onerror = () => reject(new Error("파일을 읽지 못했어요."));
            reader.readAsText(file, "utf-8");
          });
      if (rawText.length > CONFIG_IMPORT_MAX_BYTES) {
        showToast("설정 파일은 256 KB 이하만 불러올 수 있어요.", "warn");
        return;
      }
      let parsed;
      try {
        parsed = JSON.parse(rawText);
      } catch {
        showToast("올바른 JSON 설정 파일이 아니에요.", "err");
        return;
      }
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        showToast("설정 JSON 형식이 올바르지 않아요.", "err");
        return;
      }
      // 먼저 무엇이 바뀌는지만 물어보고, 덮는 것은 확인한 뒤에 해요.
      const plan = await apiFetch("/api/config/import?preview=1", { method: "POST", body: parsed });
      const count = plan.applied_keys.length;
      if (count > 0 && !await askUser({
        title: "설정을 불러올까요?", text: `설정 ${count}개가 이 파일의 값으로 바뀌어요.\n지금 설정은 사본으로 남겨 둬요.`, yes: "불러오기",
      })) return;
      const lines = plan.addresses.map((a) => `${ADJUST_LABELS[a.field] || a.field}: ${a.from || "공식 주소"} → ${a.to || "공식 주소"}`);
      const withAddresses = lines.length > 0 && await askUser({
        title: "AI 서버 주소도 바꿀까요?",
        text: `아는 주소일 때만 바꾸세요. 화면과 대화가 그 서버로 가요(저장된 키는 보내지 않아요).\n\n${lines.join("\n")}`,
        yes: "주소도 바꾸기", no: "주소는 그대로",
      });
      if (count === 0 && !withAddresses) {
        showToast(lines.length > 0 ? "주소는 바꾸지 않았어요." : "지금 설정과 같아서 바꿀 것이 없어요.", "info");
        return;
      }
      const res = await apiFetch(`/api/config/import${withAddresses ? "?addresses=1" : ""}`, { method: "POST", body: parsed });
      await loadConfig({ forceControls: true });
      await syncState();
      showToast(`설정 ${res.applied_keys.length}개를 불러왔어요. 전 설정은 자료 폴더의 ${res.backup} 에 있어요. 되돌리려면 그 파일을 「설정 불러오기」 하세요.`, "ok");
      showAdjusted(res);
    } catch (err) {
      showToast(`설정 불러오기 실패: ${formatError(err)}`, "err");
    }
  }

  /* ---------- SSE ---------- */

  function parseEventData(raw) {
    try {
      return JSON.parse(raw);
    } catch {
      return raw;
    }
  }

  function noteServerLost() {
    state.sseDisconnected = true;
    if (!state.serverGone && !state.serverGoneTimer) {
      state.serverGoneTimer = window.setTimeout(() => {
        state.serverGoneTimer = null;
        if (!state.sseDisconnected || state.quitting) return;
        state.serverGone = true;
        syncTopStatusPill();
        showToast(SERVER_GONE_TEXT, "err");
      }, SERVER_GONE_MS);
    }
    syncTopStatusPill();
  }

  function noteServerBack() {
    window.clearTimeout(state.serverGoneTimer);
    state.serverGoneTimer = null;
    if (!state.sseDisconnected) return;
    state.sseDisconnected = false;
    state.serverGone = false;
    syncTopStatusPill();
  }

  function scheduleSseReconnect() {
    if (state.sseRetryTimer) return;
    const base = SSE_BACKOFF_STEPS_MS[Math.min(state.sseRetryAttempt, SSE_BACKOFF_STEPS_MS.length - 1)];
    state.sseRetryAttempt += 1;
    const jitter = base * (Math.random() * 0.4 - 0.2);
    const delay = Math.max(200, Math.round(base + jitter));
    state.sseRetryMs = delay;
    state.sseRetryTimer = window.setTimeout(() => {
      state.sseRetryTimer = null;
      connectSse(true);
    }, delay);
  }

  async function syncState() {
    try {
      const data = await apiFetch("/api/state");
      applyState(data);
    } catch {
      // 재연결 루프에서 처리
    }
  }

  function connectSse(isReconnect = false) {
    if (state.sse) {
      state.sse.close();
      state.sse = null;
    }
    if (isReconnect) clearMessageDrafts();
    const es = new EventSource("/api/events");
    state.sse = es;
    for (const name of featureHooks.events.keys()) listenForFeatures(es, name);

    es.onopen = () => {
      state.sseRetryAttempt = 0;
      state.sseRetryMs = SSE_BACKOFF_STEPS_MS[0];
      noteServerBack();
      if (isReconnect) {
        clearMessageDrafts();
        loadMessages({ preserveView: true }); // 상태는 이 연결이 맨 먼저 통째로 보내 줘요
        // 끊긴 사이 바뀐 기능 설정을 받아. 새 연결이나 나중에 저장한 값이 먼저야.
        const previous = featureHooks.config.last;
        apiFetch("/api/config", {
          configStillCurrent: () => state.sse === es && featureHooks.config.last === previous,
        }).catch(() => {});
      } else {
        syncTopStatusPill();
      }
    };

    es.addEventListener("state", (ev) => {
      applyState(parseEventData(ev.data));
    });

    const otherRoom = data => data?._chat_room && chatRoomId() && data._chat_room !== chatRoomId();
    es.addEventListener("message", (ev) => {
      const msg = parseEventData(ev.data);
      noteDelivered(msg);
      if (otherRoom(msg)) return;
      const addedKey = appendMessage(msg, true);
      if (addedKey && msg && typeof msg === "object" && String(msg.role || "assistant").toLowerCase() === "assistant") {
        const willSpeak = tryAutoEnqueueTts(msg, typeof addedKey === "string" ? addedKey : "");
        if (!willSpeak) scheduleNotifySound();
      }
    });

    es.addEventListener("messages_cleared", (ev) => {
      const data = parseEventData(ev.data);
      if (otherRoom(data)) return;
      const sid = data && typeof data === "object" && data.session_id ? String(data.session_id) : "";
      if (sid) {
        // 대화방 생성·복제 알림: 진행 중인 전환은 스스로 목록을 불러오고,
        // 이미 그 방을 보고 있으면 늦게 온 알림이 방금 불러온 목록을 지우지 않게 해요.
        if (state.sessionBusy || sid === String(state.activeSessionId || "")) return;
        stopTts();
        clearMessageDrafts();
        loadMessages();
        return;
      }
      stopTts();
      clearMessageList();
    });

    es.addEventListener("messages_reload", (ev) => {
      if (otherRoom(parseEventData(ev.data))) return;
      clearMessageDrafts();
      loadMessages({ preserveView: true });
    });

    es.addEventListener("config_reloaded", () => {
      loadConfig({ forceControls: true });
    });

    es.addEventListener("message_deleted", (ev) => {
      const data = parseEventData(ev.data);
      if (otherRoom(data)) return;
      const id = data && typeof data === "object" ? data.id : data;
      removeMessageNodeById(id);
    });

    es.addEventListener("message_delta", (ev) => {
      const data = parseEventData(ev.data);
      if (!otherRoom(data)) upsertMessageDraft(data);
    });

    es.addEventListener("message_draft_clear", (ev) => {
      const data = parseEventData(ev.data);
      if (otherRoom(data)) return;
      const turnId = data && typeof data === "object" ? data.turn_id : "";
      clearMessageDrafts(turnId || "");
    });

    es.addEventListener("message_updated", (ev) => {
      const data = parseEventData(ev.data);
      if (!otherRoom(data)) applyMessageUpdated(data);
    });

    es.addEventListener("notice", (ev) => {
      const data = parseEventData(ev.data);
      if (data && typeof data === "object") {
        showToast(data.text || data.message || "", data.level || "info");
      } else if (data) {
        showToast(String(data), "info");
      }
    });

    es.addEventListener("ping", () => {
      // keep-alive
    });

    es.onerror = () => {
      es.close();
      if (state.quitting) return;
      state.sse = null;
      noteServerLost();
      scheduleSseReconnect();
    };
  }

  /* ---------- Event Binding ---------- */

  function openOnboardingSettings() {
    const prog = getOnboardingProgress();
    if (!prog.api) openOnboardingStep("api");
    else if (!prog.window) openOnboardingStep("window");
    else if (!prog.run) openOnboardingStep("run");
    else if (el.chatInput) el.chatInput.focus();
  }

  function bindEvents() {
    if (el.btnTtsToggle) {
      el.btnTtsToggle.addEventListener("click", () => {
        markAudioUnlocked();
        state.ttsEnabled = !state.ttsEnabled;
        if (el.chkTtsEnabled) el.chkTtsEnabled.checked = state.ttsEnabled;
        if (!state.ttsEnabled) stopTts();
        syncTtsProviderView();
        savePartialConfig({ tts_enabled: state.ttsEnabled }, state.ttsEnabled ? "음성을 켰어요." : "음성을 껐어요.");
      });
    }
    if (el.btnTtsSkip) el.btnTtsSkip.addEventListener("click", skipCurrentTts);
    if (el.btnTtsStop) el.btnTtsStop.addEventListener("click", stopTts);
    if (el.btnCancelGen) el.btnCancelGen.addEventListener("click", cancelGeneration);
    if (el.btnAnswerNow) el.btnAnswerNow.addEventListener("click", () => answerNow("chat", el.btnAnswerNow));
    if (el.btnMemoryNow) el.btnMemoryNow.addEventListener("click", () => answerNow("memory", el.btnMemoryNow));
    if (el.chkFlexOnce) {
      el.chkFlexOnce.addEventListener("change", () => {
        const why = flexWhyNot();
        if (why) showToast(`플렉스를 못 써요. ${why}`, "info");
        else state.flexOnce = el.chkFlexOnce.checked ? "flex" : "standard";
        renderSpeed();
      });
    }
    for (const [sel, key] of [[el.speedChat, "speed_chat"], [el.speedMemory, "speed_memory"], [el.speedWait, "speed_wait_min"], [el.speedOver, "speed_over"]]) {
      if (!sel) continue;
      sel.addEventListener("change", () => {
        const val = key === "speed_wait_min" ? Number(sel.value) : sel.value;
        if (key === "speed_chat") {
          state.speedChat = val;
          state.flexOnce = null;
        }
        if (key === "speed_memory") state.speedMemory = val;
        sel.blur();
        renderSpeed();
        savePartialConfig({ [key]: val }, null);
      });
    }
    if (el.btnQuickShield) {
      el.btnQuickShield.addEventListener("click", () => {
        const cur = state.previewShield || "none";
        const next = cur === "blur" ? "hide" : (cur === "hide" ? "none" : "blur");
        applyPreviewShield(next, { forceSync: true, persistLocal: true });
        savePartialConfig({ preview_shield: next }, null);
      });
    }
    if (el.chkStreamEnabled) {
      el.chkStreamEnabled.addEventListener("change", () => {
        state.streamEnabled = Boolean(el.chkStreamEnabled.checked);
        savePartialConfig({ stream_enabled: state.streamEnabled }, null);
      });
    }
    if (el.btnNoteScopeSession) {
      el.btnNoteScopeSession.addEventListener("click", () => setAuthorNoteScope("session"));
    }
    if (el.btnNoteScopeGlobal) {
      el.btnNoteScopeGlobal.addEventListener("click", () => setAuthorNoteScope("global"));
    }
    if (el.btnChatSearchToggle) {
      el.btnChatSearchToggle.addEventListener("click", () => {
        const atEnd = state.autoFollow && el.chatList.childElementCount;
        state.chatSearchOpen = !state.chatSearchOpen;
        if (!state.chatSearchOpen && state.chatSearchQuery) {
          state.chatSearchQuery = "";
          if (el.chatSearchInput) el.chatSearchInput.value = "";
          applySpeakerFilter();
        }
        renderSpeakerBar();
        if (atEnd && !state.chatSearchQuery) scrollToBottom(false);
        if (state.chatSearchOpen && el.chatSearchInput && typeof el.chatSearchInput.focus === "function") {
          el.chatSearchInput.focus();
        }
      });
    }
    if (el.chatSearchInput) {
      el.chatSearchInput.addEventListener("input", () => {
        state.chatSearchQuery = String(el.chatSearchInput.value || "");
        applySpeakerFilter();
      });
      el.chatSearchInput.addEventListener("keydown", (ev) => {
        if (ev.isComposing || ev.keyCode === 229 || ev.defaultPrevented) return;
        if (ev.key === "Escape" && el.stickerPopover && !el.stickerPopover.hidden) return;
        if (ev.key === "Enter" && !ev.isComposing) {
          if (typeof ev.preventDefault === "function") ev.preventDefault();
          stepChatSearchMatch(ev.shiftKey ? -1 : 1);
        } else if ((ev.key === "ArrowUp" || ev.key === "ArrowDown") && state.chatSearchMatches.length &&
                   !ev.shiftKey && !ev.ctrlKey && !ev.altKey && !ev.metaKey) {
          ev.preventDefault();
          stepChatSearchMatch(ev.key === "ArrowUp" ? -1 : 1);
        } else if (ev.key === "Escape") {
          ev.preventDefault();
          state.chatSearchQuery = "";
          state.chatSearchOpen = false;
          el.chatSearchInput.value = "";
          applySpeakerFilter();
          renderSpeakerBar();
          if (state.autoFollow) scrollToBottom(false);
          el.btnChatSearchToggle?.focus?.();
        }
      });
    }
    if (el.btnChatSearchPrev) el.btnChatSearchPrev.addEventListener("click", () => stepChatSearchMatch(-1));
    if (el.btnChatSearchNext) el.btnChatSearchNext.addEventListener("click", () => stepChatSearchMatch(1));
    if (el.btnChatSearchClear) {
      el.btnChatSearchClear.addEventListener("click", () => {
        state.chatSearchQuery = "";
        if (el.chatSearchInput) {
          el.chatSearchInput.value = "";
          if (typeof el.chatSearchInput.focus === "function") el.chatSearchInput.focus();
        }
        applySpeakerFilter();
      });
    }
    if (el.btnQuickChips) {
      el.btnQuickChips.addEventListener("click", () => {
        state.quickChipsOpen = !state.quickChipsOpen;
        writeStorage(LS_KEYS.quickChipsOpen, state.quickChipsOpen ? "1" : "0");
        const atEnd = state.autoFollow && el.chatList.childElementCount;
        renderQuickChips();
        if (atEnd) scrollToBottom(false); // 단추 줄이 마지막 글을 가리지 않게 해요.
      });
    }
    if (el.chkTtsEnabled) {
      el.chkTtsEnabled.addEventListener("change", () => {
        state.ttsEnabled = Boolean(el.chkTtsEnabled.checked);
        if (!state.ttsEnabled) stopTts();
        syncTtsProviderView();
        savePartialConfig({ tts_enabled: state.ttsEnabled }, null);
      });
    }
    if (el.chkTtsAutoPlay) {
      el.chkTtsAutoPlay.addEventListener("change", () => {
        state.ttsAutoPlay = Boolean(el.chkTtsAutoPlay.checked);
        if (!state.ttsAutoPlay) cancelDisabledAutoRead();
        savePartialConfig({ tts_auto_play: state.ttsAutoPlay }, null);
      });
    }
    document.querySelectorAll('input[name="ttsProvider"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        if (!VALID_TTS_PROVIDERS.has(radio.value)) return;
        stopTts();
        state.ttsProvider = radio.value;
        syncTtsProviderView();
        savePartialConfig({ tts_provider: state.ttsProvider }, null);
      });
    });
    if (el.ttsLang) {
      el.ttsLang.addEventListener("change", () => {
        if (!VALID_TTS_LANGS.has(el.ttsLang.value)) return;
        state.ttsLang = el.ttsLang.value;
        savePartialConfig({ tts_lang: state.ttsLang }, null);
      });
    }
    if (el.ttsVolume) {
      el.ttsVolume.addEventListener("input", () => {
        const pct = Math.max(0, Math.min(100, parseInt(el.ttsVolume.value, 10) || 0));
        state.ttsVolume = clampUnit(pct / 100, 0.85);
        if (state.ttsAudio) state.ttsAudio.volume = state.ttsVolume;
        syncTtsRangeLabels();
      });
      el.ttsVolume.addEventListener("change", () => savePartialConfig({ tts_volume: state.ttsVolume }, null));
    }
    if (el.ttsSpeed) {
      el.ttsSpeed.addEventListener("input", () => {
        state.ttsSpeed = clampTtsSpeed(el.ttsSpeed.value);
        if (state.ttsAudio && state.ttsCurrentProvider && state.ttsCurrentEffectiveSpeed > 0) {
          try { state.ttsAudio.preservesPitch = true; } catch {}
          state.ttsAudio.playbackRate = computeAudioPlaybackRate(
            state.ttsCurrentProvider,
            state.ttsSpeed,
            state.ttsCurrentEffectiveSpeed
          );
        }
        syncTtsRangeLabels();
      });
      el.ttsSpeed.addEventListener("change", () => savePartialConfig({ tts_speed: state.ttsSpeed }, null));
    }
    [el.elevenStability, el.elevenSimilarity, el.elevenStyle].forEach((rng) => {
      if (rng) rng.addEventListener("input", syncTtsRangeLabels);
    });
    if (el.chkOpenaiTtsReuse) el.chkOpenaiTtsReuse.addEventListener("change", syncTtsProviderView);
    if (el.btnSaveTts) el.btnSaveTts.addEventListener("click", () => saveTtsConfig());
    if (el.panelTts) {
      el.panelTts.addEventListener("toggle", () => {
        if (el.panelTts.open) loadTtsCacheStats();
      });
    }
    if (el.btnClearTtsCache) el.btnClearTtsCache.addEventListener("click", clearTtsCache);
    if (el.btnSaveElevenKey) el.btnSaveElevenKey.addEventListener("click", () => saveTtsConfig({}, "ElevenLabs 키를 저장했어요."));
    if (el.btnClearElevenKey) {
      el.btnClearElevenKey.addEventListener("click", () => {
        if (!confirmTwice(el.btnClearElevenKey, "한 번 더 누르면 지워져요")) return;
        if (el.elevenApiKey) el.elevenApiKey.value = "";
        saveTtsConfig({ clear_elevenlabs_key: true }, "ElevenLabs 키를 삭제했어요.");
      });
    }
    if (el.btnClearOpenaiTtsKey) {
      el.btnClearOpenaiTtsKey.addEventListener("click", () => {
        if (!confirmTwice(el.btnClearOpenaiTtsKey, "한 번 더 누르면 지워져요")) return;
        if (el.openaiTtsApiKey) el.openaiTtsApiKey.value = "";
        saveTtsConfig({ clear_openai_tts_key: true }, "OpenAI TTS 별도 키를 삭제했어요.");
      });
    }
    if (el.btnFetchElevenModels) el.btnFetchElevenModels.addEventListener("click", () => fetchTtsModels("elevenlabs", false));
    if (el.btnFetchOpenaiTtsModels) el.btnFetchOpenaiTtsModels.addEventListener("click", () => fetchTtsModels("openai_tts", false));
    if (el.elevenModelSelect && el.elevenModel) {
      el.elevenModelSelect.addEventListener("change", () => {
        if (el.elevenModelSelect.value) el.elevenModel.value = el.elevenModelSelect.value;
      });
    }
    if (el.openaiTtsModelSelect && el.openaiTtsModel) {
      el.openaiTtsModelSelect.addEventListener("change", () => {
        if (el.openaiTtsModelSelect.value) el.openaiTtsModel.value = el.openaiTtsModelSelect.value;
      });
    }
    document.querySelectorAll("[data-tts-model-provider]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = btn.dataset.ttsModelProvider;
        const mid = btn.dataset.ttsModelId || "";
        if (!mid) return;
        if (p === "elevenlabs" && el.elevenModel) el.elevenModel.value = mid;
        else if (p === "openai_tts" && el.openaiTtsModel) el.openaiTtsModel.value = mid;
      });
    });
    if (el.btnFetchTtsVoices) el.btnFetchTtsVoices.addEventListener("click", () => fetchTtsVoices(state.ttsProvider, false));
    if (el.btnFetchVoicevoxVoices) el.btnFetchVoicevoxVoices.addEventListener("click", () => fetchTtsVoices("voicevox", false));
    if (el.btnRefreshBrowserVoices) el.btnRefreshBrowserVoices.addEventListener("click", () => loadBrowserVoices(true));
    if (el.ttsVoiceFilter) {
      el.ttsVoiceFilter.addEventListener("input", () => {
        renderTtsDefaultVoice();
        renderTtsVoiceMap();
      });
    }
    if (el.ttsDefaultVoice) {
      el.ttsDefaultVoice.addEventListener("change", () => {
        state.ttsDefaultVoice = el.ttsDefaultVoice.value;
        savePartialConfig({ tts_default_voice: state.ttsDefaultVoice }, "기본 목소리를 저장했어요.");
      });
    }
    const addTtsSpeakerNow = () => {
      if (!el.ttsSpeakerInput) return;
      const name = normalizeSpeakerName(el.ttsSpeakerInput.value.trim().slice(0, 40));
      if (!name || name === SELF_AVATAR_KEY) {
        showToast("화자 이름을 입력하세요.", "warn");
        el.ttsSpeakerInput.focus();
        return;
      }
      if (!state.ttsExtraSpeakers.some((s) => normalizeSpeakerName(s) === name)) state.ttsExtraSpeakers.push(name);
      el.ttsSpeakerInput.value = "";
      renderTtsVoiceMap();
    };
    if (el.btnAddTtsSpeaker) el.btnAddTtsSpeaker.addEventListener("click", addTtsSpeakerNow);
    if (el.ttsSpeakerInput) {
      el.ttsSpeakerInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" && !ev.isComposing) {
          ev.preventDefault();
          addTtsSpeakerNow();
        }
      });
    }
    try {
      if (window.speechSynthesis && "onvoiceschanged" in window.speechSynthesis) {
        window.speechSynthesis.onvoiceschanged = () => loadBrowserVoices(false);
      }
    } catch {}
    window.addEventListener("pagehide", handlePageUnloadClientState);
    window.addEventListener("beforeunload", handlePageUnloadClientState);

    document.addEventListener("pointerdown", markAudioUnlocked, { once: true });
    document.addEventListener("keydown", markAudioUnlocked, { once: true });

    if (el.sessionSelect) el.sessionSelect.addEventListener("change", () => switchSession(el.sessionSelect.value));
    if (el.btnSessionNew) el.btnSessionNew.addEventListener("click", createSession);
    if (el.btnSessionRename) el.btnSessionRename.addEventListener("click", toggleSessionRename);
    if (el.btnSessionRenameSave) el.btnSessionRenameSave.addEventListener("click", saveSessionRename);
    if (el.btnSessionRenameCancel) el.btnSessionRenameCancel.addEventListener("click", closeSessionRename);
    if (el.sessionRenameInput) {
      el.sessionRenameInput.addEventListener("keydown", (ev) => {
        if (ev.isComposing || ev.keyCode === 229 || ev.defaultPrevented) return;
        if (ev.key === "Enter" && !ev.isComposing) {
          ev.preventDefault();
          saveSessionRename();
        } else if (ev.key === "Escape") {
          ev.preventDefault();
          closeSessionRename();
        }
      });
    }
    if (el.btnSessionDelete) {
      guardDeleteButton(el.btnSessionDelete, resetSessionDeleteConfirm);
      el.btnSessionDelete.addEventListener("click", deleteSession);
    }
    el.speakerChips?.addEventListener("wheel", (event) => {
      if (event.ctrlKey || event.shiftKey || event.deltaX || !event.deltaY) return;
      const row = event.currentTarget;
      if (row.scrollWidth <= row.clientWidth) return;
      const start = row.scrollLeft;
      row.scrollLeft += event.deltaY * (event.deltaMode === 2 ? row.clientWidth : event.deltaMode === 1 ? row.clientHeight : 1);
      if (row.scrollLeft !== start) event.preventDefault();
    }, { passive: false });
    if (el.btnDupSession) el.btnDupSession.addEventListener("click", duplicateSession);
    if (el.btnExportSession) el.btnExportSession.addEventListener("click", exportSession);

    if (el.chkMemoryEnabled) {
      el.chkMemoryEnabled.addEventListener("change", () => {
        savePartialConfig({ memory_enabled: Boolean(el.chkMemoryEnabled.checked) }, "장기 기억 설정을 저장했어요.");
      });
    }
    if (el.memoryInterval) {
      el.memoryInterval.addEventListener("change", () => {
        const val = clampMemoryInterval(el.memoryInterval.value);
        noteClamped("memory_interval", el.memoryInterval.value, val);
        el.memoryInterval.value = String(val);
        savePartialConfig({ memory_interval: val }, "요약 주기를 저장했어요.");
      });
    }
    if (el.memorySummary) el.memorySummary.addEventListener("input", () => {
      resetMemoryClearConfirm();
      rememberNote("memory", el.memorySummary.value);
      updateMemoryCount();
    });
    if (el.btnMemorySave) {
      guardDeleteButton(el.btnMemorySave, () => cancelConfirm(el.btnMemorySave));
      el.btnMemorySave.addEventListener("click", () => saveMemory());
    }
    if (el.btnMemorySummarize) el.btnMemorySummarize.addEventListener("click", summarizeMemory);
    if (el.btnMemoryClear) {
      guardDeleteButton(el.btnMemoryClear, resetMemoryClearConfirm);
      el.btnMemoryClear.addEventListener("click", clearMemory);
    }

    document.querySelectorAll('input[name="notifySound"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        if (!VALID_NOTIFY_SOUNDS.has(radio.value)) return;
        markAudioUnlocked();
        state.notifySound = radio.value;
        savePartialConfig({ notify_sound: state.notifySound }, null);
      });
    });
    if (el.btnTestNotify) {
      el.btnTestNotify.addEventListener("click", () => {
        markAudioUnlocked();
        if (state.notifySound === "off") {
          showToast("알림음이 꺼져 있어요. '부드럽게'나 '톡'을 먼저 고르세요.", "info");
          return;
        }
        if (state.notifyVolume <= 0) {
          showToast("알림음 볼륨이 0%예요.", "info");
          return;
        }
        playNotifySound(state.notifySound, state.notifyVolume, { fromUserGesture: true });
      });
    }
    if (el.notifyVolume) {
      el.notifyVolume.addEventListener("input", () => {
        const pct = Math.max(0, Math.min(100, parseInt(el.notifyVolume.value, 10) || 0));
        state.notifyVolume = clampNotifyVolume(pct / 100);
        if (el.notifyVolumeVal) el.notifyVolumeVal.textContent = `${pct}%`;
      });
      el.notifyVolume.addEventListener("change", () => {
        savePartialConfig({ notify_volume: state.notifyVolume }, null);
      });
    }

    if (el.tempRange && el.tempInput) {
      el.tempRange.addEventListener("input", () => {
        el.tempInput.value = el.tempRange.value;
      });
      el.tempRange.addEventListener("change", () => {
        const t = clampTemperature(el.tempRange.value);
        el.tempRange.value = String(t);
        el.tempInput.value = String(t);
        savePartialConfig({ temperature: t }, null);
      });
      el.tempInput.addEventListener("input", () => {
        const n = Number(el.tempInput.value);
        if (Number.isFinite(n) && n >= 0 && n <= 2) el.tempRange.value = String(n);
      });
      const commitTemp = () => {
        const t = clampTemperature(el.tempInput.value);
        noteClamped("temperature", el.tempInput.value, t);
        el.tempInput.value = String(t);
        el.tempRange.value = String(t);
        savePartialConfig({ temperature: t }, null);
      };
      el.tempInput.addEventListener("change", commitTemp);
    }
    if (el.topPInput) {
      el.topPInput.addEventListener("change", () => {
        const tp = parseTopP(el.topPInput.value.trim());
        noteClamped("top_p", el.topPInput.value, tp);
        el.topPInput.value = tp === null ? "" : String(tp);
        savePartialConfig({ top_p: tp }, null);
      });
    }
    if (el.reasoningEffort) {
      el.reasoningEffort.addEventListener("change", () => {
        const re = String(el.reasoningEffort.value || "");
        if (!VALID_REASONING_EFFORTS.has(re)) return;
        savePartialConfig({ reasoning_effort: re }, null);
      });
    }

    // 시작은 반드시 화면과 전송 방식을 확인하는 기존 단추에서만 해요. 멈추기는 어느 탭에서도 할 수 있어요.
    el.studioGuide?.addEventListener("click", () => {
      if (!state.running) openOnboardingSettings();
    });
    el.studioStop?.addEventListener("click", stopStudio);
    el.chkAttachScreen?.addEventListener("change", syncStudioControls);
    el.viewPick?.addEventListener("click", (event) => {
      const choice = event.target.closest("button[data-view]")?.dataset.view;
      if (["bubble", "stream", "vn"].includes(choice) && state.chatStyle !== choice) {
        updateDisplayPref({ chat_style: choice });
      }
    });
    el.btnToggleSidebar.addEventListener("click", toggleSidebar);
    el.btnCloseSidebar.addEventListener("click", () => setSidebarOpen(false));
    $("btnStudioRoom")?.addEventListener("click", openStudioRoom);
    document.querySelectorAll(".scope-route").forEach((button) => button.addEventListener("click", () => {
      const field = document.querySelector('input[name="captureMethod"]:checked');
      revealPanel(el.panelWindow, field || el.windowSelect);
    }));
    el.drawerBackdrop.addEventListener("click", () => setSidebarOpen(false));
    el.btnOpenOnboardingSettings.addEventListener("click", openOnboardingSettings);
    if (el.onboardingSteps) {
      el.onboardingSteps.querySelectorAll(".onboarding-step").forEach((btn) => {
        btn.addEventListener("click", () => openOnboardingStep(btn.dataset.onboardStep));
      });
    }
    if (el.settingsTabs) {
      el.settingsTabs.addEventListener("click", (ev) => {
        const btn = ev.target && typeof ev.target.closest === "function" ? ev.target.closest(".settings-tab") : null;
        if (btn) {
          if (el.app.dataset.sidebar === "closed") setSidebarOpen(true, { skipFocus: true });
          setSettingsTab(btn.dataset.settingsTab);
        }
      });
      el.settingsTabs.addEventListener("keydown", (ev) => {
        const focusedTab = ev.target.closest?.(".settings-tab")?.dataset.settingsTab;
        const idx = SETTINGS_TABS.indexOf(focusedTab || state.settingsTab);
        let next = -1;
        if (ev.key === "ArrowRight" || ev.key === "ArrowDown") next = (idx + 1) % SETTINGS_TABS.length;
        else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") next = (idx - 1 + SETTINGS_TABS.length) % SETTINGS_TABS.length;
        else if (ev.key === "Home") next = 0;
        else if (ev.key === "End") next = SETTINGS_TABS.length - 1;
        if (next < 0) return;
        ev.preventDefault();
        if (el.app.dataset.sidebar === "closed") setSidebarOpen(true, { skipFocus: true });
        setSettingsTab(SETTINGS_TABS[next], { focus: true });
      });
    }
    if (el.windowSelect) el.windowSelect.addEventListener("change", renderOnboarding);
    // 새 폭에서 행 높이가 바뀌기 전에, 읽고 있는 글과 그 안의 위치를 기억해요.
    let lastWidth = window.innerWidth, lastHeight = window.innerHeight;
    let restoreReading = null, readingFrame = false;
    const sizeChanged = () => lastWidth !== window.innerWidth || lastHeight !== window.innerHeight;
    const saveReading = () => {
      if (state.autoFollow) { restoreReading = null; return; }
      if (readingFrame) return;
      readingFrame = true;
      nextFrame(() => {
        readingFrame = false;
        if (!sizeChanged()) restoreReading = state.autoFollow ? null : rememberReadingPosition();
      });
    };
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(saveReading);
      observer.observe(el.chatList);
    }
    // 같은 높이의 목록으로 다시 그리면 크기 알림이 오지 않아요.
    if (typeof MutationObserver === "function") {
      new MutationObserver(saveReading).observe(el.chatList, { childList: true });
    }
    window.addEventListener("resize", () => {
      const restore = sizeChanged() ? restoreReading : null;
      lastWidth = window.innerWidth;
      lastHeight = window.innerHeight;
      // 마지막 글을 보던 창은 폭을 줄여 줄 수가 늘어나도 입력칸 위에서 읽을 수 있어야 해요.
      const atEnd = state.autoFollow && el.chatList?.children.length;
      // 폭이 넓어져 서랍이 옆자리로 바뀌면 가림막 상태가 남지 않게 맞춰요.
      if (state.wasDesktop !== isDesktop()) {
        state.wasDesktop = isDesktop();
        syncStudioNavigation();
        if (!state.wasDesktop && el.app.dataset.sidebar === "open") setSidebarOpen(false);
        else syncNoticeSlot();
      }
      revealLatestNotice();
      if (atEnd) {
        syncComposerStackHeight();
        scrollToBottom(false);
        nextFrame(() => { if (state.autoFollow) scrollToBottom(false); });
      } else {
        restore?.();
      }
      saveReading();
    });
    if (el.btnTheater) el.btnTheater.addEventListener("click", toggleTheaterMode);
    if (el.btnDockFit) el.btnDockFit.addEventListener("click", fitDockNow);
    if (el.btnDockExit) el.btnDockExit.addEventListener("click", exitTheaterMode);
    const bindDeferredFocusout = (container, checkPending, flush) => {
      if (!container) return;
      container.addEventListener("focusout", () => {
        window.setTimeout(() => {
          if (checkPending() && !isFocusInside(container)) flush();
        }, 0);
      });
    };
    bindDeferredFocusout(el.ttsVoiceMapList, () => state.pendingVoiceMapRender, () => renderTtsVoiceMap());
    bindDeferredFocusout(el.ttsDefaultVoice, () => state.pendingDefaultVoiceRender, () => renderTtsDefaultVoice());
    bindDeferredFocusout(el.avatarList, () => state.pendingAvatarListRender, () => renderAvatarPanel());
    bindDeferredFocusout(el.sessionSelect, () => state.pendingSessionsRender, () => renderSessions());
    bindDeferredFocusout(el.pilotSpeakerSelect, () => state.pendingPilotSpeakerRender, () => renderPilotSpeakerSelect());
    bindDeferredFocusout(el.pilotCohostsBox, () => state.pendingPilotCohostsRender, () => renderPilotCohosts());
    bindPilotEvents();

    if (el.dockAspectSelect) {
      el.dockAspectSelect.addEventListener("change", async () => {
        const val = el.dockAspectSelect.value;
        if (!VALID_DOCK_ASPECTS.has(val)) return;
        // Queue the resize now so a later exit always runs after it, even during a slow save.
        updateDisplayPref({ dock_aspect: val });
        if (state.layoutMode === "theater") {
          const hwnd = getValidTargetHwnd();
          if (hwnd > 0) await enableDockWithRetry(hwnd, { maximizeApp: false });
          else setStageGuide(STAGE_GUIDE_NO_WINDOW);
        }
      });
    }
    initStageResizer();

    window.addEventListener("resize", () => {
      scheduleDockUpdate(DOCK_UPDATE_DEBOUNCE_MS);
      syncComposerStackHeight();
      renderPilotTargetDot();
    });
    state.lastDpr = getCurrentDpr();
    window.setInterval(checkDprChange, 500);
    window.setInterval(checkDockAlive, 3000);
    window.addEventListener("pagehide", sendDockDisableKeepalive);
    window.addEventListener("beforeunload", sendDockDisableKeepalive);
    window.addEventListener("pagehide", sendPilotStopKeepalive);
    window.addEventListener("beforeunload", sendPilotStopKeepalive);
    window.addEventListener("pageshow", () => {
      state.dockUnloadSent = false;
      state.pilotStopUnloadSent = false;
      state.pilotClientUnloadSent = false;
    });

    el.themeSelect.addEventListener("change", () => {
      updateDisplayPref({ theme: el.themeSelect.value }, { notifyTheme: true });
    });
    document.querySelectorAll(".swatch-btn[data-theme-pick]").forEach((btn) => {
      btn.addEventListener("click", () => {
        updateDisplayPref({ theme: btn.dataset.themePick }, { notifyTheme: true });
      });
    });
    document.querySelectorAll('input[name="chatStyle"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        updateDisplayPref({ chat_style: radio.value });
      });
    });
    if (el.fontFamily) {
      el.fontFamily.addEventListener("change", () => {
        const val = el.fontFamily.value;
        if (val === "custom") loadPcFonts(true);
        updateDisplayPref({ font_family: val });
      });
    }
    const applyCustomFontNow = async () => {
      if (!el.customFont) return;
      const val = el.customFont.value.trim().slice(0, 80);
      const ok = await updateDisplayPref({ font_family: "custom", custom_font: val }, { syncCustomFont: true });
      if (ok) showToast(val ? `글꼴을 적용했어요: ${val}` : "기본 글꼴로 되돌렸어요.", "ok");
    };
    if (el.btnApplyCustomFont) el.btnApplyCustomFont.addEventListener("click", applyCustomFontNow);
    if (el.customFont) {
      el.customFont.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" && !ev.isComposing) {
          ev.preventDefault();
          applyCustomFontNow();
        }
      });
    }
    document.querySelectorAll('input[name="fontSize"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        updateDisplayPref({ font_size: radio.value });
      });
    });
    document.querySelectorAll('input[name="lineHeight"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        updateDisplayPref({ line_height: radio.value });
      });
    });
    document.querySelectorAll('input[name="letterSpacing"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        updateDisplayPref({ letter_spacing: radio.value });
      });
    });
    document.querySelectorAll('input[name="emojiMode"]').forEach((radio) => {
      radio.addEventListener("change", async () => {
        if (!VALID_EMOJI_MODES.has(radio.value)) return;
        state.emojiMode = radio.value;
        try {
          await apiFetch("/api/config", {
            method: "POST",
            body: { emoji_mode: state.emojiMode },
          });
          showToast("이모티콘 설정을 저장했어요.", "ok");
        } catch (err) {
          showToast(`이모티콘 설정 저장 실패: ${formatError(err)}`, "err");
        }
      });
    });
    document.querySelectorAll('input[name="stickerMode"]').forEach((radio) => {
      radio.addEventListener("change", async () => {
        if (!VALID_STICKER_MODES.has(radio.value)) return;
        state.stickerMode = radio.value;
        try {
          await apiFetch("/api/config", {
            method: "POST",
            body: { sticker_mode: state.stickerMode },
          });
          showToast("스티커 사용 빈도를 저장했어요.", "ok");
        } catch (err) {
          showToast(`스티커 설정 저장 실패: ${formatError(err)}`, "err");
        }
      });
    });
    document.querySelectorAll('input[name="bubbleRadius"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        updateDisplayPref({ bubble_radius: radio.value });
      });
    });
    document.querySelectorAll('input[name="chatDensity"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        updateDisplayPref({ chat_density: radio.value });
      });
    });
    document.querySelectorAll('input[name="iconMotion"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        updateDisplayPref({ icon_motion: radio.value });
      });
    });

    if (el.windowSelect) {
      el.windowSelect.addEventListener("change", () => {
        if (isTargetLocked()) {
          syncWindowSelection();
          return;
        }
        setPickedHwnd(el.windowSelect.value);
        syncPreviewPolling();
        if (state.layoutMode !== "theater") return;
        const hwnd = Number(el.windowSelect.value);
        if (Number.isInteger(hwnd) && hwnd > 0) {
          enableDockWithRetry(hwnd, { maximizeApp: false });
        } else {
          disableDock({ silent: true });
          setStageGuide(STAGE_GUIDE_NO_WINDOW);
        }
      });
    }
    el.btnRefreshWindows.addEventListener("click", () => loadWindows(false));
    if (el.watchModeSelect) {
      el.watchModeSelect.addEventListener("change", () => {
        const val = String(el.watchModeSelect.value || "");
        if (!VALID_WATCH_MODES.has(val)) return;
        state.watchMode = val;
        renderWatchModeUi();
        savePartialConfig({ watch_mode: val }, null);
      });
    }
    el.btnStart.addEventListener("click", startWatcher);
    el.btnStop.addEventListener("click", stopWatcher);
    document.querySelectorAll('[data-action="quit-app"]').forEach((btn) => btn.addEventListener("click", () => quitApp(btn)));
    el.btnPause.addEventListener("click", togglePause);
    el.btnCaptureNow.addEventListener("click", captureNow);
    el.btnResetCount.addEventListener("click", resetCount);
    el.chkPreview.addEventListener("change", () => {
      syncPreviewPolling();
      savePartialConfig({ preview_enabled: Boolean(el.chkPreview.checked) }, null);
    });

    document.querySelectorAll('input[name="provider"]').forEach((radio) => {
      radio.addEventListener("change", syncProviderView);
    });

    document.querySelectorAll(".pill-btn[data-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const preset = OPENAI_PRESETS[btn.dataset.preset];
        if (!preset) return;
        el.openaiBaseUrl.value = preset.baseUrl;
        el.openaiModel.value = preset.model;
        syncModelControls("openai_compat");
        showToast(`${btn.textContent} 주소와 기본 모델명을 채웠습니다.`);
      });
    });

    document.querySelectorAll(".pill-btn[data-gemini-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const preset = GEMINI_PRESETS[btn.dataset.geminiPreset];
        if (!preset) return;
        el.geminiBaseUrl.value = preset.baseUrl;
        el.geminiModel.value = preset.model;
        syncModelControls("gemini_native");
        showToast(`${btn.textContent} 주소와 기본 모델명을 채웠습니다.`);
      });
    });

    document.querySelectorAll("[data-fetch-models]").forEach((btn) => {
      btn.addEventListener("click", () => {
        fetchProviderModels(btn.dataset.fetchModels);
      });
    });

    MODEL_PROVIDERS.forEach((provider) => {
      const ui = getModelUi(provider);
      if (!ui) return;
      if (ui.modelInput) {
        ui.modelInput.addEventListener("input", () => syncModelControls(provider));
      }
      if (ui.filterInput) {
        ui.filterInput.addEventListener("input", () => {
          if (state.modelsByProvider[provider].loaded) renderModelPicker(provider);
        });
      }
      if (ui.select) {
        ui.select.addEventListener("change", () => {
          const idx = typeof ui.select.selectedIndex === "number" ? ui.select.selectedIndex : -1;
          if (idx >= 0 && ui.select.options[idx] && ui.select.options[idx].disabled) return;
          const val = ui.select.value;
          if (!val) return;
          selectModelForProvider(provider, val);
        });
      }
    });

    if (el.profileSelect) {
      el.profileSelect.addEventListener("change", () => {
        const val = el.profileSelect.value;
        resetProfileDeleteConfirm();
        if (!val) {
          state.activeProfileId = "";
          el.profileName.value = "";
          el.btnDeleteProfile.disabled = true;
          el.profileName.focus();
          return;
        }
        activateProfile(val);
      });
    }
    if (el.btnSaveProfile) el.btnSaveProfile.addEventListener("click", () => saveProfile(false));
    if (el.btnSaveProfileAs) el.btnSaveProfileAs.addEventListener("click", () => saveProfile(true));
    if (el.btnDeleteProfile) el.btnDeleteProfile.addEventListener("click", deleteProfile);

    if (el.personaDesc) el.personaDesc.addEventListener("input", updatePersonaCount);
    if (el.btnSavePersona) el.btnSavePersona.addEventListener("click", savePersona);
    if (el.authorNoteInput) {
      el.authorNoteInput.addEventListener("input", () => {
        resetNoteActions();
        rememberNote(state.authorNoteScope, el.authorNoteInput.value);
        updateAuthorNoteCount();
      });
    }
    document.querySelectorAll("[data-note-preset]").forEach((btn) => {
      btn.addEventListener("click", () => applyAuthorNotePreset(btn.dataset.notePreset || ""));
    });
    if (el.btnSaveAuthorNote) {
      guardDeleteButton(el.btnSaveAuthorNote, () => cancelConfirm(el.btnSaveAuthorNote));
      el.btnSaveAuthorNote.addEventListener("click", () => saveAuthorNote());
    }
    if (el.btnClearAuthorNote) {
      guardDeleteButton(el.btnClearAuthorNote, () => cancelConfirm(el.btnClearAuthorNote));
      el.btnClearAuthorNote.addEventListener("click", () => {
        if (confirmTwice(el.btnClearAuthorNote, "한 번 더 누르면 비워져요")) saveAuthorNote("");
      });
    }
    if (el.btnMismatchNewSession) {
      el.btnMismatchNewSession.addEventListener("click", async () => {
        const prevId = state.activeSessionId;
        await createSession();
        if (state.activeSessionId !== prevId) {
          state.sessionContextMismatch = false;
        }
        renderSessionMismatchBanner();
      });
    }
    if (el.btnMismatchKeep) {
      el.btnMismatchKeep.addEventListener("click", () => {
        state.dismissedMismatchKeys.add(`${state.activeSessionId || ""}|${state.detectedWatchMode || ""}`);
        renderSessionMismatchBanner();
      });
    }
    if (el.maxCalls) {
      el.maxCalls.addEventListener("input", renderPilotUi);
      el.maxCalls.addEventListener("change", renderPilotUi);
    }

    if (el.btnAddAvatar) {
      el.btnAddAvatar.addEventListener("click", () => {
        openAvatarPicker(el.avatarSpeakerInput ? el.avatarSpeakerInput.value : "");
      });
    }
    if (el.avatarSpeakerInput) {
      el.avatarSpeakerInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" && !ev.isComposing) {
          ev.preventDefault();
          openAvatarPicker(el.avatarSpeakerInput.value);
        }
      });
    }
    if (el.avatarFileInput) {
      el.avatarFileInput.addEventListener("change", () => {
        const file = el.avatarFileInput.files && el.avatarFileInput.files[0];
        const speaker = state.pendingAvatarSpeaker;
        if (!file || !speaker) return;
        uploadAvatarFile(speaker, file);
      });
    }

    if (el.stickerFileInput) {
      el.stickerFileInput.addEventListener("change", () => {
        if (el.stickerFileInput.files && el.stickerFileInput.files.length > 0) {
          uploadStickerFiles(el.stickerFileInput.files);
        }
      });
    }
    if (el.stickerDropzone) {
      el.stickerDropzone.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          if (el.stickerFileInput) el.stickerFileInput.click();
        }
      });
      ["dragenter", "dragover"].forEach((evName) => {
        el.stickerDropzone.addEventListener(evName, (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          el.stickerDropzone.classList.add("is-dragover");
        });
      });
      el.stickerDropzone.addEventListener("dragleave", (ev) => {
        if (!el.stickerDropzone.contains(ev.relatedTarget)) {
          el.stickerDropzone.classList.remove("is-dragover");
        }
      });
      el.stickerDropzone.addEventListener("drop", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        el.stickerDropzone.classList.remove("is-dragover");
        const dropped = ev.dataTransfer && ev.dataTransfer.files;
        if (dropped && dropped.length > 0) uploadStickerFiles(dropped);
      });
    }
    if (el.btnStickerSave) el.btnStickerSave.addEventListener("click", saveStickerMeta);
    if (el.btnStickerDelete) el.btnStickerDelete.addEventListener("click", deleteSticker);
    if (el.btnStickerPicker) el.btnStickerPicker.addEventListener("click", toggleStickerPopover);
    if (el.stickerPickerFilter) {
      el.stickerPickerFilter.addEventListener("input", renderStickerPopover);
      // 채팅 입력칸과 같은 폼 안에 있어, 막지 않으면 검색 Enter 가 쓰던 글을 보내요.
      el.stickerPickerFilter.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") ev.preventDefault();
      });
    }
    if (el.btnOpenStickerPanel) {
      el.btnOpenStickerPanel.addEventListener("click", () => {
        closeStickerPopover();
        revealPanel(el.panelStickers);
      });
    }
    document.addEventListener("click", (ev) => {
      if (!el.stickerPopover || el.stickerPopover.hidden) return;
      const t = ev.target;
      if (el.stickerPopover.contains(t) || t === el.btnStickerPicker || (el.btnStickerPicker && el.btnStickerPicker.contains(t))) return;
      closeStickerPopover();
    });

    document.querySelectorAll(".pill-btn[data-region]").forEach((btn) => {
      btn.addEventListener("click", () => {
        el.vertexRegion.value = btn.dataset.region || DEFAULT_VERTEX_REGION;
      });
    });

    el.vertexSaFile.addEventListener("change", () => {
      const file = el.vertexSaFile.files && el.vertexSaFile.files[0];
      handleVertexSaFile(file);
    });
    const saZone = document.getElementById("vertexSaDropzone");
    ["dragenter", "dragover"].forEach((name) => saZone.addEventListener(name, () => saZone.classList.add("is-dragover")));
    ["dragleave", "drop"].forEach((name) => saZone.addEventListener(name, () => saZone.classList.remove("is-dragover"))); // 놓은 파일은 칸이 받아서 change 로 알려요.
    el.btnClearVertexSa.addEventListener("click", clearVertexSa);
    el.btnClearVertexProxyKey.addEventListener("click", clearVertexProxyKey);

    el.btnSaveConfig.addEventListener("click", () => saveConfig());
    el.btnSaveAuto.addEventListener("click", () => saveConfig());
    el.btnTestConn.addEventListener("click", testConnection);
    el.btnClearKey.addEventListener("click", clearActiveKey);

    el.btnLoadStCard.addEventListener("click", loadSelectedStCard);
    el.cardFileInput.addEventListener("change", () => {
      const file = el.cardFileInput.files && el.cardFileInput.files[0];
      uploadCardFile(file);
    });
    el.cardDropzone.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        el.cardFileInput.click();
      }
    });
    ["dragenter", "dragover"].forEach((evName) => {
      el.cardDropzone.addEventListener(evName, (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        el.cardDropzone.classList.add("is-dragover");
      });
    });
    el.cardDropzone.addEventListener("dragleave", (ev) => {
      if (!el.cardDropzone.contains(ev.relatedTarget)) {
        el.cardDropzone.classList.remove("is-dragover");
      }
    });
    el.cardDropzone.addEventListener("drop", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      el.cardDropzone.classList.remove("is-dragover");
      const file = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
      if (!file) return;
      if (!CARD_EXT_RE.test(file.name || "")) {
        showToast("지원 형식(.png, .json, .txt, .md)만 올릴 수 있습니다.", "warn");
        return;
      }
      uploadCardFile(file);
    });
    el.btnApplyCardsDir.addEventListener("click", () => applyCardsDir(el.cardsDirInput.value));
    el.btnResetCardsDir.addEventListener("click", () => applyCardsDir(""));
    document.querySelectorAll('input[name="promptMode"]').forEach((radio) => {
      radio.addEventListener("change", () => scheduleCardSelect(true, true));
    });
    el.btnEntriesAll.addEventListener("click", () => setEntriesFilter("all"));
    el.btnEntriesChar.addEventListener("click", () => setEntriesFilter("char"));
    el.btnEntriesNone.addEventListener("click", () => setEntriesFilter("none"));
    if (el.cardEntrySearch) el.cardEntrySearch.addEventListener("input", filterCardEntries);
    if (el.btnCardSelectVisible) el.btnCardSelectVisible.addEventListener("click", () => setVisibleEntriesChecked(true));
    if (el.btnCardClearVisible) el.btnCardClearVisible.addEventListener("click", () => setVisibleEntriesChecked(false));

    el.outputLanguage.addEventListener("change", () => {
      savePartialConfig({ output_lang: el.outputLanguage.value }, "출력 언어를 저장했습니다.");
    });
    el.extraInstruction.addEventListener("blur", async () => {
      const cur = el.extraInstruction.value.trim();
      if (cur !== state.savedUserNote.trim()) {
        const ok = await savePartialConfig({ user_note: cur }, "추가 지시를 저장했습니다.");
        if (ok) state.savedUserNote = cur;
      }
    });

    [el.cooldownSec, el.diffThreshold, el.settleSec, el.historyTurns].forEach((input) => {
      input.addEventListener("input", syncRangeLabels);
    });

    guardDeleteButton(el.btnClearChat, () => cancelConfirm(el.btnClearChat));
    el.btnClearChat.addEventListener("click", clearChat);
    if (el.btnUndoClear) el.btnUndoClear.addEventListener("click", undoClearChat);
    el.btnSaveLog.addEventListener("click", saveChatLog);
    if (el.btnExportConfig) {
      el.btnExportConfig.addEventListener("click", () => {
        triggerFileDownload("/api/config/export", `${BRAND.slug}-config.json`);
      });
    }
    if (el.btnImportConfig) {
      el.btnImportConfig.addEventListener("click", () => {
        if (el.configImportInput) el.configImportInput.click();
      });
    }
    if (el.configImportInput) {
      el.configImportInput.addEventListener("change", async () => {
        const file = el.configImportInput.files && el.configImportInput.files[0];
        try {
          if (file) await importConfigFile(file);
        } finally {
          el.configImportInput.value = "";
        }
      });
    }
    if (el.btnShortcuts) el.btnShortcuts.addEventListener("click", openShortcutsModal);
    if (el.btnShortcutsClose) el.btnShortcutsClose.addEventListener("click", closeShortcutsModal);
    if (el.shortcutsModal) {
      el.shortcutsModal.addEventListener("click", (ev) => {
        if (ev.target === el.shortcutsModal) closeShortcutsModal();
      });
    }

    el.chatScroll.addEventListener("scroll", () => {
      // 창 전환으로 먼저 발생한 스크롤은 손으로 읽는 위치를 바꾼 것이 아니에요.
      if (sizeChanged()) return;
      const near = isNearBottom();
      state.autoFollow = near;
      saveReading();
      if (near) {
        state.unreadBelow = 0;
        el.scrollBottomFace.dataset.unread = "0";
        setLatestHidden(true);
      } else if (el.chatList.children.length > 0) {
        setLatestHidden(false);
      }
    });
    el.btnScrollBottom.addEventListener("click", () => scrollToBottom(true));

    el.composerForm.addEventListener("submit", sendChat);
    el.chatInput.addEventListener("input", () => {
      autoResizeInput();
      if (state.pilotComposing || el.chatInput.value.trim().length > 0) {
        reportPilotTyping(true);
      } else {
        reportPilotTyping(false, true);
      }
    });
    el.chatInput.addEventListener("compositionstart", () => {
      state.pilotComposing = true;
      reportPilotTyping(true);
    });
    el.chatInput.addEventListener("compositionend", () => {
      state.pilotComposing = false;
      if (el.chatInput.value.trim().length > 0) {
        reportPilotTyping(true);
      } else {
        reportPilotTyping(false, true);
      }
    });
    el.chatInput.addEventListener("blur", () => {
      state.pilotComposing = false;
      reportPilotTyping(false, true);
    });
    el.chatInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing && !state.pilotComposing && ev.keyCode !== 229) {
        ev.preventDefault();
        if (!ev.repeat) sendChat();
      }
    });

    document.addEventListener("keydown", (ev) => {
      if (trapModalTab(ev)) return;
      if (ev.defaultPrevented || ev.isComposing || ev.keyCode === 229) return;
      // Esc를 길게 눌러도 맨 위 창 하나만 닫아요.
      if (ev.key === "Escape" && ev.repeat) return;
      // 닫기 단추에서 목록만 넘겨요. Enter로 닫거나 Tab으로 알림을 읽을 수 있어요.
      if (ev.target === el.btnShortcutsClose && !ev.ctrlKey && !ev.altKey && !ev.metaKey && !ev.shiftKey &&
          ["Home", "End", "PageUp", "PageDown"].includes(ev.key)) {
        const list = el.shortcutsModal?.querySelector(".shortcuts-list");
        if (!list || el.shortcutsModal.hidden) return;
        ev.preventDefault();
        if (ev.key === "Home") list.scrollTop = 0;
        else if (ev.key === "End") list.scrollTop = list.scrollHeight;
        else list.scrollTop += list.clientHeight * (ev.key === "PageUp" ? -0.9 : 0.9);
        return;
      }
      if (ev.key === "Escape" && el.shortcutsModal && !el.shortcutsModal.hidden) {
        closeShortcutsModal();
        return;
      }
      if (ev.key === "Escape" && el.pilotLogModal && !el.pilotLogModal.hidden) {
        closePilotLogModal();
        return;
      }
      if (ev.key === "Escape" && getOpenModal()) return;
      if (ev.key === "Escape" && el.stickerPopover && !el.stickerPopover.hidden) {
        closeStickerPopover();
        return;
      }
      // A narrow settings drawer temporarily makes the chat and search box inert.
      if (ev.key === "Escape" && !isDesktop() && el.app.dataset.sidebar === "open") {
        setSidebarOpen(false);
        return;
      }
      if (ev.key === "Escape" && state.activeEditRow) {
        cancelInlineMessageEdit(state.activeEditRow);
        return;
      }
      if (ev.key === "Escape" && (state.chatSearchOpen || state.chatSearchQuery)) {
        const fromSearch = el.chatSearchBox?.contains?.(ev.target);
        state.chatSearchQuery = "";
        state.chatSearchOpen = false;
        if (el.chatSearchInput) el.chatSearchInput.value = "";
        applySpeakerFilter();
        renderSpeakerBar();
        if (fromSearch) el.btnChatSearchToggle?.focus?.();
        return;
      }
      if (ev.key === "Escape" && el.app.dataset.sidebar === "open" &&
          el.sidebar?.contains(ev.target) && !isEditableTarget(ev.target)) {
        setSidebarOpen(false);
        return;
      }
      if (ev.key === "/" && !ev.ctrlKey && !ev.metaKey && !ev.altKey && !ev.isComposing && !isEditableTarget(ev.target) && !getOpenModal()) {
        ev.preventDefault();
        if (el.chatInput) el.chatInput.focus();
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && !ev.shiftKey && ev.key === "," && !getOpenModal()) {
        ev.preventDefault();
        toggleSidebar();
        return;
      }
      if (ev.key === "?" && !ev.ctrlKey && !ev.metaKey && !ev.altKey && !ev.isComposing &&
          (!isEditableTarget(ev.target) || ev.target?.matches?.('.sidebar input[type="radio"]'))) {
        if (getOpenModal() && (!el.shortcutsModal || el.shortcutsModal.hidden)) return;
        if (typeof ev.preventDefault === "function") ev.preventDefault();
        if (ev.repeat) return;
        if (el.shortcutsModal && !el.shortcutsModal.hidden) closeShortcutsModal();
        else openShortcutsModal();
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && !ev.shiftKey && String(ev.key || "").toLowerCase() === "f") {
        const modalOpen = Boolean(getOpenModal());
        const hasChat = Boolean(el.chatList && el.chatList.children.length > 0);
        if (!modalOpen && (hasChat || state.chatSearchOpen || state.chatSearchQuery)) {
          if (typeof ev.preventDefault === "function") ev.preventDefault();
          if (!isDesktop() && el.app.dataset.sidebar === "open") setSidebarOpen(false, { skipFocus: true });
          state.chatSearchOpen = true;
          renderSpeakerBar();
          if (el.chatSearchInput) {
            if (typeof el.chatSearchInput.focus === "function") el.chatSearchInput.focus();
            if (typeof el.chatSearchInput.select === "function") el.chatSearchInput.select();
          }
          return;
        }
      }
      // 조합키는 기능 쪽에서 한 번만 받아요. 멈추는 키는 글을 쓰는 중에도 쓸 수 있어요.
      if (!ev.key || ev.defaultPrevented || ev.repeat || ev.altKey || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
      if (ev.key === hotkeyName("capture") && !state.hotkeys.f8 && canCaptureKey(ev)) {
        ev.preventDefault();
        captureNow();
      } else if (ev.key === hotkeyName("pause") && !state.hotkeys.f9) {
        ev.preventDefault();
        if (state.running) {
          togglePause();
        } else if (state.pilot && (state.pilot.auto_running || state.pilot.pending_action || state.pilot.has_deferred_action)) {
          stopPilot();
        }
      }
    });

    window.addEventListener("unhandledrejection", (ev) => {
      const reason = ev && ev.reason;
      if (reason && (reason.name === "AbortError" || /abort/i.test(String(reason.message || "")))) {
        if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
        return;
      }
      const now = Date.now();
      if (now - state.lastUnhandledRejectionAt >= 5000) {
        state.lastUnhandledRejectionAt = now;
        showToast(`예기치 않은 오류: ${formatError(reason)}`, "err");
      }
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && shouldPollPreview()) {
        refreshPreviewOnce();
      }
    });
  }

  /* ---------- 기능 파일(web/features)이 쓰는 문 ---------- */

  // 지금 단축키 이름. 화면의 단축키 표에 적힌 글자가 원본이에요(빈 글자면 꺼진 것).
  function hotkeyName(action) {
    const kbd = document.querySelector(`kbd[data-hotkey="${action}"]`);
    return kbd ? kbd.textContent.trim() : "";
  }

  // 기능 하나가 틀려도 본 화면은 그대로 돌게 해요.
  function tellFeatures(fns, data) {
    if (!fns) return;
    fns.last = data; // 듣는 쪽이 바로 getConfig() 를 불러도 새 값이 나오게 먼저 적어요.
    for (const fn of [...fns]) {
      try {
        fn(data);
      } catch (err) {
        console.error("[기능 오류]", err);
      }
    }
  }

  function noteConfig(cfg) {
    if (cfg && typeof cfg === "object" && cfg !== featureHooks.config.last) tellFeatures(featureHooks.config, cfg);
  }

  function listenForFeatures(es, name) {
    es.addEventListener(name, (ev) => tellFeatures(featureHooks.events.get(name), parseEventData(ev.data)));
  }

  // 듣기 시작하고, 이미 받아 둔 값이 있으면 한 번 바로 알려요. 돌려준 함수를 부르면 그만 들어요.
  function hookFeature(fns, fn) {
    fns.add(fn);
    if (fns.last !== undefined) tellFeatures([fn], fns.last);
    return () => fns.delete(fn);
  }

  window.TW = Object.freeze({
    apiFetch,
    canCaptureKey,
    getConfig: () => featureHooks.config.last || {}, // 마지막으로 받은 설정(고쳐 쓰지 않아요)
    patchConfig: savePartialConfig, // (바꿀 값, 다 됐을 때 알릴 말) → 저장됐는지. 실패하면 스스로 알려요
    onConfig: (fn) => hookFeature(featureHooks.config, fn),
    onState: (fn) => hookFeature(featureHooks.state, fn), // 기능 상태는 data.features.<이름>
    onEvent(name, fn) {
      if (!featureHooks.events.has(name)) {
        featureHooks.events.set(name, new Set());
        if (state.sse) listenForFeatures(state.sse, name);
      }
      const fns = featureHooks.events.get(name);
      fns.add(fn);
      return () => fns.delete(fn);
    },
    ask: askUser, // ({ title, text, yes, no, danger }) → 하겠다고 했는지. 취소 · Esc · 바깥 누르기는 false 예요
    toast: showToast, // (글, "ok" | "info" | "warn" | "err")
    slot: (name) => document.querySelector(`[data-slot="${name}"]`),
    reveal: revealPanel, // (설정 패널, 초점 둘 것) 옆창을 열고 그 탭의 그 자리로 가요
  });

  /* ---------- Bootstrap ---------- */

  async function init() {
    TWControls.useToast(showToast);
    restoreDrafts();
    restoreDisplayPrefs();
    initSidebar();
    syncProviderView();
    buildModelChips();
    MODEL_PROVIDERS.forEach(syncModelControls);
    updatePersonaCount();
    syncAuthorNoteUi({ skipInput: true });
    updateAuthorNoteCount();
    if (el.chkStreamEnabled) el.chkStreamEnabled.checked = Boolean(state.streamEnabled);
    renderQuickChips();
    renderAvatarPanel();
    renderStickerPanel();
    renderStickerPopover();
    renderSessions();
    renderWatchModeUi();
    renderSessionMismatchBanner();
    applyPreviewShield(state.previewShield, { persistLocal: false });
    renderPilotSpeakerSelect();
    renderPilotUi();
    updateMemoryCount();
    syncMemoryButtons();
    applyNotifyPrefs(state.notifySound, state.notifyVolume);
    syncTtsRangeLabels();
    syncTtsProviderView();
    syncTtsPlayButtons();
    syncRangeLabels();
    bindEvents();
    initComposerStackObserver();
    connectSse(false);
    await Promise.all([
      loadConfig(),
      loadWindows(true),
      loadStCards(),
      loadCurrentCard(),
      loadMessages(),
      syncState(),
    ]);
    if (state.fontFamily === "custom" && !state.pcFontsLoaded) {
      loadPcFonts(false);
    }
    if (state.layoutMode === "theater" && !state.dockActive) {
      const hwnd = getValidTargetHwnd();
      if (hwnd > 0) {
        nextFrame(() => {
          if (state.layoutMode === "theater" && !state.dockActive) {
            enableDockWithRetry(hwnd, { maximizeApp: false, silent: true });
          }
        });
      } else {
        setStageGuide(STAGE_GUIDE_NO_WINDOW);
      }
    }
  }

  init();
})();

/* 투위치 · 첫 수신과 보기 시작에만 짧게 동조해요. 실제 게임 그림은 읽지 않아요. */
;(() => {
  if (typeof HTMLCanvasElement === "undefined" || typeof IntersectionObserver === "undefined" ||
      typeof MutationObserver === "undefined" || typeof matchMedia !== "function") return;
  const app = document.getElementById("app");
  const screen = app?.querySelector(".reception-display");
  const echo = screen?.querySelector(".air-offset");
  if (!app || !screen || !echo) return;
  const strip = app.querySelector(".reception-trace .air-trace");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const root = document.documentElement;
  let visible = false, began = 0, timeout = 0, frame = 0, seed = 377, stripMotion, noise;
  let mode, firstView = true;
  function haltScreen() {
    clearTimeout(timeout);
    cancelAnimationFrame(frame);
    timeout = 0; frame = 0;
    noise?.remove();
    echo.removeAttribute("style");
    screen.removeAttribute("data-burst");
  }
  function interrupt() {
    haltScreen();
    stripMotion?.cancel();
    stripMotion = null;
  }
  const muted = () => document.hidden || root.dataset.iconMotion === "off" || motion.matches;
  const random = () => {
    seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5;
    return (seed >>> 0) / 4294967296;
  };
  function draw(t) {
    const soft = root.dataset.iconMotion === "soft";
    const span = soft ? 260 : mode === "standby" ? 1060 : 520;
    const f = (t - began) / span;
    if (muted() || !visible || !screen.isConnected || f >= 1) { haltScreen(); return; }
    const power = (1 - f) ** 1.5 * (soft ? .32 : 1);
    if (!noise) {
      noise = document.createElement("canvas");
      noise.width = 274; noise.height = 126;
      noise.setAttribute("aria-hidden","true");
    }
    const g = noise.getContext("2d");
    if (!g) { haltScreen(); return; }
    if (!noise.isConnected) screen.append(noise);
    const img = g.createImageData(noise.width,noise.height);
    const y0 = (f * 1.32 + .17) % 1;
    for (let y = 0; y < img.height; y++) {
      const line = Math.abs((y / img.height) - y0) < .035;
      const strength = power * (line ? 103 : 56) * (.55+.45*random());
      for (let x = 0; x < img.width; x++) {
        const q = (img.width*y+x)*4;
        const level = random()*240;
        img.data[q] = level + (line?-40:8);
        img.data[q+1] = level + (line?50:0);
        img.data[q+2] = level+24;
        img.data[q+3] = strength;
      }
    }
    g.putImageData(img,0,0);
    if (!screen.hasAttribute("data-burst")) screen.dataset.burst = "";
    echo.style.opacity = String(power*.76);
    echo.style.transform = soft ? "none" : "translateX(" + Math.round((random()-.5)*172*power) + "px)";
    timeout = setTimeout(() => {
      timeout = 0;
      frame = requestAnimationFrame(draw);
    },soft ? 80 : 47);
  }
  const sync = () => {
    const next = app.dataset.reception || "standby";
    if (mode === next) return;
    const previous = mode;
    mode = next;
    interrupt();
    // 확인 대기나 잠시 멈춤 뒤에는 파형만 이어 붙여요.
    const start = next === "watch" && ["ready", "standby", "stop"].includes(previous);
    const tuned = next === "ready" && previous === "standby";
    if (muted() || !(start || tuned)) return;
    if (strip && strip.getClientRects().length && strip.animate) {
      stripMotion = strip.animate(
        root.dataset.iconMotion === "soft" ? [{opacity:.75},{opacity:1}] :
          [{transform:"translateX(-4px)", opacity:.45},{transform:"translateX(0)",opacity:1}],
        {duration:root.dataset.iconMotion === "soft" ? 120 : 280, easing:"ease-out"}
      );
    }
    if (visible) { began = performance.now(); draw(began); }
  };
  const eye = new IntersectionObserver(items => {
    visible = items[items.length-1].isIntersecting;
    if (!visible) { haltScreen(); return; }
    if (firstView && !muted() && (mode === "standby" || mode === "ready")) {
      began = performance.now(); draw(began);
    }
    firstView = false;
  });
  sync();
  eye.observe(screen);
  new MutationObserver(sync).observe(app,{attributes:true,attributeFilter:["data-reception"]});
  new MutationObserver(() => { if (muted()) interrupt(); }).observe(root,{attributes:true,attributeFilter:["data-icon-motion"]});
  document.addEventListener("visibilitychange", () => { if (document.hidden) interrupt(); });
  motion.addEventListener("change", () => { if (motion.matches) interrupt(); });
})();
