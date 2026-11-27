/* YTMusic Web — interfaz vanilla, sin dependencias. */
(() => {
  "use strict";

  const TOKEN = (document.querySelector('meta[name="ytmw-token"]') || {}).content || "";
  const APP_VERSION = (document.querySelector('meta[name="ytmw-version"]') || {}).content || "";
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const TRACK_TEMPLATE = $("#trackRowTemplate");
  const JOB_TEMPLATE = $("#jobRowTemplate");

  const state = {
    engineReady: false,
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
    inspectId: null,
    inspectTimer: null,
    inspecting: false,
    destination: { path: "", valid: false, info: null },
    job: null,
    jobId: null,
    jobTimer: null,
    jobAbort: null,
    jobRows: new Map(),
    lastJobStatus: null,
    logs: [],
    logCursor: 0,
    logLevel: "ALL",
    destinationSeq: 0,
    destinationTimer: null,
    settingsSaveTimer: null,
    browse: { path: null, parent: null, busy: false, data: null },
    themeMode: "system",
    replaceConfirmed: false,
  };

  class ApiError extends Error {
    constructor(status, code, message, details = null) {
      super(message);
      this.status = status;
      this.code = code;
      this.details = details;
    }
  }

  // ---------------------------------------------------------------- utilities

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  function text(node, value) {
    if (node) node.textContent = value == null ? "" : String(value);
  }

  function make(tag, className, content) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content != null) node.textContent = content;
    return node;
  }

  function icon(name, className = "icon") {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", className);
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#i-${name}`);
    svg.appendChild(use);
    return svg;
  }

  function deepClone(value) {
    return JSON.parse(JSON.stringify(value));
  }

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
    if (h) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function formatDurationLong(seconds) {
    if (seconds == null || !Number.isFinite(Number(seconds))) return "duración desconocida";
    const total = Math.max(0, Math.round(Number(seconds)));
    if (total === 0) return "0 min";
    const h = Math.floor(total / 3600);
    const m = Math.round((total % 3600) / 60);
    if (h) return `${h} h ${m} min`;
    return `${Math.max(1, m)} min`;
  }

  function formatBytes(value, decimals = 1) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    let size = Math.max(0, Number(value));
    const units = ["B", "KB", "MB", "GB", "TB"];
    for (let index = 0; index < units.length; index += 1) {
      if (size < 1024 || index === units.length - 1) {
        if (index === 0) return `${Math.round(size)} B`;
        return `${size.toFixed(decimals)} ${units[index]}`;
      }
      size /= 1024;
    }
    return "—";
  }

  function formatSpeed(bytesPerSecond) {
    if (!Number.isFinite(Number(bytesPerSecond)) || Number(bytesPerSecond) <= 0) return "—";
    return `${formatBytes(bytesPerSecond)}/s`;
  }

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
    if (h) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function logTime(iso) {
    const date = iso ? new Date(iso) : new Date();
    if (Number.isNaN(date.getTime())) return "--:--:--";
    return date.toLocaleTimeString("es-ES", { hour12: false });
  }

  function itemDurationSummary(items) {
    let known = 0;
    let unknown = 0;
    for (const item of items) {
      if (item.duration == null) unknown += 1;
      else known += Number(item.duration) || 0;
    }
    return { known, unknown };
  }

  const AUDIO_KBPS = {
    "320k": 320, "256k": 256, "192k": 192, "128k": 128,
  };
  for (let level = 0; level <= 9; level += 1) {
    AUDIO_KBPS[`vbr-${level}`] = Math.max(96, 250 - level * 18);
  }
  const VIDEO_KBPS = { 240: 450, 360: 800, 480: 1400, 720: 2500, 1080: 4500 };

  function audioEstimateKbps(audio) {
    if (!audio) return 192;
    if (audio.format === "flac") return 900;
    if (audio.format === "opus") return 160;
    if (audio.format === "best") return 160;
    return AUDIO_KBPS[audio.quality] || 320;
  }

  function estimateItemBytes(item, settings) {
    const duration = Number(item.duration);
    if (!Number.isFinite(duration) || duration <= 0) return null;
    if (settings.mode === "audio") {
      return (duration * audioEstimateKbps(settings.audio) * 1000 / 8) * 1.05;
    }
    const height = Number(settings.video.max_height) || 720;
    let kbps = (VIDEO_KBPS[height] || 2500) + 192;
    if (settings.video.also_mp3) kbps += audioEstimateKbps(settings.audio);
    if (settings.video.keep_original && settings.video.container === "avi") {
      kbps += (VIDEO_KBPS[height] || 2500) * 0.9 + 160;
    }
    return (duration * kbps * 1000 / 8) * 1.10;
  }

  function estimateSelected() {
    let bytes = 0;
    let unknown = 0;
    const selectedItems = state.items.filter((item) => state.selected.has(item.key));
    for (const item of selectedItems) {
      const estimate = estimateItemBytes(item, state.settings);
      if (estimate == null) unknown += 1;
      else bytes += estimate;
    }
    return { bytes, unknown, items: selectedItems };
  }

  // ---------------------------------------------------------------- api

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
    try {
      payload = await response.json();
    } catch (error) {
      payload = null;
    }
    if (!response.ok || !payload || payload.success === false) {
      const error = (payload && payload.error) || {};
      throw new ApiError(
        response.status,
        error.code || "HTTP_ERROR",
        error.message || `Error HTTP ${response.status}`,
        error.details || null,
      );
    }
    return payload.data;
  }

  // ---------------------------------------------------------------- toasts

  function toast(message, type = "info", title = "") {
    const stack = $("#toasts");
    if (!stack) return;
    while (stack.children.length >= 4) stack.firstElementChild.remove();
    const node = make("div", `toast ${type}`);
    node.appendChild(icon(type === "success" ? "check-circle" : type === "error" ? "alert" : type === "warning" ? "alert" : "info"));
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
    window.setTimeout(() => node.remove(), type === "error" ? 9000 : 5500);
  }

  // ---------------------------------------------------------------- theme

  const themeQuery = window.matchMedia("(prefers-color-scheme: light)");
  function applyTheme() {
    const resolved = state.themeMode === "system"
      ? (themeQuery.matches ? "light" : "dark")
      : state.themeMode;
    document.documentElement.dataset.theme = resolved;
    const toggle = $("#themeToggle");
    const themeIcon = $("#themeIcon");
    if (themeIcon) {
      themeIcon.replaceChildren();
      const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
      use.setAttribute("href", state.themeMode === "system" ? "#i-monitor" : state.themeMode === "dark" ? "#i-moon" : "#i-sun");
      themeIcon.appendChild(use);
    }
    if (toggle) {
      toggle.title = state.themeMode === "system" ? "Tema: según el sistema" : state.themeMode === "dark" ? "Tema: oscuro" : "Tema: claro";
      toggle.setAttribute("aria-label", toggle.title);
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", resolved === "light" ? "#f3f4f8" : "#090b10");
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

  themeQuery.addEventListener("change", () => {
    if (state.themeMode === "system") applyTheme();
  });

  // ---------------------------------------------------------------- confirm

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

  // ---------------------------------------------------------------- settings

  function profileById(id) {
    return state.profiles.find((profile) => profile.id === id) || null;
  }

  function markCustomProfile() {
    if (!state.settings) return;
    if (state.settings.profile !== "custom") state.settings.profile = "custom";
    renderProfileSelection();
  }

  function renderProfiles() {
    const grid = $("#profileGrid");
    grid.replaceChildren();
    for (const profile of state.profiles) {
      const button = make("button", "profile-card");
      button.type = "button";
      button.dataset.profile = profile.id;
      button.title = profile.description;
      button.appendChild(make("span", "", profile.name));
      button.appendChild(make("small", "", profile.badge || ""));
      button.addEventListener("click", () => applyProfile(profile.id));
      grid.appendChild(button);
    }
    renderProfileSelection();
  }

  function renderProfileSelection() {
    const current = state.settings ? state.settings.profile : "car_audio";
    $$("#profileGrid .profile-card").forEach((button) => {
      button.classList.toggle("is-active", button.dataset.profile === current);
    });
    const profile = profileById(current);
    text($("#profileBadge"), current === "custom" ? "Personalizado" : (profile ? (profile.badge || profile.name) : "Personalizado"));
  }

  function applyProfile(id) {
    const profile = profileById(id);
    if (!profile) return;
    state.settings.profile = id;
    if (profile.config) {
      const config = deepClone(profile.config);
      config.output = config.output || {};
      config.output.directory = state.settings.output.directory;
      config.output.ascii_names = state.settings.output.ascii_names;
      config.theme = state.settings.theme;
      state.settings = { ...state.settings, ...config, profile: id };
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
    window.clearTimeout(state.settingsSaveTimer);
    const payload = patch || settingsPayload();
    try {
      await api("/api/settings", { method: "PUT", body: payload });
      if (!silent) toast("Preferencias guardadas.", "success");
    } catch (error) {
      if (!silent) toast(error.message, "warning", "No se guardaron las preferencias");
    }
  }

  function applySettingsToUI() {
    const settings = state.settings;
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
    $("#asciiToggle").checked = Boolean(settings.output.ascii_names);
    $("#duplicatePolicy").value = settings.duplicates.policy;
    $("#destinationInput").value = settings.output.directory || "";
    setMode(settings.mode, false);
    updateFormatControls();
    renderProfileSelection();
    refreshStorageSelect();
  }

  function syncSettingsFromUI(markCustom = true) {
    if (!state.settings) return;
    const settings = state.settings;
    settings.mode = $("#modeControl .is-active")?.dataset.mode || "audio";
    settings.audio = {
      format: $("#audioFormat").value,
      quality: $("#audioQuality").value || "320k",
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
      organization: $("#organization").value,
      ascii_names: $("#asciiToggle").checked,
    };
    settings.duplicates = { policy: $("#duplicatePolicy").value };
    if (markCustom) markCustomProfile();
  }

  function setMode(mode, sync = true) {
    if (state.settings) state.settings.mode = mode;
    $$("#modeControl button").forEach((button) => {
      button.classList.toggle("is-active", button.dataset.mode === mode);
    });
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
      const values = [
        ["320k", "CBR 320 kbps"], ["256k", "CBR 256 kbps"],
        ["192k", "CBR 192 kbps"], ["128k", "CBR 128 kbps"],
      ];
      for (let level = 0; level <= 9; level += 1) values.push([`vbr-${level}`, `VBR ${level}${level === 0 ? " (mejor)" : ""}`]);
      return values;
    }
    if (format === "m4a") {
      return [["320k", "AAC 320 kbps"], ["256k", "AAC 256 kbps"], ["192k", "AAC 192 kbps"], ["128k", "AAC 128 kbps"]];
    }
    return [];
  }

  function updateFormatControls() {
    const format = $("#audioFormat").value;
    const qualitySelect = $("#audioQuality");
    const options = qualityOptionsFor(format);
    const previous = state.settings.audio.quality;
    qualitySelect.replaceChildren();
    for (const [value, label] of options) {
      const option = make("option", "", label);
      option.value = value;
      qualitySelect.appendChild(option);
    }
    if (options.length) {
      const preferred = options.some(([value]) => value === previous) ? previous : "320k";
      qualitySelect.value = preferred;
      state.settings.audio.quality = preferred;
      $("#qualityField").hidden = false;
    } else {
      $("#qualityField").hidden = true;
      state.settings.audio.quality = "320k";
    }
    const hideSample = format === "best" || format === "opus";
    $("#sampleRateRow").hidden = hideSample;
    $("#audioQuality").disabled = !options.length;
    const notes = {
      mp3: "MP3 CBR 320 kbps por compatibilidad con el estéreo. Convertir a 320 no recupera la calidad perdida de YouTube.",
      m4a: "AAC directo en M4A. Buena compatibilidad en equipos modernos; la carátula se incrusta cuando el contenedor lo permite.",
      opus: "Opus a 48 kHz. Muchos estéreos de auto no leen Opus; la carátula puede no incrustarse y se avisará al terminar.",
      flac: "FLAC no añade fidelidad a una fuente de YouTube con pérdidas. Útil para archivo, no para el carro.",
      best: "Conserva el códec original sin recodificar. La extensión final depende de lo que entregue YouTube y puede no ser compatible con el estéreo.",
    };
    $("#formatNote").textContent = notes[format] || "";

    const container = $("#videoContainer").value;
    const isAvi = container === "avi";
    $("#keepOriginalRow").hidden = !isAvi;
    $("#allowTranscodeRow").hidden = isAvi;
    $("#videoAudioBitrateField").hidden = !isAvi;
    $("#videoNote").textContent = isAvi
      ? "AVI recodifica el video: tarda más y puede perder calidad. Es la opción más compatible con el estéreo SoundStream."
      : "MP4 se conserva sin recodificar cuando la fuente es H.264/AAC. Si no lo es, la descarga fallará salvo que autorices la recodificación.";
  }

  // ---------------------------------------------------------------- storage

  function mountLabel(mount) {
    const name = mount.label || mount.mountpoint;
    const free = mount.free != null ? formatBytes(mount.free) : "";
    const type = mount.fat32 ? "FAT32" : (mount.fstype || "");
    return `${name} — ${free} libres${type ? ` · ${type}` : ""}`;
  }

  function refreshStorageSelect() {
    if (!state.env) return;
    const select = $("#storageSelect");
    const current = ($("#destinationInput").value || "").trim();
    select.replaceChildren();
    const seen = new Set();
    const mounts = [...(state.env.mounts || [])];
    const homeMusic = `${state.env.home || ""}/Music`;
    if (homeMusic && !mounts.some((mount) => mount.mountpoint === homeMusic)) {
      mounts.push({
        mountpoint: homeMusic,
        label: "Música (predeterminada)",
        free: null,
        fstype: "",
        fat32: false,
      });
    }
    for (const mount of mounts) {
      if (!mount.mountpoint || seen.has(mount.mountpoint)) continue;
      seen.add(mount.mountpoint);
      const option = make("option", "", mountLabel(mount));
      option.value = mount.mountpoint;
      select.appendChild(option);
    }
    const custom = make("option", "", "Otra carpeta…");
    custom.value = "__custom__";
    select.appendChild(custom);
    if (seen.has(current)) select.value = current;
    else select.value = "__custom__";
  }

  function updateDestinationSelect() {
    const path = ($("#destinationInput").value || "").trim();
    const select = $("#storageSelect");
    const option = Array.from(select.options).find((item) => item.value === path);
    select.value = option ? path : "__custom__";
  }

  function renderStorageInfo(info, error = null) {
    const label = $("#storageLabel");
    const free = $("#storageFree");
    const fill = $("#storageBarFill");
    const warning = $("#storageFatWarning");
    if (error) {
      text(label, "Destino no válido");
      label.title = error;
      text(free, "—");
      fill.style.width = "0%";
      fill.className = "danger";
      warning.hidden = true;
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
    const creation = info.exists === false ? " · se creará" : "";
    text(label, `${type}${creation}`);
    label.title = info.path || "";
    text(free, info.free != null ? `${formatBytes(info.free)} libres de ${formatBytes(info.total)}` : "espacio desconocido");
    const percent = Math.max(0, Math.min(100, Number(info.percent_used) || 0));
    fill.style.width = `${percent}%`;
    fill.className = percent >= 90 ? "danger" : percent >= 75 ? "warn" : "";
    warning.hidden = !info.fat32;
  }

  async function checkDestination(showToastOnError = false) {
    const path = ($("#destinationInput").value || "").trim();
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
      // Cambiar de carpeta no convierte el perfil de formato en "personalizado".
      syncSettingsFromUI(false);
      checkDestination();
      updateSummary();
    }, 350);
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

  // ---------------------------------------------------------------- folder browser

  function openBrowser() {
    const dialog = $("#browserDialog");
    const start = ($("#destinationInput").value || "").trim() || (state.env && state.env.home) || "/";
    if (!dialog.open) dialog.showModal();
    loadBrowse(start);
  }

  async function loadBrowse(path) {
    const dialog = $("#browserDialog");
    if (!dialog.open) dialog.showModal();
    $("#browseLoading").hidden = false;
    $("#browseError").hidden = true;
    $("#browseError").textContent = "";
    $("#browseList").replaceChildren();
    $("#browseSelectBtn").disabled = true;
    state.browse.busy = true;
    try {
      const data = await api("/api/storage/browse", { method: "POST", body: { path } });
      state.browse.data = data;
      state.browse.path = data.path;
      state.browse.parent = data.parent;
      text($("#browsePath"), data.path);
      renderBreadcrumbs(data.path, data.roots || []);
      renderBrowseRoots(data.roots || []);
      renderBrowseEntries(data.entries || []);
      renderBrowseStorage(data.storage);
      $("#browseSelectBtn").disabled = false;
      $("#browseUpBtn").disabled = !data.parent;
    } catch (error) {
      state.browse.busy = false;
      $("#browseLoading").hidden = true;
      $("#browseError").hidden = false;
      $("#browseError").textContent = error.message;
      return;
    }
    state.browse.busy = false;
    $("#browseLoading").hidden = true;
  }

  function renderBreadcrumbs(path, roots = []) {
    const nav = $("#breadcrumbs");
    nav.replaceChildren();
    const homeRoot = (state.env && state.env.home) || "/";
    let rootPath = null;
    let rootLabel = "Inicio";
    for (const root of roots) {
      if (path === root.path || path.startsWith(root.path.replace(/\/$/, "") + "/")) {
        if (!rootPath || root.path.length > rootPath.length) {
          rootPath = root.path;
          rootLabel = root.label;
        }
      }
    }
    if (!rootPath) {
      rootPath = homeRoot;
      rootLabel = "Inicio";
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

  function renderBrowseRoots(roots) {
    const container = $("#browseRoots");
    container.replaceChildren();
    for (const root of roots) {
      const button = make("button", "browser-root", root.label);
      button.type = "button";
      button.title = root.path;
      button.addEventListener("click", () => loadBrowse(root.path));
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
    if (!info) {
      text($("#browseStorage"), "");
      return;
    }
    text($("#browseStorage"), info.free != null ? `${formatBytes(info.free)} libres` : "");
  }

  async function createFolderInBrowser() {
    if (!state.browse.path) return;
    const name = $("#newFolderName").value.trim();
    if (!name) {
      toast("Escribe un nombre para la nueva carpeta.", "warning");
      return;
    }
    try {
      const data = await api("/api/storage/create", {
        method: "POST",
        body: { parent: state.browse.path, name },
      });
      $("#newFolderName").value = "";
      toast(`Carpeta creada: ${data.path}`, "success");
      await loadBrowse(data.path);
    } catch (error) {
      toast(error.message, "error", "No se pudo crear la carpeta");
    }
  }

  // ---------------------------------------------------------------- engine

  function renderEngine() {
    const container = $("#engineStatus");
    container.replaceChildren();
    const deps = state.health ? state.health.dependencies : null;
    if (!deps) {
      container.appendChild(make("span", "engine-placeholder", "Motor no disponible"));
      return;
    }
    const required = [
      ["yt_dlp", "yt-dlp", true],
      ["ffmpeg", "FFmpeg", true],
      ["ffprobe", "FFprobe", true],
      ["deno", "deno", false],
    ];
    state.engineReady = required.filter(([, , mandatory]) => mandatory)
      .every(([key]) => deps[key] && deps[key].available);
    for (const [key, label, mandatory] of required) {
      const dep = deps[key] || { available: false };
      const chip = make("span", `engine-chip ${dep.available ? "ok" : mandatory ? "missing" : "optional"}`);
      chip.appendChild(make("span", "dot"));
      chip.appendChild(make("span", "", label));
      const version = dep.version || (dep.available ? "disponible" : "no instalado");
      chip.title = `${label}: ${version}${dep.path ? `\n${dep.path}` : ""}`;
      container.appendChild(chip);
    }
    if (!state.engineReady) {
      toast("Faltan yt-dlp, FFmpeg o FFprobe. Instálalos para poder descargar.", "error", "Dependencias incompletas");
    }
    updateDownloadButton();
  }

  // ---------------------------------------------------------------- inspection

  function setInspecting(active) {
    state.inspecting = active;
    $("#inspectBtn").disabled = active;
    $("#cancelInspectBtn").hidden = !active;
    $("#inspectStatus").hidden = !active;
    $("#inspectBtn").classList.toggle("is-loading", active);
    if (active) {
      text($("#inspectStatusText"), "Analizando la URL de YouTube…");
      $("#playlistSkeleton").hidden = false;
      $("#playlistEmpty").hidden = true;
      $("#inspectError").hidden = true;
      $("#trackList").hidden = true;
      $("#playlistToolbar").hidden = true;
      $("#selectionSummary").hidden = true;
      $("#filterEmpty").hidden = true;
      text($("#playlistTitle"), "Analizando…");
      text($("#playlistSubtitle"), "Obteniendo la lista de videos. Esto puede tardar unos segundos.");
      $("#playlistBadges").replaceChildren();
    } else {
      $("#playlistSkeleton").hidden = true;
    }
    updateDownloadButton();
  }

  function stopInspectionTimer() {
    if (state.inspectTimer) {
      window.clearTimeout(state.inspectTimer);
      state.inspectTimer = null;
    }
  }

  async function analyzeUrl(event) {
    if (event) event.preventDefault();
    if (state.inspecting) return;
    const url = $("#urlInput").value.trim();
    if (!url) {
      toast("Pega una URL de YouTube para analizarla.", "warning");
      $("#urlInput").focus();
      return;
    }
    try {
      const parsed = new URL(url);
      if (!["http:", "https:"].includes(parsed.protocol)) throw new Error();
    } catch (error) {
      toast("La URL no tiene un formato válido. Debe empezar por https://", "error");
      $("#urlInput").focus();
      return;
    }
    stopInspectionTimer();
    state.inspectId = null;
    state.items = [];
    state.selected.clear();
    state.rowById.clear();
    state.focusedKey = null;
    $("#trackList").replaceChildren();
    $("#playlistBadges").replaceChildren();
    $("#inspectError").hidden = true;
    $("#filterEmpty").hidden = true;
    $("#selectionSummary").hidden = true;
    $("#playlistToolbar").hidden = true;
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
      if (data.status === "running") {
        state.inspectTimer = window.setTimeout(pollInspection, 700);
        return;
      }
      if (data.status === "completed") {
        finishInspection(data.result, data.warnings || []);
        return;
      }
      if (data.status === "cancelled") {
        setInspecting(false);
        handleInspectionError("Análisis cancelado.");
        return;
      }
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
    } catch (error) {
      toast(error.message, "warning");
    }
  }

  function handleInspectionError(message) {
    stopInspectionTimer();
    state.inspectId = null;
    state.items = [];
    state.selected.clear();
    state.rowById.clear();
    setInspecting(false);
    $("#cancelInspectBtn").disabled = false;
    $("#playlistEmpty").hidden = true;
    $("#inspectError").hidden = false;
    text($("#inspectErrorMessage"), message);
    text($("#playlistTitle"), "Sin resultados");
    text($("#playlistSubtitle"), "Revisa la URL e inténtalo de nuevo.");
    $("#playlistBadges").replaceChildren();
    $("#playlistToolbar").hidden = true;
    $("#selectionSummary").hidden = true;
    updateDownloadButton();
    updateSummary();
  }

  function finishInspection(result, warnings) {
    stopInspectionTimer();
    state.inspectId = null;
    setInspecting(false);
    $("#cancelInspectBtn").disabled = false;
    if (!result) {
      handleInspectionError("El análisis terminó sin datos.");
      return;
    }
    state.playlist = result.playlist || { title: "Playlist", count: 0, known_duration: 0 };
    state.items = (result.entries || []).map((item, index) => ({
      ...item,
      key: item.video_id ? `${item.video_id}:${index}` : `u:${index}`,
    }));
    state.selected = new Set(state.items.filter((item) => item.available).map((item) => item.key));
    state.filter = "";
    $("#searchInput").value = "";
    state.focusedKey = null;
    renderPlaylist();
    updateSummary();
    updateDownloadButton();
    const warn = [...new Set([...(warnings || []), ...(result.warnings || [])].filter(Boolean))];
    if (warn.length) toast(warn.join(" "), "warning", "Avisos del análisis");
    if (!state.items.length) {
      $("#playlistEmpty").hidden = false;
      $("#playlistEmpty h3").textContent = "La lista está vacía";
      $("#playlistEmpty p").textContent = "No se encontraron videos disponibles en esta URL.";
      $("#trackList").hidden = true;
    }
    if (result.entries && result.entries.length) {
      $("#playlistScroll").scrollTop = 0;
    }
  }

  function renderPlaylist() {
    const playlist = state.playlist || { title: "Playlist", count: 0 };
    text($("#playlistTitle"), playlist.title || "Playlist");
    const summary = itemDurationSummary(state.items);
    const known = summary.known || playlist.known_duration || 0;
    const countLabel = state.items.length === 1 ? "video" : "videos";
    const parts = [
      `${state.items.length} ${countLabel}`,
      `Duración conocida ${formatDurationLong(known)}`,
    ];
    if (playlist.uploader) parts.push(playlist.uploader);
    if (playlist.truncated) parts.push("lista limitada");
    text($("#playlistSubtitle"), parts.join(" · "));
    $("#playlistEmpty").hidden = state.items.length > 0;
    $("#playlistToolbar").hidden = state.items.length === 0;
    $("#selectionSummary").hidden = state.items.length === 0;
    $("#inspectError").hidden = true;
    $("#filterEmpty").hidden = true;
    $("#playlistSkeleton").hidden = true;
    $("#trackList").hidden = state.items.length === 0;

    const badges = $("#playlistBadges");
    badges.replaceChildren();
    const totalBadge = make("span", "badge accent", "");
    totalBadge.appendChild(icon("list"));
    totalBadge.appendChild(make("span", "", `${state.items.length} ${state.items.length === 1 ? "video" : "videos"}`));
    badges.appendChild(totalBadge);
    const durationBadge = make("span", "badge");
    durationBadge.appendChild(icon("clock"));
    durationBadge.appendChild(make("span", "", formatDurationLong(known)));
    badges.appendChild(durationBadge);
    const unavailable = state.items.filter((item) => !item.available).length;
    if (unavailable) {
      const badge = make("span", "badge", "");
      badge.appendChild(icon("alert"));
      badge.appendChild(make("span", "", `${unavailable} no disponibles`));
      badges.appendChild(badge);
    }
    if (playlist.truncated) {
      const badge = make("span", "badge", "");
      badge.appendChild(icon("info"));
      badge.appendChild(make("span", "", "Lista limitada"));
      badges.appendChild(badge);
    }

    const list = $("#trackList");
    list.replaceChildren();
    state.rowById.clear();
    const fragment = document.createDocumentFragment();
    let firstAvailable = null;
    state.items.forEach((item) => {
      const row = TRACK_TEMPLATE.content.firstElementChild.cloneNode(true);
      row.dataset.key = item.key;
      row.dataset.search = normalizeSearch(`${item.title} ${item.artist} ${item.channel}`);
      row.setAttribute("aria-label", `${item.title}${item.artist ? `, ${item.artist}` : ""}`);
      row.classList.toggle("is-unavailable", !item.available);
      if (!item.available) row.setAttribute("aria-disabled", "true");
      row.tabIndex = -1;
      if (item.available && !firstAvailable) firstAvailable = row;
      const check = row.querySelector(".checkbox-box");
      if (item.available && state.selected.has(item.key)) {
        row.classList.add("is-selected");
        row.setAttribute("aria-selected", "true");
      } else {
        row.classList.remove("is-selected");
        row.setAttribute("aria-selected", "false");
      }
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
      const subtitleParts = [];
      if (item.artist) subtitleParts.push(item.artist);
      if (item.channel && item.channel !== item.artist) subtitleParts.push(item.channel);
      row.querySelector(".track-subtitle").textContent = subtitleParts.join(" · ") || "Canal desconocido";
      const stateLabel = row.querySelector(".track-state");
      if (!item.available) {
        stateLabel.textContent = item.availability && item.availability !== "unavailable" ? item.availability : "No disponible";
      } else {
        stateLabel.textContent = "";
      }
      if (check) check.title = item.available ? "Alternar selección" : "No disponible";
      state.rowById.set(item.key, row);
      fragment.appendChild(row);
    });
    list.appendChild(fragment);
    if (firstAvailable) firstAvailable.tabIndex = 0;
    updateFilterState();
  }

  function toggleItem(key) {
    const item = state.items.find((entry) => entry.key === key);
    if (!item || !item.available) return;
    if (state.selected.has(key)) state.selected.delete(key);
    else state.selected.add(key);
    const row = state.rowById.get(key);
    if (row) {
      const selected = state.selected.has(key);
      row.classList.toggle("is-selected", selected);
      row.setAttribute("aria-selected", selected ? "true" : "false");
    }
    updateSummary();
    updateDownloadButton();
  }

  function setSelection(mode) {
    const available = state.items.filter((item) => item.available);
    if (mode === "all") state.selected = new Set(available.map((item) => item.key));
    else if (mode === "none") state.selected.clear();
    else if (mode === "invert") {
      const next = new Set();
      for (const item of available) if (!state.selected.has(item.key)) next.add(item.key);
      state.selected = next;
    }
    updateRowSelection();
    updateSummary();
    updateDownloadButton();
  }

  function selectVisible() {
    let count = 0;
    for (const item of state.items) {
      if (!item.available) continue;
      const row = state.rowById.get(item.key);
      if (row && !row.classList.contains("is-filtered")) {
        state.selected.add(item.key);
        count += 1;
      }
    }
    updateRowSelection();
    updateSummary();
    updateDownloadButton();
    toast(`${count} canción(es) visibles seleccionadas.`, "success");
  }

  function updateRowSelection() {
    for (const [key, row] of state.rowById.entries()) {
      const selected = state.selected.has(key);
      row.classList.toggle("is-selected", selected);
      row.setAttribute("aria-selected", selected ? "true" : "false");
    }
  }

  function applyFilter() {
    state.filter = normalizeSearch($("#searchInput").value);
    updateFilterState();
  }

  function updateFilterState() {
    let visible = 0;
    for (const item of state.items) {
      const row = state.rowById.get(item.key);
      if (!row) continue;
      const matches = !state.filter || row.dataset.search.includes(state.filter);
      row.classList.toggle("is-filtered", !matches);
      if (matches) visible += 1;
    }
    text($("#filterCount"), state.items.length ? `${visible} de ${state.items.length}` : "");
    $("#filterEmpty").hidden = !(state.items.length > 0 && visible === 0 && state.filter);
    $("#trackList").hidden = state.items.length === 0;
    if (state.focusedKey) {
      const focused = state.rowById.get(state.focusedKey);
      if (focused && focused.classList.contains("is-filtered")) state.focusedKey = null;
    }
  }

  function visibleRows() {
    return state.items
      .map((item) => state.rowById.get(item.key))
      .filter((row) => row && !row.classList.contains("is-filtered"));
  }

  function moveFocus(currentRow, direction) {
    const rows = visibleRows();
    if (!rows.length) return;
    const current = rows.indexOf(currentRow);
    let next = current < 0 ? 0 : current + direction;
    next = Math.max(0, Math.min(rows.length - 1, next));
    focusRow(rows[next]);
  }

  function focusRow(row) {
    if (!row) return;
    for (const entry of state.rowById.values()) entry.tabIndex = -1;
    row.tabIndex = 0;
    row.focus();
    state.focusedKey = row.dataset.key;
  }

  function handleTrackKeydown(event) {
    const row = event.target.closest(".track-row");
    if (!row) return;
    if (event.key === " " || event.key === "Enter") {
      event.preventDefault();
      toggleItem(row.dataset.key);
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

  // ---------------------------------------------------------------- summary

  function updateSummary() {
    if (!state.settings) return;
    const estimate = estimateSelected();
    const duration = itemDurationSummary(estimate.items);
    text($("#selectedCount"), state.selected.size);
    text($("#selectedLabel"), state.selected.size === 1 ? "seleccionada" : "seleccionadas");
    text($("#selectedDuration"), formatDurationLong(duration.known || 0));
    const sizeText = estimate.bytes > 0 ? `≈ ${formatBytes(estimate.bytes)}` : "—";
    text($("#estimatedSize"), sizeText);
    const unknown = $("#unknownDurations");
    if (duration.unknown > 0) {
      unknown.hidden = false;
      text(unknown, `+${duration.unknown} sin duración`);
    } else {
      unknown.hidden = true;
    }
    const countPhrase = state.selected.size === 1
      ? "1 canción seleccionada"
      : `${state.selected.size} canciones seleccionadas`;
    text($("#downloadEstimate"), countPhrase);
    text($("#downloadSize"), sizeText);
    updateDownloadButton();
  }

  function updateDownloadButton() {
    const button = $("#downloadBtn");
    if (!button) return;
    if (!state.settings) {
      button.disabled = true;
      text($("#downloadBtnLabel"), "Descargar");
      $("#downloadHint").textContent = "Cargando preferencias…";
      return;
    }
    const count = state.selected.size;
    const label = $("#downloadBtnLabel");
    const hint = $("#downloadHint");
    const active = state.job && ["queued", "running", "cancelling"].includes(state.job.status);
    const estimate = estimateSelected();
    let reason = "";
    if (!state.engineReady) reason = "Faltan dependencias obligatorias (yt-dlp, FFmpeg o FFprobe).";
    else if (active) reason = "Espera a que termine el trabajo actual.";
    else if (state.inspecting) reason = "Analizando la lista…";
    else if (!state.items.length) reason = "Analiza una playlist para comenzar.";
    else if (!count) reason = "Selecciona al menos una canción.";
    else if (!state.destination.valid) reason = "Revisa la carpeta de destino.";
    else if (state.destination.info && state.destination.info.free != null && estimate.bytes > state.destination.info.free) {
      reason = "El espacio libre parece insuficiente para la selección actual.";
    } else if (state.settings.duplicates.policy === "replace") reason = "Se pedirá confirmación antes de reemplazar archivos.";
    else reason = `${state.settings.mode === "audio" ? "Audio" : "Video"} · ${state.settings.profile === "custom" ? "ajustes personalizados" : (profileById(state.settings.profile)?.name || "perfil")}`;
    const disabled = Boolean(reason.startsWith("Faltan") || reason.startsWith("Analizando") || reason.startsWith("Analiza")
      || reason.startsWith("Selecciona") || reason.startsWith("Revisa") || reason.startsWith("Espera") || reason.startsWith("El espacio"));
    button.disabled = disabled;
    if (active) {
      text(label, "Trabajo en curso");
    } else if (count) {
      text(label, `Descargar ${count} ${count === 1 ? "canción" : "canciones"}`);
    } else {
      text(label, "Descargar");
    }
    if (hint) text(hint, reason);
  }

  // ---------------------------------------------------------------- job

  function setJobPanelVisible() {
    $("#jobPanel").hidden = false;
    $("#logPanel").hidden = false;
  }

  function resetJobView() {
    state.job = null;
    state.jobId = null;
    state.jobRows.clear();
    state.logs = [];
    state.logCursor = 0;
    state.lastJobStatus = null;
    $("#jobItemList").replaceChildren();
    $("#logList").replaceChildren();
    $("#jobSummary").hidden = true;
    $("#jobSummary").replaceChildren();
    text($("#jobTitle"), "Preparando trabajo…");
    text($("#jobSubtitle"), "");
    text($("#jobStatus"), "En cola");
    text($("#jobPercent"), "0%");
    $("#jobProgressBar").style.width = "0%";
    text($("#jobCurrent"), "Esperando turno…");
    text($("#jobCounts"), "");
    text($("#jobTiming"), "");
    text($("#jobSpeed"), "—");
    text($("#jobEta"), "—");
    text($("#jobElapsed"), "0:00");
    $("#cancelJobBtn").hidden = false;
    $("#cancelJobBtn").disabled = false;
    $("#retryFailedBtn").hidden = true;
    $("#openFolderBtn").hidden = true;
    $("#exportSummaryBtn").hidden = true;
    $("#logEmpty").hidden = false;
    setLogCollapsed(false);
    updateLogCounter();
  }

  function startJob(jobId) {
    stopJobPolling();
    state.jobId = jobId;
    localStorage.setItem("ytmw.lastJob", jobId);
    setJobPanelVisible();
    updateDownloadButton();
    pollJob();
    $("#jobPanel").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function stopJobPolling() {
    if (state.jobTimer) {
      window.clearTimeout(state.jobTimer);
      state.jobTimer = null;
    }
    if (state.jobAbort) {
      state.jobAbort.abort();
      state.jobAbort = null;
    }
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
      renderJob(job);
      const active = ["queued", "running", "cancelling"].includes(job.status);
      if (active) {
        const delay = job.status === "queued" ? 900 : (document.hidden ? 2500 : 750);
        state.jobTimer = window.setTimeout(pollJob, delay);
      } else {
        stopJobPolling();
        // Conserva el último trabajo en el almacenamiento local para que al
        // recargar se pueda consultar el resumen mientras el servidor siga vivo.
        if (previousStatus && previousStatus !== job.status) {
          if (job.status === "completed") toast("Todas las canciones se procesaron correctamente.", "success", "Trabajo completado");
          else if (job.status === "completed_with_errors") toast("El trabajo terminó con errores. Puedes reintentar solo las fallidas.", "warning", "Trabajo completado con errores");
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
        return;
      }
      toast(error.message, "error", "No se pudo consultar el progreso");
      state.jobTimer = window.setTimeout(pollJob, 2500);
    } finally {
      state.jobAbort = null;
    }
  }

  const ITEM_STATUS_LABEL = {
    pending: "Pendiente",
    inspecting: "Inspeccionando",
    downloading: "Descargando",
    converting: "Convirtiendo",
    enriching: "Enriqueciendo",
    tagging: "Etiquetando",
    validating: "Validando",
    saving: "Guardando",
    completed: "Listo",
    skipped: "Omitida",
    failed: "Error",
    cancelled: "Cancelada",
  };

  function renderJob(job) {
    setJobPanelVisible();
    if (state.jobRows.size && state.job && state.job.job_id !== job.job_id) {
      state.jobRows.clear();
      $("#jobItemList").replaceChildren();
    }
    const config = job.config || {};
    const playlistTitle = config.playlist_title || "Descarga";
    text($("#jobTitle"), playlistTitle);
    const itemCount = job.counts?.total || 0;
    text($("#jobSubtitle"), `${job.summary?.destination || config.output?.directory || ""} · ${itemCount} ${itemCount === 1 ? "elemento" : "elementos"}`);
    text($("#jobStatus"), job.status_label || job.status);
    const percent = Math.max(0, Math.min(100, Number(job.progress?.percent) || 0));
    text($("#jobPercent"), `${Math.round(percent)}%`);
    $("#jobProgressBar").style.width = `${percent}%`;
    const indeterminate = Boolean(job.progress?.current_item_indeterminate) && ["running", "cancelling"].includes(job.status);
    $("#jobProgressTrack").classList.toggle("is-indeterminate", indeterminate);
    $("#jobProgressTrack").setAttribute("aria-valuenow", String(Math.round(percent)));
    const current = job.progress?.current_item_title
      ? `${job.progress.current_item_title}${job.progress.current_stage_label ? ` · ${job.progress.current_stage_label}` : ""}`
      : job.status === "queued" ? "Esperando turno…" : job.status === "completed" ? "Trabajo finalizado" : job.status_label;
    text($("#jobCurrent"), current);
    const counts = job.counts || {};
    const failedLabel = (counts.failed || 0) === 1 ? "error" : "errores";
    const skippedLabel = (counts.skipped || 0) === 1 ? "omitida" : "omitidas";
    text($("#jobCounts"), `${counts.processed || 0}/${counts.total || 0} procesadas${counts.failed ? ` · ${counts.failed} ${failedLabel}` : ""}${counts.skipped ? ` · ${counts.skipped} ${skippedLabel}` : ""}`);
    text($("#jobTiming"), "");
    text($("#jobSpeed"), formatSpeed(job.progress?.download_speed));
    text($("#jobEta"), job.progress?.eta_seconds != null ? formatEta(job.progress.eta_seconds) : "—");
    text($("#jobElapsed"), elapsedClock(job.progress?.elapsed_seconds || 0));
    const active = ["queued", "running", "cancelling"].includes(job.status);
    $("#cancelJobBtn").hidden = !active;
    $("#cancelJobBtn").disabled = job.status === "cancelling";
    const terminal = ["completed", "completed_with_errors", "cancelled", "failed"].includes(job.status);
    $("#retryFailedBtn").hidden = !(terminal && (counts.failed || 0) > 0);
    $("#openFolderBtn").hidden = !terminal;
    $("#exportSummaryBtn").hidden = !terminal;
    renderJobItems(job);
    renderSummary(job, terminal);
    if (terminal) setLogCollapsed(false);
  }

  function ensureJobRow(item) {
    let row = state.jobRows.get(item.item_id);
    if (row) return row;
    row = JOB_TEMPLATE.content.firstElementChild.cloneNode(true);
    row.dataset.itemId = item.item_id;
    const img = row.querySelector("img");
    if (item.thumbnail) {
      img.src = item.thumbnail;
      img.addEventListener("error", () => { img.hidden = true; }, { once: true });
    } else {
      img.hidden = true;
    }
    $("#jobItemList").appendChild(row);
    state.jobRows.set(item.item_id, row);
    return row;
  }

  function renderJobItems(job) {
    const list = $("#jobItemList");
    const known = new Set();
    for (const item of job.items || []) {
      known.add(item.item_id);
      const row = ensureJobRow(item);
      row.querySelector(".job-item-title").textContent = item.title || "Sin título";
      const status = item.status || "pending";
      const statusNode = row.querySelector(".job-item-status");
      statusNode.textContent = ITEM_STATUS_LABEL[status] || status;
      statusNode.className = `job-item-status ${status}`;
      const progress = item.progress || {};
      let stage = progress.current_stage_label || "";
      if (status === "failed") stage = item.error?.message || "Error";
      else if (status === "completed") stage = `Listo${describeOutputs(item.outputs)}`;
      else if (status === "skipped") stage = `${item.message || "Ya existe"}${describeOutputs(item.outputs)}`;
      else if (status === "cancelled") stage = item.message || "Cancelado";
      else if (status === "pending") stage = "Pendiente";
      else if (item.message) stage = item.message;
      if (status === "downloading" && progress.downloaded_bytes != null) {
        const downloaded = formatBytes(progress.downloaded_bytes);
        const total = progress.total_bytes != null ? ` / ${formatBytes(progress.total_bytes)}` : "";
        stage = `${stage} · ${downloaded}${total}`;
      }
      const stageNode = row.querySelector(".job-item-stage");
      stageNode.textContent = stage;
      stageNode.title = stage;
      const mini = row.querySelector(".mini-progress");
      const miniFill = mini.firstElementChild;
      let itemPercent = progress.percent;
      if (["completed", "skipped"].includes(status)) itemPercent = 100;
      if (itemPercent != null) {
        mini.classList.remove("is-indeterminate");
        miniFill.style.width = `${Math.max(0, Math.min(100, itemPercent))}%`;
      } else {
        mini.classList.add("is-indeterminate");
        miniFill.style.width = "";
      }
      const percentNode = row.querySelector(".job-item-percent");
      text(percentNode, itemPercent != null ? `${Math.round(itemPercent)}%` : "");
      const metaNode = row.querySelector(".job-item-speed");
      if (status === "downloading" && (progress.speed || progress.eta_seconds != null)) {
        const pieces = [];
        if (progress.speed) pieces.push(formatSpeed(progress.speed));
        if (progress.eta_seconds != null) pieces.push(`ETA ${formatEta(progress.eta_seconds)}`);
        text(metaNode, pieces.join(" · "));
      } else if (item.outputs && item.outputs.length) {
        text(metaNode, formatBytes(item.outputs.reduce((sum, output) => sum + (output.size || 0), 0)));
      } else {
        text(metaNode, "");
      }
      const errorNode = row.querySelector(".job-item-error");
      const displayError = ["cancelled", "skipped"].includes(status)
        ? null
        : (item.error || (item.warnings && item.warnings.length ? { message: item.warnings.join(" ") } : null));
      rowsError(errorNode, displayError);
    }
    for (const [itemId, row] of state.jobRows.entries()) {
      if (!known.has(itemId)) {
        row.remove();
        state.jobRows.delete(itemId);
      }
    }
    if (!job.items || !job.items.length) {
      list.replaceChildren(make("li", "browser-empty", "No hay elementos en este trabajo."));
    }
  }

  function rowsError(node, error) {
    if (!error || !error.message) {
      node.hidden = true;
      node.textContent = "";
      node.title = "";
      return;
    }
    node.hidden = false;
    const prefix = error.code ? "Error" : "Aviso";
    node.textContent = `${prefix}: ${error.message}`;
    node.title = error.detail ? `${error.message}\n${error.detail}` : error.message;
  }

  function renderSummary(job, terminal) {
    const summary = $("#jobSummary");
    if (!terminal) {
      summary.hidden = true;
      return;
    }
    summary.hidden = false;
    summary.replaceChildren();
    const block = make("div", "summary-block");
    block.appendChild(make("h3", "", "Resumen del trabajo"));
    const completed = job.counts.completed || 0;
    const failed = job.counts.failed || 0;
    const skipped = job.counts.skipped || 0;
    const cancelled = job.counts.cancelled || 0;
    block.appendChild(make("p", "", `${completed} ${completed === 1 ? "completada" : "completadas"} · ${failed} ${failed === 1 ? "fallida" : "fallidas"} · ${skipped} ${skipped === 1 ? "omitida" : "omitidas"} · ${cancelled} ${cancelled === 1 ? "cancelada" : "canceladas"}`));
    const path = make("p", "summary-path", job.summary?.destination || "");
    block.appendChild(path);
    const copyPath = make("button", "text-button", "");
    copyPath.type = "button";
    copyPath.appendChild(icon("copy"));
    copyPath.appendChild(make("span", "", "Copiar ruta"));
    copyPath.addEventListener("click", () => copyText(job.summary?.destination || "", "Ruta copiada."));
    block.appendChild(copyPath);
    summary.appendChild(block);
    const files = make("div", "summary-files");
    const list = job.summary?.files || [];
    if (!list.length) files.appendChild(make("p", "field-note", "No se generó ningún archivo nuevo."));
    for (const file of list) {
      const row = make("div", "summary-file");
      row.appendChild(icon("check-circle"));
      const name = make("span", "", file.path || "");
      name.title = file.path || "";
      row.appendChild(name);
      row.appendChild(make("small", "", describeFile(file)));
      files.appendChild(row);
    }
    summary.appendChild(files);
  }

  function describeOutputs(outputs) {
    if (!outputs || !outputs.length) return "";
    const parts = outputs.map((output) => {
      const rawKind = String(output.kind || output.format || "").toUpperCase();
      const kind = rawKind === "ORIGINAL" ? "MP4" : rawKind;
      const details = (output.validation && output.validation.details) || {};
      if (details.width && details.height) return `${kind} ${details.width}×${details.height}`;
      if (details.bitrate_kbps) return `${kind} ${Math.round(details.bitrate_kbps)} kbps`;
      return kind;
    }).filter(Boolean);
    return parts.length ? ` · ${parts.join(" · ")}` : "";
  }

  function describeFile(file) {
    const details = file.details || {};
    const pieces = [];
    if (file.kind) pieces.push(String(file.kind).toUpperCase() === "ORIGINAL" ? "MP4" : String(file.kind).toUpperCase());
    if (details.width && details.height) pieces.push(`${details.width}×${details.height}`);
    if (details.bitrate_kbps) pieces.push(`${Math.round(details.bitrate_kbps)} kbps`);
    if (details.sample_rate) pieces.push(`${(Number(details.sample_rate) / 1000).toFixed(1)} kHz`);
    if (file.cover_embedded) pieces.push("carátula");
    pieces.push(formatBytes(file.size));
    return pieces.join(" · ");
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

  async function cancelJob() {
    if (!state.jobId || !state.job) return;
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
    } catch (error) {
      toast(error.message, "error", "No se pudo cancelar");
    }
  }

  async function retryFailed() {
    if (!state.jobId) return;
    try {
      const data = await api(`/api/jobs/${state.jobId}/retry`, { method: "POST", body: {} });
      resetJobView();
      toast("Reintentando solo las canciones fallidas.", "info");
      startJob(data.job_id);
    } catch (error) {
      toast(error.message, "error", "No se pudo reintentar");
    }
  }

  // ---------------------------------------------------------------- logs

  function setLogCollapsed(collapsed) {
    $("#logBody").hidden = collapsed;
    $("#logToggle").setAttribute("aria-expanded", String(!collapsed));
    const chevron = $("#logChevron use");
    if (chevron) chevron.setAttribute("href", collapsed ? "#i-chevron-right" : "#i-chevron-down");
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
      if (list.firstElementChild) list.firstElementChild.remove();
    }
    while (list.children.length > 1600) list.firstElementChild.remove();
    if (logData.next_cursor != null) state.logCursor = logData.next_cursor;
    $("#logEmpty").hidden = list.children.length > 0;
    updateLogCounter();
    if ($("#logAutoscroll").checked) {
      const body = $("#logBody");
      body.scrollTop = body.scrollHeight;
    }
  }

  function updateLogCounter() {
    text($("#logCounter"), state.logs.length);
  }

  function applyLogFilter(level) {
    state.logLevel = level;
    $$("#logFilters .chip").forEach((chip) => chip.classList.toggle("is-active", chip.dataset.level === level));
    $$("#logList .log-entry").forEach((row) => {
      row.classList.toggle("is-hidden", !logMatchesLevel(row.dataset.level));
    });
    const visible = state.logs.filter((entry) => logMatchesLevel(entry.level)).length;
    text($("#logCounter"), visible);
  }

  function visibleLogText() {
    return state.logs
      .filter((entry) => logMatchesLevel(entry.level))
      .map((entry) => `[${logTime(entry.ts)}] ${entry.level} ${entry.message}`)
      .join("\n");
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

  function exportSummary() {
    if (!state.job) return;
    const copy = { exported_at: new Date().toISOString(), ...state.job };
    delete copy.logs;
    downloadBlobText(`ytmusic-web-${state.job.job_id.slice(0, 8)}.json`, JSON.stringify(copy, null, 2), "application/json");
    toast("Resumen exportado.", "success");
  }

  // ---------------------------------------------------------------- download

  async function beginDownload() {
    if (!state.settings) return;
    if (state.job && ["queued", "running", "cancelling"].includes(state.job.status)) {
      toast("Espera a que termine el trabajo actual.", "warning");
      return;
    }
    syncSettingsFromUI(false);
    const estimate = estimateSelected();
    if (!state.items.length) {
      toast("Analiza una playlist antes de descargar.", "warning");
      return;
    }
    if (!state.selected.size) {
      toast("Selecciona al menos una canción.", "warning");
      return;
    }
    if (!state.engineReady) {
      toast("Faltan dependencias obligatorias para descargar.", "error");
      return;
    }
    await checkDestination();
    if (!state.destination.valid) {
      toast("Revisa la carpeta de destino antes de descargar.", "error");
      return;
    }
    let confirmedReplace = false;
    if (state.settings.duplicates.policy === "replace") {
      confirmedReplace = await confirmAction({
        title: "Reemplazar archivos existentes",
        message: `Se sobrescribirán archivos con el mismo nombre en:\n${state.settings.output.directory}\n\nEsta acción no se puede deshacer. ¿Continuar?`,
        accept: "Reemplazar y descargar",
        danger: true,
      });
      if (!confirmedReplace) return;
    }
    const button = $("#downloadBtn");
    button.disabled = true;
    const payload = {
      items: estimate.items.map((item) => ({
        id: item.video_id || item.id,
        video_id: item.video_id || item.id,
        title: item.title,
        artist: item.artist,
        channel: item.channel,
        url: item.url,
        duration: item.duration,
        thumbnail: item.thumbnail,
        available: item.available,
      })),
      mode: state.settings.mode,
      profile: state.settings.profile,
      playlist_title: state.playlist?.title || "",
      audio: state.settings.audio,
      video: state.settings.video,
      output: state.settings.output,
      duplicates: state.settings.duplicates,
      confirm_replace: confirmedReplace,
    };
    try {
      await savePreferences(settingsPayload(), true);
      const data = await api("/api/jobs", { method: "POST", body: payload });
      resetJobView();
      toast(`${data.items} canción(es) en cola.`, "info", "Trabajo creado");
      startJob(data.job_id);
    } catch (error) {
      toast(error.message, "error", "No se pudo crear el trabajo");
      if (error.details && error.details.estimate) {
        console.warn("Estimación del servidor", error.details.estimate);
      }
      updateDownloadButton();
    }
  }

  // ---------------------------------------------------------------- events

  function bindEvents() {
    $("#themeToggle").addEventListener("click", cycleTheme);
    $("#inspectForm").addEventListener("submit", analyzeUrl);
    $("#urlInput").addEventListener("input", () => {
      $("#clearUrlBtn").hidden = !$("#urlInput").value;
    });
    $("#clearUrlBtn").addEventListener("click", () => {
      $("#urlInput").value = "";
      $("#clearUrlBtn").hidden = true;
      $("#urlInput").focus();
    });
    $("#cancelInspectBtn").addEventListener("click", cancelInspection);

    $("#searchInput").addEventListener("input", () => {
      window.clearTimeout(state.filterTimer);
      state.filterTimer = window.setTimeout(applyFilter, 120);
    });
    $("#selectVisibleBtn").addEventListener("click", selectVisible);
    $("#clearFilterBtn").addEventListener("click", () => {
      $("#searchInput").value = "";
      applyFilter();
      $("#searchInput").focus();
    });
    $$("[data-select]").forEach((button) => {
      button.addEventListener("click", () => setSelection(button.dataset.select));
    });
    $("#trackList").addEventListener("click", (event) => {
      const row = event.target.closest(".track-row");
      if (row) toggleItem(row.dataset.key);
    });
    $("#trackList").addEventListener("keydown", handleTrackKeydown);
    $("#trackList").addEventListener("focusin", (event) => {
      const row = event.target.closest(".track-row");
      if (row) {
        state.focusedKey = row.dataset.key;
        for (const entry of state.rowById.values()) entry.tabIndex = entry === row ? 0 : -1;
      }
    });

    $$("#modeControl button").forEach((button) => {
      button.addEventListener("click", () => setMode(button.dataset.mode));
    });
    const configIds = [
      "audioFormat", "audioQuality", "sampleRate", "channels", "coverToggle", "enrichToggle",
      "videoContainer", "videoQuality", "maxHeight", "maxFps", "videoAudioBitrate",
      "keepOriginalToggle", "alsoMp3Toggle", "allowTranscodeToggle", "organization",
      "asciiToggle", "duplicatePolicy",
    ];
    for (const id of configIds) {
      const element = $(`#${id}`);
      if (!element) continue;
      element.addEventListener("change", () => {
        syncSettingsFromUI();
        updateFormatControls();
        updateSummary();
        updateDownloadButton();
        if (id === "duplicatePolicy" && element.value === "replace") {
          toast("Se pedirá confirmación antes de sobrescribir archivos.", "warning");
        }
      });
    }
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
      if (value === "__custom__") {
        $("#destinationInput").focus();
        $("#destinationInput").select();
        return;
      }
      $("#destinationInput").value = value;
      state.destination.valid = false;
      updateDownloadButton();
      syncSettingsFromUI(false);
      checkDestination();
    });
    $("#refreshStorageBtn").addEventListener("click", () => refreshStorage(true));
    $("#browseBtn").addEventListener("click", openBrowser);

    $("#downloadBtn").addEventListener("click", beginDownload);
    $("#cancelJobBtn").addEventListener("click", cancelJob);
    $("#retryFailedBtn").addEventListener("click", retryFailed);
    $("#openFolderBtn").addEventListener("click", async () => {
      const path = state.job?.summary?.destination || state.job?.config?.output?.directory;
      if (!path) return;
      try {
        await api("/api/storage/open", { method: "POST", body: { path } });
        toast("Carpeta abierta en el gestor de archivos.", "success");
      } catch (error) {
        toast(error.message, "error", "No se pudo abrir la carpeta");
      }
    });
    $("#exportSummaryBtn").addEventListener("click", exportSummary);

    $("#logToggle").addEventListener("click", () => {
      const expanded = $("#logToggle").getAttribute("aria-expanded") === "true";
      setLogCollapsed(expanded);
    });
    $$("#logFilters .chip").forEach((chip) => {
      chip.addEventListener("click", () => applyLogFilter(chip.dataset.level));
    });
    $("#copyLogsBtn").addEventListener("click", () => copyText(visibleLogText(), "Registro copiado."));
    $("#exportLogsBtn").addEventListener("click", () => {
      const content = visibleLogText();
      if (!content) {
        toast("No hay líneas para exportar con el filtro actual.", "warning");
        return;
      }
      downloadBlobText(`ytmusic-web-log-${state.job ? state.job.job_id.slice(0, 8) : "local"}.txt`, `${content}\n`);
    });

    $("#browserCloseBtn").addEventListener("click", () => $("#browserDialog").close());
    $("#browseCancelBtn").addEventListener("click", () => $("#browserDialog").close());
    $("#browseUpBtn").addEventListener("click", () => {
      if (state.browse.parent) loadBrowse(state.browse.parent);
    });
    $("#browseSelectBtn").addEventListener("click", () => {
      if (!state.browse.path) return;
      $("#destinationInput").value = state.browse.path;
      $("#browserDialog").close();
      syncSettingsFromUI(false);
      updateDestinationSelect();
      checkDestination(true);
    });
    $("#createFolderBtn").addEventListener("click", createFolderInBrowser);
    $("#newFolderName").addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        createFolderInBrowser();
      }
    });
    $("#browserDialog").addEventListener("close", () => {
      state.browse.busy = false;
    });

    $("#confirmAccept").addEventListener("click", () => settleConfirm(true));
    $("#confirmCancel").addEventListener("click", () => settleConfirm(false));
    $("#confirmDialog").addEventListener("cancel", (event) => {
      event.preventDefault();
      settleConfirm(false);
    });
    $("#profileInfoBtn").addEventListener("click", () => {
      toast("Los perfiles rellenan los controles; después puedes ajustar cualquier opción antes de descargar.", "info", "Perfiles rápidos");
    });

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.jobId && state.job && ["queued", "running", "cancelling"].includes(state.job.status)) {
        window.clearTimeout(state.jobTimer);
        pollJob();
      }
    });

    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && $("#browserDialog").open) $("#browserDialog").close();
    });
  }

  // ---------------------------------------------------------------- boot

  async function loadInitialData() {
    const results = await Promise.allSettled([
      api("/api/health"),
      api("/api/env"),
      api("/api/settings"),
      api("/api/profiles"),
    ]);
    if (results[0].status === "fulfilled") {
      state.health = results[0].value;
      renderEngine();
    } else {
      toast(results[0].reason?.message || "No se pudo consultar el estado del motor.", "error");
    }
    if (results[1].status === "fulfilled") {
      state.env = results[1].value;
    } else {
      toast(results[1].reason?.message || "No se pudo consultar el entorno.", "error");
    }
    if (results[2].status === "fulfilled") {
      state.settings = results[2].value;
      if (!localStorage.getItem("ytmw.theme") && state.settings.theme) {
        state.themeMode = state.settings.theme;
        applyTheme();
      }
      state.settings.theme = state.themeMode;
    } else {
      toast(results[2].reason?.message || "No se pudieron cargar las preferencias.", "error");
      state.settings = {
        theme: "dark", profile: "car_audio", mode: "audio",
        audio: { format: "mp3", quality: "320k", sample_rate: 44100, channels: 2, cover: true, enrich: false },
        video: { container: "avi", max_height: 720, max_fps: 30, quality: 4, audio_bitrate: "192k", keep_original: false, also_mp3: false, allow_transcode: false },
        output: { directory: (state.env && state.env.default_output) || "~/Music", organization: "flat", ascii_names: false },
        duplicates: { policy: "skip" },
        inspection: { max_entries: 500, timeout: 120 },
      };
    }
    if (results[3].status === "fulfilled") {
      state.profiles = results[3].value.profiles || [];
    } else {
      state.profiles = [];
    }
    if (state.settings && state.profiles.length && !state.profiles.some((profile) => profile.id === state.settings.profile)) {
      state.settings.profile = "custom";
    }
    renderProfiles();
    if (state.settings) {
      applySettingsToUI();
      if (state.env && state.env.default_output && !state.settings.output.directory) {
        state.settings.output.directory = state.env.default_output;
        $("#destinationInput").value = state.env.default_output;
      }
    }
    refreshStorageSelect();
    await checkDestination();
    updateSummary();
    updateDownloadButton();
    if (state.env && state.env.archive) {
      // Solo información de diagnóstico; no se muestra como resultado de una descarga.
      const total = state.env.archive.existing_files || 0;
      if (total > 0) console.info(`Historial local: ${total} archivos validados.`);
    }
    await loadActiveJob();
  }

  async function loadActiveJob() {
    try {
      const data = await api("/api/jobs?limit=40");
      const active = (data.jobs || []).find((job) => ["queued", "running", "cancelling"].includes(job.status));
      if (active) {
        startJob(active.job_id);
        return;
      }
      const lastId = localStorage.getItem("ytmw.lastJob");
      if (lastId) {
        const last = (data.jobs || []).find((job) => job.job_id === lastId);
        if (last) {
          state.jobId = lastId;
          setJobPanelVisible();
          pollJob();
        } else {
          localStorage.removeItem("ytmw.lastJob");
        }
      }
    } catch (error) {
      console.warn("No se pudo recuperar el trabajo activo", error);
    }
  }

  async function init() {
    if (APP_VERSION) text($("#appVersion"), `v${APP_VERSION}`);
    initTheme();
    bindEvents();
    renderProfileSelection();
    try {
      await loadInitialData();
    } catch (error) {
      console.error(error);
      toast(error.message || "Fallo al iniciar la interfaz.", "error", "Error de inicio");
    }
  }

  init();
})();
