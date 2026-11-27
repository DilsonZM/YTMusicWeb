/* YTMusic Web 1.1.0 — interfaz local, vanilla JS. */
(() => {
  "use strict";

  const TOKEN = (document.querySelector('meta[name="ytmw-token"]') || {}).content || "";
  const APP_VERSION = (document.querySelector('meta[name="ytmw-version"]') || {}).content || "";
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const TRACK_TEMPLATE = $("#trackRowTemplate");

  const DENSITY_KEY = "ytmw.density";
  const SORT_KEY = "ytmw.sort";
  const FOLLOW_KEY = "ytmw.followCurrent";
  const ADVANCED_KEY = "ytmw.advancedOpen";

  const DENO_WARNING = "Deno no instalado: algunas calidades pueden faltar. La descarga continúa.";
  const ACTIVE_JOB_STATUSES = ["queued", "running", "cancelling"];
  const TERMINAL_JOB_STATUSES = ["completed", "completed_with_errors", "cancelled", "failed"];
  const STATUS_META = {
    pending: { label: "Pendiente", icon: "clock", group: "pending" },
    inspecting: { label: "Preparando", icon: "search", group: "processing" },
    downloading: { label: "Descargando", icon: "download", group: "processing" },
    converting: { label: "Convirtiendo", icon: "wand", group: "processing" },
    enriching: { label: "Enriqueciendo", icon: "database", group: "processing" },
    tagging: { label: "Etiquetando", icon: "check", group: "processing" },
    validating: { label: "Validando", icon: "check-circle", group: "processing" },
    saving: { label: "Guardando", icon: "download", group: "processing" },
    completed: { label: "Completada", icon: "check-circle", group: "completed" },
    skipped: { label: "Omitida", icon: "info", group: "skipped" },
    failed: { label: "Error", icon: "alert", group: "failed" },
    cancelled: { label: "Cancelada", icon: "x", group: "cancelled" },
    unselected: { label: "No seleccionada", icon: "x", group: "unselected" },
  };
  const STAGE_LABELS = {
    download: "Descargando",
    inspect: "Preparando",
    enrich: "Enriqueciendo metadatos",
    convert: "Convirtiendo",
    tag: "Etiquetando",
    validate: "Validando",
    save: "Guardando",
    done: "Completada",
  };
  const GROUP_ORDER = { processing: 0, pending: 1, failed: 2, completed: 3, skipped: 4, cancelled: 5, unselected: 6 };

  const state = {
    health: null,
    env: null,
    settings: null,
    profiles: [],
    playlist: null,
    items: [],
    selected: new Set(),
    rowById: new Map(),
    focusedKey: null,
    filter: "",
    filterTimer: null,
    sort: localStorage.getItem(SORT_KEY) || "original",
    statusFilter: "all",
    density: localStorage.getItem(DENSITY_KEY) || (window.innerWidth > 720 ? "compact" : "normal"),
    followCurrent: localStorage.getItem(FOLLOW_KEY) === "1",
    manualScrollAt: 0,
    lastFollowedItemId: null,
    inspectId: null,
    inspecting: false,
    inspectTimer: null,
    inspectionWarnings: [],
    job: null,
    jobId: null,
    jobTimer: null,
    jobAbort: null,
    lastJobStatus: null,
    previousJobItems: new Map(),
    jobWarnings: [],
    logs: [],
    logCursor: 0,
    logLevel: "ALL",
    logOpen: false,
    destination: { path: "", valid: false, info: null },
    destinationSeq: 0,
    destinationTimer: null,
    themeMode: "dark",
    engineReady: false,
    browse: { path: null, parent: null, data: null, roots: [] },
  };

  // --------------------------------------------------------------- utilities

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const text = (node, value) => { if (node) node.textContent = value == null ? "" : String(value); };
  const make = (tag, className = "", content) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content != null) node.textContent = String(content);
    return node;
  };
  function icon(name, className = "icon") {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", className);
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#i-${name}`);
    svg.appendChild(use);
    return svg;
  }
  const deepClone = (value) => JSON.parse(JSON.stringify(value));
  function normalizeSearch(value) {
    return String(value || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/\s+/g, " ")
      .trim();
  }
  function formatDuration(seconds) {
    if (seconds == null || !Number.isFinite(Number(seconds))) return "—";
    let total = Math.max(0, Math.round(Number(seconds)));
    const h = Math.floor(total / 3600);
    total -= h * 3600;
    const m = Math.floor(total / 60);
    const s = total % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  }
  function formatDurationLong(seconds) {
    if (seconds == null || !Number.isFinite(Number(seconds))) return "duración desconocida";
    const total = Math.max(0, Math.round(Number(seconds)));
    if (total === 0) return "0 min";
    const h = Math.floor(total / 3600);
    const m = Math.round((total % 3600) / 60);
    return h ? `${h} h ${m} min` : `${Math.max(1, m)} min`;
  }
  function formatBytes(value, decimals = 1) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    let size = Math.max(0, Number(value));
    const units = ["B", "KB", "MB", "GB", "TB"];
    for (let index = 0; index < units.length; index += 1) {
      if (size < 1024 || index === units.length - 1) {
        return index === 0 ? `${Math.round(size)} B` : `${size.toFixed(decimals)} ${units[index]}`;
      }
      size /= 1024;
    }
    return "—";
  }
  const formatSpeed = (value) => Number(value) > 0 ? `${formatBytes(value)}/s` : "—";
  function formatEta(seconds) {
    if (!Number.isFinite(Number(seconds)) || Number(seconds) < 0) return "—";
    const total = Math.round(Number(seconds));
    if (total < 5) return "menos de 5 s";
    if (total < 60) return `${total} s`;
    const minutes = Math.floor(total / 60);
    const secs = total % 60;
    if (minutes < 60) return `${minutes} min ${String(secs).padStart(2, "0")} s`;
    return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
  }
  function elapsedClock(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  }
  function logTime(iso) {
    const date = iso ? new Date(iso) : new Date();
    if (Number.isNaN(date.getTime())) return "--:--:--";
    return date.toLocaleTimeString("es-ES", { hour12: false });
  }
  function sanitizeFolderName(value) {
    let name = String(value || "").normalize("NFC")
      .replace(/[\x00-\x1f\x7f<>:"/\\|?*]/g, "")
      .replace(/\s+/g, " ").trim().replace(/[. ]+$/g, "");
    if (!name) name = "Playlist";
    if (/^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/i.test(name.split(".")[0])) name = `_${name}`;
    return name.slice(0, 80).replace(/[. ]+$/g, "") || "Playlist";
  }
  function itemDurationSummary(items) {
    let known = 0;
    let unknown = 0;
    for (const item of items) {
      if (item.duration == null) unknown += 1;
      else known += Math.max(0, Number(item.duration) || 0);
    }
    return { known, unknown };
  }

  const AUDIO_KBPS = { "320k": 320, "256k": 256, "192k": 192, "128k": 128 };
  for (let level = 0; level <= 9; level += 1) AUDIO_KBPS[`vbr-${level}`] = Math.max(96, 250 - level * 18);
  const VIDEO_KBPS = { 240: 450, 360: 800, 480: 1400, 720: 2500, 1080: 4500 };
  function audioEstimateKbps(audio) {
    if (!audio) return 192;
    if (audio.format === "flac") return 900;
    if (audio.format === "opus" || audio.format === "best") return 160;
    return AUDIO_KBPS[audio.quality] || 320;
  }
  function estimateItemBytes(item, settings) {
    const duration = Number(item.duration);
    if (!Number.isFinite(duration) || duration <= 0) return null;
    if (settings.mode === "audio") return (duration * audioEstimateKbps(settings.audio) * 1000 / 8) * 1.05;
    const height = Number(settings.video.max_height) || 720;
    let kbps = (VIDEO_KBPS[height] || 2500) + 192;
    if (settings.video.also_mp3) kbps += audioEstimateKbps(settings.audio);
    if (settings.video.container === "avi" && settings.video.keep_original) kbps += (VIDEO_KBPS[height] || 2500) * 0.9 + 160;
    return (duration * kbps * 1000 / 8) * 1.10;
  }
  function estimateSelected() {
    let bytes = 0;
    let unknown = 0;
    const items = state.items.filter((item) => state.selected.has(item.key));
    for (const item of items) {
      const value = estimateItemBytes(item, state.settings);
      if (value == null) unknown += 1;
      else bytes += value;
    }
    return { bytes, unknown, items };
  }
  function itemJobView(item) {
    return item.jobItem || (state.job ? item.previousJobItem : null);
  }
  function hasJob() {
    return Boolean(state.jobId || state.job);
  }
  function activeJob() {
    return Boolean(state.job && ACTIVE_JOB_STATUSES.includes(state.job.status));
  }
  function terminalJob() {
    return Boolean(state.job && TERMINAL_JOB_STATUSES.includes(state.job.status));
  }
  function isGenericWarning(message) {
    return /javascript runtime|deno|n_s challenge|n challenge|formatos? disponibles|remote components|EJS/i.test(String(message || ""));
  }
  function friendlyWarning(message) {
    const value = String(message || "").trim();
    if (!value) return "";
    if (isGenericWarning(value)) return DENO_WARNING;
    if (/read timed out|timed out|connection (reset|refused)|temporary failure|retrying \(\d+\/\d+\)/i.test(value)) {
      return "Red lenta o inestable: yt-dlp reintentó la descarga automáticamente.";
    }
    if (/unknown codec/i.test(value)) {
      // Aviso técnico sobre códecs no seleccionados; la validación FFprobe decide.
      return "";
    }
    return value.replace(/^WARNING:\s*/i, "").trim();
  }
  function statusMeta(status) {
    return STATUS_META[status] || STATUS_META.pending;
  }
  function itemWarningsSpecific(item) {
    return [...new Set((item && item.warnings || []).map(friendlyWarning).filter((warning) => warning && !isGenericWarning(warning)))];
  }
  function itemGroup(item) {
    if (!state.job) return null;
    if (!item.jobItem) return item.previousJobItem ? statusMeta(item.previousJobItem.status).group : "unselected";
    return statusMeta(item.jobItem.status).group;
  }
  function describeOutputKind(kind) {
    return { audio: "MP3", mp3: "MP3", avi: "AVI", mp4: "MP4", original: "MP4" }[kind] || String(kind || "").toUpperCase();
  }
  function describeOutputs(outputs) {
    if (!outputs || !outputs.length) return "";
    const parts = outputs.map((output) => {
      const kind = describeOutputKind(output.kind || output.format);
      const details = (output.validation && output.validation.details) || {};
      if (details.width && details.height) return `${kind} ${details.width}×${details.height}`;
      if (details.bitrate_kbps) return `${kind} ${Math.round(details.bitrate_kbps)} kbps`;
      return kind;
    });
    return [...new Set(parts)].join(" · ");
  }
  function describeFile(file) {
    const details = file.details || {};
    const pieces = [];
    if (file.kind) pieces.push(file.kind === "original" ? "MP4 original" : describeOutputKind(file.kind));
    if (details.width && details.height) pieces.push(`${details.width}×${details.height}`);
    if (details.bitrate_kbps) pieces.push(`${Math.round(details.bitrate_kbps)} kbps`);
    if (details.sample_rate) pieces.push(`${(Number(details.sample_rate) / 1000).toFixed(1)} kHz`);
    if (file.cover_embedded) pieces.push("carátula");
    pieces.push(formatBytes(file.size));
    return pieces.join(" · ");
  }

  // ------------------------------------------------------------------- api

  class ApiError extends Error {
    constructor(status, code, message, details = null) {
      super(message);
      this.status = status;
      this.code = code;
      this.details = details;
    }
  }

  async function api(path, options = {}) {
    const { method = "GET", body, signal } = options;
    const headers = { Accept: "application/json", "X-YTMusic-Token": TOKEN };
    const init = { method, headers, credentials: "same-origin", signal };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (error) {
      if (error && error.name === "AbortError") throw error;
      throw new ApiError(0, "NETWORK_ERROR", "No se pudo conectar con el servidor local. ¿Sigue en marcha?");
    }
    let payload = null;
    try { payload = await response.json(); } catch (error) { payload = null; }
    if (!response.ok || !payload || payload.success === false) {
      const detail = (payload && payload.error) || {};
      throw new ApiError(response.status, detail.code || "HTTP_ERROR", detail.message || `Error HTTP ${response.status}`, detail.details || null);
    }
    return payload.data;
  }

  // ---------------------------------------------------------------- toasts

  function toast(message, type = "info", title = "") {
    const stack = $("#toasts");
    if (!stack) return;
    while (stack.children.length >= 3) stack.firstElementChild.remove();
    const node = make("div", `toast ${type}`);
    node.appendChild(icon(type === "success" ? "check-circle" : type === "error" || type === "warning" ? "alert" : "info"));
    const copy = make("div");
    if (title) copy.appendChild(make("strong", "", title));
    copy.appendChild(make("p", "", message));
    node.appendChild(copy);
    const close = make("button", "toast-close", "×");
    close.type = "button";
    close.setAttribute("aria-label", "Cerrar aviso");
    close.addEventListener("click", () => node.remove());
    node.appendChild(close);
    stack.appendChild(node);
    window.setTimeout(() => node.remove(), type === "error" ? 8500 : 5000);
  }

  // ---------------------------------------------------------------- theme

  const themeQuery = window.matchMedia("(prefers-color-scheme: light)");
  function applyTheme() {
    const resolved = state.themeMode === "system" ? (themeQuery.matches ? "light" : "dark") : state.themeMode;
    document.documentElement.dataset.theme = resolved;
    const themeIcon = $("#themeIcon");
    if (themeIcon) {
      themeIcon.replaceChildren();
      const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
      use.setAttribute("href", state.themeMode === "system" ? "#i-monitor" : state.themeMode === "dark" ? "#i-moon" : "#i-sun");
      themeIcon.appendChild(use);
    }
    const toggle = $("#themeToggle");
    if (toggle) {
      toggle.title = state.themeMode === "system" ? "Tema: según el sistema" : state.themeMode === "dark" ? "Tema: oscuro" : "Tema: claro";
      toggle.setAttribute("aria-label", toggle.title);
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", resolved === "light" ? "#f2f4f8" : "#090b10");
  }
  function initTheme() {
    const stored = localStorage.getItem("ytmw.theme");
    state.themeMode = ["system", "dark", "light"].includes(stored) ? stored : "dark";
    applyTheme();
  }
  function cycleTheme() {
    const order = ["system", "dark", "light"];
    state.themeMode = order[(order.indexOf(state.themeMode) + 1) % order.length];
    localStorage.setItem("ytmw.theme", state.themeMode);
    if (state.settings) state.settings.theme = state.themeMode;
    applyTheme();
    savePreferences({ theme: state.themeMode }, true);
  }
  themeQuery.addEventListener("change", () => { if (state.themeMode === "system") applyTheme(); });

  // --------------------------------------------------------------- confirm

  let confirmResolve = null;
  function confirmAction({ title, message, accept = "Continuar", danger = true }) {
    const dialog = $("#confirmDialog");
    text($("#confirmTitle"), title);
    text($("#confirmMessage"), message);
    const acceptButton = $("#confirmAccept");
    text(acceptButton, accept);
    acceptButton.className = danger ? "btn btn-danger" : "btn btn-primary";
    return new Promise((resolve) => {
      if (confirmResolve) confirmResolve(false);
      confirmResolve = resolve;
      if (!dialog.open) dialog.showModal();
    });
  }
  function settleConfirm(value) {
    if (confirmResolve) {
      const resolve = confirmResolve;
      confirmResolve = null;
      resolve(value);
    }
    const dialog = $("#confirmDialog");
    if (dialog && dialog.open) dialog.close();
  }

  // --------------------------------------------------------------- settings

  function profileById(id) {
    return state.profiles.find((profile) => profile.id === id) || null;
  }
  function renderProfileOptions() {
    const select = $("#profileSelect");
    if (!select) return;
    select.replaceChildren();
    for (const profile of state.profiles) {
      const option = make("option", "", profile.name);
      option.value = profile.id;
      option.title = profile.description || "";
      select.appendChild(option);
    }
    if (!state.profiles.some((profile) => profile.id === "custom")) {
      const option = make("option", "", "Personalizado");
      option.value = "custom";
      select.appendChild(option);
    }
    renderProfileSelection();
  }
  function renderProfileSelection() {
    if (!state.settings) return;
    const current = state.settings.profile || "custom";
    const profile = profileById(current);
    const select = $("#profileSelect");
    if (select && [...select.options].some((option) => option.value === current)) select.value = current;
    text($("#profileBadge"), current === "custom" ? "Personalizado" : (profile ? profile.name : "Personalizado"));
    text($("#profileTag"), current === "custom" ? "Manual" : (profile ? (profile.badge || "Perfil") : "Manual"));
    text($("#profileDescription"), current === "custom" ? "Ajustes manuales de formato, calidad, metadatos y destino." : (profile ? profile.description : "Configura los parámetros de salida."));
  }
  function markCustomProfile() {
    if (!state.settings) return;
    state.settings.profile = "custom";
    renderProfileSelection();
  }
  function applyProfile(id) {
    const profile = profileById(id);
    if (!profile) return;
    const directory = state.settings.output.directory;
    const ascii = state.settings.output.ascii_names;
    if (profile.config) {
      const config = deepClone(profile.config);
      config.output = config.output || {};
      config.output.directory = directory;
      config.output.ascii_names = ascii;
      config.theme = state.settings.theme;
      state.settings = { ...state.settings, ...config, profile: id };
    } else {
      state.settings.profile = id;
    }
    applySettingsToUI();
    updateSummary();
    updateDownloadButton();
    savePreferences(settingsPayload(), true);
  }
  function settingsPayload() {
    return {
      theme: state.settings.theme,
      profile: state.settings.profile,
      mode: state.settings.mode,
      audio: state.settings.audio,
      video: state.settings.video,
      output: state.settings.output,
      duplicates: state.settings.duplicates,
      inspection: state.settings.inspection,
    };
  }
  async function savePreferences(patch = null, silent = false) {
    if (!state.settings) return;
    try {
      await api("/api/settings", { method: "PUT", body: patch || settingsPayload() });
      if (!silent) toast("Preferencias guardadas.", "success");
    } catch (error) {
      if (!silent) toast(error.message, "warning", "No se guardaron las preferencias");
    }
  }
  function applySettingsToUI() {
    const settings = state.settings;
    $("#profileSelect").value = settings.profile;
    $("#audioFormat").value = settings.audio.format;
    $("#sampleRate").value = String(settings.audio.sample_rate);
    $("#channels").value = String(settings.audio.channels);
    $("#coverToggle").checked = Boolean(settings.audio.cover);
    $("#enrichToggle").checked = Boolean(settings.audio.enrich);
    $("#videoContainer").value = settings.video.container;
    $("#videoQuality").value = String(settings.video.quality);
    $("#maxHeight").value = String(settings.video.max_height);
    $("#maxFps").value = String(settings.video.max_fps);
    $("#videoAudioBitrate").value = settings.video.audio_bitrate;
    $("#keepOriginalToggle").checked = Boolean(settings.video.keep_original);
    $("#alsoMp3Toggle").checked = Boolean(settings.video.also_mp3);
    $("#allowTranscodeToggle").checked = Boolean(settings.video.allow_transcode);
    $("#organization").value = settings.output.organization;
    state.previousOrganization = settings.output.organization === "playlist" ? (state.previousOrganization || "flat") : settings.output.organization;
    $("#playlistFolderToggle").checked = settings.output.organization === "playlist";
    $("#asciiToggle").checked = Boolean(settings.output.ascii_names);
    $("#duplicatePolicy").value = settings.duplicates.policy;
    $("#destinationInput").value = settings.output.directory || "";
    setMode(settings.mode, false);
    populateQualitySelects();
    updateFormatControls();
    renderProfileSelection();
    refreshStorageSelect();
    updateFinalPathPreview();
    updateSummary();
    updateDownloadButton();
  }
  function syncSettingsFromUI(markCustom = true) {
    if (!state.settings) return;
    const settings = state.settings;
    const mode = $("#modeControl .is-active")?.dataset.mode || "audio";
    const fmt = $("#audioFormat").value;
    const audioQuality = mode === "video" ? ($("#mp3Quality").value || "320k") : ($("#audioQuality").value || "320k");
    settings.mode = mode;
    settings.audio = {
      format: fmt,
      quality: ["mp3", "m4a"].includes(fmt) ? audioQuality : "320k",
      sample_rate: $("#sampleRate").value === "auto" ? "auto" : Number($("#sampleRate").value),
      channels: $("#channels").value === "auto" ? "auto" : Number($("#channels").value),
      cover: $("#coverToggle").checked,
      enrich: $("#enrichToggle").checked,
    };
    settings.video = {
      container: $("#videoContainer").value,
      max_height: Number($("#maxHeight").value),
      max_fps: $("#maxFps").value === "auto" ? "auto" : Number($("#maxFps").value),
      quality: Number($("#videoQuality").value),
      audio_bitrate: $("#videoAudioBitrate").value,
      keep_original: $("#keepOriginalToggle").checked,
      also_mp3: $("#alsoMp3Toggle").checked,
      allow_transcode: $("#allowTranscodeToggle").checked,
    };
    settings.output = {
      ...settings.output,
      directory: $("#destinationInput").value.trim(),
      organization: $("#playlistFolderToggle").checked ? "playlist" : $("#organization").value,
      ascii_names: $("#asciiToggle").checked,
    };
    settings.duplicates = { policy: $("#duplicatePolicy").value };
    if (markCustom) markCustomProfile();
    updateFinalPathPreview();
  }
  function setMode(mode, sync = true) {
    if (state.settings) state.settings.mode = mode;
    $$("#modeControl button").forEach((button) => button.classList.toggle("is-active", button.dataset.mode === mode));
    $("#audioOptions").hidden = mode !== "audio";
    $("#videoOptions").hidden = mode !== "video";
    if (sync) {
      syncSettingsFromUI();
      updateFormatControls();
      updateSummary();
      updateDownloadButton();
    }
  }
  function qualityOptionsFor(format) {
    if (format === "mp3") {
      const values = [["320k", "CBR 320 kbps"], ["256k", "CBR 256 kbps"], ["192k", "CBR 192 kbps"], ["128k", "CBR 128 kbps"]];
      for (let level = 0; level <= 9; level += 1) values.push([`vbr-${level}`, `VBR ${level}${level === 0 ? " (mejor)" : ""}`]);
      return values;
    }
    if (format === "m4a") return [["320k", "AAC 320 kbps"], ["256k", "AAC 256 kbps"], ["192k", "AAC 192 kbps"], ["128k", "AAC 128 kbps"]];
    return [];
  }
  function populateSelect(select, options, preferred) {
    if (!select) return preferred;
    const previous = preferred || select.value;
    select.replaceChildren();
    for (const [value, label] of options) {
      const option = make("option", "", label);
      option.value = value;
      select.appendChild(option);
    }
    const chosen = options.some(([value]) => value === previous) ? previous : options[0]?.[0] || "";
    select.value = chosen;
    return chosen;
  }
  function populateQualitySelects() {
    const fmt = $("#audioFormat").value;
    const quality = populateSelect($("#audioQuality"), qualityOptionsFor(fmt), state.settings.audio.quality);
    if (["mp3", "m4a"].includes(fmt)) state.settings.audio.quality = quality;
    const mp3Quality = populateSelect($("#mp3Quality"), qualityOptionsFor("mp3"), state.settings.audio.quality);
    if (!["mp3", "m4a"].includes(fmt)) state.settings.audio.quality = mp3Quality;
  }
  function updateFormatControls() {
    const mode = $("#modeControl .is-active")?.dataset.mode || "audio";
    const format = $("#audioFormat").value;
    const options = qualityOptionsFor(format);
    $("#qualityField").hidden = !options.length;
    const quality = populateSelect($("#audioQuality"), options, state.settings.audio.quality);
    if (options.length) state.settings.audio.quality = quality;
    const mp3Options = qualityOptionsFor("mp3");
    const mp3Quality = populateSelect($("#mp3Quality"), mp3Options, state.settings.audio.quality);
    if (!options.length && mode === "video") state.settings.audio.quality = mp3Quality;
    $("#mp3QualityField").hidden = !(mode === "video" && $("#alsoMp3Toggle").checked);
    $("#audioAdvanced").hidden = mode === "video" && !$("#alsoMp3Toggle").checked;
    $("#videoAdvanced").hidden = mode !== "video";
    const videoContainer = $("#videoContainer").value;
    $("#keepOriginalRow").hidden = videoContainer !== "avi";
    $("#allowTranscodeRow").hidden = videoContainer !== "mp4";
    $("#videoAudioBitrateField").hidden = videoContainer !== "avi";
    $("#sampleRateField").hidden = ["best", "opus"].includes(format);
    $("#channelsField").hidden = format === "best";
    const notes = {
      mp3: "MP3 CBR 320 kbps por compatibilidad. No recupera la calidad perdida de YouTube.",
      m4a: "AAC/M4A; la portada se incrusta cuando el contenedor lo permite.",
      opus: "OPUS 48 kHz. Muchos estéreos no lo leen; la portada puede no incrustarse.",
      flac: "FLAC no añade fidelidad a una fuente con pérdida; útil para archivo.",
      best: "Conserva el códec original de YouTube sin recodificar; puede no ser compatible con el auto.",
    };
    text($("#formatNote"), notes[format] || "");
    text($("#videoNote"), videoContainer === "avi"
      ? "AVI recodifica el video: tarda más y puede perder calidad. Es la opción más compatible con el estéreo."
      : "MP4 se copia sin recodificar si la fuente es H.264/AAC. Si no, falla salvo que autorices la recodificación.");
  }
  function setPlaylistFolder(checked) {
    if (checked) {
      if ($("#organization").value !== "playlist") state.previousOrganization = $("#organization").value;
      $("#organization").value = "playlist";
    } else if ($("#organization").value === "playlist") {
      $("#organization").value = state.previousOrganization || "flat";
    }
    updateFinalPathPreview();
    updateDownloadButton();
  }

  // --------------------------------------------------------------- storage

  function mountLabel(mount) {
    const name = mount.label || mount.mountpoint;
    const free = mount.free != null ? formatBytes(mount.free) : "";
    const type = mount.fat32 ? "FAT32" : (mount.fstype || "");
    return `${name} — ${free} libres${type ? ` · ${type}` : ""}`;
  }
  function refreshStorageSelect() {
    if (!state.env) return;
    const select = $("#storageSelect");
    const current = $("#destinationInput").value.trim();
    select.replaceChildren();
    const seen = new Set();
    for (const mount of state.env.mounts || []) {
      if (!mount.mountpoint || seen.has(mount.mountpoint)) continue;
      seen.add(mount.mountpoint);
      const option = make("option", "", mountLabel(mount));
      option.value = mount.mountpoint;
      select.appendChild(option);
    }
    const custom = make("option", "", "Otra carpeta…");
    custom.value = "__custom__";
    select.appendChild(custom);
    select.value = seen.has(current) ? current : "__custom__";
  }
  function updateDestinationSelect() {
    const path = $("#destinationInput").value.trim();
    const select = $("#storageSelect");
    const option = [...select.options].find((entry) => entry.value === path);
    select.value = option ? path : "__custom__";
  }
  function renderStorageInfo(info, error = null) {
    const label = $("#storageLabel");
    const free = $("#storageFree");
    const fill = $("#storageBarFill");
    const warning = $("#storageFatWarning");
    const destinationError = $("#destinationError");
    if (destinationError) destinationError.hidden = true;
    if (error) {
      text(label, "Destino no válido");
      label.title = error;
      text(free, "—");
      fill.style.width = "0%";
      fill.className = "danger";
      warning.hidden = true;
      if (destinationError) {
        text(destinationError, error);
        destinationError.hidden = false;
      }
      return;
    }
    if (!info) {
      text(label, "Comprobando…");
      text(free, "");
      fill.style.width = "0%";
      fill.className = "";
      warning.hidden = true;
      return;
    }
    const type = info.fat32 ? "FAT32" : (info.fstype || "disco");
    text(label, `${type}${info.exists === false ? " · se creará" : ""}`);
    label.title = info.path || "";
    text(free, info.free != null ? `${formatBytes(info.free)} libres de ${formatBytes(info.total)}` : "espacio desconocido");
    const percent = Math.max(0, Math.min(100, Number(info.percent_used) || 0));
    fill.style.width = `${percent}%`;
    fill.className = percent >= 90 ? "danger" : percent >= 75 ? "warn" : "";
    warning.hidden = !info.fat32;
  }
  function updateFinalPathPreview() {
    const node = $("#finalPathPreview");
    if (!node) return;
    const settings = state.settings;
    if (!settings) { text(node, "Ruta final: —"); return; }
    const base = state.destination.info?.path || $("#destinationInput").value.trim() || "—";
    let finalPath = base;
    if (settings.output.organization === "playlist" && state.playlist?.title) {
      finalPath = `${base.replace(/\/+$/, "")}/${sanitizeFolderName(state.playlist.title)}`;
    }
    node.replaceChildren();
    node.appendChild(make("span", "", "Ruta final: "));
    node.appendChild(make("strong", "", finalPath));
    $("#playlistFolderToggle").disabled = !state.playlist?.title || activeJob();
  }
  async function checkDestination(showToastOnError = false) {
    const path = $("#destinationInput").value.trim();
    state.destination.path = path;
    if (!path) {
      state.destination.valid = false;
      state.destination.info = null;
      renderStorageInfo(null, "Indica una carpeta de destino.");
      updateDownloadButton();
      return;
    }
    const seq = ++state.destinationSeq;
    renderStorageInfo(null);
    try {
      const data = await api("/api/storage/check", { method: "POST", body: { path } });
      if (seq !== state.destinationSeq) return;
      state.destination = { path, valid: Boolean(data.storage && data.storage.writable), info: data.storage };
      renderStorageInfo(data.storage);
      updateDestinationSelect();
      updateFinalPathPreview();
    } catch (error) {
      if (seq !== state.destinationSeq) return;
      state.destination = { path, valid: false, info: null };
      renderStorageInfo(null, error.message);
      if (showToastOnError) toast(error.message, "error", "Destino no válido");
    }
    updateDownloadButton();
  }
  function scheduleDestinationCheck() {
    window.clearTimeout(state.destinationTimer);
    state.destinationTimer = window.setTimeout(() => {
      syncSettingsFromUI(false);
      checkDestination();
      updateSummary();
    }, 320);
  }
  async function refreshStorage(showToast = true) {
    try {
      const data = await api("/api/storage");
      if (state.env) {
        state.env.mounts = data.mounts;
        state.env.allowed_roots = data.roots;
      }
      refreshStorageSelect();
      await checkDestination();
      if (showToast) toast("Unidades y espacio actualizados.", "success");
    } catch (error) {
      if (showToast) toast(error.message, "error", "No se pudo actualizar");
    }
  }

  // ----------------------------------------------------------- folder browser

  function openBrowser() {
    const dialog = $("#browserDialog");
    if (!dialog.open) dialog.showModal();
    loadBrowse($("#destinationInput").value.trim() || state.env?.home || "/tmp");
  }
  async function loadBrowse(path) {
    const dialog = $("#browserDialog");
    if (!dialog.open) dialog.showModal();
    $("#browseLoading").hidden = false;
    $("#browseError").hidden = true;
    $("#browseError").textContent = "";
    $("#browseList").replaceChildren();
    $("#browseSelectBtn").disabled = true;
    try {
      const data = await api("/api/storage/browse", { method: "POST", body: { path } });
      state.browse = { ...state.browse, path: data.path, parent: data.parent, data, roots: data.roots || [] };
      text($("#browsePath"), data.path);
      renderBreadcrumbs(data.path, data.roots || []);
      renderBrowseQuick(data.roots || []);
      renderBrowseEntries(data.entries || []);
      renderBrowseStorage(data.storage);
      $("#browseSelectBtn").disabled = false;
      $("#browseUpBtn").disabled = !data.parent;
    } catch (error) {
      $("#browseLoading").hidden = true;
      $("#browseError").hidden = false;
      $("#browseError").textContent = error.message;
      return;
    }
    $("#browseLoading").hidden = true;
  }
  function renderBreadcrumbs(path, roots = []) {
    const nav = $("#breadcrumbs");
    nav.replaceChildren();
    let rootPath = state.env?.home || "/";
    let rootLabel = "Inicio";
    for (const root of roots) {
      if (path === root.path || path.startsWith(root.path.replace(/\/$/, "") + "/")) {
        if (!rootPath || root.path.length > rootPath.length || rootPath === (state.env?.home || "/")) {
          rootPath = root.path;
          rootLabel = root.label;
        }
      }
    }
    const rootButton = make("button", "crumb", rootLabel);
    rootButton.type = "button";
    rootButton.title = rootPath;
    rootButton.addEventListener("click", () => loadBrowse(rootPath));
    nav.appendChild(rootButton);
    if (rootPath === path) return;
    const suffix = path.slice(rootPath.replace(/\/$/, "").length).split("/").filter(Boolean);
    let accumulated = rootPath.replace(/\/$/, "");
    for (const part of suffix) {
      accumulated += `/${part}`;
      const target = accumulated;
      nav.appendChild(make("span", "crumb", "›"));
      const button = make("button", "crumb", part);
      button.type = "button";
      button.addEventListener("click", () => loadBrowse(target));
      nav.appendChild(button);
    }
  }
  function renderBrowseQuick(roots) {
    const container = $("#browseQuick");
    container.replaceChildren();
    const seen = new Set();
    const candidates = [];
    if (state.env?.home) {
      candidates.push({ label: "Inicio", path: state.env.home });
      for (const name of ["Documentos", "Descargas", "Música", "Music", "Downloads", "Documents"]) {
        candidates.push({ label: name, path: `${state.env.home}/${name}` });
      }
    }
    for (const mount of state.env?.mounts || []) {
      candidates.push({ label: mount.label || mount.mountpoint, path: mount.mountpoint });
    }
    for (const root of roots) candidates.push(root);
    for (const item of candidates) {
      if (!item.path || seen.has(item.path)) continue;
      seen.add(item.path);
      const button = make("button", "browser-quick-button", item.label);
      button.type = "button";
      button.title = item.path;
      button.addEventListener("click", () => loadBrowse(item.path));
      container.appendChild(button);
    }
  }
  function renderBrowseEntries(entries) {
    const list = $("#browseList");
    list.replaceChildren();
    if (!entries.length) {
      list.appendChild(make("li", "browser-empty", "No hay subcarpetas en esta ubicación."));
      return;
    }
    for (const entry of entries) {
      const button = make("button", "browser-entry");
      button.type = "button";
      button.appendChild(icon("folder"));
      button.appendChild(make("span", "", entry.name));
      if (!entry.writable) button.appendChild(make("small", "", "solo lectura"));
      button.addEventListener("click", () => loadBrowse(entry.path));
      const li = make("li");
      li.appendChild(button);
      list.appendChild(li);
    }
  }
  function renderBrowseStorage(info) {
    text($("#browseStorage"), info && info.free != null ? `${formatBytes(info.free)} libres · ${info.fat32 ? "FAT32" : (info.fstype || "")}` : "");
  }
  async function createFolderInBrowser() {
    if (!state.browse.path) return;
    const name = $("#newFolderName").value.trim();
    if (!name) { toast("Escribe un nombre para la nueva carpeta.", "warning"); return; }
    try {
      const data = await api("/api/storage/create", { method: "POST", body: { parent: state.browse.path, name } });
      $("#newFolderName").value = "";
      toast(`Carpeta creada: ${data.path}`, "success");
      await loadBrowse(data.path);
    } catch (error) {
      toast(error.message, "error", "No se pudo crear la carpeta");
    }
  }

  // ---------------------------------------------------------------- engine

  function renderEngine() {
    const button = $("#engineStatus");
    const label = $("#engineStatusLabel");
    const deps = state.health?.dependencies;
    if (!deps) {
      state.engineReady = false;
      button.className = "engine-pill bad";
      text(label, "Motor no disponible");
      button.title = "No se pudo consultar el estado del motor.";
      updateDownloadButton();
      return;
    }
    const required = ["yt_dlp", "ffmpeg", "ffprobe"];
    state.engineReady = required.every((key) => deps[key]?.available);
    const missing = required.filter((key) => !deps[key]?.available);
    const deno = deps.deno?.available;
    const compact = window.matchMedia("(max-width: 560px)").matches;
    button.className = `engine-pill ${missing.length ? "bad" : deno ? "ok" : "warn"}`;
    text(label, missing.length ? (compact ? "Faltan apps" : "Faltan dependencias") : deno ? (compact ? "Motor OK" : "Motor operativo") : (compact ? "Sin Deno" : "Motor operativo · sin Deno"));
    const lines = [];
    for (const key of ["yt_dlp", "ffmpeg", "ffprobe", "deno", "node", "mutagen"]) {
      const dep = deps[key];
      if (dep) lines.push(`${dep.name}: ${dep.available ? (dep.version || "disponible") : "no disponible"}`);
    }
    button.title = lines.join("\n");
    updateDownloadButton();
  }
  async function openDiagnostics() {
    const dialog = $("#diagnosticsDialog");
    if (!dialog.open) dialog.showModal();
    await refreshDiagnostics();
  }
  async function refreshDiagnostics() {
    try {
      const [health, env] = await Promise.all([
        api("/api/health?refresh=1"),
        api("/api/env"),
      ]);
      state.health = health;
      state.env = env;
      renderEngine();
    } catch (error) {
      toast(error.message, "warning", "Diagnóstico incompleto");
    }
    renderDiagnostics();
  }
  function renderDiagnostics() {
    const health = state.health;
    const env = state.env;
    const content = $("#diagnosticsContent");
    content.replaceChildren();
    const status = $("#diagnosticsStatus");
    const deps = health?.dependencies || {};
    const required = ["yt_dlp", "ffmpeg", "ffprobe"];
    const missing = required.filter((key) => !deps[key]?.available);
    const hasDeno = Boolean(deps.deno?.available);
    status.className = `diagnostics-status ${missing.length ? "bad" : hasDeno ? "ok" : "warn"}`;
    text(status, missing.length
      ? `Faltan dependencias obligatorias: ${missing.map((key) => deps[key]?.name || key).join(", ")}`
      : hasDeno ? "Motor operativo. Dependencias obligatorias y Deno disponibles." : "Motor operativo para descargas básicas. Deno no está instalado.");
    const section = (title) => {
      const wrap = make("div", "diag-section");
      wrap.appendChild(make("h3", "", title));
      content.appendChild(wrap);
      return wrap;
    };
    const row = (parent, name, value) => {
      const line = make("div", "diag-row");
      line.appendChild(make("span", "", name));
      line.appendChild(make("span", "", value == null || value === "" ? "—" : value));
      parent.appendChild(line);
    };
    const system = section("Sistema");
    row(system, "YTMusic Web", APP_VERSION || "—");
    row(system, "Python", health?.diagnostics?.python || env?.python || "—");
    row(system, "Plataforma", health?.diagnostics?.platform || "—");
    row(system, "Arquitectura", health?.diagnostics?.architecture || "—");
    row(system, "Tiempo activo", health ? formatEta(health.uptime_seconds) : "—");
    const depsSection = section("Dependencias");
    for (const key of ["yt_dlp", "ffmpeg", "ffprobe", "deno", "node", "bun", "quickjs", "mutagen", "xdg_open"]) {
      const dep = deps[key];
      if (!dep) continue;
      row(depsSection, dep.name, dep.available ? (dep.version || "disponible") : "no disponible");
    }
    const warnings = health?.diagnostics?.warnings || [];
    const warnSection = section("Advertencias");
    if (!warnings.length) {
      warnSection.appendChild(make("p", "field-note", "No hay advertencias generales del motor."));
    } else {
      for (const warning of warnings) warnSection.appendChild(make("p", "diag-warning", warning));
    }
    const paths = section("Rutas y límites");
    row(paths, "Configuración", env?.paths?.config || "—");
    row(paths, "Datos", env?.paths?.data || "—");
    row(paths, "Caché", env?.paths?.cache || "—");
    row(paths, "Máx. canciones", env?.limits?.max_items ?? "—");
    row(paths, "Cuerpo JSON", env?.limits?.max_body_bytes ? `${env.limits.max_body_bytes} B` : "—");
    text($("#diagnosticsRecommendation"), missing.length
      ? "Instala yt-dlp, FFmpeg y FFprobe en PATH y reinicia el servidor. No se instala nada automáticamente."
      : hasDeno
        ? "Deno está disponible. Mantén yt-dlp actualizado; la compatibilidad de formatos puede cambiar."
        : "Deno es opcional pero recomendado por yt-dlp para resolver retos de YouTube. En Fedora consulta docs/DENO.md y añade ~/.deno/bin a PATH; no se instala automáticamente.");
  }
  function diagnosticsText() {
    const health = state.health;
    const env = state.env;
    const deps = health?.dependencies || {};
    const lines = [
      `YTMusic Web ${APP_VERSION}`,
      `Python: ${health?.diagnostics?.python || env?.python || "—"}`,
      `Plataforma: ${health?.diagnostics?.platform || "—"}`,
    ];
    for (const [key, dep] of Object.entries(deps)) {
      lines.push(`${dep.name || key}: ${dep.available ? (dep.version || "disponible") : "no disponible"}${dep.path ? ` (${dep.path})` : ""}`);
    }
    for (const warning of health?.diagnostics?.warnings || []) lines.push(`ADVERTENCIA: ${warning}`);
    return lines.join("\n");
  }

  // -------------------------------------------------------------- inspection

  function setInspecting(active) {
    state.inspecting = active;
    $("#inspectBtn").disabled = active;
    $("#cancelInspectBtn").hidden = !active;
    $("#cancelInspectBtn").disabled = false;
    $("#inspectStatus").hidden = !active;
    if (active) {
      text($("#inspectStatusText"), "Analizando la URL de YouTube…");
      $("#playlistSkeleton").hidden = false;
      $("#playlistEmpty").hidden = true;
      $("#inspectError").hidden = true;
      $("#trackList").hidden = true;
      $("#playlistToolbar").hidden = true;
      $("#filterEmpty").hidden = true;
      $("#resultStrip").hidden = true;
      $("#playlistMeta").hidden = true;
      $("#playlistWarnings").hidden = true;
      text($("#playlistTitle"), "Analizando…");
      text($("#playlistSubtitle"), "Obteniendo la lista de videos. Espera un momento.");
    } else {
      $("#playlistSkeleton").hidden = true;
    }
    updateDownloadButton();
  }
  function stopInspectionTimer() {
    if (state.inspectTimer) { window.clearTimeout(state.inspectTimer); state.inspectTimer = null; }
  }
  async function analyzeUrl(event) {
    if (event) event.preventDefault();
    if (state.inspecting) return;
    if (activeJob()) {
      toast("Espera a que termine el trabajo activo antes de analizar otra lista.", "warning");
      return;
    }
    const url = $("#urlInput").value.trim();
    if (!url) { toast("Pega una URL de YouTube para analizarla.", "warning"); $("#urlInput").focus(); return; }
    try {
      const parsed = new URL(url);
      if (!["http:", "https:"].includes(parsed.protocol)) throw new Error();
    } catch (error) {
      toast("La URL no tiene un formato válido. Debe empezar por https://", "error");
      $("#urlInput").focus();
      return;
    }
    if (state.jobId) clearJobView();
    stopInspectionTimer();
    state.inspectId = null;
    state.items = [];
    state.selected.clear();
    state.rowById.clear();
    state.playlist = null;
    state.inspectionWarnings = [];
    state.focusedKey = null;
    $("#trackList").replaceChildren();
    $("#playlistWarnings").replaceChildren();
    $("#playlistWarnings").hidden = true;
    $("#playlistMeta").hidden = true;
    $("#inspectError").hidden = true;
    $("#filterEmpty").hidden = true;
    $("#playlistToolbar").hidden = true;
    $("#resultStrip").hidden = true;
    setInspecting(true);
    try {
      const data = await api("/api/inspect", { method: "POST", body: { url } });
      state.inspectId = data.inspection_id;
      text($("#inspectStatusText"), "Leyendo la lista de videos…");
      pollInspection();
    } catch (error) {
      handleInspectionError(error.message);
    }
  }
  async function pollInspection() {
    if (!state.inspectId) return;
    const id = state.inspectId;
    try {
      const data = await api(`/api/inspect/${id}`);
      if (state.inspectId !== id) return;
      if (data.status === "running") { state.inspectTimer = window.setTimeout(pollInspection, 700); return; }
      if (data.status === "completed") { finishInspection(data.result, data.warnings || []); return; }
      if (data.status === "cancelled") { setInspecting(false); handleInspectionError("Análisis cancelado."); return; }
      handleInspectionError((data.error && data.error.message) || "No se pudo analizar la lista.");
    } catch (error) {
      if (state.inspectId === id) handleInspectionError(error.message);
    }
  }
  async function cancelInspection() {
    if (!state.inspectId) return;
    try {
      text($("#inspectStatusText"), "Cancelando análisis…");
      $("#cancelInspectBtn").disabled = true;
      await api(`/api/inspect/${state.inspectId}/cancel`, { method: "POST", body: {} });
    } catch (error) { toast(error.message, "warning"); }
  }
  function handleInspectionError(message) {
    stopInspectionTimer();
    state.inspectId = null;
    state.items = [];
    state.selected.clear();
    state.rowById.clear();
    setInspecting(false);
    $("#playlistEmpty").hidden = true;
    $("#inspectError").hidden = false;
    text($("#inspectErrorMessage"), message);
    text($("#playlistTitle"), "Sin resultados");
    text($("#playlistSubtitle"), "Revisa la URL e inténtalo de nuevo.");
    $("#playlistMeta").hidden = true;
    $("#playlistWarnings").hidden = true;
    $("#playlistToolbar").hidden = true;
    updateSummary();
    updateDownloadButton();
  }
  function finishInspection(result, warnings) {
    stopInspectionTimer();
    state.inspectId = null;
    setInspecting(false);
    if (!result) { handleInspectionError("El análisis terminó sin datos."); return; }
    state.playlist = result.playlist || { title: "Playlist", count: 0, known_duration: 0 };
    state.inspectionWarnings = [...new Set([...warnings, ...(result.warnings || [])].map(friendlyWarning).filter(Boolean))];
    state.items = (result.entries || []).map((item, index) => ({
      ...item,
      key: item.video_id ? `${item.video_id}:${index}` : `u:${index}`,
      index,
      jobItem: null,
      previousJobItem: null,
    }));
    state.selected = new Set(state.items.filter((item) => item.available).map((item) => item.key));
    state.filter = "";
    state.statusFilter = "all";
    $("#searchInput").value = "";
    $("#statusFilter").value = "all";
    state.focusedKey = null;
    renderPlaylist();
    updateSummary();
    updateDownloadButton();
    updateFinalPathPreview();
    if (!state.items.length) {
      $("#playlistEmpty").hidden = false;
      text($("#playlistEmpty h3"), "La lista está vacía");
      text($("#playlistEmpty p"), "No se encontraron videos disponibles en esta URL.");
      $("#trackList").hidden = true;
    }
    $("#playlistScroll").scrollTop = 0;
  }

  // --------------------------------------------------------------- playlist

  function updatePlaylistMeta() {
    const meta = $("#playlistMeta");
    if (!state.playlist || !state.items.length) { meta.hidden = true; return; }
    const durations = itemDurationSummary(state.items);
    const pieces = [`${state.items.length} ${state.items.length === 1 ? "canción" : "canciones"}`];
    if (durations.known > 0) pieces.push(formatDurationLong(durations.known));
    if (durations.unknown) pieces.push(`${durations.unknown} sin duración`);
    const unavailable = state.items.filter((item) => !item.available).length;
    if (unavailable) pieces.push(`${unavailable} no disponibles`);
    if (state.playlist.truncated) pieces.push("lista limitada");
    text(meta, pieces.join(" · "));
    meta.hidden = false;
    const subtitle = [];
    if (state.playlist.uploader) subtitle.push(state.playlist.uploader);
    if (state.playlist.returned_count && state.playlist.count && state.playlist.returned_count < state.playlist.count) subtitle.push(`${state.playlist.returned_count} de ${state.playlist.count}`);
    text($("#playlistSubtitle"), subtitle.join(" · ") || "Lista de YouTube");
  }
  function renderWarnings() {
    const container = $("#playlistWarnings");
    const messages = new Set();
    for (const warning of state.inspectionWarnings) {
      const friendly = friendlyWarning(warning);
      if (friendly) messages.add(friendly);
    }
    if (state.job) {
      if (!state.health?.dependencies?.deno?.available) {
        messages.add(DENO_WARNING);
      }
      for (const item of state.job.items || []) {
        for (const raw of item.warnings || []) {
          const friendly = friendlyWarning(raw);
          if (friendly) messages.add(friendly);
        }
      }
    }
    container.replaceChildren();
    if (!messages.size) { container.hidden = true; return; }
    const values = [...messages];
    for (const message of values.slice(0, 3)) {
      const chip = make("span", "warning-chip");
      chip.appendChild(icon("alert"));
      chip.appendChild(make("span", "", message));
      chip.title = message;
      container.appendChild(chip);
    }
    if (values.length > 3) {
      const more = make("span", "warning-chip", `+${values.length - 3} avisos`);
      more.title = values.slice(3).join("\n");
      container.appendChild(more);
    }
    container.hidden = false;
  }
  function resetRowClasses(row) {
    for (const name of ["is-selected", "is-unavailable", "is-unselected", "is-active", "is-completed", "is-failed", "is-skipped", "is-cancelled", "is-warning", "is-previous", "is-pending", "is-inspecting", "is-downloading", "is-converting", "is-enriching", "is-tagging", "is-validating", "is-saving", "is-job-locked"]) {
      row.classList.remove(name);
    }
  }
  function updateRowSelection(item) {
    const row = state.rowById.get(item.key);
    if (!row) return;
    const selected = state.selected.has(item.key);
    row.classList.toggle("is-selected", selected);
    row.setAttribute("aria-selected", selected ? "true" : "false");
    row.classList.toggle("is-job-locked", hasJob());
  }
  function createTrackRow(item) {
    const row = TRACK_TEMPLATE.content.firstElementChild.cloneNode(true);
    row.dataset.key = item.key;
    row.dataset.search = normalizeSearch(`${item.title} ${item.artist} ${item.channel}`);
    row.dataset.index = String(item.index);
    row.querySelector(".track-pos").textContent = String(item.index + 1).padStart(2, "0");
    const image = row.querySelector("img");
    if (item.thumbnail) {
      image.src = item.thumbnail;
      image.alt = "";
      image.addEventListener("error", () => { image.hidden = true; }, { once: true });
    } else {
      image.hidden = true;
    }
    row.querySelector(".thumb-duration").textContent = formatDuration(item.duration);
    row.querySelector(".track-title").textContent = item.title || "Sin título";
    const subtitle = [];
    if (item.artist) subtitle.push(item.artist);
    if (item.channel && item.channel !== item.artist) subtitle.push(item.channel);
    row.querySelector(".track-subtitle").textContent = subtitle.join(" · ") || "Canal desconocido";
    row.querySelector(".track-duration").textContent = formatDuration(item.duration);
    row.tabIndex = -1;
    if (!item.available) row.setAttribute("aria-disabled", "true");
    const checkbox = row.querySelector(".checkbox-box");
    if (checkbox) checkbox.title = item.available ? "Alternar selección" : "No disponible";
    return row;
  }
  function renderPlaylist() {
    const playlist = state.playlist;
    if (!playlist || !state.items.length) {
      text($("#playlistTitle"), playlist?.title || "Sin analizar");
      $("#playlistMeta").hidden = true;
      $("#playlistToolbar").hidden = true;
      $("#trackList").hidden = true;
      $("#playlistEmpty").hidden = false;
      return;
    }
    text($("#playlistTitle"), playlist.title || "Playlist");
    updatePlaylistMeta();
    $("#playlistEmpty").hidden = true;
    $("#playlistToolbar").hidden = false;
    $("#trackList").hidden = false;
    $("#inspectError").hidden = true;
    const list = $("#trackList");
    list.replaceChildren();
    state.rowById.clear();
    const fragment = document.createDocumentFragment();
    const ordered = sortedItems();
    let firstAvailable = null;
    for (const item of ordered) {
      const row = createTrackRow(item);
      if (item.available && !firstAvailable) firstAvailable = row;
      fragment.appendChild(row);
      state.rowById.set(item.key, row);
    }
    list.appendChild(fragment);
    if (firstAvailable) firstAvailable.tabIndex = 0;
    refreshAllRows();
    updateSelectionControls();
    applyView();
    renderWarnings();
  }
  function sortedItems() {
    const items = state.items.slice();
    switch (state.sort) {
      case "title": return items.sort((a, b) => String(a.title).localeCompare(String(b.title), "es", { sensitivity: "base" }));
      case "artist": return items.sort((a, b) => String(a.artist || a.channel || "").localeCompare(String(b.artist || b.channel || ""), "es", { sensitivity: "base" }) || a.index - b.index);
      case "duration": return items.sort((a, b) => (a.duration == null ? Number.MAX_SAFE_INTEGER : a.duration) - (b.duration == null ? Number.MAX_SAFE_INTEGER : b.duration) || a.index - b.index);
      case "status": return items.sort((a, b) => {
        const av = itemJobView(a); const bv = itemJobView(b);
        const ag = av ? statusMeta(av.status).group : "unselected";
        const bg = bv ? statusMeta(bv.status).group : "unselected";
        return (GROUP_ORDER[ag] ?? 9) - (GROUP_ORDER[bg] ?? 9) || a.index - b.index;
      });
      default: return items.sort((a, b) => a.index - b.index);
    }
  }
  function reorderRows() {
    const list = $("#trackList");
    if (!list || !state.rowById.size) return;
    const scrollTop = $("#playlistScroll").scrollTop;
    const focused = document.activeElement?.closest?.(".track-row")?.dataset.key;
    const fragment = document.createDocumentFragment();
    for (const item of sortedItems()) {
      const row = state.rowById.get(item.key);
      if (row) fragment.appendChild(row);
    }
    list.appendChild(fragment);
    $("#playlistScroll").scrollTop = scrollTop;
    if (focused) state.rowById.get(focused)?.focus({ preventScroll: true });
  }
  function refreshAllRows() {
    for (const item of state.items) updateRowStatus(item);
    updateSelectionUI();
  }
  function updateSelectionUI() {
    for (const item of state.items) updateRowSelection(item);
    updateSelectionControls();
  }
  function updateSelectionControls() {
    const locked = hasJob();
    for (const button of $$("#playlistToolbar [data-select], #selectVisibleBtn")) button.disabled = locked;
  }
  function updateRowStatus(item) {
    const row = state.rowById.get(item.key);
    if (!row) return;
    resetRowClasses(row);
    const currentJobItem = item.jobItem;
    const viewItem = currentJobItem || (state.job ? item.previousJobItem : null);
    const previous = !currentJobItem && Boolean(item.previousJobItem) && Boolean(state.job);
    if (!state.job) {
      row.classList.toggle("is-unavailable", !item.available);
      if (!item.available) {
        setRowStatus(row, "alert", "No disponible", item.availability || "", null);
      } else {
        const estimate = state.settings ? estimateItemBytes(item, state.settings) : null;
        setRowStatus(row, "check", "Disponible", estimate ? `≈ ${formatBytes(estimate)}` : "", null);
      }
      row.title = `${item.title}${item.artist ? `\n${item.artist}` : ""}${item.available ? "" : "\nNo disponible"}`;
      row.dataset.sig = `idle:${item.available}`;
      return;
    }
    if (!viewItem) {
      row.classList.add("is-unselected", "is-job-locked");
      setRowStatus(row, "x", "No seleccionada", "", 0);
      row.title = `${item.title}\nNo forma parte del trabajo actual.`;
      row.dataset.sig = "unselected";
      return;
    }
    const status = viewItem.status;
    const meta = statusMeta(status);
    const progress = viewItem.progress || {};
    const percent = progress.percent == null ? null : Math.max(0, Math.min(100, Number(progress.percent)));
    row.classList.add(`is-${status}`, "is-job-locked");
    if (previous) row.classList.add("is-previous");
    if (status === "completed") row.classList.add("is-completed");
    if (status === "failed") row.classList.add("is-failed");
    if (status === "skipped") row.classList.add("is-skipped");
    if (status === "cancelled") row.classList.add("is-cancelled");
    if (currentJobItem && state.job?.progress?.current_item_id === currentJobItem.item_id) row.classList.add("is-active");
    const specific = itemWarningsSpecific(viewItem);
    if (specific.length && status === "completed") row.classList.add("is-warning");
    let secondary = "";
    if (status === "completed") {
      const kind = describeOutputs(viewItem.outputs || []);
      const size = (viewItem.outputs || []).reduce((sum, output) => sum + (Number(output.size) || 0), 0);
      secondary = [kind || "Archivo", size ? formatBytes(size) : ""].filter(Boolean).join(" · ");
    } else if (status === "failed") {
      const code = viewItem.error?.code;
      secondary = code === "UNAVAILABLE"
        ? "Video no disponible"
        : String(viewItem.error?.message || viewItem.message || "Error").slice(0, 42);
    } else if (status === "skipped") {
      secondary = String(viewItem.message || "Ya existe").slice(0, 42);
    } else if (status === "cancelled") {
      secondary = "Cancelada";
    } else if (status === "pending") {
      secondary = "En cola";
    } else {
      const pieces = [];
      if (percent != null) pieces.push(`${Math.round(percent)}%`);
      if (status === "downloading" && progress.speed) pieces.push(formatSpeed(progress.speed));
      if (!pieces.length) pieces.push(STAGE_LABELS[progress.stage] || "Procesando");
      secondary = pieces.join(" · ");
    }
    if (previous) secondary = secondary ? `${secondary} · anterior` : "Trabajo anterior";
    setRowStatus(row, meta.icon, meta.label, secondary, percent, status === "completed" || status === "skipped" ? 100 : percent);
    const statusSub = row.querySelector(".track-status-sub");
    statusSub.title = [secondary, ...specific].filter(Boolean).join("\n");
    row.title = [
      item.title,
      item.artist || item.channel || "",
      meta.label + (secondary ? ` · ${secondary}` : ""),
      viewItem.error?.detail || "",
      ...specific,
    ].filter(Boolean).join("\n");
    row.dataset.sig = [status, percent, secondary, previous, specific.join("|")].join("|");
  }
  function setRowStatus(row, iconName, label, secondary, percent, barPercent = percent) {
    const main = row.querySelector(".track-status-main");
    const sub = row.querySelector(".track-status-sub");
    if (!label) {
      main.replaceChildren();
      main.dataset.label = "";
    } else if (main.dataset.label !== label) {
      main.replaceChildren(icon(iconName || "info"), make("span", "", label));
      main.dataset.label = label;
    }
    text(sub, secondary || "");
    const bar = row.querySelector(".row-progress span");
    if (bar) {
      if (barPercent == null) bar.style.width = "0%";
      else bar.style.width = `${Math.max(0, Math.min(100, barPercent))}%`;
    }
  }

  function applyView({ reorder = false } = {}) {
    const filter = state.filter;
    let visible = 0;
    for (const item of state.items) {
      const row = state.rowById.get(item.key);
      if (!row) continue;
      const searchMatch = !filter || row.dataset.search.includes(filter);
      const statusMatch = !state.job || state.statusFilter === "all" || itemGroup(item) === state.statusFilter;
      const matches = searchMatch && statusMatch;
      row.classList.toggle("is-filtered", !matches);
      if (matches) visible += 1;
    }
    text($("#filterCount"), state.items.length ? `${visible} de ${state.items.length}` : "");
    $("#filterEmpty").hidden = !(state.items.length > 0 && visible === 0 && (filter || state.statusFilter !== "all"));
    $("#trackList").hidden = state.items.length === 0;
    if (reorder) reorderRows();
  }
  function visibleRows() {
    return state.items.map((item) => state.rowById.get(item.key)).filter((row) => row && !row.classList.contains("is-filtered"));
  }
  function focusRow(row) {
    if (!row) return;
    for (const entry of state.rowById.values()) entry.tabIndex = -1;
    row.tabIndex = 0;
    row.focus();
    state.focusedKey = row.dataset.key;
  }
  function moveFocus(currentRow, direction) {
    const rows = visibleRows();
    if (!rows.length) return;
    const index = rows.indexOf(currentRow);
    focusRow(rows[Math.max(0, Math.min(rows.length - 1, index + direction))]);
  }
  function handleTrackKeydown(event) {
    const row = event.target.closest(".track-row");
    if (!row) return;
    if (event.key === " " || event.key === "Enter") {
      event.preventDefault();
      if (!row.classList.contains("is-job-locked")) toggleItem(row.dataset.key);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      moveFocus(row, event.key === "ArrowDown" ? 1 : -1);
      return;
    }
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      const rows = visibleRows();
      focusRow(event.key === "Home" ? rows[0] : rows[rows.length - 1]);
    }
  }
  function toggleItem(key) {
    if (hasJob()) return;
    const item = state.items.find((entry) => entry.key === key);
    if (!item || !item.available) return;
    if (state.selected.has(key)) state.selected.delete(key);
    else state.selected.add(key);
    updateRowSelection(item);
    updateSummary();
  }
  function setSelection(mode) {
    if (hasJob()) return;
    const available = state.items.filter((item) => item.available);
    if (mode === "all") state.selected = new Set(available.map((item) => item.key));
    else if (mode === "none") state.selected.clear();
    else if (mode === "invert") {
      const next = new Set();
      for (const item of available) if (!state.selected.has(item.key)) next.add(item.key);
      state.selected = next;
    }
    updateSelectionUI();
    updateSummary();
  }
  function selectVisible() {
    if (hasJob()) return;
    let count = 0;
    for (const item of state.items) {
      if (!item.available) continue;
      const row = state.rowById.get(item.key);
      if (row && !row.classList.contains("is-filtered")) { state.selected.add(item.key); count += 1; }
    }
    updateSelectionUI();
    updateSummary();
    if (count) toast(`${count} canción(es) visibles seleccionadas.`, "success");
  }

  // ---------------------------------------------------------------- summary

  function updateSummary() {
    if (!state.settings) return;
    const estimate = estimateSelected();
    const durations = itemDurationSummary(estimate.items);
    const format = state.settings.mode === "audio"
      ? `${state.settings.audio.format === "mp3" ? "MP3" : state.settings.audio.format.toUpperCase()}${["mp3", "m4a"].includes(state.settings.audio.format) ? ` · ${state.settings.audio.quality}` : ""}`
      : `${state.settings.video.container.toUpperCase()} · ${state.settings.video.max_height}p${state.settings.video.also_mp3 ? " + MP3" : ""}`;
    const countText = `${state.selected.size} ${state.selected.size === 1 ? "seleccionada" : "seleccionadas"}${durations.known ? ` · ${formatDurationLong(durations.known)}` : ""}`;
    text($("#downloadEstimate"), countText);
    text($("#downloadDetails"), format);
    text($("#downloadSize"), estimate.bytes ? `≈ ${formatBytes(estimate.bytes)}` : "—");
    updateDownloadButton();
  }
  function updateDownloadButton() {
    const button = $("#downloadBtn");
    if (!button || !state.settings) return;
    const count = state.selected.size;
    const estimate = estimateSelected();
    const jobRunning = state.jobId && (!state.job || activeJob() || state.job.status === "queued" || state.job.status === "cancelling");
    const jobDone = state.jobId && terminalJob();
    let hint = "";
    let disabled = false;
    if (!state.engineReady) { hint = "Faltan dependencias obligatorias del motor."; disabled = true; }
    else if (jobRunning) { hint = "Espera a que termine el trabajo actual."; disabled = true; }
    else if (jobDone) { hint = "Consulta el resumen o inicia una nueva descarga."; disabled = true; }
    else if (!state.items.length) { hint = "Analiza una playlist para comenzar."; disabled = true; }
    else if (!count) { hint = "Selecciona al menos una canción."; disabled = true; }
    else if (!state.destination.valid) { hint = "Revisa la carpeta de destino."; disabled = true; }
    else if (state.destination.info?.free != null && estimate.bytes > state.destination.info.free) { hint = "El espacio libre parece insuficiente."; disabled = true; }
    else if (state.settings.duplicates.policy === "replace") { hint = "Se pedirá confirmación antes de reemplazar archivos."; }
    else { hint = `${state.settings.profile === "custom" ? "Personalizado" : (profileById(state.settings.profile)?.name || "Perfil")} · ${state.settings.mode === "audio" ? "Audio" : "Video"}`; }
    button.disabled = disabled;
    if (jobRunning) text($("#downloadBtnLabel"), "Trabajo en curso");
    else if (jobDone) text($("#downloadBtnLabel"), "Trabajo finalizado");
    else text($("#downloadBtnLabel"), count ? `Descargar ${count} ${count === 1 ? "canción" : "canciones"}` : "Descargar");
    text($("#downloadHint"), hint);
  }

  // -------------------------------------------------------------------- job

  function startJob(jobId, { previous = null } = {}) {
    stopJobPolling();
    state.previousJobItems = previous instanceof Map ? previous : new Map();
    state.job = null;
    state.jobId = jobId;
    state.lastJobStatus = null;
    state.jobWarnings = [];
    state.logs = [];
    state.logCursor = 0;
    state.logLevel = "ALL";
    state.logOpen = false;
    localStorage.setItem("ytmw.lastJob", jobId);
    $("#logList").replaceChildren();
    $("#logEmpty").hidden = false;
    $("#logPanel").hidden = true;
    $("#activityLogsBtn").setAttribute("aria-expanded", "false");
    $("#resultStrip").hidden = true;
    $("#activityDock").hidden = false;
    $("#activityTitle").textContent = "En cola";
    $("#activityPercent").textContent = "0%";
    $("#activityProgressBar").style.width = "0%";
    $("#activityCounts").textContent = "Preparando…";
    $("#activityCurrent").textContent = state.playlist?.title || "";
    $("#activitySpeed").textContent = "—";
    $("#activityEta").textContent = "—";
    $("#activityElapsed").textContent = "0:00";
    $("#cancelJobBtn").hidden = false;
    $("#activitySummaryBtn").hidden = true;
    state.statusFilter = "all";
    $("#statusFilterWrap").hidden = false;
    $("#statusFilter").value = "all";
    setConfigLocked(true);
    refreshAllRows();
    updateSelectionUI();
    updateDownloadButton();
    pollJob();
  }
  function stopJobPolling() {
    if (state.jobTimer) { window.clearTimeout(state.jobTimer); state.jobTimer = null; }
    if (state.jobAbort) { state.jobAbort.abort(); state.jobAbort = null; }
  }
  async function pollJob() {
    if (!state.jobId) return;
    const id = state.jobId;
    if (state.jobAbort) state.jobAbort.abort();
    state.jobAbort = new AbortController();
    try {
      const job = await api(`/api/jobs/${id}?cursor=${state.logCursor}`, { signal: state.jobAbort.signal });
      if (state.jobId !== id) return;
      const previousStatus = state.lastJobStatus;
      state.job = job;
      appendLogs(job.logs);
      hydrateItemsFromJob(job);
      applyJobToItems(job);
      renderJob(job);
      const active = ACTIVE_JOB_STATUSES.includes(job.status);
      if (active) {
        state.jobTimer = window.setTimeout(pollJob, job.status === "queued" ? 900 : document.hidden ? 2200 : 750);
      } else {
        stopJobPolling();
        if (previousStatus && !TERMINAL_JOB_STATUSES.includes(previousStatus)) {
          if (job.status === "completed") toast("Todas las canciones se procesaron correctamente.", "success", "Trabajo completado");
          else if (job.status === "completed_with_errors") toast("El trabajo terminó con errores. Puedes reintentar solo las fallidas.", "warning", "Completado con errores");
          else if (job.status === "cancelled") toast("El trabajo se canceló de forma segura.", "warning", "Trabajo cancelado");
          else if (job.status === "failed") toast("El trabajo no pudo completarse.", "error", "Trabajo fallido");
        }
      }
      state.lastJobStatus = job.status;
      updateDownloadButton();
    } catch (error) {
      if (error.name === "AbortError") return;
      if (state.jobId !== id) return;
      if (error.status === 404) {
        toast("El trabajo ya no está disponible (¿se reinició el servidor?).", "warning");
        localStorage.removeItem("ytmw.lastJob");
        stopJobPolling();
        clearJobView();
        return;
      }
      toast(error.message, "error", "No se pudo consultar el progreso");
      state.jobTimer = window.setTimeout(pollJob, 2500);
    } finally {
      state.jobAbort = null;
    }
  }
  function hydrateItemsFromJob(job) {
    if (state.items.length && state.playlist) return;
    const jobConfig = job.config || {};
    if (state.settings) {
      const merged = deepClone(state.settings);
      for (const key of ["audio", "video", "output", "duplicates"]) {
        if (jobConfig[key] && typeof jobConfig[key] === "object") merged[key] = { ...merged[key], ...jobConfig[key] };
      }
      for (const key of ["mode", "profile"]) if (jobConfig[key]) merged[key] = jobConfig[key];
      state.settings = merged;
      applySettingsToUI();
      if (merged.output?.directory) {
        $("#destinationInput").value = merged.output.directory;
        checkDestination();
      }
    }
    state.playlist = {
      title: job.config?.playlist_title || "Trabajo actual",
      count: job.items.length,
      returned_count: job.items.length,
      uploader: "",
      known_duration: job.items.reduce((sum, item) => sum + (Number(item.duration) || 0), 0),
      truncated: false,
    };
    state.items = job.items.map((item, index) => ({
      key: item.client_key || `${item.video_id || item.id}:${index}`,
      video_id: item.video_id || item.id,
      id: item.id,
      title: item.title || "Sin título",
      artist: item.artist || "",
      channel: item.channel || "",
      duration: item.duration,
      thumbnail: item.thumbnail,
      available: true,
      availability: "public",
      index,
      jobItem: null,
      previousJobItem: null,
    }));
    state.selected = new Set(state.items.map((item) => item.key));
    renderPlaylist();
  }
  function applyJobToItems(job) {
    const byKey = new Map();
    const remaining = new Map();
    for (const jobItem of job.items || []) {
      const key = jobItem.client_key || `${jobItem.video_id || jobItem.id}:0`;
      byKey.set(key, jobItem);
      const video = jobItem.video_id || jobItem.id;
      if (!remaining.has(video)) remaining.set(video, []);
      remaining.get(video).push(jobItem);
    }
    const assigned = new Set();
    for (const item of state.items) {
      item.jobItem = byKey.get(item.key) || null;
      if (!item.jobItem && item.video_id && remaining.get(item.video_id)?.length) {
        item.jobItem = remaining.get(item.video_id).shift() || null;
      }
      if (item.jobItem) assigned.add(item.jobItem.item_id);
      item.previousJobItem = state.previousJobItems.get(item.key) || null;
    }
    for (const jobItem of job.items || []) {
      if (assigned.has(jobItem.item_id)) continue;
      const key = jobItem.client_key || `${jobItem.video_id || jobItem.id}:${state.items.length}`;
      const item = {
        key, video_id: jobItem.video_id, id: jobItem.id,
        title: jobItem.title || "Sin título", artist: jobItem.artist || "",
        channel: jobItem.channel || "", duration: jobItem.duration,
        thumbnail: jobItem.thumbnail, available: true, availability: "public",
        index: state.items.length, jobItem, previousJobItem: null,
      };
      state.items.push(item);
      state.selected.add(key);
      const row = createTrackRow(item);
      $("#trackList").appendChild(row);
      state.rowById.set(key, row);
      assigned.add(jobItem.item_id);
    }
  }
  function renderJob(job) {
    if (!job) return;
    text($("#playlistTitle"), state.playlist?.title || job.config?.playlist_title || "Trabajo actual");
    updatePlaylistMeta();
    $("#playlistToolbar").hidden = state.items.length === 0;
    $("#statusFilterWrap").hidden = false;
    $("#trackList").hidden = state.items.length === 0;
    refreshAllRows();
    updateSelectionControls();
    applyView();
    renderWarnings();
    updateActivity(job);
    updateSummary();
    updateDownloadButton();
    setConfigLocked(ACTIVE_JOB_STATUSES.includes(job.status));
    const terminal = TERMINAL_JOB_STATUSES.includes(job.status);
    if (terminal) {
      showResultStrip(job);
      if (state.sort === "status") reorderRows();
    } else {
      $("#resultStrip").hidden = true;
    }
    if (state.followCurrent && job.progress?.current_item_id) {
      const current = state.items.find((item) => item.jobItem?.item_id === job.progress.current_item_id);
      if (current && current.jobItem?.item_id !== state.lastFollowedItemId && Date.now() - state.manualScrollAt > 8000) {
        state.lastFollowedItemId = current.jobItem.item_id;
        state.rowById.get(current.key)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
    }
  }
  function updateActivity(job) {
    const active = ACTIVE_JOB_STATUSES.includes(job.status);
    const terminal = TERMINAL_JOB_STATUSES.includes(job.status);
    const progress = job.progress || {};
    const counts = job.counts || {};
    $("#activityDock").hidden = terminal;
    if (terminal) {
      $("#activityLogsBtn").setAttribute("aria-expanded", "false");
    }
    const labels = {
      queued: "En cola", running: "Procesando playlist", cancelling: "Cancelando",
      completed: "Trabajo completado", completed_with_errors: "Completado con errores",
      cancelled: "Trabajo cancelado", failed: "Trabajo fallido",
    };
    text($("#activityTitle"), labels[job.status] || "Procesando");
    const percent = terminal ? 100 : Math.max(0, Math.min(100, Number(progress.percent) || 0));
    text($("#activityPercent"), `${Math.round(percent)}%`);
    $("#activityProgressBar").style.width = `${percent}%`;
    const track = $("#activityProgressTrack");
    track.classList.toggle("is-indeterminate", active && progress.current_item_percent == null && progress.current_stage !== "queued");
    track.classList.toggle("is-complete", job.status === "completed");
    track.classList.toggle("is-error", job.status === "completed_with_errors" || job.status === "failed");
    track.classList.toggle("is-cancelled", job.status === "cancelled");
    track.setAttribute("aria-valuenow", String(Math.round(percent)));
    const pieces = [
      `${counts.processed || 0}/${counts.total || 0} procesadas`,
      `${counts.completed || 0} completadas`,
      `${counts.pending || 0} pendientes`,
    ];
    if (counts.failed) pieces.push(`${counts.failed} error${counts.failed === 1 ? "" : "es"}`);
    if (counts.skipped) pieces.push(`${counts.skipped} omitidas`);
    if (counts.cancelled) pieces.push(`${counts.cancelled} canceladas`);
    text($("#activityCounts"), pieces.join(" · "));
    let current = "";
    if (active && progress.current_item_title) {
      current = `${progress.current_item_title}${progress.current_stage_label ? ` · ${progress.current_stage_label}` : ""}`;
    } else if (terminal) {
      current = job.status_label || "Finalizado";
    } else {
      current = "Esperando turno…";
    }
    text($("#activityCurrent"), current);
    text($("#activitySpeed"), active ? formatSpeed(progress.download_speed) : "—");
    text($("#activityEta"), active && progress.eta_seconds != null ? formatEta(progress.eta_seconds) : "—");
    text($("#activityElapsed"), elapsedClock(progress.elapsed_seconds || 0));
    $("#cancelJobBtn").hidden = !active;
    $("#cancelJobBtn").disabled = job.status === "cancelling";
    $("#activitySummaryBtn").hidden = !terminal;
    $("#activityLogsBtn").setAttribute("aria-expanded", String(state.logOpen && !$("#logPanel").hidden));
  }
  function showResultStrip(job) {
    const summary = job.summary || {};
    const counts = job.counts || {};
    const totalSize = summary.bytes || 0;
    const files = summary.files?.length || 0;
    const parts = [`${counts.completed || 0} ${(counts.completed || 0) === 1 ? "completada" : "completadas"}`];
    if (counts.failed) parts.push(`${counts.failed} ${counts.failed === 1 ? "fallida" : "fallidas"}`);
    if (counts.skipped) parts.push(`${counts.skipped} ${counts.skipped === 1 ? "omitida" : "omitidas"}`);
    if (counts.cancelled) parts.push(`${counts.cancelled} ${counts.cancelled === 1 ? "cancelada" : "canceladas"}`);
    parts.push(`${files} ${files === 1 ? "archivo" : "archivos"}`);
    parts.push(formatBytes(totalSize));
    $("#resultStrip").hidden = false;
    text($("#resultText"), job.status === "completed" ? "Trabajo completado" : job.status === "completed_with_errors" ? "Trabajo completado con errores" : job.status === "cancelled" ? "Trabajo cancelado" : "Trabajo finalizado");
    text($("#resultMeta"), parts.join(" · "));
    $("#resultRetryBtn").hidden = !(counts.failed > 0);
    $("#resultLogsBtn").setAttribute("aria-expanded", String(state.logOpen));
  }
  function setConfigLocked(locked) {
    const selectors = [
      "#profileSelect", "#modeControl button", "#audioFormat", "#audioQuality", "#sampleRate", "#channels",
      "#videoContainer", "#videoQuality", "#maxHeight", "#maxFps", "#videoAudioBitrate", "#mp3Quality",
      "#keepOriginalToggle", "#alsoMp3Toggle", "#allowTranscodeToggle", "#coverToggle", "#enrichToggle",
      "#organization", "#duplicatePolicy", "#asciiToggle", "#storageSelect", "#destinationInput", "#browseBtn",
      "#refreshStorageBtn", "#playlistFolderToggle",
    ];
    for (const selector of selectors) {
      for (const node of $$(selector)) node.disabled = locked;
    }
    if (!locked) $("#playlistFolderToggle").disabled = !state.playlist?.title;
  }
  function clearJobView() {
    stopJobPolling();
    state.job = null;
    state.jobId = null;
    state.previousJobItems = new Map();
    state.lastJobStatus = null;
    state.jobWarnings = [];
    state.logs = [];
    state.logCursor = 0;
    state.logOpen = false;
    localStorage.removeItem("ytmw.lastJob");
    $("#activityDock").hidden = true;
    $("#logPanel").hidden = true;
    $("#resultStrip").hidden = true;
    state.statusFilter = "all";
    $("#statusFilterWrap").hidden = true;
    $("#statusFilter").value = "all";
    $("#logList").replaceChildren();
    $("#logEmpty").hidden = false;
    for (const item of state.items) { item.jobItem = null; item.previousJobItem = null; }
    refreshAllRows();
    updateSelectionControls();
    setConfigLocked(false);
    setLogOpen(false);
    updateSummary();
    updateDownloadButton();
    updateFinalPathPreview();
  }
  function clearJobRowStates() {
    for (const item of state.items) { item.jobItem = null; item.previousJobItem = null; }
  }

  // --------------------------------------------------------------- result UI

  function summaryWarnings(job) {
    const values = new Set();
    if (!state.health?.dependencies?.deno?.available) values.add(DENO_WARNING);
    for (const item of job.items || []) {
      for (const raw of item.warnings || []) {
        const friendly = friendlyWarning(raw);
        if (friendly) values.add(friendly);
      }
    }
    return [...values];
  }
  function openSummary() {
    if (!state.job) return;
    const job = state.job;
    const dialog = $("#summaryDialog");
    const counts = job.counts || {};
    const stats = [
      ["Total", counts.total || 0, ""],
      ["Completadas", counts.completed || 0, "good"],
      ["Fallidas", counts.failed || 0, "bad"],
      ["Omitidas", counts.skipped || 0, ""],
      ["Canceladas", counts.cancelled || 0, ""],
    ];
    const statsNode = $("#summaryStats");
    statsNode.replaceChildren();
    for (const [label, value, cls] of stats) {
      const item = make("div", `summary-stat ${cls}`.trim());
      item.appendChild(make("span", "", label));
      item.appendChild(make("strong", "", value));
      statsNode.appendChild(item);
    }
    text($("#summaryPath"), job.summary?.destination || job.config?.output?.directory || "—");
    const filesNode = $("#summaryFiles");
    filesNode.replaceChildren();
    const files = job.summary?.files || [];
    if (!files.length) filesNode.appendChild(make("p", "field-note", "No se generó ningún archivo nuevo."));
    for (const file of files) {
      const row = make("div", "summary-file");
      row.appendChild(icon("check-circle"));
      row.appendChild(make("span", "", file.path || ""));
      row.appendChild(make("small", "", describeFile(file)));
      filesNode.appendChild(row);
    }
    const timings = job.summary?.timings || {};
    const timingLabels = { downloading: "Descarga", inspecting: "Inspección", enriching: "MusicBrainz", converting: "Conversión", tagging: "Etiquetado", validating: "Validación", saving: "Publicación", pending: "Cola" };
    const timingText = Object.entries(timings).filter(([, value]) => Number(value) > 0)
      .map(([stage, value]) => `${timingLabels[stage] || stage}: ${Number(value) < 1 ? "<1 s" : elapsedClock(value)}`).join(" · ");
    text($("#summaryTimings"), timingText || "Sin medición de etapas.");
    const warnings = summaryWarnings(job);
    $("#summaryWarningsSection").hidden = !warnings.length;
    text($("#summaryWarnings"), warnings.join(" · "));
    $("#summaryRetryBtn").hidden = !(counts.failed > 0);
    if (!dialog.open) dialog.showModal();
  }
  function exportSummary() {
    if (!state.job) return;
    const copy = { exported_at: new Date().toISOString(), ...state.job };
    delete copy.logs;
    downloadBlobText(`ytmusic-web-${state.job.job_id.slice(0, 8)}.json`, JSON.stringify(copy, null, 2), "application/json");
    toast("Resumen exportado.", "success");
  }
  async function openFolder() {
    const path = state.job?.summary?.destination || state.job?.config?.output?.directory || state.settings?.output?.directory;
    if (!path) return;
    try {
      await api("/api/storage/open", { method: "POST", body: { path } });
      toast("Carpeta abierta en el gestor de archivos.", "success");
    } catch (error) { toast(error.message, "error", "No se pudo abrir la carpeta"); }
  }
  async function copyText(value, successMessage = "Copiado.") {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      toast(successMessage, "success");
    } catch (error) {
      const area = make("textarea");
      area.value = value;
      area.className = "sr-only";
      document.body.appendChild(area);
      area.select();
      try { document.execCommand("copy"); toast(successMessage, "success"); }
      catch (err) { toast("No se pudo copiar al portapapeles.", "error"); }
      area.remove();
    }
  }
  function downloadBlobText(filename, content, type = "text/plain;charset=utf-8") {
    const blob = new Blob([content], { type });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function cancelJob() {
    if (!state.jobId) return;
    const accepted = await confirmAction({
      title: "Cancelar descarga",
      message: "Se terminará el proceso actual y se detendrá la cola. Los archivos ya completados se conservan; los parciales se limpian de forma segura.",
      accept: "Cancelar trabajo",
      danger: true,
    });
    if (!accepted) return;
    try {
      await api(`/api/jobs/${state.jobId}/cancel`, { method: "POST", body: {} });
      toast("Cancelación solicitada.", "warning");
      if (state.job) state.job.status = "cancelling";
      updateDownloadButton();
    } catch (error) { toast(error.message, "error", "No se pudo cancelar"); }
  }
  async function retryFailed() {
    if (!state.job || !state.jobId) return;
    const previous = new Map();
    for (const item of state.items) if (item.jobItem) previous.set(item.key, deepClone(item.jobItem));
    try {
      const data = await api(`/api/jobs/${state.jobId}/retry`, { method: "POST", body: {} });
      clearJobRowStates();
      startJob(data.job_id, { previous });
      toast("Reintentando solo las canciones fallidas.", "info");
    } catch (error) { toast(error.message, "error", "No se pudo reintentar"); }
  }
  function newDownload() {
    if (activeJob()) return;
    clearJobView();
    toast("Puedes ajustar la configuración y descargar de nuevo.", "info");
  }

  // -------------------------------------------------------------------- logs

  function setLogOpen(open) {
    state.logOpen = Boolean(open);
    $("#logPanel").hidden = !state.logOpen;
    $("#activityLogsBtn").setAttribute("aria-expanded", String(state.logOpen));
    $("#logToggle").setAttribute("aria-expanded", String(state.logOpen));
    const use = $("#logChevron use");
    if (use) use.setAttribute("href", state.logOpen ? "#i-chevron-down" : "#i-chevron-right");
    const resultLogs = $("#resultLogsBtn");
    if (resultLogs) resultLogs.setAttribute("aria-expanded", String(state.logOpen));
    if (state.logOpen) {
      const body = $("#logBody");
      body.scrollTop = body.scrollHeight;
    }
  }
  function logMatchesLevel(level) {
    if (state.logLevel === "ALL") return true;
    if (state.logLevel === "WARNING") return ["WARNING", "ERROR"].includes(level);
    if (state.logLevel === "ERROR") return level === "ERROR";
    return level === state.logLevel;
  }
  function appendLogs(logData) {
    if (!logData) return;
    if (logData.truncated) {
      state.logs = [];
      $("#logList").replaceChildren();
    }
    const entries = logData.entries || [];
    if (!entries.length) {
      if (logData.next_cursor != null) state.logCursor = logData.next_cursor;
      return;
    }
    const list = $("#logList");
    const fragment = document.createDocumentFragment();
    for (const entry of entries) {
      state.logs.push(entry);
      const row = make("li", `log-entry${logMatchesLevel(entry.level) ? "" : " is-hidden"}`);
      row.dataset.level = entry.level;
      row.appendChild(make("span", "log-time", logTime(entry.ts)));
      row.appendChild(make("span", `log-level ${entry.level}`, entry.level));
      row.appendChild(make("span", "log-message", entry.message));
      fragment.appendChild(row);
    }
    list.appendChild(fragment);
    while (state.logs.length > 4000) {
      state.logs.shift();
      list.firstElementChild?.remove();
    }
    while (list.children.length > 1600) list.firstElementChild?.remove();
    if (logData.next_cursor != null) state.logCursor = logData.next_cursor;
    $("#logEmpty").hidden = list.children.length > 0;
    updateLogCounter();
    if (state.logOpen && $("#logAutoscroll").checked) {
      const body = $("#logBody");
      body.scrollTop = body.scrollHeight;
    }
  }
  function updateLogCounter() {
    const visible = state.logs.filter((entry) => logMatchesLevel(entry.level)).length;
    text($("#logCounter"), visible);
  }
  function applyLogFilter(level) {
    state.logLevel = level;
    $$("#logFilters .chip").forEach((chip) => chip.classList.toggle("is-active", chip.dataset.level === level));
    $$("#logList .log-entry").forEach((row) => row.classList.toggle("is-hidden", !logMatchesLevel(row.dataset.level)));
    updateLogCounter();
  }
  function visibleLogText() {
    return state.logs.filter((entry) => logMatchesLevel(entry.level))
      .map((entry) => `[${logTime(entry.ts)}] ${entry.level} ${entry.message}`).join("\n");
  }

  // ----------------------------------------------------------------- download

  function setDownloadBusy(busy) {
    $("#downloadBtn").disabled = busy;
  }
  async function beginDownload() {
    if (!state.settings || hasJob()) return;
    syncSettingsFromUI(false);
    if (!state.items.length) { toast("Analiza una playlist antes de descargar.", "warning"); return; }
    if (!state.selected.size) { toast("Selecciona al menos una canción.", "warning"); return; }
    if (!state.engineReady) { toast("Faltan dependencias obligatorias para descargar.", "error"); return; }
    await checkDestination();
    if (!state.destination.valid) { toast("Revisa la carpeta de destino antes de descargar.", "error"); return; }
    let confirmReplace = false;
    if (state.settings.duplicates.policy === "replace") {
      confirmReplace = await confirmAction({
        title: "Reemplazar archivos existentes",
        message: `Se sobrescribirán archivos con el mismo nombre en:\n${state.settings.output.directory}\n\nEsta acción no se puede deshacer. ¿Continuar?`,
        accept: "Reemplazar y descargar",
        danger: true,
      });
      if (!confirmReplace) return;
    }
    const estimate = estimateSelected();
    const payload = {
      items: estimate.items.map((item) => ({
        client_key: item.key, id: item.video_id || item.id, video_id: item.video_id || item.id,
        title: item.title, artist: item.artist, channel: item.channel, url: item.url,
        duration: item.duration, thumbnail: item.thumbnail, available: item.available,
      })),
      mode: state.settings.mode,
      profile: state.settings.profile,
      playlist_title: state.playlist?.title || "",
      audio: state.settings.audio,
      video: state.settings.video,
      output: state.settings.output,
      duplicates: state.settings.duplicates,
      confirm_replace: confirmReplace,
    };
    setDownloadBusy(true);
    try {
      await savePreferences(settingsPayload(), true);
      const data = await api("/api/jobs", { method: "POST", body: payload });
      clearJobRowStates();
      startJob(data.job_id);
      toast(`${data.items} canción(es) en cola.`, "info", "Trabajo creado");
    } catch (error) {
      toast(error.message, "error", "No se pudo crear el trabajo");
      setDownloadBusy(false);
      updateDownloadButton();
    }
  }

  // ------------------------------------------------------------------ events

  function bindEvents() {
    $("#themeToggle").addEventListener("click", cycleTheme);
    $("#settingsBtn").addEventListener("click", () => {
      $("#configPanel")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
      $("#profileSelect")?.focus({ preventScroll: true });
    });
    $("#engineStatus").addEventListener("click", openDiagnostics);
    $("#inspectForm").addEventListener("submit", analyzeUrl);
    $("#urlInput").addEventListener("input", () => { $("#clearUrlBtn").hidden = !$("#urlInput").value; });
    $("#clearUrlBtn").addEventListener("click", () => {
      $("#urlInput").value = "";
      $("#clearUrlBtn").hidden = true;
      $("#urlInput").focus();
    });
    $("#pasteUrlBtn").addEventListener("click", async () => {
      try {
        const value = await navigator.clipboard.readText();
        if (!value) { toast("El portapapeles está vacío.", "warning"); return; }
        $("#urlInput").value = value.trim();
        $("#clearUrlBtn").hidden = false;
        $("#urlInput").focus();
      } catch (error) {
        toast("El navegador no permitió leer el portapapeles.", "warning");
      }
    });
    $("#cancelInspectBtn").addEventListener("click", cancelInspection);

    $("#searchInput").addEventListener("input", () => {
      window.clearTimeout(state.filterTimer);
      state.filterTimer = window.setTimeout(() => {
        state.filter = normalizeSearch($("#searchInput").value);
        applyView();
      }, 110);
    });
    $("#clearFilterBtn").addEventListener("click", () => {
      $("#searchInput").value = "";
      state.filter = "";
      applyView();
      $("#searchInput").focus();
    });
    $("#selectVisibleBtn").addEventListener("click", selectVisible);
    $$("[data-select]").forEach((button) => button.addEventListener("click", () => setSelection(button.dataset.select)));
    $("#sortSelect").addEventListener("change", () => {
      state.sort = $("#sortSelect").value;
      localStorage.setItem(SORT_KEY, state.sort);
      reorderRows();
      applyView();
    });
    $("#statusFilter").addEventListener("change", () => {
      state.statusFilter = $("#statusFilter").value;
      applyView();
    });
    $("#followCurrentBtn").addEventListener("click", () => {
      state.followCurrent = !state.followCurrent;
      localStorage.setItem(FOLLOW_KEY, state.followCurrent ? "1" : "0");
      $("#followCurrentBtn").setAttribute("aria-pressed", String(state.followCurrent));
      if (state.followCurrent) state.manualScrollAt = 0;
    });
    $("#densityToggle").addEventListener("click", () => {
      state.density = state.density === "compact" ? "normal" : "compact";
      document.documentElement.dataset.density = state.density;
      localStorage.setItem(DENSITY_KEY, state.density);
      $("#densityToggle").setAttribute("aria-pressed", String(state.density === "compact"));
    });
    $("#trackList").addEventListener("click", (event) => {
      const row = event.target.closest(".track-row");
      if (!row) return;
      if (hasJob()) {
        if (state.job && itemJobView(state.items.find((item) => item.key === row.dataset.key) || {})?.status === "failed") openSummary();
        return;
      }
      toggleItem(row.dataset.key);
    });
    $("#trackList").addEventListener("keydown", handleTrackKeydown);
    $("#trackList").addEventListener("focusin", (event) => {
      const row = event.target.closest(".track-row");
      if (!row) return;
      state.focusedKey = row.dataset.key;
      for (const entry of state.rowById.values()) entry.tabIndex = entry === row ? 0 : -1;
    });
    $("#playlistScroll").addEventListener("wheel", () => { state.manualScrollAt = Date.now(); }, { passive: true });
    $("#playlistScroll").addEventListener("touchmove", () => { state.manualScrollAt = Date.now(); }, { passive: true });

    $("#profileSelect").addEventListener("change", () => applyProfile($("#profileSelect").value));
    $("#profileInfoBtn").addEventListener("click", () => toast("Los perfiles rellenan los controles. Puedes ajustar cualquier opción después.", "info", "Perfiles rápidos"));
    $$("#modeControl button").forEach((button) => button.addEventListener("click", () => setMode(button.dataset.mode)));
    const configIds = [
      "audioFormat", "audioQuality", "sampleRate", "channels", "mp3Quality", "coverToggle", "enrichToggle",
      "videoContainer", "videoQuality", "maxHeight", "maxFps", "videoAudioBitrate", "keepOriginalToggle",
      "alsoMp3Toggle", "allowTranscodeToggle", "organization", "asciiToggle", "duplicatePolicy",
    ];
    for (const id of configIds) {
      const element = $(`#${id}`);
      if (!element) continue;
      element.addEventListener("change", () => {
        if (id === "organization") {
          if (element.value === "playlist") $("#playlistFolderToggle").checked = true;
          else { state.previousOrganization = element.value; $("#playlistFolderToggle").checked = false; }
        }
        syncSettingsFromUI(true);
        updateFormatControls();
        updateSummary();
        updateDownloadButton();
        if (id === "duplicatePolicy" && element.value === "replace") toast("Se pedirá confirmación antes de sobrescribir archivos.", "warning");
      });
    }
    $("#playlistFolderToggle").addEventListener("change", () => {
      setPlaylistFolder($("#playlistFolderToggle").checked);
      syncSettingsFromUI(false);
      savePreferences(settingsPayload(), true);
    });
    $("#destinationInput").addEventListener("input", () => {
      state.destination.valid = false;
      updateDestinationSelect();
      updateDownloadButton();
      scheduleDestinationCheck();
    });
    $("#destinationInput").addEventListener("blur", () => {
      syncSettingsFromUI(false);
      checkDestination();
    });
    $("#storageSelect").addEventListener("change", () => {
      const value = $("#storageSelect").value;
      if (value === "__custom__") { $("#destinationInput").focus(); $("#destinationInput").select(); return; }
      $("#destinationInput").value = value;
      state.destination.valid = false;
      updateDownloadButton();
      syncSettingsFromUI(false);
      checkDestination();
    });
    $("#refreshStorageBtn").addEventListener("click", () => refreshStorage(true));
    $("#browseBtn").addEventListener("click", openBrowser);
    $("#advancedConfig").addEventListener("toggle", () => {
      localStorage.setItem(ADVANCED_KEY, $("#advancedConfig").open ? "1" : "0");
      updateFormatControls();
    });

    $("#downloadBtn").addEventListener("click", beginDownload);
    $("#cancelJobBtn").addEventListener("click", cancelJob);
    $("#resultSummaryBtn").addEventListener("click", openSummary);
    $("#resultOpenFolderBtn").addEventListener("click", openFolder);
    $("#resultRetryBtn").addEventListener("click", retryFailed);
    $("#resultNewBtn").addEventListener("click", newDownload);
    $("#resultLogsBtn").addEventListener("click", () => setLogOpen(!state.logOpen));
    $("#activitySummaryBtn").addEventListener("click", openSummary);
    $("#activityLogsBtn").addEventListener("click", () => setLogOpen(!state.logOpen));
    $("#logToggle").addEventListener("click", () => setLogOpen(false));

    $$("#logFilters .chip").forEach((chip) => chip.addEventListener("click", () => applyLogFilter(chip.dataset.level)));
    $("#copyLogsBtn").addEventListener("click", () => copyText(visibleLogText(), "Registro copiado."));
    $("#exportLogsBtn").addEventListener("click", () => {
      const content = visibleLogText();
      if (!content) { toast("No hay líneas para exportar con el filtro actual.", "warning"); return; }
      downloadBlobText(`ytmusic-web-log-${state.jobId?.slice(0, 8) || "local"}.txt`, `${content}\n`);
    });

    $("#summaryCloseBtn").addEventListener("click", () => $("#summaryDialog").close());
    $("#summaryExportBtn").addEventListener("click", exportSummary);
    $("#summaryCopyPathBtn").addEventListener("click", () => copyText(state.job?.summary?.destination || state.job?.config?.output?.directory || "", "Ruta copiada."));
    $("#summaryOpenFolderBtn").addEventListener("click", openFolder);
    $("#summaryRetryBtn").addEventListener("click", retryFailed);
    $("#summaryNewBtn").addEventListener("click", () => { $("#summaryDialog").close(); newDownload(); });

    $("#browserCloseBtn").addEventListener("click", () => $("#browserDialog").close());
    $("#browseCancelBtn").addEventListener("click", () => $("#browserDialog").close());
    $("#browseUpBtn").addEventListener("click", () => { if (state.browse.parent) loadBrowse(state.browse.parent); });
    $("#browseSelectBtn").addEventListener("click", () => {
      if (!state.browse.path) return;
      $("#destinationInput").value = state.browse.path;
      $("#browserDialog").close();
      syncSettingsFromUI(false);
      updateDestinationSelect();
      checkDestination(true);
    });
    $("#createFolderBtn").addEventListener("click", createFolderInBrowser);
    $("#newFolderName").addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); createFolderInBrowser(); } });

    $("#confirmAccept").addEventListener("click", () => settleConfirm(true));
    $("#confirmCancel").addEventListener("click", () => settleConfirm(false));
    $("#confirmDialog").addEventListener("cancel", (event) => { event.preventDefault(); settleConfirm(false); });

    $("#diagnosticsCloseBtn").addEventListener("click", () => $("#diagnosticsDialog").close());
    $("#diagnosticsRefreshBtn").addEventListener("click", refreshDiagnostics);
    $("#diagnosticsCopyBtn").addEventListener("click", () => copyText(diagnosticsText(), "Diagnóstico copiado."));

    let resizeTimer = null;
    window.addEventListener("resize", () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => { if (state.health) renderEngine(); }, 150);
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.jobId && activeJob()) {
        window.clearTimeout(state.jobTimer);
        pollJob();
      }
    });
    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && $("#browserDialog").open) $("#browserDialog").close();
    });
  }

  // -------------------------------------------------------------------- boot

  function configureInitialControls() {
    document.documentElement.dataset.density = state.density;
    $("#densityToggle").setAttribute("aria-pressed", String(state.density === "compact"));
    $("#followCurrentBtn").setAttribute("aria-pressed", String(state.followCurrent));
    $("#sortSelect").value = state.sort;
    $("#advancedConfig").open = localStorage.getItem(ADVANCED_KEY) === "1";
    if (!navigator.clipboard?.readText) $("#pasteUrlBtn").hidden = true;
  }
  function fallbackSettings() {
    return {
      theme: "dark", profile: "car_audio", mode: "audio",
      audio: { format: "mp3", quality: "320k", sample_rate: 44100, channels: 2, cover: true, enrich: false },
      video: { container: "avi", max_height: 720, max_fps: 30, quality: 4, audio_bitrate: "192k", keep_original: false, also_mp3: false, allow_transcode: false },
      output: { directory: `${state.env?.home || "~"}/Music`, organization: "flat", ascii_names: false },
      duplicates: { policy: "skip" },
      inspection: { max_entries: 500, timeout: 120 },
    };
  }
  async function loadInitialData() {
    const results = await Promise.allSettled([
      api("/api/health"), api("/api/env"), api("/api/settings"), api("/api/profiles"),
    ]);
    if (results[0].status === "fulfilled") state.health = results[0].value;
    else toast(results[0].reason?.message || "No se pudo consultar el motor.", "error");
    if (results[1].status === "fulfilled") state.env = results[1].value;
    else toast(results[1].reason?.message || "No se pudo consultar el entorno.", "error");
    if (results[2].status === "fulfilled") {
      state.settings = results[2].value;
      if (!localStorage.getItem("ytmw.theme") && state.settings.theme) { state.themeMode = state.settings.theme; applyTheme(); }
      state.settings.theme = state.themeMode;
    } else {
      state.settings = fallbackSettings();
      toast(results[2].reason?.message || "No se pudieron cargar las preferencias.", "error");
    }
    if (results[3].status === "fulfilled") state.profiles = results[3].value.profiles || [];
    if (state.profiles.length && !state.profiles.some((profile) => profile.id === state.settings.profile)) state.settings.profile = "custom";
    renderProfileOptions();
    applySettingsToUI();
    $("#destinationInput").value = $("#destinationInput").value || state.settings.output.directory;
    await checkDestination();
    renderEngine();
    updateSummary();
    updateDownloadButton();
    await loadLastJob();
  }
  async function loadLastJob() {
    try {
      const data = await api("/api/jobs?limit=40");
      const active = (data.jobs || []).find((job) => ACTIVE_JOB_STATUSES.includes(job.status));
      const lastId = localStorage.getItem("ytmw.lastJob");
      const id = active?.job_id || ((data.jobs || []).some((job) => job.job_id === lastId) ? lastId : null);
      if (id) startJob(id);
      else localStorage.removeItem("ytmw.lastJob");
    } catch (error) {
      console.warn("No se pudo recuperar el trabajo activo", error);
    }
  }
  async function init() {
    initTheme();
    configureInitialControls();
    bindEvents();
    try { await loadInitialData(); }
    catch (error) { console.error(error); toast(error.message || "Fallo al iniciar la interfaz.", "error", "Error de inicio"); }
  }

  init();
})();
