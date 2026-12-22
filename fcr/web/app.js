/* FlexColor Reborn — 本地工作台前端（无任何外部依赖） */
(() => {
  'use strict';

  // ======================================================================
  // 基础工具
  // ======================================================================
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const IS_MAC = /Mac|iPhone|iPad|iPod/i.test((navigator.platform || '') + ' ' + (navigator.userAgent || ''));
  window.FCR_IS_MAC = IS_MAC;
  const i18nT = (s, ...args) => (window.FCRI18N ? window.FCRI18N.t(s, ...args) : String(s));

  const fmtSigned = (v) => { const n = Math.round(Number(v) || 0); return n > 0 ? `+${n}` : String(n); };
  const fmtInt = (v) => String(Math.round(Number(v) || 0));
  const fmtGamma = (v) => Number(v).toFixed(2);
  const fmtBytes = (n) => {
    n = Number(n) || 0;
    if (n >= 1024 * 1024 * 1024) return (n / (1024 ** 3)).toFixed(2) + ' GB';
    if (n >= 1024 * 1024) return (n / (1024 ** 2)).toFixed(2) + ' MB';
    if (n >= 1024) return (n / 1024).toFixed(1) + ' KB';
    return n + ' B';
  };
  const formatDpi = (v) => {
    const n = Number(v);
    if (!Number.isFinite(n) || n <= 0) return '—';
    return Math.abs(n - Math.round(n)) < 0.05 ? `${Math.round(n)} dpi` : `${n.toFixed(1)} dpi`;
  };
  const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const signedNum = (v) => { const n = Number(v) || 0; return n > 0 ? `+${n}` : `${n}`; };

  const TAU = Math.PI * 2;

  // ======================================================================
  // 应用状态
  // ======================================================================
  const state = {
    server: null,
    settings: null,
    file: null,
    presets: [],
    activePreset: null,
    histogram: null,
    stats: null,
    density: null,
    densityRolls: [],
    densityPicker: null,
    grayDrag: null,
    grayCommitBusy: false,
    graySuppressClickUntil: 0,
    previewSize: [0, 0],
    previewRev: 0,
    developMs: 0,
    recent: [],
    examples: [],
    frames: [],
    firmware: null,
    scanLog: null,
    zoom: 'fit',
    zoomFactor: 1,
    zoomDrag: null,
    panDrag: null,
    spacePan: false,
    canPan: false,
    grid: true,
    split: false,
    splitPct: 50,
    compareMode: 'developed',
    compareHoldActive: false,
    compareHoldPrev: null,
    fsFilter: 'all',
    fsSort: 'order',
    ctxTarget: null,
    activeTab: 'tone',
    activeChannel: 0,
    curve: { interior: [], dragIndex: -1, hoverIndex: -1, geom: null },
    output: { format: 'jpg', bits: 8, quality: 98, path: '', savePath: '' },
    library: [],
    activeId: null,
    batch: { format: 'jpg', bits: 8, quality: 98, dir: '', running: false, timer: null, outDir: '' },
    progressTimer: null,
    confirmResolve: null,
    scan: { frameKey: '760a:2', dpi: 950, scene: 'demo', running: false, timers: [], playing: false },
    lastPath: null,
    actionBusy: false,
    statusMode: 'idle',
    statusTimer: null,
    themeMode: 'light',
    systemDark: null,
    themePollTimer: null,
    // 修复 / 裁剪 / 史册 / Export As 预览（4.8.9.1.9+）
    historyEntries: [],
    historyIndex: -1,
    canUndo: false,
    canRedo: false,
    snapshots: [],
    rollPresets: [],
    flexEdit: null,
    effectiveSize: [0, 0],
    activeVirtual: false,
    activeRootId: null,
    tool: null,                // null | 'heal' | 'clone' | 'crop'
    healMode: 'heal',          // 'heal' | 'clone'
    brushRadius: 0.010,        // 相对画面宽度
    cloneSource: null,         // [x, y] 归一化取样点
    retouchDrag: null,
    overlayHover: null,
    editBusy: false,
    cropDrag: null,
    cropBusy: false,
    cropTimer: null,
    exportPreview: null,
    exportPreviewReq: 0,
    exportPreviewTimer: null,
    batchEstimate: null,
    batchEstimateReq: 0,
    batchEstimateTimer: null,
    // HSL / 胶片特效 / 智能除尘 / 目标调整（4.8.9.1.12+）
    hslBand: 'red',
    targetMode: null,          // null | 'hsl' | 'curve'
    targetMetric: 's',         // 'h' | 's' | 'l'
    targetDrag: null,
    fxDustSens: 50,
    fxDustMode: 'both',
    developLabel: '调整参数',
    // AI 强力除尘（PURE Neg + film-dust + FibreNet，4.8.9.1.15+）
    aiDust: null,
    aiJob: null,
    aiDustSens: 100,
    aiDustMode: 'auto',
    aiDustCats: ['dust', 'fibers', 'scratches', 'patches'],
    aiBusy: false,
    aiPollTimer: null,
  };

  let editActionBusy = false;
  let densityActionEpoch = 0;
  let densityActionChain = Promise.resolve();
  let developTimer = null;
  let developAbort = null;
  let developSeq = 0;
  let developPending = false;
  let developRunning = null;
  let previewToken = 0;
  let resizeRaf = 0;
  let grayLiveBusy = false;
  let grayLiveQueued = null;
  let grayLivePromise = null;
  let grayLiveSeq = 0;

  // ======================================================================
  // API
  // ======================================================================
  async function apiGet(path) {
    const res = await fetch(path, { cache: 'no-store' });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error((data && data.error) || `请求失败（${res.status}）`);
    return data;
  }

  async function apiPost(path, body, opts = {}) {
    const res = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
      signal: opts.signal,
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) throw new Error((data && data.error) || `请求失败（${res.status}）`);
    return data;
  }

  // ======================================================================
  // 外观主题：浅色（经典）/ 深色 / 自适应（跟随系统）
  // ======================================================================
  const THEME_MODES = ['light', 'dark', 'auto'];
  const THEME_LABELS = { light: '浅色', dark: '深色', auto: '自适应' };
  const THEME_FULL_LABELS = { light: '浅色（经典）', dark: '深色', auto: '自适应（跟随系统）' };

  function normalizeThemeMode(mode) {
    const m = String(mode || '').trim().toLowerCase();
    return THEME_MODES.includes(m) ? m : 'light';
  }

  function isDarkTheme() {
    return document.documentElement.getAttribute('data-theme') === 'dark';
  }

  function systemDarkNow() {
    if (typeof state.systemDark === 'boolean') return state.systemDark;
    try { return !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches); }
    catch (e) { return false; }
  }

  function resolveTheme(mode) {
    const m = normalizeThemeMode(mode);
    if (m === 'dark') return 'dark';
    if (m === 'auto') return systemDarkNow() ? 'dark' : 'light';
    return 'light';
  }

  function refreshThemeControls() {
    const m = normalizeThemeMode(state.themeMode);
    $$('.menu-item[data-theme-cmd]').forEach((it) => {
      const on = it.dataset.themeCmd === m;
      it.classList.toggle('checked', on);
      it.setAttribute('aria-checked', on ? 'true' : 'false');
    });
    const resolved = resolveTheme(m);
    const lbl = $('#btn-theme-label');
    if (lbl) lbl.textContent = m === 'auto' ? (resolved === 'dark' ? '自适应·深' : '自适应·浅') : THEME_LABELS[m];
    const btn = $('#btn-theme-cycle');
    if (btn) {
      const cur = m === 'auto' ? `自适应（当前${resolved === 'dark' ? '深色' : '浅色'}，跟随系统）` : THEME_FULL_LABELS[m];
      btn.title = `外观主题：${cur} · 点击切换（浅色 → 深色 → 自适应）`;
    }
  }

  function applyThemeVisual() {
    const mode = normalizeThemeMode(state.themeMode);
    const resolved = resolveTheme(mode);
    const root = document.documentElement;
    root.setAttribute('data-theme-mode', mode);
    root.setAttribute('data-theme', resolved);
    refreshThemeControls();
    // 画布（直方图、曲线、密度图）依赖主题配色，切换后立即重绘
    try { drawHistogram(); } catch (e) {}
    try { drawCurves(); } catch (e) {}
    try { drawDensityWaveform(); drawDensityCurves(); } catch (e) {}
  }

  async function setThemeMode(mode, opts = {}) {
    const m = normalizeThemeMode(mode);
    state.themeMode = m;
    try { localStorage.setItem('fcr.themeMode', m); } catch (e) {}
    applyThemeVisual();
    if (m === 'auto') refreshSystemTheme();
    if (opts.syncServer !== false) {
      try {
        const res = await apiPost('/api/theme', { mode: m });
        if (res && res.theme_mode) state.themeMode = normalizeThemeMode(res.theme_mode);
        applyThemeVisual();
      } catch (err) {
        toast('外观主题未能保存到设置：' + (err.message || err), 'warn', 3200);
      }
    }
    if (opts.toast) toast(`外观主题：${THEME_FULL_LABELS[m]}`, 'info', 2000);
  }

  function cycleThemeMode() {
    const idx = THEME_MODES.indexOf(normalizeThemeMode(state.themeMode));
    const next = THEME_MODES[(idx + 1) % THEME_MODES.length];
    setThemeMode(next, { toast: true });
  }

  async function refreshSystemTheme() {
    try {
      const rep = await apiGet('/api/system-theme');
      if (rep && typeof rep.system_dark === 'boolean') {
        state.systemDark = rep.system_dark;
        if (state.themeMode === 'auto') applyThemeVisual();
      }
    } catch (e) { /* 系统主题接口不可用时继续用 matchMedia */ }
  }

  function syncThemeFromState(st) {
    if (st && typeof st.system_dark === 'boolean') state.systemDark = st.system_dark;
    else state.systemDark = null;
    if (st && st.theme_mode && THEME_MODES.includes(st.theme_mode)) {
      state.themeMode = st.theme_mode;
      try { localStorage.setItem('fcr.themeMode', state.themeMode); } catch (e) {}
    }
    applyThemeVisual();
  }

  function initThemeSystem() {
    state.themeMode = normalizeThemeMode(document.documentElement.getAttribute('data-theme-mode') || state.themeMode);
    let mq = null;
    try { mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null; } catch (e) { mq = null; }
    if (mq) {
      const onChange = () => {
        if (state.themeMode !== 'auto') return;
        applyThemeVisual();          // 先用浏览器 matchMedia 立即切换
        refreshSystemTheme();        // 再核对系统主题（Windows 注册表 / macOS defaults，桌面版更准确）
      };
      if (mq.addEventListener) mq.addEventListener('change', onChange);
      else if (mq.addListener) mq.addListener(onChange);
    }
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && state.themeMode === 'auto') refreshSystemTheme();
    });
    window.addEventListener('focus', () => {
      if (state.themeMode === 'auto') refreshSystemTheme();
    });
    clearInterval(state.themePollTimer);
    state.themePollTimer = setInterval(() => {
      if (state.themeMode === 'auto' && !document.hidden) refreshSystemTheme();
    }, 20000);
    applyThemeVisual();
  }

  // ======================================================================
  // Toast / 状态栏 / 模态框
  // ======================================================================
  function toast(message, kind = 'info', ms = 2800) {
    const root = $('#toast-root');
    if (!root) return;
    const el = document.createElement('div');
    el.className = `toast ${kind || ''}`;
    el.textContent = message;
    root.appendChild(el);
    setTimeout(() => {
      el.classList.add('leaving');
      setTimeout(() => el.remove(), 230);
    }, ms);
  }

  function setStatus(text, mode = 'idle') {
    const txt = $('#status-text');
    const dot = $('#status-dot');
    if (txt) txt.textContent = text;
    state.statusMode = mode;
    if (dot) {
      dot.classList.toggle('busy', mode === 'busy');
      dot.classList.toggle('error', mode === 'error');
    }
  }

  function flashError(message, ms = 3600) {
    setStatus(message, 'error');
    clearTimeout(state.statusTimer);
    state.statusTimer = setTimeout(() => {
      if (state.statusMode === 'error') setStatus(state.file ? '就绪' : '就绪', 'idle');
    }, ms);
  }

  function openModal(id) {
    const m = $('#' + id);
    if (!m) return;
    if (id === 'modal-open') renderOpenModalLists();
    if (id === 'modal-scan') renderScanModal();
    if (id === 'modal-about') renderAbout();
    if (id === 'modal-batch-export') updateBatchFormatUi();
    m.classList.remove('hidden');
    if (id === 'modal-open') setTimeout(() => $('#open-browse-btn')?.focus(), 80);
    if (id === 'modal-batch-export') setTimeout(() => $('#batch-start-export')?.focus(), 80);
  }

  function closeModal(id) {
    const m = $('#' + id);
    if (!m) return;
    if (id === 'modal-scan' && state.scan.running) return;
    if (id === 'modal-batch-export' && state.batch.running) return;
    if (id === 'modal-confirm' && state.confirmResolve) {
      const r = state.confirmResolve;
      state.confirmResolve = null;
      m.classList.add('hidden');
      r(false);
      return;
    }
    m.classList.add('hidden');
    if (id === 'modal-scan') cancelScanPlayback();
  }

  // ======================================================================
  // 设置访问器与滑块绑定
  // ======================================================================
  function curSetting() {
    const sl = state.settings;
    if (!sl || !Array.isArray(sl.ImageSettings) || !sl.ImageSettings.length) return null;
    const ix = clamp(parseInt(sl.CurrentIx, 10) || 0, 0, sl.ImageSettings.length - 1);
    return sl.ImageSettings[ix];
  }
  function curCorr() { const s = curSetting(); return s ? s.ImageCorrection : null; }
  function curDesc() { const s = curSetting(); return s ? s.ImageDescription : null; }

  function intv(v, def) { const n = Number(v); return Number.isFinite(n) ? Math.round(n) : def; }
  function arr4(v, def) {
    const out = [def, def, def, def];
    if (Array.isArray(v)) for (let i = 0; i < 4 && i < v.length; i++) { const n = Number(v[i]); if (Number.isFinite(n)) out[i] = Math.round(n); }
    return out;
  }
  function arr36(v) {
    const out = new Array(36).fill(0);
    if (Array.isArray(v)) for (let i = 0; i < 36 && i < v.length; i++) { const n = Number(v[i]); if (Number.isFinite(n)) out[i] = Math.round(n); }
    return out;
  }
  function neutralArr(v) {
    const out = [8192, 8192, 8192];
    if (Array.isArray(v)) for (let i = 0; i < 3 && i < v.length; i++) { const n = Number(v[i]); if (Number.isFinite(n)) out[i] = Math.round(n); }
    return out;
  }

  const CC_INDEX = { cc1: 1, cc2: 2, cc6: 6, cc8: 8, cc12: 12, cc13: 13 };
  const NEUTRAL_CH = { neutralR: 0, neutralG: 1, neutralB: 2 };

  const BINDINGS = {
    highlight: { get: (c) => arr4(c.Highlight, 14400)[1], set: (c, v) => { c.Highlight = [v, v, v, v]; }, fmt: fmtInt },
    shadow: { get: (c) => arr4(c.Shadow, 960)[1], set: (c, v) => { c.Shadow = [v, v, v, v]; }, fmt: fmtInt },
    gamma: { get: (c) => { const g = Number(c.Gamma); return Number.isFinite(g) ? g : 2.0; }, set: (c, v) => { c.Gamma = Math.round(v * 100) / 100; }, fmt: fmtGamma },
    gray: { get: (c) => arr4(c.Gray, 128)[1], set: (c, v) => { c.Gray = [v, v, v, v]; }, fmt: fmtInt },
    contrast: { get: (c) => intv(c.Contrast, 0), set: (c, v) => { c.Contrast = Math.round(v); }, fmt: fmtSigned },
    brightness: { get: (c) => intv(c.Brightness, 0), set: (c, v) => { c.Brightness = Math.round(v); }, fmt: fmtSigned },
    saturation: { get: (c) => intv(c.Saturation, 0), set: (c, v) => { c.Saturation = Math.round(v); }, fmt: fmtSigned },
    usmAmount: { get: (c) => intv(c.USMAmount, 0), set: (c, v) => { c.USMAmount = Math.round(v); }, fmt: fmtSigned },
    usmRadius: { get: (c) => intv(c.USMRadius, 10), set: (c, v) => { c.USMRadius = Math.round(v); }, fmt: fmtInt },
    usmDark: { get: (c) => intv(c.USMDarkLimit, 10), set: (c, v) => { c.USMDarkLimit = Math.round(v); }, fmt: fmtInt },
    usmNoise: { get: (c) => intv(c.USMNoiseLimit, 0), set: (c, v) => { c.USMNoiseLimit = Math.round(v); }, fmt: fmtInt },
    colorNoiseRadius: { get: (c) => intv(c.ColorNoiseRadius, 4), set: (c, v) => { c.ColorNoiseRadius = Math.round(v); }, fmt: fmtInt },
  };
  for (const [key, idx] of Object.entries(CC_INDEX)) {
    BINDINGS[key] = {
      get: (c) => intv(arr36(c.ColorCorr)[idx], 0),
      set: (c, v) => { const cc = arr36(c.ColorCorr); cc[idx] = Math.round(v * 0.64); c.ColorCorr = cc; },
      fmt: fmtSigned,
    };
  }
  for (const [key, ch] of Object.entries(NEUTRAL_CH)) {
    BINDINGS[key] = {
      get: (c) => { const np = neutralArr(c.NeutralPoint); return Math.round((np[ch] - 8192) / 2048 * 100); },
      set: (c, v) => { const np = neutralArr(c.NeutralPoint); np[ch] = 8192 + Math.round(v * 20.48); c.NeutralPoint = np; },
      fmt: fmtSigned,
    };
  }

  function updateSliderFill(input) {
    if (!input) return;
    const min = parseFloat(input.min), max = parseFloat(input.max), val = parseFloat(input.value);
    const pct = max > min ? clamp((val - min) / (max - min) * 100, 0, 100) : 0;
    input.style.setProperty('--fill', pct.toFixed(1) + '%');
  }

  function syncControls() {
    const c = curCorr();
    if (!c) return;
    $$('input[data-bind]').forEach((inp) => {
      const key = inp.dataset.bind;
      const b = BINDINGS[key];
      if (!b) return;
      let v = b.get(c);
      if (!Number.isFinite(v)) v = parseFloat(inp.min) || 0;
      inp.value = String(v);
      updateSliderFill(inp);
      const valEl = $(`[data-val="${key}"]`);
      if (valEl) valEl.textContent = b.fmt(v);
    });
    $$('[data-toggle]').forEach((cb) => { cb.checked = !!c[cb.dataset.toggle]; });

    const film = Number.isFinite(Number(c.FilmType)) ? Number(c.FilmType) : 0;
    $$('#film-seg button').forEach((btn) => btn.classList.toggle('active', Number(btn.dataset.film) === film));

    const mode = Number.isFinite(Number(c.Mode)) ? Number(c.Mode) : 0;
    const ms = $('#mode-select');
    if (ms) {
      const m = [0, 2, 3].includes(mode) ? mode : 0;
      if (ms.value !== String(m)) ms.value = String(m);
    }
    syncLevelInputs(c);
    updatePresetChips();
    loadCurveFromCorr();
    updateOutputFormatUi();
    syncDensityControls();
    syncFxControls();
    if (state.file) renderLeftPanel();
    renderEditPanels();
    scheduleExportPreview();
  }

  function syncLevelInputs(c) {
    if (!c) return;
    const s = arr4(c.Shadow, 960), g = arr4(c.Gray, 128), h = arr4(c.Highlight, 14400);
    $$('.lv-input').forEach((inp) => {
      if (document.activeElement === inp) return;
      const ch = Number(inp.dataset.ch) || 0;
      const lvl = inp.dataset.level;
      const raw = lvl === 'shadow' ? s[ch] : (lvl === 'gray' ? g[ch] : h[ch]);
      const v = lvl === 'gray' ? raw : (lvl === 'shadow' ? clamp(Math.round(raw / 64), 0, 255) : clamp(Math.round(raw / 64), 128, 255));
      inp.value = String(v);
    });
  }

  // ======================================================================
  // 密度域 / Cineon 去色罩
  // ======================================================================
  function makeDensityCfg(enabled = false) {
    return {
      Enabled: !!enabled, Version: 1, InputSpace: 'direct', OutputSpace: 'sRGB',
      InputGain: 1.0, MasterGain: 0.0, MasterShift: 0.0,
      ChannelGain: [0, 0, 0], ChannelShift: [0, 0, 0], Blackpoint: [0, 0, 0],
      FitToCineonBase: true,
      RawBase: [0, 0, 0], RawWhite: [0, 0, 0], HasBase: false, HasWhite: false,
      Dmin: [0, 0, 0], Dmax: [0, 0, 0],
      GrayPoint: [0, 0, 0], GrayPointXY: [0, 0], HasGrayPoint: false,
      Exposure: 0.0, Contrast: 0.0, Saturation: 0.0, Temperature: 0.0, Tint: 0.0, Note: '',
    };
  }

  function syncRequiresFileState() {
    const has = !!state.file;
    $$('.requires-file').forEach((b) => { b.disabled = !has; });
    if (has) {
      const isTiff = state.file.kind === 'tiff' || state.file.raw_encoding === 'tiff16';
      if (isTiff) {
        ['#btn-save3f', '#btn-save3f-panel'].forEach((sel) => { const b = $(sel); if (b) b.disabled = true; });
      }
    }
  }

  function resetEditTransientState() {
    densityActionEpoch += 1;
    if (developTimer) { clearTimeout(developTimer); developTimer = null; }
    if (developAbort) { try { developAbort.abort(); } catch (e) { /* ignore */ } developAbort = null; }
    developPending = false;
    developSeq += 1;
    if (state.cropFlushTimer) { clearTimeout(state.cropFlushTimer); state.cropFlushTimer = null; }
    if (state.cropResetRetryTimer) { clearTimeout(state.cropResetRetryTimer); state.cropResetRetryTimer = null; }
    state.cropPending = null;
    state.cropResetPending = false;
    state.retouchDrag = null;
    state.cropDrag = null;
    state.targetDrag = null;
    state.overlayHover = null;
    state.cloneSource = null;
    state.pendingStroke = null;
    state.grayDrag = null;
    grayLiveQueued = null;
    grayLiveSeq += 1;
    document.body.classList.remove('gray-dragging');
    drawEditOverlay();
  }

  function syncEditState(st) {
    if (!st || typeof st !== 'object') return;
    if (Array.isArray(st.history_entries)) {
      state.historyEntries = st.history_entries;
      state.historyIndex = Number.isInteger(st.history_index) ? st.history_index : -1;
      state.canUndo = !!st.can_undo;
      state.canRedo = !!st.can_redo;
    }
    if (Array.isArray(st.snapshots)) state.snapshots = st.snapshots;
    if (Array.isArray(st.roll_presets)) state.rollPresets = st.roll_presets;
    if (st.flex_edit && typeof st.flex_edit === 'object') state.flexEdit = st.flex_edit;
    if (Array.isArray(st.effective_size) && st.effective_size.length >= 2) {
      state.effectiveSize = [Number(st.effective_size[0]) || 0, Number(st.effective_size[1]) || 0];
    }
    state.activeVirtual = !!st.active_virtual;
    state.activeRootId = st.active_root_id || null;
  }

  function densityCfg(create = false) {
    const c = curCorr();
    if (!c) return null;
    if (!c.DensityCorrection || typeof c.DensityCorrection !== 'object') {
      if (!create) return null;
      c.DensityCorrection = makeDensityCfg(false);
    }
    const d = c.DensityCorrection;
    for (const k of ['ChannelGain', 'ChannelShift', 'Blackpoint', 'GrayPoint']) {
      if (!Array.isArray(d[k])) d[k] = [0, 0, 0];
      while (d[k].length < 3) d[k].push(0);
    }
    if (!Array.isArray(d.GrayPointXY)) d.GrayPointXY = [0, 0];
    while (d.GrayPointXY.length < 2) d.GrayPointXY.push(0);
    return d;
  }

  function densityGet(cfg, path) {
    const [k, idx] = String(path).split('.');
    let v = cfg[k];
    if (idx !== undefined) v = Array.isArray(v) ? v[Number(idx)] : 0;
    return v;
  }

  function densitySet(cfg, path, val) {
    const [k, idx] = String(path).split('.');
    if (idx !== undefined) {
      if (!Array.isArray(cfg[k])) cfg[k] = [0, 0, 0];
      while (cfg[k].length < 3) cfg[k].push(0);
      cfg[k][Number(idx)] = val;
    } else {
      cfg[k] = val;
    }
  }

  function densityFmt(path, v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '0';
    if (path === 'InputGain' || path === 'Exposure') return n.toFixed(2);
    if (/^(MasterGain|MasterShift|ChannelGain|ChannelShift)/.test(path)) return n.toFixed(3);
    return String(Math.round(n));
  }

  function densitySpaceHint(space) {
    if (space === 'Rec709') return 'Rec.709 显示（Gamma 2.4）：完整显示编码但不嵌入 ICC，请按 Rec.709 查看。';
    if (space === 'ARRI LogC3') return 'ARRI LogC3（EI 800）中间片：画面偏灰/偏平正常，请在后期软件套 LogC3 → Rec.709 等还原 LUT。';
    if (space === 'Cineon10') return 'Cineon 10-bit 对数中间片：保留 0..1023 对数码值；需外部色彩转换或 Print / ARRI LUT 流程。';
    return 'sRGB 显示：完整执行 Cineon → 线性 → sRGB 并嵌入 sRGB ICC，避免导出“发灰”。';
  }

  function syncDensityControls() {
    const cfg = densityCfg(false) || makeDensityCfg(false);
    if (!cfg) return;
    const d = state.density || { enabled: false };
    const en = $('#density-enabled');
    if (en) en.checked = !!cfg.Enabled;
    const fit = $('#density-fit');
    if (fit) fit.checked = cfg.FitToCineonBase !== false;
    const isp = $('#density-input-space');
    if (isp) isp.value = cfg.InputSpace || 'direct';
    const osp = $('#density-output-space');
    if (osp) osp.value = cfg.OutputSpace || 'sRGB';

    $$('[data-density-bind]').forEach((inp) => {
      const path = inp.dataset.densityBind;
      const v = densityGet(cfg, path);
      if (inp.type === 'checkbox') inp.checked = !!v;
      else if (inp.tagName === 'SELECT') inp.value = String(v ?? '');
      else if (inp.type === 'number') {
        if (document.activeElement !== inp) inp.value = String(Math.round(Number(v) || 0));
      } else {
        inp.value = String(Number.isFinite(Number(v)) ? Number(v) : 0);
        updateSliderFill(inp);
        const valEl = document.getElementById(inp.id.replace(/^d-/, 'v-'));
        if (valEl) valEl.textContent = densityFmt(path, v);
      }
    });

    const status = $('#density-status');
    if (status) {
      const on = !!cfg.Enabled;
      status.textContent = on ? '密度引擎 · 已启用' : '原 14-bit 管线';
      status.classList.toggle('on', on);
    }
    const spacePill = $('#density-space-pill');
    if (spacePill) spacePill.textContent = cfg.OutputSpace || 'sRGB';
    const spaceHint = $('#density-space-hint');
    if (spaceHint) spaceHint.textContent = densitySpaceHint(cfg.OutputSpace || 'sRGB');

    const codes = $('#density-codes');
    if (codes) {
      if (d.enabled) {
        const b = d.base_codes || [0, 0, 0], w = d.white_codes || [0, 0, 0];
        codes.textContent = `片基 → 95：R ${b[0] ?? '—'} / G ${b[1] ?? '—'} / B ${b[2] ?? '—'}\n白场 → 685：R ${w[0] ?? '—'} / G ${w[1] ?? '—'} / B ${w[2] ?? '—'}`;
      } else {
        codes.textContent = 'R — · G — · B —（未启用密度引擎）';
      }
    }
    const diag = $('#density-diag');
    if (diag) {
      if (!d.enabled) {
        diag.textContent = '对齐诊断：尚未启用。勾选上方“启用密度域去色罩”即可自动对齐到 95 / 685。';
      } else {
        const b = d.base_codes || [0, 0, 0], w = d.white_codes || [0, 0, 0];
        const fitOn = !!d.fit;
        const res = fitOn
          ? Math.max(...b.map((v) => Math.abs(v - 95)), ...w.map((v) => Math.abs(v - 685)))
          : null;
        const pct = (v) => `${(Number(v || 0) * 100).toFixed(2)}%`;
        const sl = d.slopes || [{}, {}, {}];
        const slTxt = sl.map((s, i) => `${'RGB'[i]} ${s.base ?? '—'}`).join(' / ');
        const warn = (Number(d.clip_low) > 0.08 || Number(d.clip_high) > 0.08);
        diag.innerHTML =
          `片基码值：R ${b[0]} / G ${b[1]} / B ${b[2]} ${fitOn ? `· 对齐残差 ${Number(res).toFixed(1)} 码` : '· 未贴合（0–1023）'}<br>` +
          `白场码值：R ${w[0]} / G ${w[1]} / B ${w[2]} · 末端斜率(码/D)：${slTxt}<br>` +
          `<span class="${warn ? 'warn' : ''}">区间外：&lt;95 ${pct(d.clip_low)} · &gt;685 ${pct(d.clip_high)} · 0 ${pct(d.clip_black)} · 1023 ${pct(d.clip_max)}</span>`;
      }
    }
    const grayInfo = (d && d.gray) ? d.gray : null;
    const graySel = !!(grayInfo && grayInfo.enabled);
    const grayBefore = (grayInfo && grayInfo.before_rgb ? grayInfo.before_rgb : [0, 0, 0]).join('/');
    const grayAfter = (grayInfo && grayInfo.after_rgb ? grayInfo.after_rgb : [0, 0, 0]).join('/');
    const grayStatus = $('#density-gray-status');
    if (grayStatus) {
      if (graySel) {
        const gs = grayInfo.gains || [1, 1, 1];
        const res = Number(grayInfo.residual || 0);
        let tail = '（已中性）';
        if (grayInfo.clamped) tail = '（增益触顶，建议换一个更亮的中性灰点）';
        else if (!grayInfo.balanced || res > 2) tail = `（残差 ${res} 码，可换更中性的区域）`;
        grayStatus.textContent = `灰点：R×${Number(gs[0]).toFixed(3)} G×${Number(gs[1]).toFixed(3)} B×${Number(gs[2]).toFixed(3)} · ${grayBefore} → ${grayAfter} ${tail}`;
        grayStatus.classList.add('on');
        grayStatus.classList.toggle('warn', !grayInfo.balanced);
        grayStatus.title = '灰点中性平衡：按当前密度/显影设置动态推导的三通道线性增益；8-bit 读数仅作界面诊断。';
      } else {
        grayStatus.textContent = '灰点平衡：未取样（可选；残留偏色时使用）';
        grayStatus.classList.remove('on', 'warn');
        grayStatus.title = '点击“吸取灰点”后，在画面中点击应为中性灰的区域；类似 Photoshop 色阶灰点吸管。';
      }
    }
    const grayClear = $('#density-pick-clear-gray');
    if (grayClear) grayClear.disabled = !graySel || !state.file;
    const marker = $('#gray-marker');
    if (marker) {
      const drag = state.grayDrag;
      const dragXY = drag ? { x: drag.x, y: drag.y } : null;
      if ((graySel || dragXY) && state.file) {
        const mx = dragXY ? dragXY.x : grayInfo.x;
        const my = dragXY ? dragXY.y : grayInfo.y;
        marker.hidden = false;
        marker.style.left = `${clamp(Number(mx) || 0, 0, 1) * 100}%`;
        marker.style.top = `${clamp(Number(my) || 0, 0, 1) * 100}%`;
        marker.classList.toggle('dragging', !!(drag && drag.active));
        marker.title = graySel
          ? `灰点取样位置（中性灰参考，可直接拖动）· 8-bit ${grayBefore} → ${grayAfter}`
          : '灰点取样位置（拖动到中性灰区域可实时预览）';
      } else {
        marker.hidden = true;
        marker.classList.remove('dragging');
      }
    }
    const pickHint = $('#density-pick-hint');
    if (pickHint) {
      pickHint.classList.remove('warn');
      if (state.grayDrag && state.grayDrag.active) pickHint.textContent = '正在拖动灰点：在画面上连续移动即可实时预览去色罩效果，松开鼠标确定最终位置（按 Esc 取消）。';
      else if (state.grayDrag && !state.grayDrag.active) pickHint.textContent = '正在应用灰点并生成全分辨率预览…';
      else if (state.densityPicker === 'base') pickHint.textContent = '正在吸取片基：请在中央画面上点击未曝光的橙色片基边缘（按 Esc 取消）。';
      else if (state.densityPicker === 'white') pickHint.textContent = '正在吸取白场：请在中央画面上点击 90% 漫射白 / 高光参考（按 Esc 取消）。';
      else if (state.densityPicker === 'gray') pickHint.textContent = '灰点取样模式：在画面上点击或按住拖动灰点，连续预览不同位置的中性平衡；也可直接拖动画面上的黄色十字灰点。按 Esc 或再次点击“吸取灰点”退出。';
      else pickHint.textContent = '点击“吸取片基”后在画面里点选未曝光片基（必须让片基露出，成片再裁掉）；再点“吸取白场”选取高光参考；若仍有残留偏色，用“吸取灰点”点选中性灰区域，自动把该点校成 R=G=B。灰点放好后可直接在画面上拖动灰点，实时预览去色罩效果。';
    }

    const sel = $('#density-roll-select');
    if (sel) {
      const rolls = state.densityRolls || [];
      const prev = sel.value;
      if (!rolls.length) sel.innerHTML = '<option value="">（暂无同卷设置）</option>';
      else {
        sel.innerHTML = '<option value="">选择已保存同卷设置…</option>' +
          rolls.map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.name)} · ${escapeHtml(r.created || '')}</option>`).join('');
        if (rolls.some((r) => r.id === prev)) sel.value = prev;
      }
    }
    drawDensityWaveform();
    drawDensityCurves();
  }

  function drawDensityWaveform() {
    const cvs = $('#density-waveform');
    if (!cvs || !cvs.getContext) return;
    const ctx = cvs.getContext('2d');
    const w = cvs.width, h = cvs.height;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#1f1f1f';
    ctx.fillRect(0, 0, w, h);
    const d = state.density || {};
    if (!d.enabled) {
      ctx.fillStyle = '#9a9a9a';
      ctx.font = '11px "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(i18nT('密度引擎未启用'), w / 2, h / 2 + 4);
      return;
    }
    // 参考线 95 / 470 / 685
    const xOf = (code) => 2 + (code / 1023) * (w - 4);
    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(232,232,232,.55)';
    ctx.beginPath(); ctx.moveTo(xOf(95), 0); ctx.lineTo(xOf(95), h); ctx.stroke();
    ctx.strokeStyle = 'rgba(190,190,190,.45)';
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(xOf(470), 0); ctx.lineTo(xOf(470), h); ctx.stroke();
    ctx.setLineDash([]);
    ctx.strokeStyle = 'rgba(235,190,95,.8)';
    ctx.beginPath(); ctx.moveTo(xOf(685), 0); ctx.lineTo(xOf(685), h); ctx.stroke();
    const wf = d.waveform || [];
    const cols = ['#e2574b', '#4fbf66', '#5b91ec'];
    ctx.globalCompositeOperation = 'lighter';
    for (let ch = 0; ch < 3; ch++) {
      const arr = wf[ch] || [];
      if (!arr.length) continue;
      ctx.strokeStyle = cols[ch];
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      for (let i = 0; i < arr.length; i++) {
        const x = 2 + (i / (arr.length - 1 || 1)) * (w - 4);
        const y = h - 2 - clamp(Number(arr[i]) || 0, 0, 1) * (h - 10);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    ctx.globalCompositeOperation = 'source-over';
    ctx.fillStyle = '#d6d6d6';
    ctx.font = '9px Consolas, monospace';
    ctx.textAlign = 'left';
    ctx.fillText('95', xOf(95) + 2, 10);
    ctx.textAlign = 'right';
    ctx.fillStyle = '#e8be6a';
    ctx.fillText('685', xOf(685) - 2, 10);
  }

  function drawDensityCurves() {
    const cvs = $('#density-curves');
    if (!cvs || !cvs.getContext) return;
    const ctx = cvs.getContext('2d');
    const w = cvs.width, h = cvs.height;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = '#1f1f1f';
    ctx.fillRect(0, 0, w, h);
    const d = state.density || {};
    if (!d.enabled) {
      ctx.fillStyle = '#9a9a9a';
      ctx.font = '11px "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(i18nT('启用后显示三通道绝对密度响应曲线'), w / 2, h / 2 + 4);
      return;
    }
    const padL = 20, padR = 6, padT = 12, padB = 14;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    const yOf = (v) => padT + (1 - clamp(v, 0, 1)) * plotH;
    // 网格
    ctx.strokeStyle = 'rgba(255,255,255,.10)';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = padT + (i / 4) * plotH;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    }
    // 95 / 470 / 685
    const lines = [[95 / 1023, 'rgba(232,232,232,.65)', []], [470 / 1023, 'rgba(190,190,190,.45)', [3, 3]], [685 / 1023, 'rgba(235,190,95,.85)', []]];
    for (const [v, st, dash] of lines) {
      ctx.strokeStyle = st;
      ctx.setLineDash(dash);
      const y = yOf(v);
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
    }
    ctx.setLineDash([]);
    // 标签
    ctx.font = '9px Consolas, monospace';
    ctx.fillStyle = '#bdbdbd';
    ctx.textAlign = 'right';
    ctx.fillText('1023', padL - 2, padT + 3);
    ctx.fillText('685', padL - 2, yOf(685 / 1023) + 3);
    ctx.fillText('95', padL - 2, yOf(95 / 1023) + 3);
    ctx.fillText('0', padL - 2, padT + plotH + 3);
    ctx.textAlign = 'left';
    ctx.fillStyle = '#d6d6d6';
    ctx.fillText(`D ${Number(d.curve_x_min).toFixed(2)} → ${Number(d.curve_x_max).toFixed(2)}`, padL + 2, h - 3);
    // 三通道曲线
    const curves = d.curves || [];
    const cols = ['#e2574b', '#4fbf66', '#5b91ec'];
    for (let ch = 0; ch < 3; ch++) {
      const arr = curves[ch] || [];
      if (!arr.length) continue;
      ctx.strokeStyle = cols[ch];
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      for (let i = 0; i < arr.length; i++) {
        const x = padL + (i / (arr.length - 1 || 1)) * plotW;
        const y = yOf(Number(arr[i]) || 0);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    // 图例
    ctx.font = '9px Consolas, monospace';
    ctx.fillStyle = '#e2574b'; ctx.fillText('R', w - 52, 10);
    ctx.fillStyle = '#4fbf66'; ctx.fillText('G', w - 38, 10);
    ctx.fillStyle = '#5b91ec'; ctx.fillText('B', w - 24, 10);
  }

  function positionGrayMarker(x, y, visible = true) {
    const marker = $('#gray-marker');
    if (!marker) return;
    if (!visible) {
      marker.hidden = true;
      marker.classList.remove('dragging');
      return;
    }
    marker.hidden = false;
    marker.style.left = `${clamp(Number(x) || 0, 0, 1) * 100}%`;
    marker.style.top = `${clamp(Number(y) || 0, 0, 1) * 100}%`;
  }

  function grayPointFromClient(clientX, clientY) {
    const img = $('#img-developed');
    if (!img) return null;
    const r = img.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return null;
    return {
      x: clamp((clientX - r.left) / r.width, 0, 1),
      y: clamp((clientY - r.top) / r.height, 0, 1),
    };
  }

  function updateDensityPickerUi() {
    const active = state.densityPicker;
    $$('.density-pick').forEach((b) => b.classList.toggle('active', b.dataset.densityPick === active));
    document.body.classList.toggle('density-picking', !!active);
    syncDensityControls();
  }

  function cancelDensityPicker() {
    if (!state.densityPicker) return;
    state.densityPicker = null;
    updateDensityPickerUi();
  }

  function toggleDensityPicker(kind) {
    if (!state.file || state.grayCommitBusy) return;
    if (state.grayDrag && (state.grayDrag.active || state.grayDrag.finishing)) return;
    state.densityPicker = state.densityPicker === kind ? null : kind;
    updateDensityPickerUi();
    if (state.densityPicker === 'base') toast('请在画面上点击未曝光片基（Dmin → 95）', 'info', 2400);
    else if (state.densityPicker === 'white') toast('请在画面上点击 90% 漫射白 / 高光参考（Dmax → 685）', 'info', 2400);
    else if (state.densityPicker === 'gray') toast('点击或按住拖动画面设置灰点；松开后仍可继续拖动灰点实时预览，按 Esc 退出', 'info', 3200);
  }

  function queueGrayLiveSample(x, y) {
    grayLiveQueued = { x, y };
    pumpGrayLiveQueue();
  }

  function pumpGrayLiveQueue() {
    if (grayLiveBusy) return;
    const drag = state.grayDrag;
    if (!drag || !drag.active || drag.finishing) return;
    const target = grayLiveQueued;
    grayLiveQueued = null;
    if (!target) return;
    grayLiveBusy = true;
    const seq = ++grayLiveSeq;
    const requestPromise = (async () => {
      try {
        const st = await apiPost('/api/density/sample', { kind: 'gray', x: target.x, y: target.y, live: true });
        const cur = state.grayDrag;
        if (cur && cur === drag && cur.active && !cur.finishing && seq === grayLiveSeq) {
          cur.error = null;
          cur.lastValid = { x: target.x, y: target.y };
          applyServerState(st, { sync: true, keepStatus: true });
        }
      } catch (err) {
        const cur = state.grayDrag;
        if (cur && cur === drag && cur.active && !cur.finishing) {
          cur.error = (err && err.message) ? err.message : '此处无法作为灰点';
          const hint = $('#density-pick-hint');
          if (hint) {
            hint.textContent = `灰点位置不可用：${cur.error}（继续拖动到中性灰区域）`;
            hint.classList.add('warn');
          }
        }
      } finally {
        grayLiveBusy = false;
        grayLivePromise = null;
        const cur = state.grayDrag;
        if (cur && cur.active && !cur.finishing && grayLiveQueued) pumpGrayLiveQueue();
      }
    })();
    grayLivePromise = requestPromise;
  }

  function beginGrayDrag(ev, pt, fromMarker) {
    if (!state.file || state.grayCommitBusy || state.actionBusy) return false;
    if (state.grayDrag && (state.grayDrag.active || state.grayDrag.finishing)) return false;
    const wrap = $('#canvas-wrap');
    if (ev.pointerId !== undefined && wrap && wrap.setPointerCapture) {
      try { wrap.setPointerCapture(ev.pointerId); } catch (err) { /* ignore */ }
    }
    const grayInfo = (state.density && state.density.gray && state.density.gray.enabled) ? state.density.gray : null;
    const prevXY = grayInfo ? { x: Number(grayInfo.x) || 0, y: Number(grayInfo.y) || 0 } : null;
    state.grayDrag = {
      pointerId: ev.pointerId,
      x: pt.x, y: pt.y,
      startX: pt.x, startY: pt.y,
      active: true, finishing: false,
      fromMarker: !!fromMarker,
      previous: prevXY,
      moved: false,
      error: null,
    };
    state.graySuppressClickUntil = performance.now() + 600;
    document.body.classList.add('gray-dragging');
    positionGrayMarker(pt.x, pt.y, true);
    syncDensityControls();
    queueGrayLiveSample(pt.x, pt.y);
    return true;
  }

  function onDensityCanvasPointerDown(ev) {
    if (!state.file || ev.button !== 0) return;
    const target = ev.target;
    if (target && target.closest && target.closest('#split-handle')) return;
    const markerHit = !!(target && target.closest && target.closest('#gray-marker'));
    if (!markerHit && state.densityPicker !== 'gray') return;
    if (state.grayCommitBusy || state.actionBusy) return;
    if (state.grayDrag && (state.grayDrag.active || state.grayDrag.finishing)) return;
    const pt = grayPointFromClient(ev.clientX, ev.clientY);
    if (!pt) return;
    ev.preventDefault();
    ev.stopPropagation();
    beginGrayDrag(ev, pt, markerHit);
  }

  function onGrayPointerMove(ev) {
    const drag = state.grayDrag;
    if (!drag || !drag.active || drag.finishing || drag.pointerId !== ev.pointerId) return;
    const pt = grayPointFromClient(ev.clientX, ev.clientY);
    if (!pt) return;
    ev.preventDefault();
    if (Math.abs(pt.x - drag.startX) > 0.001 || Math.abs(pt.y - drag.startY) > 0.001) drag.moved = true;
    drag.x = pt.x; drag.y = pt.y;
    state.graySuppressClickUntil = performance.now() + 600;
    positionGrayMarker(pt.x, pt.y, true);
    queueGrayLiveSample(pt.x, pt.y);
  }

  function onGrayPointerUp(ev) {
    const drag = state.grayDrag;
    if (!drag || !drag.active || drag.finishing || drag.pointerId !== ev.pointerId) return;
    ev.preventDefault();
    const wrap = $('#canvas-wrap');
    if (wrap && wrap.releasePointerCapture) {
      try { wrap.releasePointerCapture(ev.pointerId); } catch (err) { /* ignore */ }
    }
    const pt = grayPointFromClient(ev.clientX, ev.clientY) || { x: drag.x, y: drag.y };
    drag.x = pt.x; drag.y = pt.y;
    state.graySuppressClickUntil = performance.now() + 600;
    finishGrayDrag(drag, pt.x, pt.y);
  }

  function onGrayPointerCancel(ev) {
    const drag = state.grayDrag;
    if (!drag || !drag.active || drag.pointerId !== ev.pointerId) return;
    cancelGrayDrag();
  }

  async function finalizeGraySample(drag, x, y, opts = {}) {
    try {
      // 先把尚未落盘的显影/裁剪参数结算掉，避免灰点结果与刚拖动的参数互相覆盖。
      await settlePendingCrop();
      await flushDevelopNow();
      const st = await apiPost('/api/density/sample', { kind: 'gray', x, y });
      if (state.grayDrag === drag) state.grayDrag = null;
      applyServerState(st, { sync: true, keepStatus: true });
      if (opts.toast !== false) {
        toast(st.toast || opts.toastMsg || '灰点已更新：已按中性灰目标校正三通道偏色', 'ok', opts.toastMs || 2600);
      }
      setStatus('就绪', 'idle');
      return true;
    } catch (err) {
      if (state.grayDrag === drag) state.grayDrag = null;
      toast((err && err.message) ? err.message : '灰点取样失败', 'error', 4200);
      flashError('灰点取样失败');
      syncDensityControls();
      setStatus('就绪', 'idle');
      return false;
    } finally {
      state.grayCommitBusy = false;
      document.body.classList.remove('gray-dragging');
      syncRequiresFileState();
    }
  }

  async function finishGrayDrag(drag, x, y) {
    if (!drag || !drag.active) return;
    drag.x = x; drag.y = y;
    drag.active = false;
    drag.finishing = true;
    state.grayCommitBusy = true;
    grayLiveQueued = null;
    document.body.classList.remove('gray-dragging');
    positionGrayMarker(x, y, true);
    syncDensityControls();
    const liveTask = grayLivePromise;
    if (liveTask) { try { await liveTask; } catch (err) { /* ignore */ } }
    if (state.grayDrag !== drag) {
      state.grayCommitBusy = false;
      syncRequiresFileState();
      return;
    }
    await finalizeGraySample(drag, x, y, { toast: true, toastMsg: '灰点已更新：已按中性灰目标校正三通道偏色' });
  }

  async function commitGraySample(x, y, opts = {}) {
    if (!state.file || state.grayCommitBusy || state.actionBusy) return false;
    state.grayCommitBusy = true;
    const drag = { active: false, finishing: true, x, y, pointerId: null, previous: null, moved: false, error: null };
    state.grayDrag = drag;
    document.body.classList.remove('gray-dragging');
    positionGrayMarker(x, y, true);
    syncDensityControls();
    return finalizeGraySample(drag, x, y, opts);
  }

  async function cancelGrayDrag() {
    const drag = state.grayDrag;
    if (!drag || !drag.active || state.grayCommitBusy) return false;
    drag.active = false;
    drag.finishing = true;
    state.grayCommitBusy = true;
    grayLiveQueued = null;
    document.body.classList.remove('gray-dragging');
    positionGrayMarker(drag.x, drag.y, true);
    syncDensityControls();
    const liveTask = grayLivePromise;
    if (liveTask) { try { await liveTask; } catch (err) { /* ignore */ } }
    if (state.grayDrag !== drag) {
      state.grayCommitBusy = false;
      syncRequiresFileState();
      return true;
    }
    try {
      const prev = drag.previous;
      const st = prev
        ? await apiPost('/api/density/sample', { kind: 'gray', x: prev.x, y: prev.y })
        : await apiPost('/api/density/gray/clear', {});
      state.grayDrag = null;
      applyServerState(st, { sync: true, keepStatus: true });
      toast('已取消灰点拖动', 'info', 1800);
      setStatus('就绪', 'idle');
    } catch (err) {
      state.grayDrag = null;
      syncDensityControls();
      setStatus('就绪', 'idle');
    } finally {
      state.grayCommitBusy = false;
      document.body.classList.remove('gray-dragging');
      syncRequiresFileState();
    }
    return true;
  }

  async function onDensityCanvasClick(ev) {
    if (!state.file) return;
    if (performance.now() < state.graySuppressClickUntil) {
      state.graySuppressClickUntil = 0;
      return;
    }
    const kind = state.densityPicker;
    if (!kind) return;
    const pt = grayPointFromClient(ev.clientX, ev.clientY);
    if (!pt) return;
    ev.preventDefault();
    ev.stopPropagation();
    if (kind === 'gray') {
      // 灰点取样不再一次点击后退出：保持取样模式，可直接继续点击或拖动灰点实时预览。
      if (state.grayDrag || state.grayCommitBusy || state.actionBusy) return;
      await commitGraySample(pt.x, pt.y, { toastMsg: '灰点已取样：可继续在画面上拖动灰点实时预览，按 Esc 退出', toastMs: 3200 });
      return;
    }
    state.densityPicker = null;
    updateDensityPickerUi();
    const pickedMsg = kind === 'base' ? '片基已取样：三通道 Dmin → 95'
      : '白场已取样：三通道 Dmax → 685';
    await runDensityAction('/api/density/sample', { kind, x: pt.x, y: pt.y }, pickedMsg);
  }

  function runDensityAction(path, body, okMsg) {
    if (!state.file) return Promise.resolve(false);
    const epoch = densityActionEpoch;
    const fileId = state.activeId;
    const filePath = state.file.path;
    const samePhoto = () => epoch === densityActionEpoch && !!state.file
      && state.activeId === fileId && state.file.path === filePath;
    const task = async () => {
      if (!samePhoto() || state.grayCommitBusy) return false;
      if (state.actionBusy) return false;
      state.actionBusy = true;
      setStatus('去色罩处理中…', 'busy');
      try {
        await settlePendingCrop();
        await flushDevelopNow();
        if (!samePhoto()) return false;
        const st = await apiPost(path, body || {});
        if (!samePhoto()) return false;
        applyServerState(st, { sync: true, keepStatus: true });
        if (st.toast) toast(st.toast, 'ok', 2800);
        else if (okMsg) toast(okMsg, 'ok', 2600);
        setStatus('就绪', 'idle');
        return true;
      } catch (err) {
        toast(err.message || '去色罩操作失败', 'error', 4200);
        flashError('去色罩操作失败');
        return false;
      } finally {
        state.actionBusy = false;
        syncRequiresFileState();
      }
    };
    const p = densityActionChain.then(task, task);
    densityActionChain = p.catch(() => false);
    return p;
  }

  // ======================================================================
  // HSL 颜色混合器 / 黑白胶片 / 镜头与胶片特效 / 智能除尘 / 目标调整
  // ======================================================================
  const HSL_BANDS = ['red', 'orange', 'yellow', 'green', 'aqua', 'blue', 'purple', 'magenta'];
  const HSL_BAND_LABELS = { red: '红', orange: '橙', yellow: '黄', green: '绿', aqua: '青', blue: '蓝', purple: '紫', magenta: '洋红' };
  const HSL_CENTERS = { red: 0, orange: 30, yellow: 60, green: 120, aqua: 180, blue: 240, purple: 280, magenta: 320 };
  const FX_DEFAULT = {
    hsl: {
      master: { h: 0, s: 0, l: 0 },
      bands: Object.fromEntries(HSL_BANDS.map((n) => [n, { h: 0, s: 0, l: 0 }])),
    },
    mono: { enabled: false, filter: 'none', contrast: 0 },
    finish: { structure: 0, glow: 0 },
    lens: { distortion: 0, ca: 0 },
    grain: { enabled: true, amount: 0, size: 45, roughness: 45 },
    vignette: { enabled: true, amount: 0, midpoint: 50, feather: 60 },
    dust: {
      enabled: true,
      spots: [],
      ai: {
        enabled: false, id: '', width: 0, height: 0, preview_width: 0, preview_height: 0,
        mirror: false, count: 0, pixels: 0, sensitivity: 1, mode: 'auto',
        categories: ['dust', 'fibers', 'scratches', 'patches'], runtime: '', provider: '',
        engine: 'PURE Neg + film-dust + FibreNet', by_kind: {}, stats: {},
      },
    },
  };

  function defaultFxJs() {
    return JSON.parse(JSON.stringify(FX_DEFAULT));
  }

  function fxSettingsObj(create = false) {
    if (!state.settings || typeof state.settings !== 'object') return null;
    let fe = state.settings.FlexEdit;
    if (!fe || typeof fe !== 'object') {
      if (!create) return null;
      fe = { version: 1, geometry: {}, heal: { enabled: true, strokes: [] }, effects: defaultFxJs() };
      state.settings.FlexEdit = fe;
    }
    let fx = fe.effects;
    if (!fx || typeof fx !== 'object') {
      if (!create) return null;
      fx = defaultFxJs();
      fe.effects = fx;
    }
    if (create) {
      if (!fx.hsl || typeof fx.hsl !== 'object') fx.hsl = defaultFxJs().hsl;
      if (!fx.hsl.master || typeof fx.hsl.master !== 'object') fx.hsl.master = { h: 0, s: 0, l: 0 };
      if (!fx.hsl.bands || typeof fx.hsl.bands !== 'object') fx.hsl.bands = defaultFxJs().hsl.bands;
      HSL_BANDS.forEach((n) => {
        if (!fx.hsl.bands[n] || typeof fx.hsl.bands[n] !== 'object') fx.hsl.bands[n] = { h: 0, s: 0, l: 0 };
      });
      ['mono', 'finish', 'lens', 'grain', 'vignette', 'dust'].forEach((k) => {
        if (!fx[k] || typeof fx[k] !== 'object') fx[k] = defaultFxJs()[k];
      });
    }
    return fx;
  }

  function getFx() {
    const local = fxSettingsObj(false);
    if (local) return local;
    const sum = state.flexEdit && state.flexEdit.effects && state.flexEdit.effects.effects;
    return (sum && typeof sum === 'object') ? sum : FX_DEFAULT;
  }

  function fxGetPath(fx, path) {
    if (!fx || !path) return undefined;
    if (path === 'hsl.band.h' || path === 'hsl.band.s' || path === 'hsl.band.l') {
      const band = ((fx.hsl || {}).bands || {})[state.hslBand] || {};
      return band[path.split('.')[2]];
    }
    let cur = fx;
    for (const k of path.split('.')) {
      if (cur == null || typeof cur !== 'object') return undefined;
      cur = cur[k];
    }
    return cur;
  }

  function fxSetPath(path, value) {
    const fx = fxSettingsObj(true);
    if (!fx || !path) return false;
    if (path === 'hsl.band.h' || path === 'hsl.band.s' || path === 'hsl.band.l') {
      const b = fx.hsl.bands[state.hslBand];
      b[path.split('.')[2]] = Math.round(Number(value) || 0);
      return true;
    }
    const parts = path.split('.');
    let cur = fx;
    for (let i = 0; i < parts.length - 1; i++) {
      const k = parts[i];
      if (!cur[k] || typeof cur[k] !== 'object') cur[k] = {};
      cur = cur[k];
    }
    const last = parts[parts.length - 1];
    cur[last] = (typeof value === 'boolean') ? !!value
      : (typeof value === 'string') ? value
      : Math.round((Number(value) || 0) * 100) / 100;
    return true;
  }

  function fxFmtValue(inp, v) {
    const min = inp ? parseFloat(inp.min) : 0;
    return (Number.isFinite(min) && min < 0) ? fmtSigned(v) : fmtInt(v);
  }

  function syncFxControls() {
    const fx = getFx();
    $$('input[data-fx-bind]').forEach((inp) => {
      const path = inp.dataset.fxBind;
      let v = fxGetPath(fx, path);
      if (v === undefined || v === null || !Number.isFinite(Number(v))) v = parseFloat(inp.value) || 0;
      if (document.activeElement !== inp) inp.value = String(Math.round(Number(v)));
      updateSliderFill(inp);
      const valEl = $(`[data-fx-val="${path}"]`);
      if (valEl) valEl.textContent = fxFmtValue(inp, Number(inp.value));
    });
    $$('[data-fx-toggle]').forEach((cb) => { cb.checked = !!fxGetPath(fx, cb.dataset.fxToggle); });

    $$('#hsl-bands .hsl-band').forEach((b) => {
      const name = b.dataset.hslBand;
      const bb = (((fx.hsl || {}).bands || {})[name]) || {};
      const active = Math.abs(Number(bb.h) || 0) > 0.01 || Math.abs(Number(bb.s) || 0) > 0.01 || Math.abs(Number(bb.l) || 0) > 0.01;
      b.classList.toggle('active', name === state.hslBand);
      b.classList.toggle('has-adjust', active);
    });
    const bandName = $('#hsl-band-name');
    if (bandName) bandName.textContent = HSL_BAND_LABELS[state.hslBand] || state.hslBand;

    const mono = fx.mono || {};
    $$('#mono-filter-seg button').forEach((b) => b.classList.toggle('active', b.dataset.monoFilter === (mono.filter || 'none')));
    $$('#hsl-target-metric button').forEach((b) => b.classList.toggle('active', b.dataset.hslMetric === state.targetMetric));

    const dust = fx.dust || {};
    const count = Array.isArray(dust.spots) ? dust.spots.length : 0;
    const dc = $('#dust-count');
    if (dc) dc.textContent = count ? `${count} 处` : '0 处';
    const ds = $('#fx-dust-sens');
    if (ds) {
      if (document.activeElement !== ds) ds.value = String(state.fxDustSens);
      updateSliderFill(ds);
    }
    const dsv = $('#fx-dust-sens-val');
    if (dsv) dsv.textContent = String(Math.round(state.fxDustSens));
    $$('#dust-mode-seg button').forEach((b) => b.classList.toggle('active', b.dataset.dustMode === state.fxDustMode));

    syncAiDustUi(fx);
    refreshTargetUi(count);
  }

  const AI_STAGE_KEYS = {
    download: '正在下载组件…',
    extract: '正在解压组件…',
    probe: '正在自检模型…',
    prepare: '正在准备全分辨率图像…',
    model: '正在生成纤维概率图…',
    detect: '正在检测并修补瑕疵…',
    done: '完成',
    error: '失败',
  };
  const AI_KIND_KEYS = {
    dust: '灰尘点', soft: '软尘', speck: '小斑点',
    'hair/fibre': '纤维 / 毛发', fibre: '纤维 / 毛发', fiber: '纤维 / 毛发',
    scratch: '划痕', scratches: '划痕', patch: '亮色斑块', patches: '亮色斑块',
  };

  function aiStageLabel(stage) {
    const key = AI_STAGE_KEYS[stage] || '准备中…';
    return i18nT(key);
  }

  function syncAiControls() {
    const s = $('#ai-dust-sens');
    if (s) {
      if (document.activeElement !== s) s.value = String(state.aiDustSens);
      updateSliderFill(s);
    }
    const sv = $('#ai-dust-sens-val');
    if (sv) sv.textContent = `${Math.round(state.aiDustSens)}%`;
    $$('#ai-dust-mode-seg button').forEach((b) => {
      b.classList.toggle('active', b.dataset.aiMode === state.aiDustMode);
    });
    $$('.ai-cat').forEach((cb) => { cb.checked = state.aiDustCats.includes(cb.value); });
  }

  function syncAiDustUi(fxOpt) {
    const fx = fxOpt || getFx();
    syncAiControls();
    const dust = fx.dust || {};
    const ai = (dust.ai && typeof dust.ai === 'object') ? dust.ai : {};
    const info = state.aiDust || { supported: true, installed: false, provider: '', model_format: '', runtime: '' };
    const job = (info.job && typeof info.job === 'object') ? info.job : (state.aiJob || {});
    const has = !!state.file;
    const busy = !!state.editBusy || !!state.actionBusy || !!state.aiBusy;
    const running = !!job.running;
    const installed = !!info.installed;
    const supported = info.supported !== false;
    const pct = clamp(Number(job.percent) || 0, 0, 100);

    const stateEl = $('#ai-dust-state');
    if (stateEl) {
      let key = '未安装（首次约 86 MB）';
      if (!supported) key = '当前平台暂不支持';
      else if (running) key = AI_STAGE_KEYS[job.stage] || '准备中…';
      else if (installed) key = '已安装';
      stateEl.textContent = i18nT(key);
    }
    const verEl = $('#ai-dust-version');
    if (verEl) {
      verEl.textContent = installed ? String(info.installed_release || info.revision || '—') : '—';
    }
    const updEl = $('#ai-dust-update');
    if (updEl) {
      if (!supported) updEl.textContent = i18nT('当前平台暂不支持');
      else if (!installed) updEl.textContent = i18nT('安装后自动检查');
      else if (info.last_check_error) updEl.textContent = i18nT('检查失败：{0}', String(info.last_check_error));
      else if (info.update_available) updEl.textContent = i18nT('发现新版本：{0}', String(info.latest_release || ''));
      else if (info.update_checked_at) updEl.textContent = i18nT('已是最新（{0}）', String(info.update_checked_at));
      else updEl.textContent = i18nT('每次启动自动检查');
    }
    const engEl = $('#ai-dust-engine');
    if (engEl) {
      if (installed) {
        const provMap = { directml: 'DirectML', cpu: 'CPU', cuda: 'CUDA', coreml: 'CoreML' };
        const rawProv = String(info.provider || '').toLowerCase();
        const prov = provMap[rawProv] || (info.provider ? String(info.provider) : '—');
        const fmt = String(info.model_format || info.runtime || '').toUpperCase();
        engEl.textContent = fmt ? `${prov} · ${fmt}` : prov;
      } else {
        engEl.textContent = '—';
      }
    }
    const hint = $('#ai-dust-install-hint');
    if (hint) hint.hidden = installed;
    const installBtn = $('#btn-ai-install');
    if (installBtn) {
      installBtn.hidden = installed || running || !supported;
      installBtn.disabled = !has || busy || running;
    }
    const reBtn = $('#btn-ai-reinstall');
    if (reBtn) {
      reBtn.hidden = !installed || running;
      reBtn.disabled = !has || busy || running;
    }
    const checkBtn = $('#btn-ai-check');
    if (checkBtn) {
      checkBtn.hidden = !installed || !supported || running;
      checkBtn.disabled = busy || running;
    }
    const updateBtn = $('#btn-ai-update');
    if (updateBtn) {
      updateBtn.hidden = !installed || !supported || running || !info.update_available;
      updateBtn.disabled = busy || running;
    }
    const detectBtn = $('#btn-ai-detect');
    if (detectBtn) detectBtn.disabled = !has || busy || running || !installed || !supported;
    const clearBtn = $('#btn-ai-clear');
    if (clearBtn) clearBtn.disabled = !has || busy || running || (!ai.id && !ai.enabled);
    const en = $('#ai-dust-enabled');
    if (en) {
      en.checked = !!ai.enabled;
      en.disabled = !has || busy || running || !ai.id || !(Number(ai.pixels) > 0);
    }
    const wrap = $('#ai-dust-progress-wrap');
    const showBar = running || (!running && job.stage === 'error' && !!job.error);
    if (wrap) wrap.hidden = !showBar;
    if (showBar) {
      const fill = $('#ai-dust-progress-fill');
      if (fill) fill.style.width = `${pct.toFixed(1)}%`;
      const ptxt = $('#ai-dust-progress-text');
      if (ptxt) {
        ptxt.textContent = running
          ? `${aiStageLabel(job.stage)} ${Math.round(pct)}%`
          : i18nT('失败：{0}', String(job.error || ''));
      }
    }
    const sumEl = $('#ai-dust-summary');
    if (sumEl) {
      const count = Number(ai.count) || 0;
      const pixels = Number(ai.pixels) || 0;
      if (!ai.id) sumEl.textContent = i18nT('未运行');
      else if (!(pixels > 0)) sumEl.textContent = i18nT('未发现明显瑕疵');
      else if (ai.enabled) sumEl.textContent = i18nT('已修复 {0} 处 / {1} 像素', count, pixels);
      else sumEl.textContent = i18nT('已暂停（{0} 处 / {1} 像素）', count, pixels);
    }
    const detailEl = $('#ai-dust-detail');
    if (detailEl) {
      const bk = (ai.by_kind && typeof ai.by_kind === 'object') ? ai.by_kind : null;
      const parts = [];
      if (bk) {
        Object.keys(bk).forEach((k) => {
          const n = Number(bk[k]) || 0;
          if (n > 0) {
            const key = AI_KIND_KEYS[k] || AI_KIND_KEYS[String(k).toLowerCase()] || k;
            parts.push(`${i18nT(key)} ${n}`);
          }
        });
      }
      detailEl.textContent = parts.length ? parts.join(' · ') : '—';
    }
  }

  function refreshTargetUi(dustCount) {
    const has = !!state.file;
    const busy = !!state.editBusy || !!state.actionBusy;
    const ht = $('#btn-hsl-target');
    if (ht) {
      ht.disabled = !has || busy;
      ht.classList.toggle('active', state.targetMode === 'hsl');
      ht.setAttribute('aria-pressed', state.targetMode === 'hsl' ? 'true' : 'false');
      ht.title = state.targetMode === 'hsl' ? '目标调整已启用：点击退出（Esc）' : '目标调整：在画面上某个颜色上点按并左右拖动，直接调整该色段';
    }
    const ct = $('#btn-curve-target');
    if (ct) {
      ct.disabled = !has || busy;
      ct.classList.toggle('active', state.targetMode === 'curve');
      ct.setAttribute('aria-pressed', state.targetMode === 'curve' ? 'true' : 'false');
      ct.title = state.targetMode === 'curve' ? '曲线目标调整已启用：点击退出（Esc）' : '目标调整：在画面上按住上下拖动，直接调整当前通道对应亮度的曲线';
    }
    const hr = $('#btn-hsl-reset');
    if (hr) hr.disabled = !has || busy;
    const fxr = $('#btn-fx-reset');
    if (fxr) fxr.disabled = !has || busy;
    const detect = $('#btn-dust-detect');
    if (detect) detect.disabled = !has || busy;
    const dc = (dustCount === undefined) ? ((getFx().dust || {}).spots || []).length : dustCount;
    const clear = $('#btn-dust-clear');
    if (clear) clear.disabled = !has || busy || !dc;
  }

  function renderFxPanel() {
    syncFxControls();
  }

  function setHslBand(name) {
    if (!HSL_BANDS.includes(name)) return;
    state.hslBand = name;
    const chip = $('#hsl-sample-chip');
    if (chip) chip.hidden = true;
    syncFxControls();
  }

  function rgbToHsv(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    let h = 0;
    if (d > 1e-6) {
      if (mx === r) h = ((g - b) / d) % 6;
      else if (mx === g) h = (b - r) / d + 2;
      else h = (r - g) / d + 4;
      h *= 60;
      if (h < 0) h += 360;
    }
    return { h, s: mx > 1e-6 ? d / mx : 0, v: mx };
  }

  function nearestHslBand(h) {
    let best = HSL_BANDS[0], bd = 999;
    HSL_BANDS.forEach((name) => {
      let d = Math.abs(h - HSL_CENTERS[name]);
      if (d > 180) d = 360 - d;
      if (d < bd) { bd = d; best = name; }
    });
    return best;
  }

  function sampleCanvasAt(clientX, clientY) {
    const wrap = $('#canvas-wrap');
    const img = (state.compareMode === 'original' && $('#img-original')) ? $('#img-original') : $('#img-developed');
    if (!wrap || !img) return null;
    const r = wrap.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return null;
    const u = clamp((clientX - r.left) / r.width, 0.0001, 0.9999);
    const v = clamp((clientY - r.top) / r.height, 0.0001, 0.9999);
    const iw = img.naturalWidth || img.width || 0, ih = img.naturalHeight || img.height || 0;
    if (!iw || !ih) return null;
    const cx = Math.min(iw - 1, Math.floor(u * iw));
    const cy = Math.min(ih - 1, Math.floor(v * ih));
    try {
      const cv = document.createElement('canvas');
      cv.width = 1; cv.height = 1;
      const ctx = cv.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(img, cx, cy, 1, 1, 0, 0, 1, 1);
      const d = ctx.getImageData(0, 0, 1, 1).data;
      return { r: d[0], g: d[1], b: d[2], u, v, clientX, clientY };
    } catch (e) {
      return null;
    }
  }

  function showTargetMarker(u, v, drag) {
    const m = $('#target-marker');
    const wrap = $('#canvas-wrap');
    if (!m || !wrap) return;
    const wr = wrap.getBoundingClientRect();
    m.hidden = false;
    m.style.left = (u * wr.width) + 'px';
    m.style.top = (v * wr.height) + 'px';
    m.classList.toggle('metric-h', !!drag && drag.mode === 'hsl' && drag.metric === 'h');
    m.classList.toggle('metric-s', !!drag && drag.mode === 'hsl' && drag.metric === 's');
    m.classList.toggle('metric-l', !!drag && drag.mode === 'hsl' && drag.metric === 'l');
    m.classList.toggle('mode-curve', !!drag && drag.mode === 'curve');
  }

  function hideTargetMarker() {
    const m = $('#target-marker');
    if (m) m.hidden = true;
    const chip = $('#hsl-sample-chip');
    if (chip) chip.hidden = true;
  }

  function setTargetMode(mode) {
    const valid = [null, 'hsl', 'curve'];
    const next = valid.includes(mode) ? mode : null;
    if (next && (!state.file || state.editBusy || state.actionBusy)) return;
    const finalMode = state.targetMode === next ? null : next;
    if (finalMode && state.tool) setTool(null);
    if (state.densityPicker) cancelDensityPicker();
    state.targetMode = finalMode;
    state.targetDrag = null;
    document.body.classList.toggle('target-adjust', !!finalMode);
    document.body.classList.toggle('target-hsl', finalMode === 'hsl');
    document.body.classList.toggle('target-curve', finalMode === 'curve');
    if (!finalMode) hideTargetMarker();
    syncFxControls();
    if (finalMode === 'hsl') {
      toast('HSL 目标调整：在画面上按住某个颜色并左右拖动，调整该色段的当前指标（Esc 退出）', 'info', 3000);
    } else if (finalMode === 'curve') {
      toast('曲线目标调整：在画面上按住并上下拖动，直接调整当前通道对应亮度的曲线（Esc 退出）', 'info', 3000);
    }
  }

  function beginTargetDrag(ev) {
    if (!state.file || !state.targetMode || ev.button !== 0) return false;
    const px = sampleCanvasAt(ev.clientX, ev.clientY);
    if (!px) return false;
    const wrap = $('#canvas-wrap');
    if (!wrap) return false;
    const mode = state.targetMode;
    const drag = {
      pointerId: ev.pointerId, mode, startX: ev.clientX, startY: ev.clientY,
      pixel: px, wrap, moved: false,
    };
    if (mode === 'hsl') {
      const hsv = rgbToHsv(px.r, px.g, px.b);
      const band = nearestHslBand(hsv.h);
      state.hslBand = band;
      const fx = getFx();
      const cur = (((fx.hsl || {}).bands || {})[band]) || {};
      drag.band = band;
      drag.metric = state.targetMetric;
      drag.startVal = Number(cur[state.targetMetric]) || 0;
      drag.hsv = hsv;
      if (hsv.s < 0.08) toast('该区域接近中性灰，仍按最近色段调整；可改在彩色区域取样', 'info', 2600);
      const chip = $('#hsl-sample-chip');
      if (chip) {
        chip.hidden = false;
        chip.style.background = `rgb(${px.r},${px.g},${px.b})`;
        chip.title = `采样 RGB ${px.r} / ${px.g} / ${px.b} · HSV ${Math.round(hsv.h)}° / ${Math.round(hsv.s * 100)}% / ${Math.round(hsv.v * 100)}%`;
      }
      syncFxControls();
    } else if (mode === 'curve') {
      const X = Math.round(clamp(0.2126 * px.r + 0.7152 * px.g + 0.0722 * px.b, 1, 254));
      const tab = curveTableJS(state.curve.interior);
      let idx = -1, bestD = 999;
      state.curve.interior.forEach((p, i) => { const dd = Math.abs(p[0] - X); if (dd < bestD) { bestD = dd; idx = i; } });
      if (idx >= 0 && bestD <= 8) {
        drag.point = state.curve.interior[idx];
        drag.created = false;
        drag.startY = drag.point[1];
        drag.X = drag.point[0];
      } else {
        drag.point = null;
        drag.created = true;
        drag.X = X;
        drag.startY = Math.round(tab[X]);
      }
    }
    state.targetDrag = drag;
    document.body.classList.add('target-dragging');
    if (wrap.setPointerCapture) { try { wrap.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ } }
    showTargetMarker(px.u, px.v, drag);
    ev.preventDefault();
    return true;
  }

  function updateTargetDrag(ev) {
    const d = state.targetDrag;
    if (!d || ev.pointerId !== d.pointerId) return false;
    const dx = ev.clientX - d.startX, dy = ev.clientY - d.startY;
    if (Math.abs(dx) > 1 || Math.abs(dy) > 1) d.moved = true;
    if (d.mode === 'hsl') {
      const val = clamp(d.startVal + dx * 0.45, -100, 100);
      fxSetPath(`hsl.band.${d.metric}`, val);
      syncFxControls();
      scheduleDevelop(70, 'HSL 目标调整');
    } else if (d.mode === 'curve') {
      let ref = d.point;
      if (!ref) {
        if (state.curve.interior.length >= 8) {
          let bi = 0, bd = 999;
          state.curve.interior.forEach((p, i) => { const dd = Math.abs(p[0] - d.X); if (dd < bd) { bd = dd; bi = i; } });
          ref = state.curve.interior[bi];
          d.created = false;
          d.startY = ref[1];
        } else {
          ref = [d.X, d.startY];
          state.curve.interior.push(ref);
          d.point = ref;
        }
      }
      const ny = Math.round(clamp(d.startY - dy * 0.9, 0, 255));
      if (d.created) ref[0] = Math.round(clamp(d.X + dx * 0.15, 1, 254));
      ref[1] = ny;
      state.curve.interior.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      setGradation(state.activeChannel, state.curve.interior);
      drawCurves();
      updateCurvePointList();
      scheduleDevelop(70, '曲线目标调整');
    }
    if (ev.clientX != null) {
      const wrap = $('#canvas-wrap');
      if (wrap) {
        const wr = wrap.getBoundingClientRect();
        if (wr.width > 0 && wr.height > 0) {
          showTargetMarker(clamp((ev.clientX - wr.left) / wr.width, 0, 1), clamp((ev.clientY - wr.top) / wr.height, 0, 1), d);
        }
      }
    }
    return true;
  }

  function endTargetDrag(ev) {
    const d = state.targetDrag;
    if (!d) return;
    state.targetDrag = null;
    document.body.classList.remove('target-dragging');
    hideTargetMarker();
    if (d.wrap && d.wrap.releasePointerCapture && ev && ev.pointerId !== undefined) {
      try { d.wrap.releasePointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    }
    if (d.moved) scheduleDevelop(0, d.mode === 'hsl' ? 'HSL 目标调整' : '曲线目标调整');
  }

  function resetHslNow() {
    if (!state.file || state.editBusy) return;
    const fx = fxSettingsObj(true);
    if (!fx) return;
    fx.hsl = defaultFxJs().hsl;
    syncFxControls();
    scheduleDevelop(0, '重置 HSL');
    toast('已重置 HSL 颜色混合器', 'info', 1800);
  }

  function commitFxSlider(inp, immediate) {
    if (!state.file || !inp) return;
    const path = inp.dataset.fxBind;
    const v = parseFloat(inp.value);
    if (!Number.isFinite(v)) return;
    fxSetPath(path, v);
    updateSliderFill(inp);
    const valEl = $(`[data-fx-val="${path}"]`);
    if (valEl) valEl.textContent = fxFmtValue(inp, v);
    let label = '调整特效';
    if (path.startsWith('hsl.')) label = '调整 HSL';
    else if (path.startsWith('mono.')) label = '调整黑白胶片';
    else if (path.startsWith('lens.')) label = '镜头校正';
    else if (path.startsWith('finish.structure')) label = '调整结构';
    else if (path.startsWith('finish.glow')) label = '调整柔焦辉光';
    else if (path.startsWith('grain.')) label = '调整胶片颗粒';
    else if (path.startsWith('vignette.')) label = '调整暗角';
    scheduleDevelop(immediate ? 0 : 70, label);
  }

  // ======================================================================
  // 显影请求（防抖 + 取消过期请求）
  // ======================================================================
  function scheduleDevelop(delay = 110, label = '调整参数') {
    if (!state.settings) return;
    state.developLabel = label || '调整参数';
    clearTimeout(developTimer);
    // 立刻推进序号并中止在途请求：拖动期间旧响应绝不能覆盖刚输入的新值。
    developSeq += 1;
    if (developAbort) { try { developAbort.abort(); } catch (e) { /* ignore */ } developAbort = null; }
    developPending = true;
    developTimer = setTimeout(() => { developTimer = null; runDevelop(); }, delay);
  }

  async function doDevelop() {
    if (!state.settings) { developPending = false; return true; }
    const seq = developSeq;
    developPending = false;
    if (developAbort) { try { developAbort.abort(); } catch (e) { /* ignore */ } }
    const controller = new AbortController();
    developAbort = controller;
    setStatus('显影中…', 'busy');
    try {
      const st = await apiPost('/api/develop', { settings: state.settings, label: state.developLabel || '调整参数' }, { signal: controller.signal });
      if (seq !== developSeq) return false;
      state.settings = st.settings;
      state.histogram = st.histogram;
      state.stats = st.stats;
      state.density = st.density || { enabled: false };
      if (st.density_rolls) state.densityRolls = st.density_rolls;
      state.previewRev = st.preview_rev;
      state.developMs = st.develop_ms;
      state.activePreset = st.active_preset;
      syncEditState(st);
      preloadPreview(st.preview_rev, { thumb: true });
      syncControls();
      drawHistogram();
      drawCurves();
      drawDensityWaveform();
      drawDensityCurves();
      renderEditPanels();
      updateStageInfo();
      updateStatusRight();
      scheduleExportPreview();
      setStatus('就绪', 'idle');
      return true;
    } catch (err) {
      if (err && err.name === 'AbortError') return false;
      if (seq !== developSeq) return false;
      toast(err.message || '显影失败', 'error', 4200);
      flashError('显影失败');
      setStatus('就绪', 'idle');
      return false;
    } finally {
      if (developAbort === controller) developAbort = null;
    }
  }

  function runDevelop() {
    if (developTimer) { clearTimeout(developTimer); developTimer = null; }
    const p = doDevelop();
    developRunning = p;
    p.finally(() => { if (developRunning === p) developRunning = null; });
    return p;
  }

  async function flushDevelopNow() {
    // 把仍在防抖队列里的显影立即发送并等待结果，避免随后的裁剪/导出/切换读到旧参数。
    if (developTimer) { clearTimeout(developTimer); developTimer = null; }
    for (let i = 0; i < 8; i++) {
      if (developRunning) {
        try { await developRunning; } catch (e) { /* ignore */ }
      }
      if (!developPending) return true;
      const ok = await runDevelop();
      if (!ok && !developPending) return false;
    }
    return !developPending && !developRunning;
  }

  function preloadPreview(rev, opts = {}) {
    const token = ++previewToken;
    const url = `/api/preview.jpg?rev=${rev}`;
    const im = new Image();
    im.onload = () => {
      if (token !== previewToken) return;
      const dev = $('#img-developed');
      if (dev) {
        if (!dev._fcrOverlayBound) {
          dev._fcrOverlayBound = true;
          dev.addEventListener('load', () => drawEditOverlay());
        }
        dev.src = url;
      }
      requestAnimationFrame(() => drawEditOverlay());
    };
    im.onerror = () => {
      if (token === previewToken) {
        const dev = $('#img-developed');
        if (dev) dev.src = url;
      }
    };
    im.src = url;
  }

  function loadRawPreview() {
    if (state.rawToken === undefined) state.rawToken = 0;
    const token = ++state.rawToken;
    const url = `/api/raw_preview.jpg?rev=${state.previewRev}-${Date.now()}`;
    const img = $('#img-original');
    const pre = new Image();
    pre.onload = () => { if (token === state.rawToken) img.src = url; };
    pre.onerror = () => { if (token === state.rawToken) img.src = url; };
    pre.src = url;
  }

  // ======================================================================
  // 应用状态（来自后端）
  // ======================================================================
  function applyServerState(st, opts = {}) {
    if (!st) return;
    state.server = st;
    state.settings = st.settings || null;
    state.file = st.file || null;
    if (st.presets) state.presets = st.presets;
    state.activePreset = st.active_preset || null;
    state.histogram = st.histogram || null;
    state.stats = st.stats || null;
    state.density = st.density || { enabled: false };
    if (Array.isArray(st.density_rolls)) state.densityRolls = st.density_rolls;
    state.previewSize = st.preview_size || [0, 0];
    state.previewRev = st.preview_rev || 0;
    state.developMs = st.develop_ms || 0;
    state.recent = st.recent || [];
    state.examples = st.examples || [];
    if (st.library) state.library = Array.isArray(st.library) ? st.library : [];
    if (st.ai_dust && typeof st.ai_dust === 'object') {
      state.aiDust = st.ai_dust;
      state.aiJob = st.ai_dust.job || null;
    } else if (!state.aiDust) {
      state.aiDust = { supported: true, installed: false, provider: '', model_format: '', runtime: '', job: null };
    }
    const prevActiveId = state.activeId;
    state.activeId = st.active_id || null;
    if (prevActiveId !== state.activeId) resetEditTransientState();
    syncEditState(st);
    if (Array.isArray(st.frames) && st.frames.length) state.frames = st.frames;
    if (st.firmware) state.firmware = st.firmware;
    if (st.scan_log !== undefined) state.scanLog = st.scan_log;
    syncThemeFromState(st);
    const hasFile = !!st.has_file && !!st.file;

    document.body.classList.toggle('no-file', !hasFile);
    document.body.classList.toggle('has-file-ui', hasFile);
    syncRequiresFileState();
    $$('.menu-item[data-need-file]').forEach((b) => { b.disabled = !hasFile; });
    renderRecentNav();

    if (hasFile) {
      const p = st.file.path;
      const gKey = JSON.stringify((st.flex_edit && st.flex_edit.geometry) || {});
      const rawDirty = state.lastPath !== p || state._rawGeomKey !== gKey;
      if (rawDirty) {
        state.lastPath = p;
        state._rawGeomKey = gKey;
        loadRawPreview();
        const er = $('#export-result'); if (er) er.classList.add('hidden');
      }
      preloadPreview(state.previewRev, { thumb: true });
      renderLeftPanel();
      renderPresetChips();
      if (opts.sync !== false) syncControls();
      drawHistogram();
      drawCurves();
      drawDensityWaveform();
      drawDensityCurves();
      updateStageInfo();
      layoutStage();
      updateOutputFormatUi();
      scheduleExportPreview();
      renderEditPanels();
      updateStatusRight();
      if (opts.keepStatus !== true) setStatus('就绪', 'idle');
    } else {
      state.lastPath = null;
      state._rawGeomKey = null;
      renderLeftPanel();
      renderRecentNav();
      renderEditPanels();
      setStatus('就绪', 'idle');
    }
    if (st.saved) showSaveResult(st.saved);
    renderLibraryUi();
    // 刷新打开弹窗里的列表（如果它存在）
    renderOpenModalLists();
  }

  // ======================================================================
  // 左栏
  // ======================================================================
  function renderLeftPanel() {
    const f = state.file;
    const has = !!f;
    const set = (id, txt) => { const el = $(id); if (el) el.textContent = txt; };

    if (has) {
      set('#fact-dims', `${f.width} × ${f.height} px`);
      set('#fact-dpi', formatDpi(f.dpi));
      const encTxt = f.kind === 'tiff' || f.raw_encoding === 'tiff16'
        ? '16-bit 线性 TIFF (scene-linear)'
        : (f.raw_encoding === 'sqrt16' ? 'sqrt16 · 14-bit' : 'γ2 14-bit (<<2)');
      set('#fact-encoding', encTxt);
      const src = f.source || {};
      set('#fact-scanner', `${src.scanner_name || ('模型 ' + src.scanner_model)}${src.scan_ppi ? ' · ' + Math.round(src.scan_ppi) + ' ppi' : ''}`);
      const meta = f.metadata || {};
      let frameTxt = '—';
      if (meta.FrameName) {
        const code = meta.FrameCode !== undefined ? ` · 0x${Number(meta.FrameCode).toString(16).padStart(4, '0')}` : '';
        frameTxt = `${meta.FrameName}${code}`;
      } else if (f.description && f.description.Frame !== undefined) {
        frameTxt = `Frame ${f.description.Frame}`;
      }
      set('#fact-frame', frameTxt);
      const fs = $('#frame-select');
      if (fs) {
        fs.innerHTML = `<option>${escapeHtml(frameTxt)}</option>`;
        fs.selectedIndex = 0;
      }
      set('#fact-take', meta.Take ? ((meta.Simulated || meta.Simulation) ? `take ${meta.Take}（模拟）` : `take ${meta.Take}`) : '—');
      const srcMap = { xml: '0xC519 XML', binary: '0xB4C5 二进制', legacy: '0xB4C0 旧版', default: '默认回退', tiff: '16-bit TIFF 输入' };
      set('#fact-settings-src', srcMap[f.settings_source] || f.settings_source || '—');
      set('#fact-size', fmtBytes(f.file_size));
      set('#fact-settings-count', `${f.settings_count ?? 1} 个 · 当前 #${(f.current_index ?? 0) + 1}`);
      set('#stage-file-name', f.name);
      const kindTxt = (f.kind === 'tiff' || f.raw_encoding === 'tiff16') ? 'TIFF 16-bit' : '3F';
      set('#stage-file-sub', `${kindTxt} · ${f.width}×${f.height} · ${formatDpi(f.dpi)} · ${srcMap[f.settings_source] || f.settings_source}`);
      const saveB1 = $('#btn-save3f'), saveB2 = $('#btn-save3f-panel');
      const canSave3f = f.can_save_3f !== false && f.kind !== 'tiff';
      if (saveB1) { saveB1.disabled = !canSave3f; saveB1.title = canSave3f ? '另存为 3F 工程文件' : 'TIFF 输入不支持另存为 3F，请导出成片'; }
      if (saveB2) { saveB2.disabled = !canSave3f; saveB2.title = canSave3f ? '' : 'TIFF 输入不支持另存为 3F，请导出成片'; }
      const sm = $('#status-mid');
      if (sm) { sm.textContent = f.path || ''; sm.title = f.path || ''; }

      const dpi = Number(f.dpi) > 0 ? Number(f.dpi) : 300;
      const eff = (state.effectiveSize && state.effectiveSize[0] > 0) ? state.effectiveSize : [f.width, f.height];
      set('#size-width', (eff[0] / dpi * 2.54).toFixed(2));
      set('#size-height', (eff[1] / dpi * 2.54).toFixed(2));
      set('#size-zoom', String(Math.max(1, Math.round(eff[0] / Math.max(1, f.width) * 100))));
      const corr = curCorr();
      const gray = corr && [2, 3, 5].includes(Number(corr.Mode));
      set('#size-mb', (eff[0] * eff[1] * (gray ? 2 : 6) / (1024 * 1024)).toFixed(2));
      set('#size-ppi', String(Math.round(Number(f.dpi) || 300)));

      const nb = $('#notice-box');
      const notes = Array.isArray(f.notices) ? f.notices : [];
      if (notes.length) {
        nb.classList.remove('hidden');
        nb.innerHTML = `<b>解析提示（${notes.length}）</b><br>` + notes.slice(0, 3).map(escapeHtml).join('<br>') + (notes.length > 3 ? `<br>…等 ${notes.length} 条` : '');
      } else {
        nb.classList.add('hidden');
        nb.textContent = '';
      }
    } else {
      ['#fact-dims', '#fact-dpi', '#fact-encoding', '#fact-scanner', '#fact-frame', '#fact-take', '#fact-settings-src', '#fact-size', '#fact-settings-count',
        '#size-width', '#size-height', '#size-mb', '#size-ppi'].forEach((id) => set(id, '—'));
      set('#size-zoom', '100');
      const fs = $('#frame-select');
      if (fs) { fs.innerHTML = '<option>—</option>'; fs.selectedIndex = 0; }
      const nb = $('#notice-box');
      if (nb) { nb.classList.add('hidden'); nb.textContent = ''; }
      set('#stage-file-name', '未打开文件');
      set('#stage-file-sub', '—');
      const sm = $('#status-mid');
      if (sm) { sm.textContent = ''; sm.title = ''; }
    }

    renderOutputFileFacts();
    renderRecentNav();
  }

  function renderRecentNav() {
    const prev = $('#btn-prev'), next = $('#btn-next');
    if (!prev || !next) return;
    const recent = state.recent || [];
    const cur = state.file && state.file.path;
    const ix = recent.findIndex((r) => r.path === cur);
    prev.disabled = recent.length < 2;
    next.disabled = recent.length < 2;
    prev.title = ix > 0 ? `上一个：${recent[ix - 1].name}` : '最近文件：上一个';
    next.title = (ix >= 0 && ix < recent.length - 1) ? `下一个：${recent[ix + 1].name}` : '最近文件：下一个';
  }

  function tagByHex(f, hex) {
    return (f.tags || []).find((t) => t.tag_hex === hex) || null;
  }

  function renderOutputFileFacts() {
    const wrap = $('#output-file-facts');
    if (!wrap) return;
    const f = state.file;
    let rows;
    if (!f) {
      rows = [['IFD0', '—'], ['预览 IFD1 / IFD2', '—'], ['0xC519 XML', '—'], ['0xB4C5 二进制', '—'], ['缩略图 0xC51A', '—'], ['字节序 / 标签数', '—'], ['SourceInfo 0xB4C7', '—'], ['SHA-256 前 16 位', '—']];
    } else {
      const tXml = tagByHex(f, '0xC519');
      const tBin = tagByHex(f, '0xB4C5');
      const tThumb = tagByHex(f, '0xC51A') || tagByHex(f, '0xB4C1');
      const tSrc = tagByHex(f, '0xB4C7');
      rows = [
        ['IFD0', `${f.width} × ${f.height} · ${f.order || ''}`],
        ['预览 IFD1 / IFD2', `${f.preview1_size ? f.preview1_size.join('×') : '—'} / ${f.preview2_size ? f.preview2_size.join('×') : '—'}`],
        ['0xC519 XML', tXml ? `载荷 ${fmtBytes(tXml.size)} · 来源 ${f.settings_source}` : '—'],
        ['0xB4C5 二进制', tBin ? `${fmtBytes(tBin.size)}` : '—'],
        ['缩略图 0xC51A', f.thumbnail ? `${f.thumbnail[0]}×${f.thumbnail[1]}${tThumb ? ' · ' + fmtBytes(tThumb.size) : ''}` : '—'],
        ['字节序 / 标签数', `${f.order || '—'} · ${f.tag_count ?? '—'} 项`],
        ['SourceInfo 0xB4C7', tSrc ? `${tSrc.size} B` : '—'],
        ['SHA-256 前 16 位', f.sha256_16 || '—'],
      ];
    }
    wrap.innerHTML = rows.map(([k, v]) => `<div class="fact"><span>${escapeHtml(k)}</span><b>${escapeHtml(v)}</b></div>`).join('');
  }

  // ======================================================================
  // 舞台 / 预览 / 直方图
  // ======================================================================
  const ZOOM_MIN = 0.05;
  const ZOOM_MAX = 6;

  function fitScaleValue() {
    if (!state.file || !state.previewSize || state.previewSize[0] <= 0) return 1;
    const [iw, ih] = state.previewSize;
    const scroll = $('#viewport-scroll');
    if (!scroll) return 1;
    const availW = Math.max(60, scroll.clientWidth - 36);
    const availH = Math.max(60, scroll.clientHeight - 36);
    return Math.max(0.001, Math.min(availW / iw, availH / ih));
  }

  function currentZoomScale() {
    return state.zoom === 'fit' ? fitScaleValue() : clamp(state.zoomFactor || 1, ZOOM_MIN, ZOOM_MAX);
  }

  function viewportAnchor(clientX, clientY) {
    const img = $('#img-developed');
    const scroll = $('#viewport-scroll');
    if (!img || !scroll) return null;
    const r = img.getBoundingClientRect();
    const sr = scroll.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0 || sr.width <= 0 || sr.height <= 0) return null;
    const x = clientX == null ? sr.left + sr.width / 2 : clientX;
    const y = clientY == null ? sr.top + sr.height / 2 : clientY;
    return {
      u: clamp((x - r.left) / r.width, 0, 1),
      v: clamp((y - r.top) / r.height, 0, 1),
      x, y,
    };
  }

  function restoreViewportAnchor(anchor) {
    if (!anchor) return;
    const img = $('#img-developed');
    const scroll = $('#viewport-scroll');
    if (!img || !scroll) return;
    const r = img.getBoundingClientRect();
    const px = r.left + anchor.u * r.width;
    const py = r.top + anchor.v * r.height;
    scroll.scrollLeft += (px - anchor.x);
    scroll.scrollTop += (py - anchor.y);
  }

  function syncCanvasPanState(forceOff) {
    const scroll = $('#viewport-scroll');
    const canPan = !forceOff && !!state.file && !!scroll && (
      scroll.scrollWidth > scroll.clientWidth + 1 ||
      scroll.scrollHeight > scroll.clientHeight + 1
    );
    state.canPan = canPan;
    document.body.classList.toggle('canvas-pannable', canPan);
    return canPan;
  }

  function layoutStage() {
    if (!state.file || !state.previewSize || state.previewSize[0] <= 0) {
      syncCanvasPanState(true);
      const zv = $('#zoom-value'); if (zv) zv.textContent = '—';
      const zs = $('#status-zoom'); if (zs) zs.textContent = '—';
      const zsl = $('#zoom-slider'); if (zsl) { zsl.disabled = true; }
      return;
    }
    const [iw, ih] = state.previewSize;
    let scale, label, segKey;
    if (state.zoom === 'fit') {
      scale = fitScaleValue();
      label = `适应 · ${Math.round(scale * 100)}%`;
      segKey = 'fit';
    } else {
      scale = clamp(state.zoomFactor || 1, ZOOM_MIN, ZOOM_MAX);
      label = `${Math.round(scale * 100)}%`;
      const fitS = fitScaleValue();
      segKey = Math.abs(scale - fitS) < 0.002 ? 'fit' : 'actual';
      if (segKey === 'fit') label = `适应 · ${Math.round(scale * 100)}%`;
    }
    const w = Math.max(1, Math.round(iw * scale));
    const h = Math.max(1, Math.round(ih * scale));
    const wrap = $('#canvas-wrap');
    wrap.style.width = w + 'px';
    wrap.style.height = h + 'px';
    const zv = $('#zoom-value');
    if (zv) zv.textContent = `${Math.round(scale * 100)}%`;
    $$('#zoom-seg button').forEach((b) => b.classList.toggle('active', b.dataset.zoom === segKey));
    const zs = $('#status-zoom');
    if (zs) zs.textContent = label;
    const zsl = $('#zoom-slider');
    if (zsl) {
      zsl.disabled = false;
      if (document.activeElement !== zsl) zsl.value = String(Math.round(clamp(scale * 100, 5, 600)));
      updateSliderFill(zsl);
    }
    syncCanvasPanState();
    drawEditOverlay();
  }

  function setZoom(zoom, factor, anchor) {
    if (!state.file || !state.previewSize || state.previewSize[0] <= 0) return;
    const a = anchor === undefined ? viewportAnchor() : anchor;
    if (zoom === 'fit') {
      state.zoom = 'fit';
    } else {
      state.zoom = 'actual';
      state.zoomFactor = clamp(factor || 1, ZOOM_MIN, ZOOM_MAX);
    }
    layoutStage();
    restoreViewportAnchor(a);
  }

  function zoomBy(factor) {
    if (!state.file || !state.previewSize || !state.previewSize[0]) return;
    const cur = currentZoomScale();
    const next = clamp(cur * factor, ZOOM_MIN, ZOOM_MAX);
    if (Math.abs(next - cur) < 0.0005) return;
    // 不再在适应窗口附近硬跳：缩小可平滑低于适应比例（居中显示），随时可点“适应”复位。
    setZoom('actual', next, viewportAnchor());
  }

  function zoomMarqueeRect() {
    const d = state.zoomDrag;
    const wrap = $('#canvas-wrap');
    if (!d || !wrap) return null;
    const wr = wrap.getBoundingClientRect();
    const x0 = clamp(Math.min(d.startX, d.lastX), wr.left, wr.right);
    const x1 = clamp(Math.max(d.startX, d.lastX), wr.left, wr.right);
    const y0 = clamp(Math.min(d.startY, d.lastY), wr.top, wr.bottom);
    const y1 = clamp(Math.max(d.startY, d.lastY), wr.top, wr.bottom);
    return { x0, y0, x1, y1, width: x1 - x0, height: y1 - y0, wr };
  }

  function zoomTargetForBox(rect) {
    if (!rect || !state.previewSize || state.previewSize[0] <= 0) return currentZoomScale();
    const scroll = $('#viewport-scroll');
    const wrap = $('#canvas-wrap');
    if (!scroll || !wrap) return currentZoomScale();
    const wr = rect.wr;
    if (wr.width <= 0 || wr.height <= 0) return currentZoomScale();
    const u0 = clamp((rect.x0 - wr.left) / wr.width, 0, 1);
    const u1 = clamp((rect.x1 - wr.left) / wr.width, 0, 1);
    const v0 = clamp((rect.y0 - wr.top) / wr.height, 0, 1);
    const v1 = clamp((rect.y1 - wr.top) / wr.height, 0, 1);
    const selW = Math.max(1, (u1 - u0) * state.previewSize[0]);
    const selH = Math.max(1, (v1 - v0) * state.previewSize[1]);
    const availW = Math.max(20, scroll.clientWidth - 32);
    const availH = Math.max(20, scroll.clientHeight - 32);
    return clamp(Math.min(availW / selW, availH / selH), ZOOM_MIN, ZOOM_MAX);
  }

  function updateZoomMarquee() {
    const rect = zoomMarqueeRect();
    const mq = $('#zoom-marquee');
    if (!rect || !mq) return;
    if (rect.width < 1 || rect.height < 1) { mq.hidden = true; return; }
    mq.hidden = false;
    mq.style.left = (rect.x0 - rect.wr.left) + 'px';
    mq.style.top = (rect.y0 - rect.wr.top) + 'px';
    mq.style.width = Math.max(1, rect.width) + 'px';
    mq.style.height = Math.max(1, rect.height) + 'px';
    const lbl = $('#zoom-marquee-label');
    if (lbl) lbl.textContent = `${Math.round(zoomTargetForBox(rect) * 100)}%`;
  }

  function cancelZoomDrag() {
    const d = state.zoomDrag;
    const mq = $('#zoom-marquee');
    if (mq) mq.hidden = true;
    state.zoomDrag = null;
    document.body.classList.remove('zoom-dragging');
    if (d && d.pointerId !== undefined) {
      const wrap = $('#canvas-wrap');
      if (wrap && wrap.releasePointerCapture) {
        try { wrap.releasePointerCapture(d.pointerId); } catch (err) { /* ignore */ }
      }
    }
  }

  function beginPanDrag(ev) {
    const scroll = $('#viewport-scroll');
    if (!scroll) return;
    state.panDrag = {
      pointerId: ev.pointerId,
      startX: ev.clientX,
      startY: ev.clientY,
      left: scroll.scrollLeft,
      top: scroll.scrollTop,
    };
    document.body.classList.add('canvas-panning');
    const wrap = $('#canvas-wrap');
    if (wrap && wrap.setPointerCapture) {
      try { wrap.setPointerCapture(ev.pointerId); } catch (err) { /* ignore */ }
    }
    ev.preventDefault();
  }

  function endPanDrag() {
    const d = state.panDrag;
    state.panDrag = null;
    document.body.classList.remove('canvas-panning');
    if (d && d.pointerId !== undefined) {
      const wrap = $('#canvas-wrap');
      if (wrap && wrap.releasePointerCapture) {
        try { wrap.releasePointerCapture(d.pointerId); } catch (err) { /* ignore */ }
      }
    }
  }

  function onCanvasZoomPointerDown(ev) {
    if (!state.file || !state.previewSize || state.previewSize[0] <= 0) return;
    const isMiddle = ev.button === 1;
    const spaceLeft = ev.button === 0 && state.spacePan;
    if (isMiddle || spaceLeft) {
      if (state.zoomDrag) cancelZoomDrag();
      beginPanDrag(ev);
      return;
    }
    if (ev.button !== 0 || state.zoomDrag || state.panDrag || state.targetDrag) return;
    const target = ev.target;
    if (target && target.closest && target.closest('#split-handle, #compare-bar, #gray-marker, #target-marker, button, input, select, textarea, a')) return;
    if (state.targetMode && !state.tool && !state.densityPicker) {
      if (beginTargetDrag(ev)) return;
    }
    if (state.tool || state.densityPicker) return;
    // 放大到超出视口后，左键拖动默认平移画面；Shift+拖动仍可框选放大。
    // 适应窗口时画面无法平移，左键拖动仍直接框选放大。
    if (state.canPan && !ev.shiftKey) {
      beginPanDrag(ev);
      return;
    }
    const wrap = ev.currentTarget;
    const wr = wrap.getBoundingClientRect();
    if (wr.width <= 0 || wr.height <= 0) return;
    const sx = clamp(ev.clientX, wr.left, wr.right);
    const sy = clamp(ev.clientY, wr.top, wr.bottom);
    state.zoomDrag = {
      pointerId: ev.pointerId,
      startX: sx, startY: sy,
      lastX: sx, lastY: sy,
    };
    document.body.classList.add('zoom-dragging');
    if (wrap.setPointerCapture) {
      try { wrap.setPointerCapture(ev.pointerId); } catch (err) { /* ignore */ }
    }
    ev.preventDefault();
    updateZoomMarquee();
  }

  function onCanvasZoomPointerMove(ev) {
    if (state.targetDrag && ev.pointerId === state.targetDrag.pointerId) {
      if (updateTargetDrag(ev)) { ev.preventDefault(); return; }
    }
    if (state.panDrag && ev.pointerId === state.panDrag.pointerId) {
      const scroll = $('#viewport-scroll');
      if (scroll) {
        scroll.scrollLeft = state.panDrag.left - (ev.clientX - state.panDrag.startX);
        scroll.scrollTop = state.panDrag.top - (ev.clientY - state.panDrag.startY);
      }
      ev.preventDefault();
      return;
    }
    const d = state.zoomDrag;
    if (!d || ev.pointerId !== d.pointerId) return;
    const wrap = $('#canvas-wrap');
    if (!wrap) return;
    const wr = wrap.getBoundingClientRect();
    d.lastX = clamp(ev.clientX, wr.left, wr.right);
    d.lastY = clamp(ev.clientY, wr.top, wr.bottom);
    ev.preventDefault();
    updateZoomMarquee();
  }

  function onCanvasZoomPointerUp(ev) {
    if (state.targetDrag && ev.pointerId === state.targetDrag.pointerId) {
      endTargetDrag(ev);
      return;
    }
    if (state.panDrag && ev.pointerId === state.panDrag.pointerId) {
      endPanDrag();
      return;
    }
    const d = state.zoomDrag;
    if (!d || ev.pointerId !== d.pointerId) return;
    const wrap = $('#canvas-wrap');
    if (wrap) {
      const wr = wrap.getBoundingClientRect();
      d.lastX = clamp(ev.clientX, wr.left, wr.right);
      d.lastY = clamp(ev.clientY, wr.top, wr.bottom);
    }
    const rect = zoomMarqueeRect();
    const next = zoomTargetForBox(rect);
    cancelZoomDrag();
    if (!rect || rect.width < 6 || rect.height < 6) return;
    const wr = rect.wr;
    const u0 = clamp((rect.x0 - wr.left) / wr.width, 0, 1);
    const u1 = clamp((rect.x1 - wr.left) / wr.width, 0, 1);
    const v0 = clamp((rect.y0 - wr.top) / wr.height, 0, 1);
    const v1 = clamp((rect.y1 - wr.top) / wr.height, 0, 1);
    if (Math.abs(next - currentZoomScale()) < 0.004) return;
    const scroll = $('#viewport-scroll');
    const sr = scroll ? scroll.getBoundingClientRect() : { left: 0, top: 0, width: innerWidth, height: innerHeight };
    setZoom('actual', next, {
      u: (u0 + u1) / 2,
      v: (v0 + v1) / 2,
      x: sr.left + sr.width / 2,
      y: sr.top + sr.height / 2,
    });
  }

  function onCanvasZoomPointerCancel(ev) {
    if (state.targetDrag && ev.pointerId === state.targetDrag.pointerId) endTargetDrag(ev);
    if (state.panDrag && ev.pointerId === state.panDrag.pointerId) endPanDrag();
    if (state.zoomDrag && ev.pointerId === state.zoomDrag.pointerId) cancelZoomDrag();
  }

  function onCanvasWheel(ev) {
    if (!state.file || !state.previewSize || state.previewSize[0] <= 0) return;
    if (state.zoomDrag || state.panDrag) return;
    const modalOpen = $$('.modal-backdrop').some((m) => !m.classList.contains('hidden'));
    if (modalOpen) return;
    ev.preventDefault();
    let dy = Number(ev.deltaY) || 0;
    if (!dy) return;
    if (ev.deltaMode === 1) dy *= 33;
    else if (ev.deltaMode === 2) dy *= 400;
    dy = clamp(dy, -500, 500);
    // 更细、更平滑的滚轮步进；缩小不硬跳到适应比例，保留鼠标锚点。
    const factor = Math.exp(-dy * 0.0013);
    const cur = currentZoomScale();
    const next = clamp(cur * factor, ZOOM_MIN, ZOOM_MAX);
    if (Math.abs(next - cur) < 0.0004) return;
    setZoom('actual', next, viewportAnchor(ev.clientX, ev.clientY));
  }

  function onCanvasDblClick(ev) {
    if (!state.file || !state.previewSize || state.previewSize[0] <= 0) return;
    if (state.densityPicker || state.spacePan) return;
    const target = ev.target;
    if (target && target.closest && target.closest('#split-handle, #compare-bar, #gray-marker, button, input, select, textarea, a')) return;
    ev.preventDefault();
    const cur = currentZoomScale();
    if (state.zoom === 'fit' || cur < 0.999) setZoom('actual', 1, viewportAnchor(ev.clientX, ev.clientY));
    else setZoom('fit', 1, null);
  }

  function setSplitPct(pct) {
    state.splitPct = clamp(pct, 0, 100);
    const wrap = $('#canvas-wrap');
    wrap.style.setProperty('--split', state.splitPct + '%');
    const handle = $('#split-handle');
    if (handle) handle.setAttribute('aria-valuenow', String(Math.round(state.splitPct)));
  }

  const COMPARE_MODES = ['developed', 'split', 'original'];

  function setCompareMode(mode) {
    const m = COMPARE_MODES.includes(mode) ? mode : 'developed';
    state.compareMode = m;
    state.split = m === 'split';
    const wrap = $('#canvas-wrap');
    if (wrap) {
      wrap.classList.toggle('no-split', m !== 'split');
      wrap.classList.toggle('compare-original', m === 'original');
    }
    const splitBtn = $('#btn-split');
    if (splitBtn) splitBtn.classList.toggle('active', m === 'split');
    const beforeBtn = $('#btn-before');
    if (beforeBtn) {
      beforeBtn.classList.toggle('active', m === 'original');
      const lbl = beforeBtn.querySelector('span');
      if (lbl) lbl.textContent = m === 'original' ? '查看成片' : '查看原片';
      beforeBtn.setAttribute('aria-pressed', m === 'original' ? 'true' : 'false');
    }
    $$('.compare-btn').forEach((b) => {
      const on = b.dataset.compare === m;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    if (m !== 'developed' && state.file) {
      const orig = $('#img-original');
      if (orig && !orig.getAttribute('src')) loadRawPreview();
    }
  }

  function setSplitEnabled(on) {
    setCompareMode(on ? 'split' : 'developed');
  }

  function beginCompareHold() {
    if (!state.file || state.compareHoldActive) return;
    state.compareHoldActive = true;
    state.compareHoldPrev = state.compareMode;
    setCompareMode('original');
  }

  function endCompareHold() {
    if (!state.compareHoldActive) return;
    state.compareHoldActive = false;
    const prev = state.compareHoldPrev || 'developed';
    state.compareHoldPrev = null;
    setCompareMode(prev);
  }

  function updateStageInfo() {
    const el = $('#status-mid');
    if (!el) return;
    const f = state.file;
    if (!f) { el.title = ''; return; }
    const parts = [];
    const push = (label, value, warn = false) => parts.push(`${label} ${value}${warn ? '（注意）' : ''}`);
    push('尺寸', `${f.width}×${f.height}`);
    push('分辨率', formatDpi(f.dpi));
    push('原始', f.raw_encoding === 'sqrt16' ? 'sqrt16 · 14-bit' : 'γ2 · 14-bit');
    const meta = f.metadata || {};
    if (meta.Take) push('take', String(meta.Take));
    if (state.previewSize[0]) push('预览', `${state.previewSize[0]}×${state.previewSize[1]}`);
    if (state.stats && Array.isArray(state.stats.mean8)) push('均值 RGB', state.stats.mean8.map((v) => Number(v).toFixed(0)).join('/'));
    if (state.developMs) push('显影', `${Math.round(state.developMs)} ms`);
    const notes = Array.isArray(f.notices) ? f.notices.length : 0;
    if (notes) push('解析提示', `${notes} 条`, true);
    el.title = `${f.path || ''} · ${parts.join(' · ')}`;
  }

  function updateStatusRight() {
    const sd = $('#status-develop');
    if (sd) sd.textContent = state.developMs ? `${Math.round(state.developMs)} ms` : '—';
    const sr = $('#status-rev');
    if (sr) sr.textContent = `rev ${state.previewRev}`;
  }

  function drawOneHistogram(cv, arr, stroke, fill) {
    if (!cv) return;
    const rect = cv.getBoundingClientRect();
    const W = Math.max(60, Math.round(rect.width || 280));
    const H = Math.max(24, Math.round(rect.height || 40));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const pw = Math.round(W * dpr), ph = Math.round(H * dpr);
    if (cv.width !== pw || cv.height !== ph) { cv.width = pw; cv.height = ph; }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const dark = isDarkTheme();
    ctx.fillStyle = dark ? '#181818' : '#ffffff';
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = dark ? '#343434' : '#ededed';
    ctx.lineWidth = 1;
    for (let i = 1; i < 4; i++) {
      const x = Math.round(W * i / 4) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
    }
    const yMid = Math.round(H / 2) + 0.5;
    ctx.beginPath(); ctx.moveTo(0, yMid); ctx.lineTo(W, yMid); ctx.stroke();
    if (!arr || !arr.length) return;
    let m = 0;
    for (let i = 0; i < arr.length; i++) { const v = Math.sqrt(Math.max(0, arr[i] || 0)); if (v > m) m = v; }
    m = m || 1;
    ctx.beginPath();
    ctx.moveTo(0, H);
    for (let i = 0; i < 256; i++) {
      const x = (i / 255) * W;
      const y = H - 1 - (Math.sqrt(Math.max(0, arr[i] || 0)) / m) * (H - 3);
      ctx.lineTo(x, y);
    }
    ctx.lineTo(W, H);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 1;
    ctx.stroke();
  }

  function drawHistogram() {
    const h = state.histogram;
    const L = h ? (h.l || []) : [], R = h ? (h.r || []) : [], G = h ? (h.g || []) : [], B = h ? (h.b || []) : [];
    if (isDarkTheme()) {
      drawOneHistogram($('#histogram'), L, '#cfcfcf', 'rgba(196,196,196,0.58)');
      drawOneHistogram($('#hist-r'), R, '#e27272', 'rgba(218,82,82,0.72)');
      drawOneHistogram($('#hist-g'), G, '#63bf88', 'rgba(78,176,118,0.72)');
      drawOneHistogram($('#hist-b'), B, '#78a6e6', 'rgba(92,140,218,0.74)');
    } else {
      drawOneHistogram($('#histogram'), L, '#383838', 'rgba(62,62,62,0.82)');
      drawOneHistogram($('#hist-r'), R, '#9f1d1d', 'rgba(198,40,40,0.82)');
      drawOneHistogram($('#hist-g'), G, '#1e6b40', 'rgba(46,139,87,0.82)');
      drawOneHistogram($('#hist-b'), B, '#1c4c84', 'rgba(43,108,176,0.82)');
    }
    const clipEl = $('#hist-clip');
    if (clipEl) {
      if (!h) clipEl.textContent = '';
      else {
        const cs = Number(h.clipped_shadow || 0) * 100, ch = Number(h.clipped_highlight || 0) * 100;
        clipEl.textContent = `暗切 ${cs.toFixed(1)}% · 亮切 ${ch.toFixed(1)}%`;
      }
    }
  }

  // ======================================================================
  // 点曲线（与后端 CPointCurve 同算法）
  // ======================================================================
  const CHANNEL_COLORS = ['#111111', '#b71c1c', '#1b6e3c', '#1b4f8a'];

  const IDENTITY_POINTS = () => [{ X: 0, Y: 0, DY: 1 }, { X: 255, Y: 255, DY: 1 }];

  function ensureGradations(c) {
    if (!Array.isArray(c.Gradations)) c.Gradations = [];
    while (c.Gradations.length < 7) c.Gradations.push({ Points: IDENTITY_POINTS() });
    return c.Gradations;
  }

  function getGradation(ch) {
    const c = curCorr();
    if (!c) return IDENTITY_POINTS();
    const gs = ensureGradations(c);
    let g = gs[ch];
    if (!g || typeof g !== 'object' || !Array.isArray(g.Points) || !g.Points.length) {
      gs[ch] = { Points: IDENTITY_POINTS() };
      g = gs[ch];
    }
    return g.Points.map((p) => ({
      X: Math.round(Number(p && p.X) || 0),
      Y: Math.round(Number(p && p.Y) || 0),
      DY: Number.isFinite(Number(p && p.DY)) ? Number(p.DY) : 1,
    }));
  }

  function setGradation(ch, interior) {
    const c = curCorr();
    if (!c) return;
    const gs = ensureGradations(c);
    const pts = [{ X: 0, Y: 0, DY: 1 }];
    interior.slice().sort((a, b) => a[0] - b[0]).forEach((p) => pts.push({ X: Math.round(p[0]), Y: Math.round(p[1]), DY: 1 }));
    pts.push({ X: 255, Y: 255, DY: 1 });
    const extra = (gs[ch] && typeof gs[ch] === 'object') ? Object.keys(gs[ch]).filter((k) => k !== 'Points') : [];
    const newG = {};
    extra.forEach((k) => { newG[k] = gs[ch][k]; });
    newG.Points = pts;
    gs[ch] = newG;
  }

  function loadCurveFromCorr() {
    const pts = getGradation(state.activeChannel);
    state.curve.interior = pts
      .filter((p) => p.X > 0 && p.X < 255)
      .map((p) => [clamp(p.X, 1, 254), clamp(p.Y, 0, 255)])
      .sort((a, b) => a[0] - b[0] || a[1] - b[1])
      .slice(0, 8);
    state.curve.dragIndex = -1;
    state.curve.hoverIndex = -1;
    drawCurves();
    updateCurvePointList();
  }

  function commitCurve() {
    setGradation(state.activeChannel, state.curve.interior);
    updateCurvePointList();
    scheduleDevelop(60, '调整曲线');
  }

  function updateCurvePointList() {
    const info = $('#curve-points-info');
    const n = state.curve.interior.length + 2;
    if (info) info.textContent = `${n} 点 · 内部 ${state.curve.interior.length}`;
    const list = $('#curve-point-list');
    if (!list) return;
    const items = ['<span class="curve-point-chip end">0, 0（固定）</span>'];
    state.curve.interior.forEach((p) => items.push(`<span class="curve-point-chip">${p[0]}, ${p[1]}</span>`));
    items.push('<span class="curve-point-chip end">255, 255（固定）</span>');
    list.innerHTML = items.join('');
  }

  function binomJS(n, k) {
    if (k < 0 || k > n) return 0;
    k = Math.min(k, n - k);
    let r = 1;
    for (let i = 1; i <= k; i++) r = r * (n - k + i) / i;
    return r;
  }

  function linInterp(xs, ys, x) {
    const n = xs.length;
    if (!n) return 0;
    if (x <= xs[0]) return ys[0];
    if (x >= xs[n - 1]) return ys[n - 1];
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (xs[mid] <= x) lo = mid; else hi = mid;
    }
    const x0 = xs[lo], x1 = xs[hi];
    const t = (x1 === x0) ? 0 : (x - x0) / (x1 - x0);
    return ys[lo] + (ys[hi] - ys[lo]) * t;
  }

  function curveTableJS(interior) {
    const pts = [];
    (interior || []).forEach((p) => {
      const x = Math.round(p[0]), y = Math.round(p[1]);
      if (x > 0 && x < 255) pts.push([x, y]);
    });
    pts.sort((a, b) => a[0] - b[0]);
    const ded = [[0, 0]];
    pts.forEach((p) => {
      if (p[0] === ded[ded.length - 1][0]) ded[ded.length - 1] = p;
      else ded.push(p);
    });
    ded.push([255, 255]);
    const table = new Float64Array(256);
    const linear = () => {
      const xs = ded.map((p) => p[0]), ys = ded.map((p) => p[1]);
      for (let x = 0; x < 256; x++) table[x] = clamp(linInterp(xs, ys, x), 0, 255);
      return table;
    };
    if (ded.length < 3 || ded.every((p) => p[0] === p[1])) return linear();
    const n = ded.length - 1, N = 1024;
    const bx = new Float64Array(N + 1), by = new Float64Array(N + 1);
    const binoms = [];
    for (let i = 0; i <= n; i++) binoms.push(binomJS(n, i));
    for (let k = 0; k <= N; k++) {
      const t = k / N;
      let x = 0, y = 0;
      for (let i = 0; i <= n; i++) {
        const b = binoms[i] * Math.pow(t, i) * Math.pow(1 - t, n - i);
        x += b * ded[i][0];
        y += b * ded[i][1];
      }
      bx[k] = x; by[k] = y;
    }
    let mono = true;
    for (let k = 1; k <= N; k++) {
      if (bx[k] - bx[k - 1] < -1e-6) { mono = false; break; }
    }
    if (mono) {
      for (let x = 0; x < 256; x++) table[x] = clamp(linInterp(bx, by, x), 0, 255);
    } else {
      const xs = ded.map((p) => p[0]), ys = ded.map((p) => p[1]);
      for (let x = 0; x < 256; x++) table[x] = clamp(linInterp(xs, ys, x), 0, 255);
    }
    return table;
  }

  function drawCurves() {
    const cv = $('#curve-canvas');
    if (!cv) return;
    const rect = cv.getBoundingClientRect();
    const W = Math.max(160, rect.width || 300), H = Math.max(160, rect.height || 300);
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const pw = Math.round(W * dpr), ph = Math.round(H * dpr);
    if (cv.width !== pw || cv.height !== ph) { cv.width = pw; cv.height = ph; }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const pad = 10, iw = W - pad * 2, ih = H - pad * 2;
    state.curve.geom = { pad, iw, ih };
    const mx = (v) => pad + (v / 255) * iw;
    const my = (v) => H - pad - (v / 255) * ih;
    const dark = isDarkTheme();
    const channelColors = dark ? ['#e6e6e6', '#ff7070', '#63d18d', '#7aadff'] : CHANNEL_COLORS;
    const ptFill = dark ? '#1c1c1c' : '#ffffff';
    const ptStroke = dark ? '#a8a8a8' : '#777777';
    const ink = dark ? '#a9a9a9' : '#666666';

    ctx.fillStyle = dark ? '#181818' : '#ffffff';
    ctx.fillRect(0, 0, W, H);

    // 直方图底纹
    const hist = state.histogram;
    if (hist) {
      const key = state.activeChannel === 0 ? 'l' : (state.activeChannel === 1 ? 'r' : (state.activeChannel === 2 ? 'g' : 'b'));
      const arr = hist[key];
      if (arr) {
        let m = 0;
        for (let i = 0; i < arr.length; i++) { const q = Math.sqrt(Math.max(0, arr[i])); if (q > m) m = q; }
        m = m || 1;
        const fill = (dark
          ? ['rgba(200,200,200,0.14)', 'rgba(230,90,90,0.20)', 'rgba(80,180,120,0.20)', 'rgba(95,145,225,0.22)']
          : ['rgba(60,60,60,0.10)', 'rgba(183,28,28,0.16)', 'rgba(27,110,60,0.16)', 'rgba(27,79,138,0.16)'])[state.activeChannel];
        ctx.beginPath();
        ctx.moveTo(mx(0), my(0));
        for (let i = 0; i < 256; i++) {
          const yv = clamp((Math.sqrt(Math.max(0, arr[i] || 0)) / m) * 255, 0, 255);
          ctx.lineTo(mx(i), my(yv));
        }
        ctx.lineTo(mx(255), my(0));
        ctx.closePath();
        ctx.fillStyle = fill;
        ctx.fill();
      }
    }

    // 四等分网格
    ctx.strokeStyle = dark ? '#343434' : '#e4e4e4';
    ctx.lineWidth = 1;
    for (let i = 1; i < 4; i++) {
      const p = i / 4;
      ctx.beginPath();
      ctx.moveTo(Math.round(mx(255 * p)) + 0.5, pad);
      ctx.lineTo(Math.round(mx(255 * p)) + 0.5, H - pad);
      ctx.moveTo(pad, Math.round(my(255 * p)) + 0.5);
      ctx.lineTo(W - pad, Math.round(my(255 * p)) + 0.5);
      ctx.stroke();
    }
    ctx.strokeStyle = dark ? '#586b80' : '#8fa1b3';
    ctx.strokeRect(pad + 0.5, pad + 0.5, iw - 1, ih - 1);

    // 对角线
    ctx.setLineDash([2, 3]);
    ctx.strokeStyle = dark ? '#5a5a5a' : '#b8b8b8';
    ctx.beginPath();
    ctx.moveTo(mx(0), my(0));
    ctx.lineTo(mx(255), my(255));
    ctx.stroke();
    ctx.setLineDash([]);

    // 曲线
    const color = channelColors[state.activeChannel];
    const table = curveTableJS(state.curve.interior);
    ctx.beginPath();
    for (let x = 0; x < 256; x++) {
      const px = mx(x), py = my(table[x]);
      if (x === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.stroke();

    const drawPt = (x, y, r, fill, stroke) => {
      ctx.beginPath();
      ctx.arc(mx(x), my(y), r, 0, TAU);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    };
    drawPt(0, 0, 3, ptFill, ptStroke);
    drawPt(255, 255, 3, ptFill, ptStroke);

    state.curve.interior.forEach((p, i) => {
      const active = i === state.curve.dragIndex || i === state.curve.hoverIndex;
      if (active) {
        ctx.beginPath();
        ctx.arc(mx(p[0]), my(p[1]), 9, 0, TAU);
        ctx.fillStyle = dark ? 'rgba(90,170,255,0.26)' : 'rgba(51,153,255,0.20)';
        ctx.fill();
      }
      drawPt(p[0], p[1], active ? 5.0 : 4.0, ptFill, color);
    });

    // 轴刻度
    ctx.fillStyle = ink;
    ctx.font = '9px Tahoma, "SimSun", sans-serif';
    ctx.fillText('0', pad + 3, H - pad - 4);
    ctx.fillText(i18nT('输入'), W / 2 - 9, H - pad - 4);
    ctx.save();
    ctx.translate(pad + 2, pad + 4);
    ctx.fillText(i18nT('输出'), 2, 0);
    ctx.restore();
  }

  function curvePointerPos(ev) {
    const cv = $('#curve-canvas');
    const rect = cv.getBoundingClientRect();
    const g = state.curve.geom || { pad: 10, iw: rect.width - 20, ih: rect.height - 20 };
    const x = clamp((ev.clientX - rect.left - g.pad) / g.iw * 255, 0, 255);
    const y = clamp(255 - (ev.clientY - rect.top - g.pad) / g.ih * 255, 0, 255);
    return { x, y, iw: g.iw, ih: g.ih };
  }

  function hitCurvePoint(pos) {
    let best = -1, bestD = 12;
    state.curve.interior.forEach((p, i) => {
      const dx = (p[0] - pos.x) * pos.iw / 255;
      const dy = (p[1] - pos.y) * pos.ih / 255;
      const d = Math.hypot(dx, dy);
      if (d <= bestD) { bestD = d; best = i; }
    });
    return best;
  }

  // ======================================================================
  // 预设 / 胶片类型
  // ======================================================================
  function renderPresetChips() {
    const grid = $('#preset-grid');
    if (!grid) return;
    grid.innerHTML = '';
    (state.presets || []).forEach((p) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'preset-chip';
      b.dataset.preset = p.id;
      b.innerHTML = `<div class="pc-name">${escapeHtml(p.name)}</div><div class="pc-sub">${escapeHtml(p.subtitle)}</div>`;
      b.title = p.key || '';
      b.addEventListener('click', () => applyPreset(p.id));
      grid.appendChild(b);
    });
    const sel = $('#preset-select');
    if (sel) {
      sel.innerHTML = (state.presets || []).map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`).join('')
        + '<option value="custom">自定义</option>';
    }
    updatePresetChips();
  }

  function updatePresetChips() {
    const ap = state.activePreset;
    $$('#preset-grid .preset-chip').forEach((el) => el.classList.toggle('active', el.dataset.preset === ap));
    const pill = $('#preset-state');
    const p = (state.presets || []).find((x) => x.id === ap);
    if (pill) pill.textContent = p ? p.name : (ap === 'custom' ? '自定义' : (ap || '—'));
    const sel = $('#preset-select');
    if (sel) {
      const known = (state.presets || []).some((x) => x.id === ap);
      sel.value = known ? ap : 'custom';
    }
  }

  async function applyPreset(id) {
    if (!state.settings || state.actionBusy || state.editBusy || state.cropBusy || state.grayCommitBusy || editActionBusy) return;
    state.actionBusy = true;
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      setStatus('应用预设…', 'busy');
      const st = await apiPost('/api/preset', { id });
      applyServerState(st, { sync: true });
      setStatus('就绪', 'idle');
    } catch (err) {
      toast(err.message || '应用预设失败', 'error', 4000);
      flashError('应用预设失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      syncRequiresFileState();
    }
  }

  // ======================================================================
  // 现代图库：命令栏 / 胶片条 / 切换 / 移除 / 批量工作流
  // ======================================================================
  function kindLabel(kind) { return kind === 'tiff' ? 'TIFF' : '3F'; }

  function renderLibraryUi() {
    renderFilmstrip();
    renderCommandBar();
    renderBatchResultButtons();
  }

  function renderBatchResultButtons() {
    const empty = !(state.library || []).length;
    ['#btn-batch-auto', '#btn-batch-export', '#fs-batch-export', '#fs-clear'].forEach((sel) => {
      const b = $(sel);
      if (b) b.disabled = empty || state.actionBusy || state.batch.running;
    });
  }

  function renderCommandBar() {
    const lib = state.library || [];
    const f = state.file;
    const idx = lib.findIndex((x) => x.active);
    const prev = $('#btn-prev-photo');
    const next = $('#btn-next-photo');
    if (prev) prev.disabled = state.actionBusy || state.batch.running || idx <= 0;
    if (next) next.disabled = state.actionBusy || state.batch.running || idx < 0 || idx >= lib.length - 1;
    const nameEl = $('#cb-file-name');
    const metaEl = $('#cb-file-meta');
    if (nameEl) nameEl.textContent = f ? (f.name || '未命名') : (lib.length ? `图库中有 ${lib.length} 张照片` : '未选择照片');
    if (metaEl) {
      if (f) {
        const pos = lib.length > 1 && idx >= 0 ? ` · 图库 ${idx + 1}/${lib.length}` : '';
        metaEl.textContent = `${kindLabel(f.kind || (f.raw_encoding === 'tiff16' ? 'tiff' : '3f'))} · ${f.width}×${f.height} · ${formatDpi(f.dpi)}${pos}`;
      } else if (lib.length) {
        metaEl.textContent = `点击下方缩略图选择照片${idx < 0 ? '（当前没有打开的照片）' : ''}`;
      } else {
        metaEl.textContent = '导入 3F 或 16-bit TIFF 开始显影';
      }
    }
    const imp = $('#btn-import');
    const impFolder = $('#btn-import-folder');
    if (imp) imp.disabled = state.actionBusy || state.batch.running;
    if (impFolder) impFolder.disabled = state.actionBusy || state.batch.running;
  }

  const FS_FILTERS = ['all', 'edited', 'pick', 'exported'];
  const FS_SORTS = ['order', 'name', 'rating', 'edited'];
  const FS_COLORS = ['red', 'yellow', 'green', 'blue', 'purple'];

  function fsVisibleLibrary() {
    let lib = (state.library || []).slice();
    if (state.fsFilter === 'edited') lib = lib.filter((it) => !!it.edited);
    else if (state.fsFilter === 'pick') lib = lib.filter((it) => it.flag === 'pick');
    else if (state.fsFilter === 'exported') lib = lib.filter((it) => !!it.exported);
    if (state.fsSort === 'name') {
      lib.sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), undefined, { numeric: true, sensitivity: 'base' }));
    } else if (state.fsSort === 'rating') {
      lib.sort((a, b) => (Number(b.rating) || 0) - (Number(a.rating) || 0));
    } else if (state.fsSort === 'edited') {
      lib.sort((a, b) => Number(!!b.edited) - Number(!!a.edited));
    }
    return lib;
  }

  function setFsFilter(filter) {
    const f = FS_FILTERS.includes(filter) ? filter : 'all';
    state.fsFilter = f;
    state._lastFsActive = null;
    $$('#fs-filter .fs-filter-btn').forEach((b) => {
      const on = b.dataset.filter === f;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    renderFilmstrip();
    const track = $('#filmstrip-track');
    if (track) track.scrollLeft = 0;
  }

  function setFsSort(sort) {
    state.fsSort = FS_SORTS.includes(sort) ? sort : 'order';
    const sel = $('#fs-sort');
    if (sel) sel.value = state.fsSort;
    state._lastFsActive = null;
    renderFilmstrip();
  }

  function scrollFilmstrip(dir) {
    const track = $('#filmstrip-track');
    if (!track) return;
    const delta = Math.max(230, Math.round(track.clientWidth * 0.72));
    track.scrollLeft += dir > 0 ? delta : -delta;
  }

  async function markLibraryItem(id, patch) {
    if (!id || state.actionBusy || state.batch.running) return;
    closeContextMenu();
    try {
      const st = await apiPost('/api/library/mark', Object.assign({ id }, patch || {}));
      state.library = Array.isArray(st.library) ? st.library : state.library;
      if (st.active_id !== undefined) state.activeId = st.active_id || null;
      renderLibraryUi();
    } catch (err) {
      toast(err.message || '保存图库标记失败', 'error', 4200);
      flashError('保存图库标记失败');
    }
  }

  function renderFilmstrip() {
    const track = $('#filmstrip-track');
    const empty = $('#filmstrip-empty');
    const count = $('#fs-count');
    if (!track) return;
    const lib = state.library || [];
    if (count) count.textContent = `${lib.length} 张`;
    if (empty) empty.classList.toggle('hidden', lib.length > 0);
    track.classList.toggle('hidden', lib.length === 0);
    $$('#fs-filter .fs-filter-btn').forEach((b) => {
      const on = b.dataset.filter === state.fsFilter;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    const sortSel = $('#fs-sort');
    if (sortSel && sortSel.value !== state.fsSort) sortSel.value = state.fsSort;

    const visible = fsVisibleLibrary();
    const keepScroll = track.scrollLeft;
    if (!lib.length) {
      track.innerHTML = '';
    } else if (!visible.length) {
      track.innerHTML = '<div class="fs-track-empty"><span>当前筛选条件下没有照片</span><button type="button" data-fs-show-all>显示全部</button></div>';
    } else {
      track.innerHTML = visible.map((it) => {
        const badge = kindLabel(it.kind);
        const dims = (it.width && it.height) ? `${it.width}×${it.height}` : '';
        const rating = clamp(Number(it.rating) || 0, 0, 5);
        const color = FS_COLORS.includes(it.color_label) ? it.color_label : '';
        const flag = (it.flag === 'pick' || it.flag === 'reject') ? it.flag : '';
        const flags = [];
        if (flag === 'pick') flags.push('<span class="fs-flag pick" title="留用">⚑</span>');
        else if (flag === 'reject') flags.push('<span class="fs-flag reject" title="排除">✕</span>');
        if (it.edited) flags.push('<span class="fs-edited" title="有独立调整"></span>');
        const flagsHtml = flags.length ? `<span class="fs-flags">${flags.join('')}</span>` : '';
        const exported = it.exported ? '<span class="fs-exported" title="已导出">已导出</span>' : '';
        const vcBadge = it.virtual_copy ? `<span class="fs-vc-badge" title="虚拟副本：共享源文件，调整独立">副本 ${Number(it.copy_index) || 1}</span>` : '';
        const thumb = it.missing
          ? '<div class="fs-missing">源文件缺失</div>'
          : `<img src="${escapeHtml(it.thumb_url || '')}" alt="" loading="lazy" draggable="false">`;
        const stars = [1, 2, 3, 4, 5].map((n) =>
          `<span class="fs-star${n <= rating ? ' on' : ''}" data-star="${n}" title="设为 ${n} 星">★</span>`).join('');
        const subBits = [];
        if (it.edited) subBits.push('已调整');
        if (it.exported) subBits.push('已导出');
        if (it.missing) subBits.push('缺失');
        const sub = `${dims}${subBits.length ? (dims ? ' · ' : '') + subBits.join(' · ') : ''}`;
        const cls = `fs-item${it.active ? ' active' : ''}${it.missing ? ' missing' : ''}${it.edited ? ' edited' : ''}${flag ? ' flagged' : ''}${it.virtual_copy ? ' virtual' : ''}`;
        return `<div class="${cls}" role="listitem" tabindex="0" data-id="${escapeHtml(it.id)}" data-color="${escapeHtml(color)}" title="${escapeHtml(it.path || it.name)}">
          <div class="fs-thumb">
            ${thumb}
            ${vcBadge}
            <span class="fs-badge">${badge}</span>
            ${flagsHtml}
            ${exported}
            <button type="button" class="fs-remove" data-remove="${escapeHtml(it.id)}" title="从图库移除（不删除源文件）" aria-label="从图库移除 ${escapeHtml(it.name)}">
              <svg viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><use href="#i-x"/></svg>
            </button>
          </div>
          <div class="fs-rating" role="group" aria-label="星级">${stars}</div>
          <div class="fs-name-row">
            <span class="fs-label-dot" title="色标"></span>
            <div class="fs-name">${escapeHtml((it.name || '') + (it.virtual_copy ? ` · 副本 ${Number(it.copy_index) || 1}` : ''))}</div>
          </div>
          <div class="fs-sub">${escapeHtml(sub)}</div>
        </div>`;
      }).join('');
    }
    track.scrollLeft = keepScroll;
    track.querySelectorAll('.fs-thumb img').forEach((img) => {
      img.addEventListener('error', () => {
        img.style.display = 'none';
        const box = img.parentElement;
        if (box && !box.querySelector('.fs-missing')) {
          const ph = document.createElement('div');
          ph.className = 'fs-missing';
          ph.textContent = '无预览';
          box.prepend(ph);
        }
      });
    });
    track.querySelectorAll('.fs-item').forEach((el) => {
      el.addEventListener('click', (e) => {
        const rm = e.target.closest('.fs-remove');
        if (rm) {
          e.stopPropagation();
          libraryRemove(rm.dataset.remove);
          return;
        }
        const star = e.target.closest('.fs-star');
        if (star) {
          e.stopPropagation();
          markLibraryItem(el.dataset.id, { rating: Number(star.dataset.star) || 0 });
          return;
        }
        librarySwitch(el.dataset.id);
      });
      el.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          if (e.target.closest('.fs-remove')) return;
          e.preventDefault();
          librarySwitch(el.dataset.id);
        }
      });
    });
    const activeId = state.activeId;
    if (activeId && activeId !== state._lastFsActive) {
      const el = track.querySelector(`.fs-item[data-id="${CSS.escape(activeId)}"]`);
      if (el) setTimeout(() => { try { el.scrollIntoView({ inline: 'center', block: 'nearest', behavior: 'smooth' }); } catch (e) { /* ignore */ } }, 30);
    }
    state._lastFsActive = activeId || null;
  }

  // ---------- 右键菜单（Photoshop / Camera Raw 风格；经典 Win7 外观） ----------
  function ctxItem(act, label, opts = {}) {
    const key = opts.key ? `<span class="ctx-key">${escapeHtml(opts.key)}</span>` : '';
    return `<button type="button" class="ctx-item${opts.checked ? ' checked' : ''}" role="menuitem" data-ctx-act="${act}" title="${escapeHtml(label)}"${opts.disabled ? ' disabled' : ''}><span class="ctx-check">✓</span><span class="ctx-label">${escapeHtml(label)}</span>${key}</button>`;
  }

  function ctxMarksHtml(entry) {
    const rating = clamp(Number(entry.rating) || 0, 0, 5);
    const flag = (entry.flag === 'pick' || entry.flag === 'reject') ? entry.flag : '';
    const color = FS_COLORS.includes(entry.color_label) ? entry.color_label : '';
    const stars = [1, 2, 3, 4, 5].map((n) => {
      const cls = `ctx-mini${n <= rating ? ' on' : ''}${n === rating ? ' selected' : ''}`;
      return `<button type="button" class="${cls}" data-ctx-mark="rating" data-value="${n}" title="设为 ${n} 星" aria-label="设为 ${n} 星">★</button>`;
    }).join('');
    const flagBtn = (value, cls, label, title) =>
      `<button type="button" class="ctx-mini ${cls}${flag === value ? ' selected' : ''}" data-ctx-mark="flag" data-value="${value}" title="${title}" aria-label="${title}">${label}</button>`;
    const colorNames = { red: '红色标', yellow: '黄色标', green: '绿色标', blue: '蓝色标', purple: '紫色标' };
    const colors = `<button type="button" class="ctx-mini ctx-color${color === '' ? ' selected' : ''}" data-ctx-mark="color_label" data-value="" data-color="none" title="清除色标" aria-label="清除色标">∅</button>` +
      FS_COLORS.map((c) => `<button type="button" class="ctx-mini ctx-color${color === c ? ' selected' : ''}" data-ctx-mark="color_label" data-value="${c}" data-color="${c}" title="${colorNames[c]}" aria-label="${colorNames[c]}"></button>`).join('');
    return `<div class="ctx-row"><span class="ctx-row-label">星级</span><span class="ctx-mark-btns ctx-stars" role="group" aria-label="星级">${stars}</span></div>` +
      `<div class="ctx-row"><span class="ctx-row-label">旗标</span><span class="ctx-mark-btns" role="group" aria-label="旗标">${flagBtn('pick', 'ctx-flag pick', '⚑', '留用（P）')}${flagBtn('reject', 'ctx-flag reject', '✕', '排除（X）')}${flagBtn('', 'ctx-flag clear', '∅', '清除旗标（U）')}</span></div>` +
      `<div class="ctx-row"><span class="ctx-row-label">色标</span><span class="ctx-mark-btns" role="group" aria-label="色标">${colors}</span></div>`;
  }

  function closeContextMenu() {
    const menu = $('#ctx-menu');
    if (!menu) return;
    if (!menu.classList.contains('hidden')) {
      menu.classList.add('hidden');
      menu.innerHTML = '';
    }
    state.ctxTarget = null;
  }

  function openContextMenu(kind, x, y, target) {
    const modalOpen = $$('.modal-backdrop').some((m) => !m.classList.contains('hidden'));
    if (modalOpen || state.batch.running) return;
    const menu = $('#ctx-menu');
    if (!menu) return;
    closeMenus();
    closeContextMenu();
    let t;
    if (kind === 'thumb') {
      if (!target) return;
      t = { kind: 'thumb', id: target.id, path: target.path || '', name: target.name || '' };
    } else {
      if (!state.file) return;
      const active = (state.library || []).find((x) => x.id === state.activeId) || null;
      t = { kind: 'canvas', id: active ? active.id : (state.activeId || null), path: state.file.path || (active && active.path) || '', name: state.file.name || '' };
    }
    if (!t.path) return;
    state.ctxTarget = t;
    const entry = t.id ? ((state.library || []).find((x) => x.id === t.id) || null) : null;
    let html = '';
    if (kind === 'canvas') {
      const mode = state.compareMode;
      html += ctxItem('fit', '适应窗口', { checked: state.zoom === 'fit' });
      html += ctxItem('actual', '实际像素 100%', { checked: state.zoom === 'actual' && Math.abs((state.zoomFactor || 1) - 1) < 0.001 });
      html += ctxItem('zoom-in', '放大');
      html += ctxItem('zoom-out', '缩小');
      html += '<div class="ctx-sep"></div>';
      html += ctxItem('compare-original', '查看原片（未调整）', { checked: mode === 'original', key: '\\' });
      html += ctxItem('compare-split', '分屏对比（左原片 / 右成片）', { checked: mode === 'split' });
      html += ctxItem('compare-developed', '查看成片（当前设置）', { checked: mode === 'developed' });
      html += '<div class="ctx-sep"></div>';
      html += ctxItem('autolevels', '自动色阶 / 自动去色罩');
      html += ctxItem('reset', '重置为原设置');
      html += '<div class="ctx-sep"></div>';
      html += ctxItem('export', '导出当前照片…', { key: 'Ctrl+E' });
      const canvasTiff = state.file.kind === 'tiff' || state.file.raw_encoding === 'tiff16';
      html += ctxItem('save3f', canvasTiff ? '另存为 3F…（TIFF 来源不支持）' : '另存为 3F…', { key: 'Ctrl+S', disabled: canvasTiff });
    } else {
      html += ctxItem('open', '打开此照片', { disabled: !!(entry && entry.active) });
      html += ctxItem('virtual-copy', '创建虚拟副本');
      html += ctxItem('batch-export', '批量导出图库…');
    }
    html += '<div class="ctx-sep"></div>';
    if (entry) html += ctxMarksHtml(entry);
    html += ctxItem('reveal', '在资源管理器中显示');
    html += ctxItem('copy-path', '复制文件路径');
    if (kind === 'thumb') {
      html += '<div class="ctx-sep"></div>';
      html += ctxItem('remove', '从图库移除');
    }
    menu.innerHTML = html;
    menu.classList.remove('hidden');
    menu.style.left = '0px';
    menu.style.top = '0px';
    const r = menu.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth || 1280;
    const vh = window.innerHeight || document.documentElement.clientHeight || 800;
    const left = Math.min(Math.max(4, x), Math.max(4, vw - r.width - 6));
    const top = Math.min(Math.max(4, y), Math.max(4, vh - r.height - 6));
    menu.style.left = Math.round(left) + 'px';
    menu.style.top = Math.round(top) + 'px';
  }

  async function copyTextToClipboard(text) {
    if (!text) return false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (e) { /* fall through to legacy copy */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      ta.style.top = '0px';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (e) {
      return false;
    }
  }

  async function handleCtxAction(act) {
    const t = state.ctxTarget;
    if (!t) return;
    closeContextMenu();
    if (act === 'fit') return setZoom('fit');
    if (act === 'actual') return setZoom('actual', 1);
    if (act === 'zoom-in') return zoomBy(1.25);
    if (act === 'zoom-out') return zoomBy(0.8);
    if (act === 'compare-original') return setCompareMode('original');
    if (act === 'compare-split') return setCompareMode('split');
    if (act === 'compare-developed') return setCompareMode('developed');
    if (act === 'autolevels') return runAutoLevels();
    if (act === 'reset') return runReset();
    if (act === 'export') return runExport();
    if (act === 'save3f') return runSave3f();
    if (act === 'open') return librarySwitch(t.id);
    if (act === 'virtual-copy') return createVirtualCopy(t.id);
    if (act === 'batch-export') return openBatchExportModal();
    if (act === 'remove') return libraryRemove(t.id);
    if (act === 'reveal') {
      try {
        await apiPost('/api/reveal', { path: t.path, select_file: true });
        toast('已在文件管理器中定位文件', 'ok', 2200);
      } catch (err) {
        toast(err.message || '无法打开文件管理器', 'error', 4200);
      }
      return;
    }
    if (act === 'copy-path') {
      const ok = await copyTextToClipboard(t.path);
      toast(ok ? '已复制文件路径' : '复制文件路径失败', ok ? 'ok' : 'error', 2200);
    }
  }

  async function librarySwitch(id) {
    const grayBusy = state.grayCommitBusy || (state.grayDrag && (state.grayDrag.active || state.grayDrag.finishing));
    if (grayBusy) { toast('正在应用灰点，请稍候再切换照片…', 'info', 1800); return; }
    if (!id || id === state.activeId || state.actionBusy || state.editBusy || state.cropBusy || editActionBusy) return;
    state.actionBusy = true;
    renderLibraryUi();
    try {
      // 切走前先把当前照片尚未发送的显影 / 裁剪防抖提交到原照片，避免定时器落到新照片上。
      if (!(await settlePendingCrop())) {
        toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400);
        return;
      }
      await flushDevelopNow();
      if (state.activeId === id) return;
      setStatus('正在切换照片…', 'busy');
      const st = await apiPost('/api/library/switch', { id });
      applyServerState(st, { sync: true });
      setStatus('就绪', 'idle');
    } catch (err) {
      toast(err.message || '切换照片失败', 'error', 4600);
      flashError('切换照片失败');
    } finally {
      state.actionBusy = false;
      renderLibraryUi();
    }
  }

  function navigateLibrary(dir) {
    const lib = state.library || [];
    if (!lib.length) return;
    let idx = lib.findIndex((x) => x.active || x.id === state.activeId);
    if (idx < 0) idx = dir > 0 ? -1 : lib.length;
    const nxt = lib[idx + dir];
    if (nxt) librarySwitch(nxt.id);
  }

  async function libraryRemove(id) {
    if (!id || state.actionBusy || state.batch.running || editActionBusy) return;
    const it = (state.library || []).find((x) => x.id === id);
    state.actionBusy = true;
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      const st = await apiPost('/api/library/remove', { id });
      applyServerState(st, { sync: true });
      toast(`已从图库移除：${it ? it.name : id}（源文件未删除）`, 'ok', 2600);
    } catch (err) {
      toast(err.message || '移除失败', 'error', 4200);
      flashError('移除失败');
    } finally {
      state.actionBusy = false;
      renderLibraryUi();
    }
  }

  function showConfirm(title, message, okLabel = '确认') {
    return new Promise((resolve) => {
      if (state.confirmResolve) state.confirmResolve(false);
      state.confirmResolve = resolve;
      const t = $('#confirm-title'); if (t) t.textContent = title;
      const m = $('#confirm-message'); if (m) m.textContent = message;
      const ok = $('#confirm-ok'); if (ok) ok.textContent = okLabel;
      openModal('modal-confirm');
      setTimeout(() => { try { $('#confirm-ok')?.focus(); } catch (e) { /* ignore */ } }, 60);
    });
  }

  function resolveConfirm(ok) {
    const r = state.confirmResolve;
    state.confirmResolve = null;
    const m = $('#modal-confirm');
    if (m) m.classList.add('hidden');
    if (r) r(!!ok);
  }

  async function clearLibrary() {
    const lib = state.library || [];
    if (!lib.length || state.actionBusy || state.batch.running) return;
    const ok = await showConfirm('清空图库',
      `将把图库中的全部 ${lib.length} 张照片及其调整记录移除。磁盘上的源照片不会被删除，最近打开列表保留。`,
      '清空图库');
    if (!ok || state.actionBusy) return;
    state.actionBusy = true;
    setStatus('正在清空图库…', 'busy');
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); setStatus('就绪', 'idle'); return; }
      await flushDevelopNow();
      const st = await apiPost('/api/library/clear', {});
      applyServerState(st, { sync: true });
      toast('图库已清空（源文件未受影响）', 'ok', 2600);
      setStatus('就绪', 'idle');
    } catch (err) {
      toast(err.message || '清空图库失败', 'error', 4200);
      flashError('清空图库失败');
    } finally {
      state.actionBusy = false;
      renderLibraryUi();
    }
  }

  // ---------- 进度条（导入 / 批量自动 / 批量导出） ----------
  function progressText(p) {
    if (!p) return '';
    const kind = { import: '正在导入', auto: '正在批量自动校正', export: '正在批量导出' }[p.kind] || '正在处理';
    const total = Number(p.total) || 0;
    const done = Number(p.done) || 0;
    if (!p.running) return p.message || '已完成';
    const cur = p.current ? ` · ${p.current}` : '';
    return `${kind} ${Math.min(total, done + 1)}/${total}${cur}`;
  }

  function setProgressUi(p) {
    if (!p) return;
    const wrap = $('#fs-progress');
    const total = Number(p.total) || 0;
    const done = Number(p.done) || 0;
    const pct = total > 0 ? clamp(Math.round((p.running ? done : total) / total * 100), 0, 100) : (p.running ? 0 : 100);
    if (wrap) {
      wrap.classList.remove('hidden');
      wrap.classList.toggle('done', !p.running);
      const txt = $('#fs-progress-text'); if (txt) txt.textContent = progressText(p);
      const fill = $('#fs-progress-fill'); if (fill) fill.style.width = pct + '%';
      const pc = $('#fs-progress-pct'); if (pc) pc.textContent = pct + '%';
    }
    if (p.kind === 'export') {
      const bp = $('#batch-progress');
      if (bp && p.running) bp.classList.remove('hidden');
      const bt = $('#batch-progress-text'); if (bt) bt.textContent = progressText(p);
      const bf = $('#batch-progress-fill'); if (bf) bf.style.width = pct + '%';
      const bpc = $('#batch-progress-pct'); if (bpc) bpc.textContent = pct + '%';
      const bpBox = bp ? bp.querySelector('.fs-spinner') : null;
      if (bpBox) bpBox.classList.toggle('paused', !p.running);
    }
  }

  function startProgressPolling() {
    stopProgressPolling(false);
    const seq = (state.progressSeq = (state.progressSeq || 0) + 1);
    const tick = async () => {
      try {
        const p = await apiGet('/api/progress');
        if (seq !== state.progressSeq) return;  // 丢弃已停止轮询后才返回的过期响应
        if (p && p.kind) setProgressUi(p);
      } catch (e) { /* 忽略瞬时轮询失败 */ }
    };
    tick();
    state.progressTimer = setInterval(tick, 280);
  }

  function stopProgressPolling(hideFilmstrip = true) {
    state.progressSeq = (state.progressSeq || 0) + 1;
    if (state.progressTimer) {
      clearInterval(state.progressTimer);
      state.progressTimer = null;
    }
    if (hideFilmstrip) {
      const wrap = $('#fs-progress');
      if (wrap) {
        wrap.classList.add('done');
        const fill = $('#fs-progress-fill'); if (fill) fill.style.width = '100%';
        const pc = $('#fs-progress-pct'); if (pc) pc.textContent = '100%';
        setTimeout(() => { if (!state.progressTimer) wrap.classList.add('hidden'); }, 1100);
      }
    }
  }

  // ---------- 导入：原生多选 / 文件夹 / 多文件上传 / 拖放 ----------
  const IMPORT_EXTS = /\.(fff|3f|tif|tiff)$/i;

  async function importPaths(paths) {
    const list = (Array.isArray(paths) ? paths : [paths]).map((s) => String(s || '').trim()).filter(Boolean);
    if (!list.length) { toast('请输入文件或文件夹路径', 'warn'); return; }
    if (state.actionBusy || editActionBusy) return;
    state.actionBusy = true;
    renderLibraryUi();
    try {
      // 导入会把 active 切到新照片；先把当前照片的显影 / 裁剪防抖提交完。
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      setStatus(list.length > 1 ? `正在导入 ${list.length} 项…` : '正在导入照片…', 'busy');
      startProgressPolling();
      const st = await apiPost('/api/library/add', { paths: list });
      stopProgressPolling(true);
      applyServerState(st, { sync: true });
      closeModal('modal-open');
      const res = st.library_result || {};
      const added = res.added || [];
      const existing = res.existing || [];
      const errors = res.errors || [];
      if (added.length) {
        toast(`已导入 ${added.length} 张照片${existing.length ? `，${existing.length} 张已在图库中` : ''}`, 'ok', 3200);
      } else if (existing.length > 1) {
        toast(`已在图库中：${existing[0].name} 等 ${existing.length} 张`, 'info', 2800);
      } else if (existing.length === 1) {
        toast(`已在图库中：${existing[0].name}`, 'info', 2800);
      }
      if (errors.length) {
        const first = errors[0];
        flashError(`有 ${errors.length} 项未能导入`);
        toast(`导入失败：${first.name || first.path || ''} — ${first.error || '未知错误'}`, 'error', 5600);
      }
      setStatus('就绪', 'idle');
    } catch (err) {
      stopProgressPolling(true);
      toast(err.message || '导入失败', 'error', 5200);
      flashError('导入失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      renderLibraryUi();
    }
  }

  async function pickAndImportFiles() {
    if (state.actionBusy || state.pickBusy || state.batch.running) return;
    state.pickBusy = true;
    setStatus('请在系统对话框中选择照片（可多选）…', 'busy');
    try {
      const r = await apiPost('/api/pick-files', { multiple: true });
      state.pickBusy = false;
      if (r.cancelled || !r.paths || !r.paths.length) {
        setStatus('就绪', 'idle');
        return;
      }
      await importPaths(r.paths);
    } catch (err) {
      toast(err.message || '无法打开系统文件选择框', 'error', 4600);
      flashError('无法打开文件选择框');
      setStatus('就绪', 'idle');
    } finally {
      state.pickBusy = false;
    }
  }

  async function pickAndImportFolder() {
    if (state.actionBusy || state.pickBusy || state.batch.running) return;
    state.pickBusy = true;
    setStatus('请选择要导入的文件夹…', 'busy');
    try {
      const r = await apiPost('/api/pick-folder', { title: '选择要导入的胶片文件夹（含子文件夹）' });
      state.pickBusy = false;
      if (r.cancelled || !r.path) {
        setStatus('就绪', 'idle');
        return;
      }
      await importPaths([r.path]);
    } catch (err) {
      toast(err.message || '无法打开文件夹选择框', 'error', 4600);
      flashError('无法打开文件夹选择框');
      setStatus('就绪', 'idle');
    } finally {
      state.pickBusy = false;
    }
  }

  async function pickOutDir() {
    try {
      const cur = ($('#out-path')?.value || '').trim();
      const r = await apiPost('/api/pick-folder', { title: '选择导出文件夹', initial_dir: cur || null });
      if (!r.cancelled && r.path) {
        const inp = $('#out-path');
        if (inp) inp.value = r.path;
        state.output.path = r.path;
      }
    } catch (err) {
      toast(err.message || '无法打开文件夹选择框', 'error', 4200);
    }
  }

  async function pickBatchDir() {
    try {
      const cur = ($('#batch-out-dir')?.value || '').trim();
      const r = await apiPost('/api/pick-folder', { title: '选择批量导出文件夹', initial_dir: cur || null });
      if (!r.cancelled && r.path) {
        const inp = $('#batch-out-dir');
        if (inp) inp.value = r.path;
      }
    } catch (err) {
      toast(err.message || '无法打开文件夹选择框', 'error', 4200);
    }
  }

  async function uploadFiles(fileList) {
    const files = Array.from(fileList || []).filter((f) => IMPORT_EXTS.test(f.name || ''));
    if (!files.length) {
      toast('仅支持导入 .fff / .3f 3F 文件或 .tif / .tiff 16-bit TIFF', 'warn', 4200);
      return;
    }
    if (state.actionBusy || state.batch.running || editActionBusy) return;
    state.actionBusy = true;
    renderLibraryUi();
    if (!(await settlePendingCrop())) {
      state.actionBusy = false;
      renderLibraryUi();
      toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400);
      return;
    }
    await flushDevelopNow();
    closeModal('modal-open');
    const wrap = $('#fs-progress');
    if (wrap) wrap.classList.remove('hidden', 'done');
    let lastSt = null;
    let okCount = 0;
    const errors = [];
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      const p = { running: true, kind: 'import', total: files.length, done: i, current: `${f.name}`, ok: okCount, failed: errors.length };
      setProgressUi(p);
      setStatus(`正在上传 ${i + 1}/${files.length}：${f.name}…`, 'busy');
      try {
        const res = await fetch(`/api/upload?name=${encodeURIComponent(f.name || 'upload.fff')}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream' },
          body: f,
        });
        const data = await res.json().catch(() => null);
        if (!res.ok) throw new Error((data && data.error) || `上传失败（${res.status}）`);
        lastSt = data;
        okCount += 1;
        applyServerState(data, { sync: true });
      } catch (err) {
        errors.push(`${f.name}: ${err.message || err}`);
      }
    }
    const finalP = { running: false, kind: 'import', total: files.length, done: files.length, ok: okCount, failed: errors.length, message: '导入完成' };
    setProgressUi(finalP);
    stopProgressPolling(true);
    state.actionBusy = false;
    renderLibraryUi();
    if (lastSt) {
      toast(`已上传并导入 ${okCount} 张照片${errors.length ? `，${errors.length} 张失败` : ''}`, errors.length ? 'warn' : 'ok', 3200);
    }
    if (errors.length) {
      flashError(`有 ${errors.length} 张上传失败`);
      toast(`上传失败：${errors[0]}`, 'error', 5600);
    }
    setStatus('就绪', 'idle');
  }

  async function uploadAndOpen(file) {
    await uploadFiles([file]);
  }

  async function collectDroppedFiles(dt) {
    const out = [];
    const items = dt && dt.items ? Array.from(dt.items) : [];
    const entries = items.map((it) => (it.webkitGetAsEntry ? it.webkitGetAsEntry() : null)).filter(Boolean);
    if (entries.length) {
      const walk = async (entry) => {
        if (out.length >= 4000) return;
        if (entry.isFile) {
          const f = await new Promise((res, rej) => entry.file(res, rej));
          if (f && IMPORT_EXTS.test(f.name || '')) out.push(f);
        } else if (entry.isDirectory) {
          const reader = entry.createReader();
          let batch;
          do {
            batch = await new Promise((res, rej) => reader.readEntries(res, rej));
            for (const e of batch) await walk(e);
            if (out.length >= 4000) break;
          } while (batch.length);
        }
      };
      for (const e of entries) {
        try { await walk(e); } catch (err) { /* 忽略单个条目的读取失败 */ }
      }
      if (out.length) return out;
    }
    const files = dt && dt.files ? Array.from(dt.files) : [];
    return files.filter((f) => IMPORT_EXTS.test(f.name || ''));
  }

  // ---------- 批量自动校正 ----------
  async function runBatchAuto() {
    const lib = state.library || [];
    if (!lib.length) { toast('图库为空，请先导入照片', 'warn'); return; }
    if (state.actionBusy || state.batch.running || editActionBusy) return;
    const editedCount = lib.filter((x) => x.edited).length;
    if (editedCount > 0) {
      const ok = await showConfirm('批量自动校正',
        `图库共 ${lib.length} 张照片，其中 ${editedCount} 张已有独立调整。继续将对所有照片重新计算自动色阶 / 去色罩自动对齐，并覆盖它们当前的调整。`,
        '开始自动校正');
      if (!ok) return;
    }
    state.actionBusy = true;
    renderLibraryUi();
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      // 批量自动会覆盖每张照片的显影设置，必须等当前照片的显影 / 裁剪先落盘。
      setStatus(`正在批量自动校正 ${lib.length} 张照片…`, 'busy');
      startProgressPolling();
      const st = await apiPost('/api/library/auto', {});
      stopProgressPolling(true);
      applyServerState(st, { sync: true });
      const res = st.batch_result || {};
      const ok = res.succeeded || 0;
      const fail = res.failed || 0;
      toast(`批量自动校正完成：成功 ${ok} 张${fail ? `，失败 ${fail} 张` : ''} · ${((res.elapsed_ms || 0) / 1000).toFixed(1)} s`,
        fail ? 'warn' : 'ok', 4200);
      if (fail) {
        const firstFail = (res.results || []).find((r) => !r.ok);
        if (firstFail) toast(`失败：${firstFail.name} — ${firstFail.error || ''}`, 'error', 5200);
      }
      setStatus('就绪', 'idle');
    } catch (err) {
      stopProgressPolling(true);
      toast(err.message || '批量自动校正失败', 'error', 4800);
      flashError('批量自动校正失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      renderLibraryUi();
    }
  }

  // ---------- 批量导出对话框 ----------
  function updateBatchFormatUi() {
    const b = state.batch;
    $$('#batch-format-seg button').forEach((x) => x.classList.toggle('active', x.dataset.format === b.format));
    $$('#batch-bits-seg button').forEach((x) => {
      const bits = Number(x.dataset.bits);
      const dis = bits === 16 && b.format === 'jpg';
      x.disabled = dis;
      x.classList.toggle('active', bits === b.bits && !dis);
      if (dis) x.title = 'JPEG 不支持 16-bit；请选择 TIFF 或 PNG'; else x.removeAttribute('title');
    });
    if (b.format === 'jpg' && b.bits === 16) b.bits = 8;
    const row = $('#batch-row-jpg-quality');
    if (row) row.classList.toggle('hidden', b.format !== 'jpg');
    const q = $('#batch-quality');
    if (q) { q.value = String(b.quality); updateSliderFill(q); }
    const qv = $('#batch-quality-val');
    if (qv) qv.textContent = String(b.quality);
    const hint = $('#batch-bits-hint');
    if (hint) {
      if (b.format === 'tif') hint.textContent = 'TIFF 支持 8 / 16-bit 无压缩 RGB（灰度模式按 Gray 输出）；16-bit 适合归档与继续调色。';
      else if (b.format === 'jpg') {
        const chroma = b.quality >= 95 ? '4:4:4 无色度抽样（接近无损）' : (b.quality >= 90 ? '4:2:2' : '4:2:0');
        hint.textContent = `JPEG 固定 8-bit · 当前 Q${b.quality} · ${chroma}；16-bit 请选择 TIFF 或 PNG。`;
      }
      else hint.textContent = 'PNG 支持 8 / 16-bit 无损压缩（每通道 16-bit 时嵌入 sRGB ICC，文件明显更大）；16-bit 适合归档与继续调色。';
    }
    const dirInp = $('#batch-out-dir');
    if (dirInp) dirInp.placeholder = `留空 → out/batch_<日期时间>${b.format === 'tif' ? '' : '.' + b.format}/`;
    const n = (state.library || []).length;
    const label = $('#batch-start-label');
    if (label) {
      const ext = String(b.format || 'jpg').toUpperCase();
      const spec = b.format === 'jpg' ? `JPEG · Q${b.quality}${b.quality >= 95 ? ' · 4:4:4' : ''}` : `${ext} · ${b.bits}-bit`;
      label.textContent = b.running ? '正在导出…' : `导出 ${n} 张（${spec}）`;
    }
    const bm = $('#modal-batch-export');
    if (bm && !bm.classList.contains('hidden')) scheduleBatchEstimate();
  }

  function openBatchExportModal() {
    const lib = state.library || [];
    if (!lib.length) { toast('图库为空，请先导入照片', 'warn'); return; }
    if (state.batch.running) return;
    const cnt = $('#batch-count-text');
    if (cnt) cnt.textContent = `图库共 ${lib.length} 张照片，将按各自的设置逐张显影并导出到同一文件夹（源照片不会被修改）。`;
    $('#batch-progress')?.classList.add('hidden');
    const box = $('#batch-result');
    if (box) { box.classList.add('hidden'); box.innerHTML = ''; }
    const openDir = $('#batch-open-dir');
    if (openDir) { openDir.hidden = true; openDir.dataset.path = ''; }
    const dirInp = $('#batch-out-dir');
    if (dirInp) dirInp.value = state.batch.dir || '';
    updateBatchFormatUi();
    openModal('modal-batch-export');
    scheduleBatchEstimate();
  }

  async function runBatchExport() {
    const lib = state.library || [];
    if (!lib.length) { toast('图库为空，请先导入照片', 'warn'); return; }
    if (state.actionBusy || state.batch.running || editActionBusy) return;
    const b = state.batch;
    const dirInp = $('#batch-out-dir');
    b.dir = dirInp ? dirInp.value.trim() : '';
    state.actionBusy = true;
    b.running = true;
    updateBatchFormatUi();
    renderLibraryUi();
    const startBtn = $('#batch-start-export');
    if (startBtn) startBtn.disabled = true;
    const prog = $('#batch-progress');
    if (prog) prog.classList.remove('hidden');
    const box = $('#batch-result');
    if (box) { box.classList.add('hidden'); box.innerHTML = ''; }
    const openDir = $('#batch-open-dir');
    if (openDir) { openDir.hidden = true; openDir.dataset.path = ''; }
    setProgressUi({ running: true, kind: 'export', total: lib.length, done: 0, current: lib[0].name });
    setStatus(`正在批量导出 ${lib.length} 张照片…`, 'busy');
    try {
      // 批量导出前先把当前照片的防抖显影 / 裁剪落盘，否则导出的成片会缺最新参数。
      if (!(await settlePendingCrop())) {
        toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400);
        if (prog) prog.classList.add('hidden');
        setStatus('就绪', 'idle');
        return;
      }
      await flushDevelopNow();
      startProgressPolling();
      const st = await apiPost('/api/library/export', { format: b.format, bits: b.bits, quality: b.quality, dir: b.dir || null });
      stopProgressPolling(true);
      applyServerState(st, { sync: true });
      const res = st.batch_result || {};
      if (res.out_dir) {
        b.outDir = res.out_dir;
        b.dir = res.out_dir;
        if (dirInp) dirInp.value = res.out_dir;
      }
      renderBatchResult(res);
      toast(`批量导出完成：成功 ${res.succeeded || 0} 张${res.failed ? `，失败 ${res.failed} 张` : ''}`, res.failed ? 'warn' : 'ok', 4200);
      setStatus('就绪', 'idle');
    } catch (err) {
      stopProgressPolling(true);
      const progEl = $('#batch-progress'); if (progEl) progEl.classList.add('hidden');
      if (box) {
        box.classList.remove('hidden');
        box.classList.add('error');
        box.innerHTML = `<div class="br-error"><b>批量导出失败</b><br>${escapeHtml(err.message || String(err))}</div>`;
      }
      toast(err.message || '批量导出失败', 'error', 5200);
      flashError('批量导出失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      b.running = false;
      if (startBtn) startBtn.disabled = false;
      updateBatchFormatUi();
      renderLibraryUi();
    }
  }

  function renderBatchResult(res) {
    const box = $('#batch-result');
    const prog = $('#batch-progress');
    if (prog) prog.classList.add('hidden');
    if (!box) return;
    box.classList.remove('hidden', 'error');
    const rows = Array.isArray(res.results) ? res.results : [];
    const head = `<div class="br-head">
      <div class="br-summary"><span class="br-chip ok">✓ 成功 ${Number(res.succeeded) || 0} 张</span>${res.failed ? `<span class="br-chip fail">! 失败 ${Number(res.failed)} 张</span>` : ''}<span class="br-time">${((Number(res.elapsed_ms) || 0) / 1000).toFixed(1)} s</span></div>
      <div class="br-dir" title="${escapeHtml(res.out_dir || '')}">${escapeHtml(res.out_dir || '')}</div>
    </div>`;
    const list = rows.map((row) => {
      if (row.ok && row.result) {
        const r = row.result;
        const meta = `${String(r.format || '').toUpperCase()} · ${r.width}×${r.height}${r.format === 'jpg' && r.quality ? ` · Q${r.quality}${r.subsampling ? ' ' + r.subsampling : ''}` : ''}${r.note ? '' : ''}`;
        return `<div class="br-row">
          <span class="br-mark ok">✓</span>
          <span class="br-name" title="${escapeHtml(r.name || row.name)}">${escapeHtml(row.name || r.name || '')}</span>
          <span class="br-meta">${escapeHtml(meta)}</span>
          <span class="br-size">${fmtBytes(r.size)}</span>
        </div>`;
      }
      return `<div class="br-row fail">
        <span class="br-mark fail">!</span>
        <span class="br-name" title="${escapeHtml(row.name || '')}">${escapeHtml(row.name || '')}</span>
        <span class="br-meta">${escapeHtml(row.error || '导出失败')}</span>
        <span class="br-size">—</span>
      </div>`;
    }).join('');
    box.innerHTML = `${head}<div class="br-list">${list || '<div class="br-empty">没有导出结果</div>'}</div>`;
    const openDir = $('#batch-open-dir');
    if (openDir) {
      openDir.hidden = !res.out_dir;
      openDir.dataset.path = res.out_dir || '';
    }
  }

  async function revealPath(path) {
    try {
      await apiPost('/api/reveal', { path: path || null });
    } catch (err) {
      toast(err.message || '无法打开文件夹', 'error', 4200);
    }
  }

  // ======================================================================
  // 打开 / 重置 / 自动色阶 / 导出 / 另存 3F
  // ======================================================================
  async function openFromPath(path) {
    const raw = String(path || '').trim();
    if (!raw) { toast('请输入 3F 或 16-bit TIFF 文件路径', 'warn'); return; }
    const paths = raw.split(/[\r\n;|]+/).map((s) => s.trim().replace(/^"|"$/g, '')).filter(Boolean);
    await importPaths(paths);
  }

  async function runAutoLevels() {
    if (!state.file || state.actionBusy || state.editBusy || state.cropBusy || state.grayCommitBusy || editActionBusy) return;
    state.actionBusy = true;
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      setStatus('正在计算自动色阶…', 'busy');
      const st = await apiPost('/api/auto-levels', {});
      applyServerState(st, { sync: true });
      toast('已应用自动色阶（Shadow / Highlight 已重算）', 'ok', 2400);
      setStatus('就绪', 'idle');
    } catch (err) {
      toast(err.message || '自动色阶失败', 'error', 4200);
      flashError('自动色阶失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      syncRequiresFileState();
    }
  }

  async function runReset() {
    if (!state.file || state.actionBusy || state.editBusy || state.cropBusy || state.grayCommitBusy || editActionBusy) return;
    state.actionBusy = true;
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      setStatus('正在还原设置…', 'busy');
      const st = await apiPost('/api/reset', {});
      applyServerState(st, { sync: true });
      toast('已还原为文件内的原始设置', 'ok', 2200);
      setStatus('就绪', 'idle');
    } catch (err) {
      toast(err.message || '重置失败', 'error', 4200);
      flashError('重置失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      syncRequiresFileState();
    }
  }

  function showExportResult(r) {
    const el = $('#export-result');
    if (!el) return;
    el.classList.remove('hidden', 'error');
    if (r.error) {
      el.classList.add('error');
      el.innerHTML = `<div class="rc-title"><span>导出失败</span></div><div class="rc-path">${escapeHtml(r.error)}</div>`;
      return;
    }
    const pipeTxt = r.pipeline === 'density' ? ` · 密度域 ${escapeHtml(r.output_space || '')}` : '';
    const bitsTxt = `${Number(r.bits) || 8}-bit`;
    const jpgExtra = r.format === 'jpg' && r.quality ? ` · Q${r.quality}${r.subsampling ? ' · ' + escapeHtml(r.subsampling) : ''}` : '';
    el.innerHTML = `
      <div class="rc-title"><span>${escapeHtml(String(r.format || '').toUpperCase())} · ${escapeHtml(bitsTxt)} · ${r.width}×${r.height}</span><span>${fmtBytes(r.size)}</span></div>
      <div class="rc-path">${escapeHtml(r.path)}</div>
      <div class="rc-meta">${Math.round(r.elapsed_ms)} ms · ${r.pixels === 'gray' ? '灰度' : 'RGB'} · ${escapeHtml(formatDpi(r.dpi))}${r.icc ? ' · sRGB ICC' : ''}${pipeTxt}${jpgExtra}</div>
      ${r.note ? `<div class="rc-note">${escapeHtml(r.note)}</div>` : ''}
      <div class="rc-actions"><button type="button" class="btn ghost small" data-reveal="${escapeHtml(r.path || '')}">
        <svg class="ico" width="13" height="13"><use href="#i-folder-open"/></svg><span>打开所在文件夹</span></button></div>`;
  }

  function showSaveResult(s) {
    const el = $('#save-result');
    if (!el) return;
    el.classList.remove('hidden', 'error');
    el.innerHTML = `
      <div class="rc-title"><span>已另存 3F</span><span>${fmtBytes(s.size)}</span></div>
      <div class="rc-path">${escapeHtml(s.path)}</div>
      <div class="rc-meta">${s.width}×${s.height} · XML ${Number(s.xml_len).toLocaleString()} B · 0xB4C5 ${Number(s.binary_len).toLocaleString()} B · ${Math.round(s.elapsed_ms)} ms</div>`;
  }

  async function runExport() {
    if (!state.file || state.actionBusy || state.editBusy || state.cropBusy || state.grayCommitBusy || state.batch.running || editActionBusy) return;
    const o = state.output;
    o.path = ($('#out-path')?.value || '').trim();
    o.quality = parseInt($('#out-quality')?.value, 10) || 98;
    const btns = [$('#btn-export'), $('#btn-export-panel'), $('#btn-export-top')];
    state.actionBusy = true;
    btns.forEach((b) => { if (b) b.disabled = true; });
    setStatus('正在导出成片…', 'busy');
    try {
      // 导出前先把防抖中的显影与裁剪提交完，保证成片包含用户刚调的最新参数。
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      const resp = await apiPost('/api/export', { format: o.format, bits: o.bits, quality: o.quality, path: o.path || null });
      const r = resp.result;
      showExportResult(r);
      toast(`已导出：${r.name}`, 'ok', 3000);
      setStatus('就绪', 'idle');
    } catch (err) {
      showExportResult({ error: err.message || String(err) });
      toast(err.message || '导出失败', 'error', 4500);
      flashError('导出失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      btns.forEach((b) => { if (b) b.disabled = !state.file; });
      syncRequiresFileState();
    }
  }

  async function runSave3f() {
    if (!state.file || state.actionBusy || state.editBusy || state.cropBusy || state.grayCommitBusy || state.batch.running || editActionBusy) return;
    const isTiff = state.file.kind === 'tiff' || state.file.raw_encoding === 'tiff16';
    if (isTiff) {
      syncRequiresFileState();
      toast('TIFF 是只读来源，不能另存为 3F；请使用导出 TIFF / PNG / JPEG', 'warn', 3400);
      return;
    }
    const path = ($('#out-savepath')?.value || '').trim();
    const btns = [$('#btn-save3f'), $('#btn-save3f-panel')];
    state.actionBusy = true;
    btns.forEach((b) => { if (b) b.disabled = true; });
    setStatus('正在另存 3F…', 'busy');
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      const st = await apiPost('/api/save3f', { path: path || null });
      applyServerState(st, { sync: true });
      const saveInput = $('#out-savepath');
      if (saveInput) saveInput.value = '';
      if (st.saved) {
        showSaveResult(st.saved);
        toast(`已另存 3F：${st.saved.name}`, 'ok', 3000);
      }
      setStatus('就绪', 'idle');
    } catch (err) {
      toast(err.message || '另存失败', 'error', 4500);
      flashError('另存失败');
      setStatus('就绪', 'idle');
    } finally {
      state.actionBusy = false;
      btns.forEach((b) => { if (b) b.disabled = !state.file; });
      syncRequiresFileState();
    }
  }

  // ======================================================================
  // 输出面板
  // ======================================================================
  // ======================================================================
  // 修复画笔 / 仿制图章 / 裁剪拉直透视 / 史册 / Export As（4.8.9.1.9+）
  // ======================================================================
  function currentGeometry() {
    const fe = state.flexEdit || {};
    const g = (fe && fe.geometry) || {};
    const cr = (g && g.crop) || {};
    return {
      crop: {
        left: clamp(Number(cr.left) || 0, 0, 1),
        top: clamp(Number(cr.top) || 0, 0, 1),
        right: clamp(cr.right === undefined ? 1 : Number(cr.right) || 0, 0, 1),
        bottom: clamp(cr.bottom === undefined ? 1 : Number(cr.bottom) || 0, 0, 1),
      },
      angle: clamp(Number(g.angle) || 0, -45, 45),
      perspective_v: clamp(Number(g.perspective_v) || 0, -100, 100),
      perspective_h: clamp(Number(g.perspective_h) || 0, -100, 100),
    };
  }

  function setTool(tool) {
    const valid = [null, 'heal', 'clone', 'crop'];
    const t = valid.includes(tool) ? tool : null;
    if (t && (!state.file || state.editBusy)) return;
    if (state.tool === t) { renderRepairPanel(); renderCropPanel(); drawEditOverlay(); return; }
    if (state.targetMode) setTargetMode(null);
    if (state.densityPicker && typeof cancelDensityPicker === 'function') cancelDensityPicker();
    state.tool = t;
    if (t === 'heal' || t === 'clone') state.healMode = t;
    state.retouchDrag = null;
    state.cropDrag = null;
    state.overlayHover = null;
    state.pendingStroke = null;
    if (state.cropFlushTimer) { clearTimeout(state.cropFlushTimer); state.cropFlushTimer = null; }
    // 离开裁剪 / 拉直 / 透视面板或按 Esc 时，把尚未发送的防抖裁剪参数立即提交，不能丢。
    if (state.cropPending) flushCropApply();
    document.body.classList.toggle('tool-heal', t === 'heal');
    document.body.classList.toggle('tool-clone', t === 'clone');
    document.body.classList.toggle('tool-crop', t === 'crop');
    renderRepairPanel();
    renderCropPanel();
    drawEditOverlay();
  }

  function onTabChanged(tab) {
    if (state.targetMode) {
      const keep = (tab === 'hsl' && state.targetMode === 'hsl') || (tab === 'curves' && state.targetMode === 'curve');
      if (!keep) setTargetMode(null);
    }
    if (tab === 'repair') {
      if (state.file) setTool(state.healMode === 'clone' ? 'clone' : 'heal');
    } else if (tab === 'crop') {
      if (state.file) setTool('crop');
    } else if (state.tool) {
      setTool(null);
    }
    if (tab === 'history') renderHistoryPanel();
  }

  function renderEditPanels() {
    renderRepairPanel();
    renderHistoryPanel();
    renderCropPanel();
    renderFxPanel();
    updateStackFacts();
    drawEditOverlay();
  }

  function renderRepairPanel() {
    const has = !!state.file;
    const fe = state.flexEdit || {};
    const heal = fe.heal || {};
    const count = Math.max(0, Number(heal.count) || 0);
    const enabled = heal.enabled !== false;
    const mode = state.tool === 'clone' || (state.healMode === 'clone' && state.tool !== 'heal') ? 'clone' : 'heal';
    $$('#repair-mode-seg button').forEach((b) => {
      const on = b.dataset.repairMode === (state.tool === 'clone' || state.tool === 'heal' ? state.tool : mode);
      b.classList.toggle('active', on);
      b.disabled = !has || state.editBusy;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    const rad = $('#repair-radius');
    if (rad) {
      if (document.activeElement !== rad) rad.value = String(state.brushRadius);
      rad.disabled = !has || state.editBusy;
      updateSliderFill(rad);
    }
    const rv = $('#repair-radius-val');
    if (rv) rv.textContent = `${(state.brushRadius * 100).toFixed(1)}%`;
    const en = $('#repair-enabled');
    if (en) {
      en.checked = enabled;
      en.disabled = !has || state.editBusy || !count;
    }
    const cnt = $('#repair-count');
    if (cnt) cnt.textContent = count ? `${count} 笔${enabled ? '' : '（已暂停）'}` : '暂无修复笔迹';
    const status = $('#repair-status');
    if (status) {
      status.classList.remove('active', 'clone');
      if (!has) status.textContent = '请先导入照片，再使用修复画笔或仿制图章。';
      else if (state.editBusy) status.textContent = '正在应用修复…';
      else if (state.tool === 'clone') {
        status.classList.add('active', 'clone');
        status.textContent = state.cloneSource ? '仿制图章已启用：在瑕疵上拖动；Alt + 点击可重新取样。' : '仿制图章：先按住 Alt 点击画面取样（直接点击画面也可设定取样点）。';
      } else if (state.tool === 'heal') {
        status.classList.add('active');
        status.textContent = '修复画笔已启用：点按灰尘或沿划痕拖动；Esc 退出。';
      } else status.textContent = '选择“修复画笔”或“仿制图章”后可直接在画面上涂抹。';
    }
    const undoBtn = $('#repair-undo-stroke');
    if (undoBtn) undoBtn.disabled = !has || state.editBusy || count <= 0;
    const clearBtn = $('#repair-clear');
    if (clearBtn) clearBtn.disabled = !has || state.editBusy || count <= 0;
  }

  function updateStackFacts() {
    const set = (id, txt) => { const el = $(id); if (el) el.textContent = txt; };
    const f = state.file;
    if (!f) {
      ['#stack-photo', '#stack-density', '#stack-geometry', '#stack-heal', '#stack-output'].forEach((id) => set(id, '—'));
      return;
    }
    const lib = state.library || [];
    const act = lib.find((x) => x.id === state.activeId);
    set('#stack-photo', `${f.name || ''}${act && act.virtual_copy ? ` · 虚拟副本 ${Number(act.copy_index) || 1}` : ''}`);
    const den = state.density || {};
    set('#stack-density', den.enabled ? `启用 · ${den.output_space || 'sRGB'}` : '关闭（14-bit 直出管线）');
    const g = currentGeometry();
    const fe = state.flexEdit || {};
    const hasGeo = !!fe.has_geometry || Math.abs(g.angle) > 0.001 || Math.abs(g.perspective_v) > 0.01 || Math.abs(g.perspective_h) > 0.01 || g.crop.left > 0.001 || g.crop.top > 0.001 || g.crop.right < 0.999 || g.crop.bottom < 0.999;
    const eff = (state.effectiveSize && state.effectiveSize[0] > 0) ? state.effectiveSize : [f.width, f.height];
    set('#stack-geometry', hasGeo ? `${eff[0]}×${eff[1]} · ${g.angle.toFixed(1)}°${Math.abs(g.perspective_v) > 0.01 || Math.abs(g.perspective_h) > 0.01 ? ' · 透视' : ''}` : `全幅 ${f.width}×${f.height} · 0°`);
    const heal = fe.heal || {};
    const hc = Math.max(0, Number(heal.count) || 0);
    set('#stack-heal', hc ? `${hc} 笔${heal.enabled === false ? '（暂停）' : ''}` : '无');
    const o = state.output || {};
    const spec = o.format === 'jpg' ? `JPEG Q${o.quality}` : `${String(o.format || '').toUpperCase()} ${o.bits}-bit`;
    set('#stack-output', `${spec} · ${eff[0]}×${eff[1]}`);
  }

  function renderHistoryPanel() {
    const has = !!state.file;
    const list = $('#history-list');
    const entries = state.historyEntries || [];
    const idx = Number.isInteger(state.historyIndex) ? state.historyIndex : -1;
    if (list) {
      list.innerHTML = entries.length ? entries.map((h, i) => {
        const cur = i === idx;
        return `<button type="button" class="history-item${cur ? ' current' : ''}" data-history-index="${i}" title="${escapeHtml((h.time || '') + ' · ' + (h.label || ''))}"${cur ? ' aria-current="true"' : ''}>
          <span class="hi-idx">${i + 1}</span><span class="hi-label">${escapeHtml(h.label || '步骤')}</span><span class="hi-time">${escapeHtml(h.time || '')}</span>
        </button>`;
      }).join('') : '<div class="empty-list">（暂无记录）</div>';
      const curEl = list.querySelector('.history-item.current');
      if (curEl) setTimeout(() => { try { curEl.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ } }, 0);
    }
    const pos = $('#history-pos');
    if (pos) pos.textContent = entries.length ? `${idx + 1} / ${entries.length}` : '0 / 0';
    const undo = $('#history-undo');
    if (undo) undo.disabled = !has || state.editBusy || !state.canUndo;
    const redo = $('#history-redo');
    if (redo) redo.disabled = !has || state.editBusy || !state.canRedo;

    const snaps = state.snapshots || [];
    const sList = $('#snapshot-list');
    if (sList) {
      sList.innerHTML = snaps.length ? snaps.map((s) => `<div class="snapshot-row" data-snap-id="${escapeHtml(s.id)}">
        <div class="snap-info"><div class="snap-name" title="${escapeHtml(s.name || '')}">${escapeHtml(s.name || '快照')}</div><div class="snap-meta">${escapeHtml(s.created || '')}</div></div>
        <div class="snap-actions"><button type="button" class="btn tiny" data-snap-act="apply"${state.editBusy ? ' disabled' : ''}>载入</button><button type="button" class="btn tiny" data-snap-act="delete"${state.editBusy ? ' disabled' : ''}>删除</button></div>
      </div>`).join('') : '<div class="empty-list">（暂无记录）</div>';
    }
    const snapSave = $('#snapshot-save');
    if (snapSave) snapSave.disabled = !has || state.editBusy;
    const snapName = $('#snapshot-name');
    if (snapName) snapName.disabled = !has || state.editBusy;

    const rolls = state.rollPresets || [];
    const rList = $('#roll-list');
    if (rList) {
      rList.innerHTML = rolls.length ? rolls.map((r) => `<div class="snapshot-row" data-roll-id="${escapeHtml(r.id)}">
        <div class="snap-info"><div class="snap-name" title="${escapeHtml(r.name || '')}">${escapeHtml(r.name || '同卷参数')}</div><div class="snap-meta">${escapeHtml((r.created || '') + (r.source_name ? ' · ' + r.source_name : ''))}</div></div>
        <div class="snap-actions"><button type="button" class="btn tiny" data-roll-act="current"${!has || state.editBusy ? ' disabled' : ''}>当前</button><button type="button" class="btn tiny" data-roll-act="folder"${!has || state.editBusy ? ' disabled' : ''}>同目录</button><button type="button" class="btn tiny" data-roll-act="delete"${state.editBusy ? ' disabled' : ''}>删除</button></div>
      </div>`).join('') : '<div class="empty-list">（暂无记录）</div>';
    }
    const rollSave = $('#roll-save');
    if (rollSave) rollSave.disabled = !has || state.editBusy;
    const rollName = $('#roll-name');
    if (rollName) rollName.disabled = !has || state.editBusy;
  }

  function renderCropPanel() {
    const has = !!state.file;
    const g = currentGeometry();
    const ang = $('#crop-angle');
    if (ang) {
      if (document.activeElement !== ang) ang.value = String(g.angle);
      ang.disabled = !has;
      updateSliderFill(ang);
    }
    const pv = $('#crop-pv');
    if (pv) {
      if (document.activeElement !== pv) pv.value = String(g.perspective_v);
      pv.disabled = !has;
      updateSliderFill(pv);
    }
    const ph = $('#crop-ph');
    if (ph) {
      if (document.activeElement !== ph) ph.value = String(g.perspective_h);
      ph.disabled = !has;
      updateSliderFill(ph);
    }
    const set = (id, txt) => { const el = $(id); if (el) el.textContent = txt; };
    set('#crop-angle-val', `${g.angle.toFixed(1)}°`);
    set('#crop-pv-val', String(Math.round(g.perspective_v)));
    set('#crop-ph-val', String(Math.round(g.perspective_h)));
    const tgl = $('#crop-tool-toggle');
    if (tgl) {
      tgl.disabled = !has;
      tgl.classList.toggle('active', state.tool === 'crop');
      tgl.setAttribute('aria-pressed', state.tool === 'crop' ? 'true' : 'false');
      tgl.textContent = state.tool === 'crop' ? '退出裁剪框（Esc）' : '启用裁剪框（画面内拖动）';
    }
    const reset = $('#crop-reset');
    if (reset) reset.disabled = !has || !(state.flexEdit && state.flexEdit.has_geometry);
    const autoBtn = $('#crop-auto');
    if (autoBtn) autoBtn.disabled = !has || state.editBusy || state.actionBusy;
    const eff = (has && state.effectiveSize && state.effectiveSize[0] > 0) ? state.effectiveSize : (has ? [state.file.width, state.file.height] : [0, 0]);
    set('#crop-effective-size', has ? `${eff[0]} × ${eff[1]} px` : '—');
    const gcd = (a, b) => { a = Math.abs(Math.round(a)); b = Math.abs(Math.round(b)); while (b) { const t = a % b; a = b; b = t; } return a || 1; };
    let ratio = '—';
    if (has && eff[0] > 0 && eff[1] > 0) {
      const d = gcd(eff[0], eff[1]);
      let a = Math.round(eff[0] / d), b = Math.round(eff[1] / d);
      if (a > 40 || b > 40) ratio = `${(eff[0] / eff[1]).toFixed(3)} : 1`; else ratio = `${a} : ${b}`;
    }
    set('#crop-effective-ratio', ratio);
    const cw = Math.max(0, (g.crop.right - g.crop.left) * 100);
    const ch = Math.max(0, (g.crop.bottom - g.crop.top) * 100);
    set('#crop-effective-box', has ? `${cw.toFixed(0)}% × ${ch.toFixed(0)}%（相对当前全幅）` : '—');
  }

  async function createVirtualCopy(id) {
    if (!id || state.actionBusy || state.editBusy || state.cropBusy || state.grayCommitBusy || editActionBusy) return;
    closeContextMenu();
    state.actionBusy = true;
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      const st = await apiPost('/api/library/virtual-copy', { id });
      applyServerState(st, { sync: true, keepStatus: true });
      if (st.toast) toast(st.toast, 'ok', 3200);
    } catch (err) {
      toast(err.message || '创建虚拟副本失败', 'error', 4200);
      flashError('创建虚拟副本失败');
    } finally {
      state.actionBusy = false;
      renderLibraryUi();
    }
  }

  async function applyActionState(st, opts = {}) {
    if (!st) return;
    const msg = st.toast ? i18nT(st.toast) : '';
    applyServerState(st, { sync: true, keepStatus: opts.keepStatus !== false });
    if (opts.toast !== false && msg) toast(msg, opts.toastType || 'ok', 2600);
  }

  async function runEditAction(fn, errLabel, opts = {}) {
    if (state.editBusy || state.actionBusy || editActionBusy) return null;
    editActionBusy = true;
    try {
      // 编辑类动作（历史、快照、同卷、修复、特效）会读写当前设置，先结算防抖中的显影与裁剪。
      if (state.cropPending || state.cropResetPending || state.cropBusy) {
        if (!(await settlePendingCrop())) {
          toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400);
          return null;
        }
      }
      await flushDevelopNow();
      if (state.editBusy || state.actionBusy) return null;
      state.editBusy = true;
      renderEditPanels();
      try {
        const st = await fn();
        await applyActionState(st, opts);
        return st;
      } catch (err) {
        toast(err.message || errLabel, 'error', 4400);
        flashError(errLabel);
        return null;
      } finally {
        state.editBusy = false;
        renderEditPanels();
      }
    } finally {
      editActionBusy = false;
    }
  }

  async function historyJump(index) {
    if (!state.file || state.editBusy) return;
    const n = Number(index);
    if (!Number.isInteger(n) || n === state.historyIndex) return;
    setStatus('正在切换历史步骤…', 'busy');
    await runEditAction(() => apiPost('/api/history/jump', { index: n }), '切换历史步骤失败', { toast: false });
    setStatus('就绪', 'idle');
  }

  async function historyUndo() {
    if (!state.file || !state.canUndo || state.editBusy) return;
    setStatus('撤销中…', 'busy');
    await runEditAction(() => apiPost('/api/history/undo', {}), '撤销失败', { toast: false });
    setStatus('就绪', 'idle');
  }

  async function historyRedo() {
    if (!state.file || !state.canRedo || state.editBusy) return;
    setStatus('重做中…', 'busy');
    await runEditAction(() => apiPost('/api/history/redo', {}), '重做失败', { toast: false });
    setStatus('就绪', 'idle');
  }

  async function saveSnapshotNow() {
    const inp = $('#snapshot-name');
    const name = inp ? inp.value.trim() : '';
    if (!name) { toast('请输入快照名称', 'warn', 2600); if (inp) inp.focus(); return; }
    const st = await runEditAction(() => apiPost('/api/snapshots/save', { name }), '保存快照失败');
    if (st && inp) inp.value = '';
  }

  async function applySnapshotNow(id) {
    if (!id) return;
    await runEditAction(() => apiPost('/api/snapshots/apply', { id }), '载入快照失败');
  }

  async function deleteSnapshotNow(id) {
    if (!id) return;
    await runEditAction(() => apiPost('/api/snapshots/delete', { id }), '删除快照失败', { toast: false });
  }

  async function saveRollPresetNow() {
    const inp = $('#roll-name');
    const name = inp ? inp.value.trim() : '';
    if (!name) { toast('请输入同卷参数名称', 'warn', 2600); if (inp) inp.focus(); return; }
    const st = await runEditAction(() => apiPost('/api/rolls/save', { name }), '保存同卷参数失败');
    if (st && inp) inp.value = '';
  }

  async function applyRollPresetNow(id, scope) {
    if (!id) return;
    const label = scope === 'folder' ? '将同卷参数应用到同目录照片' : '应用同卷参数';
    await runEditAction(() => apiPost('/api/rolls/apply', { id, scope: scope || 'current' }), `${label}失败`);
  }

  async function deleteRollPresetNow(id) {
    if (!id) return;
    await runEditAction(() => apiPost('/api/rolls/delete', { id }), '删除同卷参数失败', { toast: false });
  }

  function cancelPendingCropReset() {
    state.cropResetPending = false;
    if (state.cropResetRetryTimer) { clearTimeout(state.cropResetRetryTimer); state.cropResetRetryTimer = null; }
  }

  function scheduleCropApply(updates, delay = 260) {
    if (!state.file) return;
    cancelPendingCropReset();
    state.cropPending = Object.assign({}, state.cropPending || {}, updates || {});
    if (state.cropFlushTimer) clearTimeout(state.cropFlushTimer);
    state.cropFlushTimer = setTimeout(() => { state.cropFlushTimer = null; flushCropApply(); }, delay);
  }

  function applyCropNow(updates) {
    if (!state.file) return;
    cancelPendingCropReset();
    state.cropPending = Object.assign({}, state.cropPending || {}, updates || {});
    if (state.cropFlushTimer) { clearTimeout(state.cropFlushTimer); state.cropFlushTimer = null; }
    flushCropApply();
  }

  async function flushCropApply(allowRetry = true) {
    if (!state.file) return true;
    if (state.cropBusy || state.editBusy) {
      if (allowRetry && !state.cropFlushTimer && (state.cropPending || state.cropResetPending)) {
        state.cropFlushTimer = setTimeout(() => { state.cropFlushTimer = null; flushCropApply(); }, 90);
      }
      return false;
    }
    if (!state.cropPending) {
      if (!state.cropResetPending) return true;
      state.cropResetPending = false;
      state.editBusy = true;
      renderCropPanel();
      drawEditOverlay();
      try {
        const st = await apiPost('/api/crop/reset', {});
        await applyActionState(st, { toast: false, keepStatus: true });
        return true;
      } catch (err) {
        toast(err.message || '重置裁剪失败', 'error', 4400);
        flashError('重置裁剪失败');
        return false;
      } finally {
        state.editBusy = false;
        renderCropPanel();
        drawEditOverlay();
        if (state.cropPending && !state.cropFlushTimer) {
          state.cropFlushTimer = setTimeout(() => { state.cropFlushTimer = null; flushCropApply(); }, 70);
        } else if (state.cropResetPending && !state.cropPending) {
          setTimeout(() => { flushCropApply(); }, 30);
        }
      }
    }
    const body = state.cropPending;
    state.cropPending = null;
    state.cropBusy = true;
    state.editBusy = true;
    renderCropPanel();
    drawEditOverlay();
    let ok = true;
    try {
      const st = await apiPost('/api/crop/apply', body);
      await applyActionState(st, { toast: false, keepStatus: true });
    } catch (err) {
      ok = false;
      toast(err.message || '裁剪 / 拉直 / 透视失败', 'error', 4400);
      flashError('裁剪失败');
    } finally {
      state.cropBusy = false;
      state.editBusy = false;
      renderCropPanel();
      drawEditOverlay();
      if (state.cropPending && !state.cropFlushTimer) {
        state.cropFlushTimer = setTimeout(() => { state.cropFlushTimer = null; flushCropApply(); }, 70);
      } else if (state.cropResetPending && !state.cropPending) {
        setTimeout(() => { flushCropApply(); }, 30);
      }
    }
    return ok;
  }

  async function settlePendingCrop() {
    // 立即结算防抖中的裁剪与重置；裁剪请求在途时等待其完成，避免旧参数落到下一张照片。
    if (state.cropFlushTimer) { clearTimeout(state.cropFlushTimer); state.cropFlushTimer = null; }
    const deadline = performance.now() + 8000;
    while (performance.now() < deadline) {
      if (!state.cropPending && !state.cropResetPending && !state.cropBusy) return true;
      if (state.cropBusy || state.editBusy) {
        await new Promise((resolve) => setTimeout(resolve, 35));
        continue;
      }
      const ok = await flushCropApply(false);
      if (!ok) {
        state.cropPending = null;
        return false;
      }
    }
    return !state.cropPending && !state.cropResetPending && !state.cropBusy;
  }

  async function cropReset() {
    if (!state.file) return;
    if (state.cropFlushTimer) { clearTimeout(state.cropFlushTimer); state.cropFlushTimer = null; }
    cancelPendingCropReset();
    state.cropPending = null;
    if (state.cropBusy || state.editBusy || editActionBusy) {
      state.cropResetPending = true;
      let tries = 0;
      const retry = () => {
        state.cropResetRetryTimer = null;
        if (!state.cropResetPending || !state.file) return;
        if (state.cropBusy || state.editBusy || editActionBusy) {
          if (++tries < 100) state.cropResetRetryTimer = setTimeout(retry, 80);
          else cancelPendingCropReset();
          return;
        }
        flushCropApply();
      };
      state.cropResetRetryTimer = setTimeout(retry, 80);
      return;
    }
    await flushCropApply();
  }

  async function repairToggle(enabled) {
    await runEditAction(() => apiPost('/api/retouch/toggle', { enabled: !!enabled }), '切换修复启用状态失败', { toast: false });
  }

  async function repairClear(mode) {
    await runEditAction(() => apiPost('/api/retouch/clear', { mode: mode || 'last' }), '移除修复笔迹失败', { toast: false });
  }

  function canvasPoint(ev) {
    const wrap = $('#canvas-wrap');
    if (!wrap) return { u: 0, v: 0, w: 1, h: 1, px: 0, py: 0 };
    const r = wrap.getBoundingClientRect();
    const w = Math.max(1, r.width), h = Math.max(1, r.height);
    const px = ev.clientX - r.left, py = ev.clientY - r.top;
    return { u: clamp(px / w, 0, 1), v: clamp(py / h, 0, 1), w, h, px, py };
  }

  function hitCropHandle(u, v, w, h) {
    const tx = Math.max(0.022, 13 / Math.max(1, w));
    const ty = Math.max(0.022, 13 / Math.max(1, h));
    let hz = '';
    if (u <= tx) hz += 'w'; else if (u >= 1 - tx) hz += 'e';
    if (v <= ty) hz += 'n'; else if (v >= 1 - ty) hz += 's';
    return hz || null;
  }

  function startCropDrag(ev) {
    const wrap = $('#canvas-wrap');
    if (!wrap) return;
    const p = canvasPoint(ev);
    const handle = hitCropHandle(p.u, p.v, p.w, p.h);
    state.cropDrag = {
      pointerId: ev.pointerId, handle: handle || 'new',
      start: [p.u, p.v], rect: handle ? { left: 0, top: 0, right: 1, bottom: 1 } : { left: p.u, top: p.v, right: p.u, bottom: p.v },
    };
    state.overlayHover = [p.u, p.v];
    try { wrap.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    drawEditOverlay();
  }

  function updateCropDrag(ev) {
    const d = state.cropDrag;
    if (!d || ev.pointerId !== d.pointerId) return;
    const p = canvasPoint(ev);
    const min = 0.025;
    if (d.handle === 'new') {
      const x0 = Math.min(d.start[0], p.u), x1 = Math.max(d.start[0], p.u);
      const y0 = Math.min(d.start[1], p.v), y1 = Math.max(d.start[1], p.v);
      d.rect = { left: clamp(x0, 0, 1), top: clamp(y0, 0, 1), right: clamp(x1, 0, 1), bottom: clamp(y1, 0, 1) };
    } else {
      const r = d.rect;
      if (d.handle.includes('w')) r.left = clamp(p.u, 0, r.right - min);
      if (d.handle.includes('e')) r.right = clamp(p.u, r.left + min, 1);
      if (d.handle.includes('n')) r.top = clamp(p.v, 0, r.bottom - min);
      if (d.handle.includes('s')) r.bottom = clamp(p.v, r.top + min, 1);
    }
    drawEditOverlay();
  }

  function finishCropDrag(ev) {
    const d = state.cropDrag;
    const wrap = $('#canvas-wrap');
    if (!d) return;
    try { if (wrap && wrap.hasPointerCapture && wrap.hasPointerCapture(ev.pointerId)) wrap.releasePointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    state.cropDrag = null;
    if (ev && ev.type === 'pointercancel') { drawEditOverlay(); return; }
    const r = d.rect;
    const rw = r.right - r.left, rh = r.bottom - r.top;
    if (!(rw > 0.012 && rh > 0.012)) { drawEditOverlay(); return; }
    if (r.left <= 0.001 && r.top <= 0.001 && r.right >= 0.999 && r.bottom >= 0.999 && d.handle !== 'new') { drawEditOverlay(); return; }
    const g = currentGeometry();
    const p = g.crop;
    const pw = p.right - p.left, ph = p.bottom - p.top;
    const crop = {
      left: clamp(p.left + r.left * pw, 0, 1), top: clamp(p.top + r.top * ph, 0, 1),
      right: clamp(p.left + r.right * pw, 0, 1), bottom: clamp(p.top + r.bottom * ph, 0, 1),
    };
    applyCropNow({ crop });
  }

  function cancelCropDrag() {
    const d = state.cropDrag;
    const wrap = $('#canvas-wrap');
    if (d) { try { if (wrap && wrap.hasPointerCapture && wrap.hasPointerCapture(d.pointerId)) wrap.releasePointerCapture(d.pointerId); } catch (e) { /* ignore */ } }
    state.cropDrag = null;
    drawEditOverlay();
  }

  function startRetouchDrag(ev) {
    if (state.retouchDrag || state.editBusy) return;
    const wrap = $('#canvas-wrap');
    const p = canvasPoint(ev);
    if (state.tool === 'clone') {
      if (ev.altKey || !state.cloneSource) {
        state.cloneSource = [p.u, p.v];
        renderRepairPanel();
        drawEditOverlay();
        return;
      }
      state.retouchDrag = {
        pointerId: ev.pointerId,
        stroke: { mode: 'clone', r: state.brushRadius, points: [[p.u, p.v]], src: [state.cloneSource[0], state.cloneSource[1]], enabled: true },
      };
    } else {
      state.retouchDrag = {
        pointerId: ev.pointerId,
        stroke: { mode: 'heal', r: state.brushRadius, points: [[p.u, p.v]], enabled: true },
      };
    }
    try { if (wrap) wrap.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    drawEditOverlay();
  }

  function updateRetouchDrag(ev) {
    const d = state.retouchDrag;
    if (!d || ev.pointerId !== d.pointerId) return;
    const p = canvasPoint(ev);
    const pts = d.stroke.points;
    const last = pts[pts.length - 1];
    if (last && Math.hypot(p.u - last[0], p.v - last[1]) < 0.0025) return;
    if (pts.length >= 580) return;
    pts.push([p.u, p.v]);
    state.overlayHover = [p.u, p.v];
    drawEditOverlay();
  }

  async function finishRetouchDrag(ev) {
    const d = state.retouchDrag;
    const wrap = $('#canvas-wrap');
    if (!d) return;
    try { if (wrap && wrap.hasPointerCapture && wrap.hasPointerCapture(ev.pointerId)) wrap.releasePointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    state.retouchDrag = null;
    if (ev && ev.type === 'pointercancel') { drawEditOverlay(); return; }
    const stroke = d.stroke;
    state.pendingStroke = stroke;
    renderRepairPanel();
    drawEditOverlay();
    setStatus(stroke.mode === 'clone' ? '仿制图章处理中…' : '修复画笔处理中…', 'busy');
    try {
      if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
      await flushDevelopNow();
      state.editBusy = true;
      const st = await apiPost('/api/retouch/add', { stroke });
      await applyActionState(st, { toast: false, keepStatus: true });
    } catch (err) {
      toast(err.message || '修复失败', 'error', 4400);
      flashError('修复失败');
    } finally {
      state.pendingStroke = null;
      state.editBusy = false;
      renderRepairPanel();
      drawEditOverlay();
      setStatus('就绪', 'idle');
    }
  }

  function cancelRetouchDrag() {
    const d = state.retouchDrag;
    const wrap = $('#canvas-wrap');
    if (d) { try { if (wrap && wrap.hasPointerCapture && wrap.hasPointerCapture(d.pointerId)) wrap.releasePointerCapture(d.pointerId); } catch (e) { /* ignore */ } }
    state.retouchDrag = null;
    state.pendingStroke = null;
    drawEditOverlay();
  }

  function onEditPointerDown(ev) {
    if (!state.file || !state.tool) return;
    if (ev.button === 1 || ev.button === 2 || state.spacePan) return;
    if (state.editBusy || state.cropBusy) return;
    ev.preventDefault();
    ev.stopPropagation();
    if (state.tool === 'crop') startCropDrag(ev);
    else startRetouchDrag(ev);
  }

  function onEditPointerMove(ev) {
    if (!state.file || !state.tool) return;
    if (state.cropDrag && ev.pointerId === state.cropDrag.pointerId) {
      ev.preventDefault();
      ev.stopPropagation();
      updateCropDrag(ev);
      return;
    }
    if (state.retouchDrag && ev.pointerId === state.retouchDrag.pointerId) {
      ev.preventDefault();
      ev.stopPropagation();
      updateRetouchDrag(ev);
      return;
    }
    if (state.tool === 'heal' || state.tool === 'clone' || state.tool === 'crop') {
      const p = canvasPoint(ev);
      state.overlayHover = [p.u, p.v];
      drawEditOverlay();
    }
  }

  function onEditPointerUp(ev) {
    if (state.cropDrag && ev.pointerId === state.cropDrag.pointerId) {
      ev.preventDefault();
      ev.stopPropagation();
      finishCropDrag(ev);
      return;
    }
    if (state.retouchDrag && ev.pointerId === state.retouchDrag.pointerId) {
      ev.preventDefault();
      ev.stopPropagation();
      finishRetouchDrag(ev);
    }
  }

  function onEditPointerCancel(ev) {
    if (state.cropDrag && ev.pointerId === state.cropDrag.pointerId) { ev.stopPropagation(); cancelCropDrag(); return; }
    if (state.retouchDrag && ev.pointerId === state.retouchDrag.pointerId) { ev.stopPropagation(); cancelRetouchDrag(); }
  }

  function drawStrokePreview(ctx, stroke, W, H, alphaScale) {
    if (!stroke) return;
    const pts = Array.isArray(stroke.points) ? stroke.points : [];
    if (!pts.length) return;
    const r = Math.max(2, (Number(stroke.r) || 0.01) * W);
    const isClone = stroke.mode === 'clone';
    ctx.save();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = r * 2;
    ctx.strokeStyle = isClone ? `rgba(70,160,255,${0.30 * alphaScale})` : `rgba(255,88,72,${0.30 * alphaScale})`;
    ctx.fillStyle = ctx.strokeStyle;
    if (pts.length === 1) {
      ctx.beginPath();
      ctx.arc(pts[0][0] * W, pts[0][1] * H, r, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.moveTo(pts[0][0] * W, pts[0][1] * H);
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0] * W, pts[i][1] * H);
      ctx.stroke();
    }
    const last = pts[pts.length - 1];
    ctx.lineWidth = 1.2;
    ctx.strokeStyle = isClone ? 'rgba(190,230,255,0.95)' : 'rgba(255,220,215,0.95)';
    ctx.beginPath();
    ctx.arc(last[0] * W, last[1] * H, r, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }

  function drawEditOverlay() {
    const cv = $('#edit-overlay');
    const wrap = $('#canvas-wrap');
    if (!cv || !wrap) return;
    const r = wrap.getBoundingClientRect();
    const W = Math.max(1, Math.round(r.width)), H = Math.max(1, Math.round(r.height));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const pw = Math.max(1, Math.round(W * dpr)), ph = Math.max(1, Math.round(H * dpr));
    if (cv.width !== pw || cv.height !== ph) { cv.width = pw; cv.height = ph; }
    const ctx = cv.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    if (!state.file || !state.tool) return;

    if (state.tool === 'crop') {
      const d = state.cropDrag;
      const rect = d ? d.rect : { left: 0, top: 0, right: 1, bottom: 1 };
      const x = rect.left * W, y = rect.top * H, w = Math.max(1, (rect.right - rect.left) * W), h = Math.max(1, (rect.bottom - rect.top) * H);
      if (d) {
        ctx.fillStyle = 'rgba(0,0,0,0.48)';
        ctx.fillRect(0, 0, W, y);
        ctx.fillRect(0, y + h, W, Math.max(0, H - y - h));
        ctx.fillRect(0, y, x, h);
        ctx.fillRect(x + w, y, Math.max(0, W - x - w), h);
      }
      ctx.save();
      ctx.strokeStyle = 'rgba(0,0,0,0.75)';
      ctx.lineWidth = 3;
      ctx.strokeRect(x + 1.5, y + 1.5, Math.max(1, w - 3), Math.max(1, h - 3));
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 1.2;
      ctx.strokeRect(x + 1.5, y + 1.5, Math.max(1, w - 3), Math.max(1, h - 3));
      // 三分线
      ctx.strokeStyle = 'rgba(255,255,255,0.42)';
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      for (let i = 1; i <= 2; i++) {
        ctx.beginPath(); ctx.moveTo(x + w * i / 3, y); ctx.lineTo(x + w * i / 3, y + h); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x, y + h * i / 3); ctx.lineTo(x + w, y + h * i / 3); ctx.stroke();
      }
      ctx.setLineDash([]);
      if (d) {
        const hs = 9;
        const pts = [[x, y], [x + w / 2, y], [x + w, y], [x, y + h / 2], [x + w, y + h / 2], [x, y + h], [x + w / 2, y + h], [x + w, y + h]];
        pts.forEach(([hx, hy]) => {
          ctx.fillStyle = '#ffffff';
          ctx.strokeStyle = 'rgba(0,0,0,0.8)';
          ctx.lineWidth = 1.5;
          ctx.fillRect(hx - hs / 2, hy - hs / 2, hs, hs);
          ctx.strokeRect(hx - hs / 2, hy - hs / 2, hs, hs);
        });
      } else {
        // 四角 L 形把手，提示可拖动边缘或画面内框选
        const L = 18;
        ctx.strokeStyle = 'rgba(0,0,0,0.8)';
        ctx.lineWidth = 4;
        const corners = [[x + 3, y + 3, 1, 1], [x + w - 3, y + 3, -1, 1], [x + 3, y + h - 3, 1, -1], [x + w - 3, y + h - 3, -1, -1]];
        corners.forEach(([cx, cy, sx, sy]) => {
          ctx.beginPath(); ctx.moveTo(cx + L * sx, cy); ctx.lineTo(cx, cy); ctx.lineTo(cx, cy + L * sy); ctx.stroke();
        });
        ctx.strokeStyle = '#ffe27a';
        ctx.lineWidth = 1.6;
        corners.forEach(([cx, cy, sx, sy]) => {
          ctx.beginPath(); ctx.moveTo(cx + L * sx, cy); ctx.lineTo(cx, cy); ctx.lineTo(cx, cy + L * sy); ctx.stroke();
        });
      }
      ctx.restore();
      return;
    }

    // 修复画笔 / 仿制图章叠加层
    const brushR = Math.max(2, state.brushRadius * W);
    const isClone = state.tool === 'clone';
    const accent = isClone ? '#5ab4ff' : '#ff7b6e';
    if (state.pendingStroke) drawStrokePreview(ctx, state.pendingStroke, W, H, 0.85);
    if (state.retouchDrag && state.retouchDrag.stroke) drawStrokePreview(ctx, state.retouchDrag.stroke, W, H, 1);
    if (isClone && state.cloneSource) {
      const sx = state.cloneSource[0] * W, sy = state.cloneSource[1] * H;
      ctx.save();
      ctx.strokeStyle = 'rgba(0,0,0,0.8)';
      ctx.lineWidth = 3.5;
      ctx.beginPath(); ctx.arc(sx, sy, brushR, 0, Math.PI * 2); ctx.stroke();
      ctx.strokeStyle = '#4be08a';
      ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(sx, sy, brushR, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(sx - 7, sy); ctx.lineTo(sx + 7, sy); ctx.moveTo(sx, sy - 7); ctx.lineTo(sx, sy + 7); ctx.stroke();
      ctx.restore();
    }
    const hov = state.overlayHover;
    if (hov) {
      const hx = hov[0] * W, hy = hov[1] * H;
      ctx.save();
      if (isClone && state.cloneSource && (state.retouchDrag || true)) {
        ctx.strokeStyle = 'rgba(255,255,255,0.45)';
        ctx.lineWidth = 1;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.moveTo(state.cloneSource[0] * W, state.cloneSource[1] * H);
        ctx.lineTo(hx, hy);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.strokeStyle = 'rgba(0,0,0,0.85)';
      ctx.lineWidth = 3.5;
      ctx.beginPath(); ctx.arc(hx, hy, brushR, 0, Math.PI * 2); ctx.stroke();
      ctx.strokeStyle = accent;
      ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(hx, hy, brushR, 0, Math.PI * 2); ctx.stroke();
      ctx.fillStyle = 'rgba(255,255,255,0.9)';
      ctx.beginPath(); ctx.arc(hx, hy, 1.4, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    }
  }

  // ---------- Export As 预览 / 批量预计大小 ----------
  function scheduleExportPreview() {
    if (state.exportPreviewTimer) clearTimeout(state.exportPreviewTimer);
    state.exportPreviewTimer = setTimeout(() => {
      state.exportPreviewTimer = null;
      refreshExportPreview();
    }, 240);
  }

  async function refreshExportPreview() {
    if (!state.file) { state.exportPreview = null; renderExportPreview(); return; }
    const o = state.output || { format: 'jpg', bits: 8, quality: 98 };
    const req = ++state.exportPreviewReq;
    try {
      const res = await apiPost('/api/export/preview', { format: o.format, bits: o.bits, quality: o.quality });
      if (req !== state.exportPreviewReq) return;
      state.exportPreview = res && res.ok ? res : { error: true };
    } catch (err) {
      if (req !== state.exportPreviewReq) return;
      state.exportPreview = { error: true, message: err.message || String(err) };
    }
    renderExportPreview();
  }

  function renderExportPreview() {
    const box = $('#export-preview-box');
    if (!box) return;
    const st = state.exportPreview;
    if (!state.file) { box.classList.add('hidden'); return; }
    if (!st) { box.classList.remove('hidden'); const note = $('#export-preview-note'); if (note) note.textContent = '正在计算预计大小…'; return; }
    box.classList.remove('hidden');
    const img = $('#export-preview-img');
    const size = $('#export-preview-size');
    const dims = $('#export-preview-dims');
    const note = $('#export-preview-note');
    if (st.error) {
      if (size) size.textContent = '—';
      if (dims) dims.textContent = '预览不可用';
      if (note) note.textContent = st.message || '无法估算导出大小';
      return;
    }
    if (img && st.preview_url && img.getAttribute('src') !== st.preview_url) img.src = st.preview_url;
    const fmtName = st.format === 'jpg' ? 'JPEG' : String(st.format || '').toUpperCase();
    const spec = st.format === 'jpg' ? `${fmtName} · Q${st.quality}` : `${fmtName} · ${st.bits}-bit`;
    if (size) size.textContent = `约 ${fmtBytes(st.estimated_bytes)}`;
    if (dims) dims.textContent = `${st.width}×${st.height} px · ${spec}`;
    if (note) note.textContent = st.method === 'uncompressed-exact' ? 'TIFF 无压缩：这是精确的文件大小（不含 ICC 少量开销）。' : '预计大小由当前预览试编码外推，实际文件随画面细节浮动。';
  }

  function scheduleBatchEstimate() {
    if (state.batchEstimateTimer) clearTimeout(state.batchEstimateTimer);
    state.batchEstimateTimer = setTimeout(() => {
      state.batchEstimateTimer = null;
      refreshBatchEstimate();
    }, 260);
  }

  async function refreshBatchEstimate() {
    const lib = state.library || [];
    if (!lib.length) { state.batchEstimate = null; renderBatchEstimate(); return; }
    const b = state.batch || { format: 'jpg', bits: 8, quality: 98 };
    const req = ++state.batchEstimateReq;
    try {
      const res = await apiPost('/api/export/estimate', { format: b.format, bits: b.bits, quality: b.quality });
      if (req !== state.batchEstimateReq) return;
      state.batchEstimate = res && res.ok ? res : { error: true };
    } catch (err) {
      if (req !== state.batchEstimateReq) return;
      state.batchEstimate = { error: true, message: err.message || String(err) };
    }
    renderBatchEstimate();
  }

  function renderBatchEstimate() {
    const box = $('#batch-preview-box');
    if (!box) return;
    const st = state.batchEstimate;
    if (!st) { box.classList.remove('hidden'); const size = $('#batch-est-size'); if (size) size.textContent = '正在估算…'; const dims = $('#batch-est-dims'); if (dims) dims.textContent = '—'; return; }
    box.classList.remove('hidden');
    const img = $('#batch-preview-img');
    const size = $('#batch-est-size');
    const dims = $('#batch-est-dims');
    const note = $('#batch-est-note');
    if (st.error) {
      if (size) size.textContent = '—';
      if (dims) dims.textContent = '估算不可用';
      if (note) note.textContent = st.message || '无法估算批量大小';
      return;
    }
    if (img && st.preview_url && img.getAttribute('src') !== st.preview_url) img.src = st.preview_url;
    const count = Math.max(1, Number(st.count) || 1);
    const fmtName = st.format === 'jpg' ? 'JPEG' : String(st.format || '').toUpperCase();
    const spec = st.format === 'jpg' ? `${fmtName} · Q${st.quality}` : `${fmtName} · ${st.bits}-bit`;
    if (size) size.textContent = `约 ${fmtBytes(st.estimated_bytes)}`;
    if (dims) dims.textContent = `${count} 张 · 平均约 ${fmtBytes(Math.round(st.estimated_bytes / count))}/张 · ${spec}`;
    if (note) note.textContent = st.note || '预计总大小按当前照片预览试编码外推到各张像素数，实际以写出文件为准。';
  }

  function updateOutputFormatUi() {
    const o = state.output;
    $$('#format-seg button').forEach((b) => b.classList.toggle('active', b.dataset.format === o.format));
    $$('#bits-seg button').forEach((b) => {
      const bits = Number(b.dataset.bits);
      b.classList.toggle('active', bits === o.bits);
      const dis = bits === 16 && o.format === 'jpg';
      b.disabled = dis;
      if (dis) b.title = 'JPEG 不支持 16-bit；请选择 TIFF 或 PNG';
      else b.removeAttribute('title');
    });
    const jq = $('#row-jpg-quality');
    if (jq) jq.classList.toggle('hidden', o.format !== 'jpg');
    const hint = $('#bits-hint');
    if (hint) {
      if (o.format === 'tif') hint.textContent = 'TIFF 支持 8 / 16-bit 无压缩 RGB（灰度模式自动按 Gray 输出）；16-bit 采用 14-bit 左移 2 位并复制高 2 位，适合归档与继续调色。';
      else if (o.format === 'jpg') {
        const chroma = o.quality >= 95 ? '使用 4:4:4 无色度抽样（接近无损，文件更大）' : (o.quality >= 90 ? '使用 4:2:2' : '使用 4:2:0');
        hint.textContent = `JPEG 固定 8-bit（sRGB ICC）· 当前 Q${o.quality} · ${chroma}；16-bit 请选择 TIFF 或 PNG。`;
      }
      else hint.textContent = 'PNG 支持 8 / 16-bit 无损压缩（每通道 16-bit 时嵌入 sRGB ICC，文件明显更大）；16-bit 采用 14-bit 左移 2 位并复制高 2 位，适合归档与继续调色。';
    }
    const ext = o.format === 'tif' ? 'tif' : o.format;
    const op = $('#out-path');
    if (op) op.placeholder = `留空 → out/<文件名>_developed.${ext}（也可填文件夹或完整路径）`;
    const q = $('#out-quality');
    if (q) { q.value = String(o.quality); updateSliderFill(q); }
    const qv = $('#out-quality-val');
    if (qv) qv.textContent = String(o.quality);
    const lbl = $('#btn-export-panel-label');
    if (lbl) {
      const extU = o.format === 'tif' ? 'TIFF' : o.format.toUpperCase();
      const spec = o.format === 'jpg'
        ? `JPEG · Q${o.quality}${o.quality >= 95 ? ' · 4:4:4' : ''}`
        : `${extU} · ${o.bits}-bit`;
      lbl.textContent = `导出当前照片（${spec}）`;
    }
    scheduleExportPreview();
  }

  function setExportFormat(fmt) {
    state.output.format = fmt;
    if (fmt === 'jpg' && state.output.bits === 16) state.output.bits = 8;
    updateOutputFormatUi();
  }

  // ======================================================================
  // 打开弹窗列表 / 关于
  // ======================================================================
  function renderOpenModalLists() {
    const exRoot = $('#open-examples');
    const rcRoot = $('#open-recent');
    if (!exRoot || !rcRoot) return;
    exRoot.innerHTML = '';
    const ex = state.examples || [];
    if (!ex.length) exRoot.innerHTML = '<div class="empty-list">examples/ 下暂无 .fff</div>';
    else ex.forEach((e) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'file-item';
      b.innerHTML = `<span class="fi-name">${escapeHtml(e.name)}</span><span class="fi-sub">${fmtBytes(e.size)}</span>`;
      b.title = e.path;
      b.addEventListener('click', () => { $('#open-path-input').value = e.path; openFromPath(e.path); });
      exRoot.appendChild(b);
    });
    rcRoot.innerHTML = '';
    const rc = state.recent || [];
    if (!rc.length) rcRoot.innerHTML = '<div class="empty-list">暂无记录</div>';
    else rc.forEach((r) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'file-item';
      b.innerHTML = `<span class="fi-name">${escapeHtml(r.name)}</span><span class="fi-sub">${r.width ? `${r.width}×${r.height}` : fmtBytes(r.size || 0)}</span>`;
      b.title = r.path;
      b.addEventListener('click', () => { $('#open-path-input').value = r.path; openFromPath(r.path); });
      rcRoot.appendChild(b);
    });
  }

  function renderAbout() {
    const st = state.server || {};
    const app = st.app || {};
    const ver = $('#about-version');
    if (ver && app.version) ver.textContent = 'v' + app.version;
    const fw = state.firmware || {};
    const sm = fw.summary || {};
    const lines = [];
    lines.push(`软件：${app.software || 'FlexColor Reborn'} · Python ${app.python || '?'} · ${app.platform || ''}`);
    lines.push(`项目根：${st.project_root || '—'}`);
    lines.push(`输出目录：${st.out_dir || '—'}`);
    if (fw.roles_ready_848) lines.push(`848 固件：OSCode ${sm.os_revision} / P3Main v${sm.main_fpga_version} / P3CCD v${sm.ccd_fpga_version} — 四件套校验通过（${fw.dir}）`);
    else if (fw.dir) lines.push(`848 固件：校验未通过 — ${(fw.issues || []).slice(0, 2).join('；') || '未知问题'}（${fw.dir}）`);
    else lines.push('848 固件：未找到已解包目录（设置环境变量 FCR_FIRMWARE_DIR 或把 oscode.bin / p3main.bit / p3ccd.bit 放入 firmware/848/）');
    lines.push(`当前文件：${state.file ? state.file.name + ' · ' + state.file.path : '未打开'}`);
    const facts = $('#about-facts');
    if (facts) facts.innerHTML = lines.map((line) => `<div class="fact">${escapeHtml(line)}</div>`).join('');
  }

  // ======================================================================
  // 模拟扫描
  // ======================================================================
  function scanFrame() {
    return state.frames.find((f) => f.key === state.scan.frameKey) || state.frames[0] || null;
  }

  function updateScanEstimate() {
    const el = $('#scan-estimate');
    const frame = scanFrame();
    if (!el || !frame) return;
    const dpi = state.scan.dpi;
    let w = Math.max(16, Math.round(frame.width_cm / 2.54 * dpi));
    let h = Math.max(16, Math.round(frame.height_cm / 2.54 * dpi));
    let take = 1;
    for (const t of [4, 3, 2, 1]) { if (Math.floor(7992 / t) >= w) { take = t; break; } }
    let scale = 1;
    if (w > 7992) { scale = 7992 / w; w = 7992; h = Math.max(16, Math.round(h * scale)); }
    if (w * h > 12000000) { scale = Math.sqrt(12000000 / (w * h)); w = Math.round(w * scale); h = Math.round(h * scale); }
    const raw = w * h * 6;
    const est = raw + Math.round(raw * 0.02) + 700000;
    el.innerHTML = `
      <div class="est-row"><span>像素尺寸</span><b>${w} × ${h}</b></div>
      <div class="est-row"><span>取数 take</span><b>${take} · ${Math.floor(7992 / take)} px 宽</b></div>
      <div class="est-row"><span>3F 预计体积</span><b>${fmtBytes(est)}</b></div>`;
  }

  function renderScanModal() {
    const sel = $('#scan-frame');
    if (sel && state.frames.length) {
      sel.innerHTML = state.frames.map((f) => `<option value="${escapeHtml(f.key)}" title="${escapeHtml(f.holder_name)}">${escapeHtml(f.name)}（0x${Number(f.code).toString(16).padStart(4, '0')} · ${f.width_cm}×${f.height_cm} cm）</option>`).join('');
      if (!state.frames.some((f) => f.key === state.scan.frameKey)) state.scan.frameKey = state.frames[0].key;
      sel.value = state.scan.frameKey;
    }
    $$('#scan-dpi-seg button').forEach((b) => b.classList.toggle('active', Number(b.dataset.dpi) === state.scan.dpi));
    $$('#scan-scene-seg button').forEach((b) => b.classList.toggle('active', b.dataset.scene === state.scan.scene));
    updateScanEstimate();

    // 固件状态
    const fwEl = $('#scan-fw-note');
    if (fwEl) {
      const fw = state.firmware || {};
      const sm = fw.summary || {};
      fwEl.classList.remove('ok', 'warn');
      if (fw.roles_ready_848) {
        fwEl.classList.add('ok');
        fwEl.textContent = `固件：OSCode ${sm.os_revision} · P3Main v${sm.main_fpga_version} · P3CCD v${sm.ccd_fpga_version}（848 四件套校验通过）`;
      } else if (fw.dir) {
        fwEl.classList.add('warn');
        fwEl.textContent = `固件：目录校验未通过（${(fw.issues || []).slice(0, 1).join('') || '未知'}）；模拟继续但不声称匹配。`;
      } else {
        fwEl.classList.add('warn');
        fwEl.textContent = '固件：未找到已解包的 848 固件目录，跳过版本比对（模拟继续）。';
      }
    }

    // 恢复按钮状态与终端
    const startBtn = $('#scan-start');
    const cancelBtn = $('#scan-cancel');
    const running = $('#scan-running-line');
    if (!state.scan.running) {
      if (running) running.remove();
      if (startBtn) { startBtn.disabled = false; startBtn.textContent = state.scanLog && state.scanLog.length ? '再次扫描' : '开始扫描'; }
      if (cancelBtn) cancelBtn.disabled = false;
    }
    if (!state.scan.playing) {
      const log = $('#scan-log');
      if (log) {
        log.innerHTML = '<div class="log-welcome">FlexColor Reborn 模拟扫描仪就绪。选择画幅与分辨率后点击“开始扫描”。</div>';
        if (Array.isArray(state.scanLog) && state.scanLog.length) {
          state.scanLog.forEach((entry) => appendLogLine(entry, false));
        }
      }
    }
  }

  function appendLogLine(e, animate = true) {
    const log = $('#scan-log');
    if (!log) return;
    const div = document.createElement('div');
    let cls = 'log-line';
    if (e.status === 'warn') cls += ' warn';
    else if (e.status === 'err' || e.status === 'error') cls += ' err';
    div.className = cls;
    if (!animate) div.style.animation = 'none';
    const no = typeof e.no === 'number' ? String(e.no).padStart(2, '0') : (e.no || '·');
    const ms = (e.ms !== undefined && e.ms !== null) ? `<span class="log-ms">${escapeHtml(e.ms)} ms</span>` : '';
    div.innerHTML = `<div class="log-head"><span class="log-no">${escapeHtml(no)}</span><span class="log-title">${escapeHtml(e.title || '')}</span>${ms}</div><div class="log-detail">${escapeHtml(e.detail || '')}</div>`;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
  }

  function cancelScanPlayback() {
    (state.scan.timers || []).forEach((t) => clearTimeout(t));
    state.scan.timers = [];
    state.scan.playing = false;
  }

  function playScanLog(scan) {
    cancelScanPlayback();
    const log = $('#scan-log');
    if (!log) return;
    log.innerHTML = '';
    if (!scan || !Array.isArray(scan.log) || !scan.log.length) return;
    state.scan.playing = true;
    scan.log.forEach((entry, idx) => {
      const t = setTimeout(() => {
        appendLogLine(entry, true);
        if (idx === scan.log.length - 1) {
          const fin = document.createElement('div');
          fin.className = 'log-line log-final';
          const fwOk = scan.firmware && scan.firmware.ok;
          fin.innerHTML = `<div class="log-head"><span class="log-no">✓</span><span class="log-title">扫描完成 · 3F 已写出并载入工作台</span><span class="log-ms">${escapeHtml(scan.duration_ms)} ms</span></div><div class="log-detail">${escapeHtml(scan.path)} · ${fmtBytes(scan.size)} · ${scan.width}×${scan.height} px · take ${scan.take} · 固件${fwOk ? '校验通过' : '未校验'}</div>`;
          log.appendChild(fin);
          log.scrollTop = log.scrollHeight;
          state.scan.playing = false;
        }
      }, 140 + idx * 150);
      state.scan.timers.push(t);
    });
  }

  async function startScan() {
    if (state.scan.running) return;
    const frame = scanFrame();
    if (!frame) { toast('没有可用画幅', 'warn'); return; }
    // 扫描完成会载入新照片为 active；先结算当前照片的防抖参数，避免发到错误条目上。
    if (!(await settlePendingCrop())) { toast('裁剪参数尚未应用完成，请稍候重试', 'warn', 2400); return; }
    await flushDevelopNow();
    cancelScanPlayback();
    const log = $('#scan-log');
    log.innerHTML = '';
    appendLogLine({ no: '▶', title: '开始模拟扫描', detail: `Flextight 848 · 画幅 ${frame.name}（0x${Number(frame.code).toString(16).padStart(4, '0')} sub ${frame.sub}）· ${state.scan.dpi} dpi · 场景 ${state.scan.scene}`, status: 'ok' }, false);

    const running = document.createElement('div');
    running.className = 'log-line log-running';
    running.id = 'scan-running-line';
    running.innerHTML = '<div class="log-head"><span class="log-no">…</span><span class="log-title">正在执行 848 流程</span></div><div class="log-detail">INQUIRY / 固件校验 / 片夹光学码 / SET WINDOW / 白暗校准 / READ(10) / 写出 3F<span class="cursor"></span></div>';
    log.appendChild(running);
    log.scrollTop = log.scrollHeight;

    state.scan.running = true;
    const startBtn = $('#scan-start');
    const cancelBtn = $('#scan-cancel');
    startBtn.disabled = true;
    startBtn.textContent = '扫描中…';
    cancelBtn.disabled = true;
    setStatus('正在模拟扫描…', 'busy');

    try {
      const resp = await apiPost('/api/scan/simulate', {
        frame_code: frame.code, subframe: frame.sub, dpi: state.scan.dpi, scene: state.scan.scene,
      });
      state.scan.running = false;
      const rl = $('#scan-running-line');
      if (rl) rl.remove();
      state.scanLog = resp.scan && resp.scan.log ? resp.scan.log : state.scanLog;
      applyServerState(resp, { sync: true, keepStatus: true });
      playScanLog(resp.scan);
      toast(`模拟扫描完成：${resp.scan.name}`, 'ok', 3200);
      setStatus('就绪', 'idle');
      startBtn.disabled = false;
      startBtn.textContent = '再次扫描';
      cancelBtn.disabled = false;
    } catch (err) {
      state.scan.running = false;
      const rl = $('#scan-running-line');
      if (rl) rl.remove();
      appendLogLine({ no: '✕', title: '模拟扫描失败', detail: err.message || String(err), status: 'err' }, false);
      toast(err.message || '模拟扫描失败', 'error', 4500);
      flashError('扫描失败');
      startBtn.disabled = false;
      startBtn.textContent = '开始扫描';
      cancelBtn.disabled = false;
    }
  }

  // ======================================================================
  // 界面控制：标签 / 菜单 / 8-bit 直方图数值 / 最近文件
  // ======================================================================
  function switchTab(tab) {
    const valid = ['tone', 'curves', 'color', 'hsl', 'density', 'detail', 'fx', 'repair', 'history', 'crop', 'output'];
    if (!valid.includes(tab)) return;
    state.activeTab = tab;
    $$('.tabs .tab').forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
    $$('.panel-tab').forEach((p) => p.classList.toggle('active', p.dataset.panel === tab));
    $$('.corr-btn').forEach((b) => b.classList.toggle('active', b.dataset.gotoTab === tab));
    if (tab === 'curves') requestAnimationFrame(() => drawCurves());
    if (tab === 'tone') requestAnimationFrame(() => drawHistogram());
    if (tab === 'density') requestAnimationFrame(() => { syncDensityControls(); drawDensityWaveform(); drawDensityCurves(); });
    if (tab === 'output') updateOutputFormatUi();
    if (tab === 'history') renderHistoryPanel();
    if (tab === 'repair') renderRepairPanel();
    if (tab === 'crop') renderCropPanel();
    if (tab === 'hsl' || tab === 'fx') renderFxPanel();
    onTabChanged(tab);
    requestAnimationFrame(() => drawEditOverlay());
  }

  function closeMenus() {
    $$('.menu-btn.open').forEach((b) => b.classList.remove('open'));
    $$('.menu-drop').forEach((d) => d.classList.add('hidden'));
  }

  function openMenu(name) {
    closeMenus();
    const btn = $(`.menu-btn[data-menu="${name}"]`);
    const drop = $(`.menu-drop[data-menu-panel="${name}"]`);
    if (btn && drop) {
      btn.classList.add('open');
      drop.classList.remove('hidden');
    }
  }

  function setModeValue(v) {
    const c = curCorr();
    if (!c) { toast('请先打开 3F 或 16-bit TIFF 文件', 'warn', 1800); return; }
    if (![0, 2, 3].includes(v)) return;
    c.Mode = v;
    syncControls();
    scheduleDevelop(40);
    toast(`模式：${({ 0: '红绿蓝', 2: '灰度', 3: '线稿黑白' })[v]}`, 'info', 1800);
  }

  function navigateRecent(dir) {
    const recent = state.recent || [];
    if (!recent.length) return;
    const ix = state.file ? recent.findIndex((r) => r.path === state.file.path) : -1;
    const next = ix < 0 ? (dir > 0 ? 0 : recent.length - 1) : ix + dir;
    if (next < 0 || next >= recent.length) {
      toast('没有更多最近文件', 'info', 1600);
      return;
    }
    openFromPath(recent[next].path);
  }

  function toggleGrid() {
    state.grid = !state.grid;
    const wrap = $('#canvas-wrap');
    if (wrap) wrap.classList.toggle('crop-off', !state.grid);
    const btn = $('#btn-grid');
    if (btn) btn.classList.toggle('active', state.grid);
  }

  function applyLevelInput(inp) {
    const c = curCorr();
    if (!c) return;
    const ch = Number(inp.dataset.ch) || 0;
    const level = inp.dataset.level;
    let v = parseInt(inp.value, 10);
    if (!Number.isFinite(v)) { syncControls(); return; }
    if (level === 'gray') {
      v = clamp(v, 1, 254);
      const g = arr4(c.Gray, 128);
      if (ch === 0) c.Gray = [v, v, v, v];
      else { g[ch] = v; c.Gray = g; }
    } else {
      v = clamp(v, 0, 255);
      const s = arr4(c.Shadow, 960), h = arr4(c.Highlight, 14400);
      if (level === 'shadow') {
        const v14 = v * 64;
        if (ch === 0) {
          const lim = Math.max(0, Math.max(...h.slice(1)) - 64);
          const vv = Math.min(v14, lim);
          c.Shadow = [vv, vv, vv, vv];
        } else {
          s[ch] = Math.min(v14, Math.max(0, h[ch] - 64));
          c.Shadow = s;
        }
      } else if (level === 'highlight') {
        const v14 = Math.min(v * 64, 16383);
        if (ch === 0) {
          const vv = Math.min(16383, Math.max(v14, Math.max(...s.slice(1)) + 64));
          c.Highlight = [vv, vv, vv, vv];
        } else {
          h[ch] = Math.min(16383, Math.max(v14, s[ch] + 64));
          c.Highlight = h;
        }
      }
    }
    inp.blur();
    syncControls();
    scheduleDevelop(50);
  }

  async function runFirmwareScan() {
    try {
      setStatus('正在校验 848 固件…', 'busy');
      const rep = await apiPost('/api/firmware/scan', {});
      state.firmware = rep;
      const ok = !!rep.ok || !!rep.roles_ready_848;
      const sm = rep.summary || {};
      if (ok) toast(`848 固件校验通过：OSCode ${sm.os_revision} · P3Main v${sm.main_fpga_version} · P3CCD v${sm.ccd_fpga_version}`, 'ok', 3800);
      else toast(`848 固件校验未通过：${(rep.issues || [])[0] || '未找到固件目录'}`, 'warn', 4200);
      setStatus('就绪', 'idle');
    } catch (err) {
      toast('固件校验失败：' + (err.message || err), 'error', 4200);
      flashError('固件校验失败');
    }
  }

  async function runHardwareProbe() {
    try {
      setStatus('正在探测扫描仪硬件…', 'busy');
      const rep = await apiPost('/api/hardware/probe', {});
      const msg = rep.ok
        ? (rep.scanners && rep.scanners.length ? `发现 ${rep.scanners.length} 台扫描仪` : (rep.message || '未发现扫描仪'))
        : (rep.message || '未检测到可用扫描仪');
      toast(`硬件探测：${msg}`, rep.ok && rep.scanners && rep.scanners.length ? 'ok' : 'warn', 4200);
      setStatus('就绪', 'idle');
    } catch (err) {
      toast('硬件探测失败：' + (err.message || err), 'error', 4200);
      flashError('硬件探测失败');
    }
  }

  async function runCommand(cmd) {
    if (!cmd) return;
    if (cmd === 'open') return openModal('modal-open');
    if (cmd === 'import-folder') return pickAndImportFolder();
    if (cmd === 'batch-export') return openBatchExportModal();
    if (cmd === 'batch-auto') return runBatchAuto();
    if (cmd === 'scan') return openModal('modal-scan');
    if (cmd === 'about') return openModal('modal-about');
    if (cmd === 'density-help') return openModal('modal-density-help');
    if (cmd === 'theme-light' || cmd === 'theme-dark' || cmd === 'theme-auto') {
      return setThemeMode(cmd.slice(6), { toast: true });
    }
    if (cmd.startsWith('tab-')) return switchTab(cmd.slice(4));
    if (cmd.startsWith('film-')) return applyPreset(cmd.slice(5));
    if (cmd.startsWith('mode-')) return setModeValue(Number(cmd.slice(5)));
    if (cmd === 'zoom-fit') return setZoom('fit');
    if (cmd === 'zoom-actual') return setZoom('actual', 1);
    if (cmd === 'zoom-in') return zoomBy(1.25);
    if (cmd === 'zoom-out') return zoomBy(0.8);
    if (cmd === 'grid-toggle') return toggleGrid();
    if (cmd === 'split') { if (state.file) setCompareMode(state.compareMode === 'split' ? 'developed' : 'split'); return; }
    if (cmd === 'before') { if (state.file) setCompareMode(state.compareMode === 'original' ? 'developed' : 'original'); return; }
    if (cmd === 'fw-scan') return runFirmwareScan();
    if (cmd === 'hw-probe') return runHardwareProbe();
    if (!state.file) { toast('请先导入并选择一张照片（3F 或 16-bit TIFF）', 'warn', 2200); return; }
    if (cmd === 'save3f') return runSave3f();
    if (cmd === 'export') return runExport();
    if (cmd === 'reset') return runReset();
    if (cmd === 'autolevels') return runAutoLevels();
    if (cmd === 'neutral-reset') {
      const c = curCorr();
      if (c) { c.NeutralPoint = [8192, 8192, 8192]; syncControls(); scheduleDevelop(30); }
    }
  }

  // ======================================================================
  // 事件绑定
  // ======================================================================
  function bindStaticEvents() {
    // 菜单栏
    $$('.menu-btn').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (btn.classList.contains('open')) closeMenus();
        else openMenu(btn.dataset.menu);
      });
      btn.addEventListener('mouseenter', () => {
        if ($('.menu-btn.open')) openMenu(btn.dataset.menu);
      });
    });
    $$('.menu-item').forEach((it) => it.addEventListener('click', (e) => {
      e.stopPropagation();
      if (it.disabled) return;
      closeMenus();
      runCommand(it.dataset.cmd);
    }));
    document.addEventListener('click', () => closeMenus());

    // 顶部、命令栏、空状态与图库
    $('#btn-theme-cycle')?.addEventListener('click', (e) => {
      e.stopPropagation();
      closeMenus();
      cycleThemeMode();
    });
    $('#btn-open')?.addEventListener('click', () => openModal('modal-open'));
    $('#btn-import')?.addEventListener('click', pickAndImportFiles);
    $('#empty-open')?.addEventListener('click', pickAndImportFiles);
    $('#btn-import-folder')?.addEventListener('click', pickAndImportFolder);
    $('#btn-import-more')?.addEventListener('click', () => openModal('modal-open'));
    $('#fs-import-more')?.addEventListener('click', () => openModal('modal-open'));
    $('#btn-prev-photo')?.addEventListener('click', () => navigateLibrary(-1));
    $('#btn-next-photo')?.addEventListener('click', () => navigateLibrary(1));
    $('#btn-batch-auto')?.addEventListener('click', runBatchAuto);
    $('#btn-batch-export')?.addEventListener('click', openBatchExportModal);
    $('#fs-batch-export')?.addEventListener('click', openBatchExportModal);
    $('#btn-open-batch-export')?.addEventListener('click', openBatchExportModal);
    $('#fs-clear')?.addEventListener('click', clearLibrary);
    $('#btn-export-top')?.addEventListener('click', runExport);
    $('#out-browse-btn')?.addEventListener('click', pickOutDir);
    // 批量导出对话框
    $$('#batch-format-seg button').forEach((b) => b.addEventListener('click', () => {
      state.batch.format = b.dataset.format;
      if (state.batch.format === 'jpg' && state.batch.bits === 16) state.batch.bits = 8;
      updateBatchFormatUi();
    }));
    $$('#batch-bits-seg button').forEach((b) => b.addEventListener('click', () => {
      if (b.disabled) return;
      state.batch.bits = Number(b.dataset.bits);
      updateBatchFormatUi();
    }));
    const bq = $('#batch-quality');
    if (bq) bq.addEventListener('input', () => {
      state.batch.quality = parseInt(bq.value, 10) || 98;
      updateBatchFormatUi();
    });
    $('#batch-browse-dir')?.addEventListener('click', pickBatchDir);
    $('#batch-start-export')?.addEventListener('click', runBatchExport);
    $('#batch-open-dir')?.addEventListener('click', (e) => revealPath(e.currentTarget.dataset.path || null));
    $('#confirm-ok')?.addEventListener('click', () => resolveConfirm(true));
    $('#confirm-cancel')?.addEventListener('click', () => resolveConfirm(false));
    document.addEventListener('click', (e) => {
      const rv = e.target.closest('[data-reveal]');
      if (rv) revealPath(rv.dataset.reveal || null);
    });

    $('#btn-scan')?.addEventListener('click', () => openModal('modal-scan'));
    $('#empty-scan')?.addEventListener('click', () => openModal('modal-scan'));
    $('#btn-about')?.addEventListener('click', () => openModal('modal-about'));

    // 界面语言切换：保存到服务端并重绘画布上的语言相关文案
    document.addEventListener('fcr-languagechange', (ev) => {
      const d = ev.detail || {};
      if (!d.silent && d.source !== 'server') {
        apiPost('/api/language', { language: d.lang }).catch((err) => {
          toast('界面语言未能保存到设置：' + (err.message || err), 'warn', 4200);
        });
      }
      try {
        if (state.file) { drawHistogram(); drawCurves(); }
        drawDensityWaveform();
        drawDensityCurves();
        updateStageInfo();
        updateStatusRight();
        syncAiDustUi();
      } catch (e) { /* 初始化前尚无画布数据 */ }
    });
    $('#btn-save3f')?.addEventListener('click', runSave3f);
    $('#btn-save3f-panel')?.addEventListener('click', runSave3f);
    $('#btn-export')?.addEventListener('click', runExport);
    $('#btn-export-panel')?.addEventListener('click', runExport);

    // 模态框关闭
    $$('[data-close]').forEach((b) => b.addEventListener('click', () => closeModal(b.dataset.close)));
    $$('.modal-backdrop').forEach((m) => {
      m.addEventListener('mousedown', (e) => {
        if (e.target === m) {
          if (m.id === 'modal-scan' && state.scan.running) return;
          if (m.id === 'modal-batch-export' && state.batch.running) return;
          closeModal(m.id);
        }
      });
    });
    document.addEventListener('keydown', (e) => {
      const ctxMenu = $('#ctx-menu');
      if (ctxMenu && !ctxMenu.classList.contains('hidden')) {
        if (e.key === 'Escape') { e.preventDefault(); closeContextMenu(); return; }
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Home' || e.key === 'End') {
          const btns = $$('#ctx-menu button:not(:disabled)');
          if (btns.length) {
            e.preventDefault();
            let idx = btns.indexOf(document.activeElement);
            if (e.key === 'Home') idx = 0;
            else if (e.key === 'End') idx = btns.length - 1;
            else if (e.key === 'ArrowDown') idx = (idx + 1) % btns.length;
            else idx = idx <= 0 ? btns.length - 1 : idx - 1;
            try { btns[idx].focus({ preventScroll: true }); } catch (err) { btns[idx].focus(); }
          }
          return;
        }
      }
      if (e.key === 'Escape') {
        closeContextMenu();
        closeMenus();
        if (state.zoomDrag) { e.preventDefault(); cancelZoomDrag(); return; }
        if (state.panDrag) { e.preventDefault(); endPanDrag(); return; }
        if (state.grayDrag && state.grayDrag.active) { e.preventDefault(); cancelGrayDrag(); return; }
        if (state.densityPicker) { cancelDensityPicker(); return; }
        const editModalOpen = $$('.modal-backdrop').some((m) => !m.classList.contains('hidden'));
        if (!editModalOpen) {
          if (state.targetDrag || state.targetMode) {
            e.preventDefault();
            if (state.targetDrag) endTargetDrag();
            if (state.targetMode) setTargetMode(null);
            return;
          }
          if (state.retouchDrag) { e.preventDefault(); cancelRetouchDrag(); return; }
          if (state.cropDrag) { e.preventDefault(); cancelCropDrag(); return; }
          if (state.tool) { e.preventDefault(); setTool(null); return; }
        }
        $$('.modal-backdrop').forEach((m) => {
          if (!m.classList.contains('hidden')) {
            if (m.id === 'modal-scan' && state.scan.running) return;
            if (m.id === 'modal-batch-export' && state.batch.running) return;
            closeModal(m.id);
          }
        });
        return;
      }
      const tag = (e.target && e.target.tagName) || '';
      const typing = tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA';
      const modalOpen = $$('.modal-backdrop').some((m) => !m.classList.contains('hidden'));
      if (!modalOpen && !typing && (e.code === 'Space' || e.key === ' ') && tag !== 'BUTTON' && tag !== 'A') {
        e.preventDefault();
        if (!state.spacePan) {
          state.spacePan = true;
          document.body.classList.add('pan-ready');
        }
        return;
      }
      if (!modalOpen && !typing && !e.ctrlKey && !e.altKey && !e.metaKey) {
        if (e.code === 'Backslash' || e.key === '\\') {
          if (state.file) {
            e.preventDefault();
            if (!e.repeat) beginCompareHold();
          }
          return;
        }
        if (e.key === 'ArrowLeft') { e.preventDefault(); navigateLibrary(-1); return; }
        if (e.key === 'ArrowRight') { e.preventDefault(); navigateLibrary(1); return; }
        const active = state.file && state.activeId ? (state.library || []).find((x) => x.id === state.activeId) : null;
        if (active) {
          const k = e.key.toLowerCase();
          if (k === 'p') { e.preventDefault(); markLibraryItem(active.id, { flag: active.flag === 'pick' ? '' : 'pick' }); return; }
          if (k === 'x') { e.preventDefault(); markLibraryItem(active.id, { flag: active.flag === 'reject' ? '' : 'reject' }); return; }
          if (k === 'u') { e.preventDefault(); if (active.flag) markLibraryItem(active.id, { flag: '' }); return; }
          if (/^[0-5]$/.test(e.key)) { e.preventDefault(); markLibraryItem(active.id, { rating: Number(e.key) }); return; }
          if (/^[6-9]$/.test(e.key)) {
            e.preventDefault();
            const color = { '6': 'red', '7': 'yellow', '8': 'green', '9': 'blue' }[e.key];
            markLibraryItem(active.id, { color_label: color });
            return;
          }
        }
      }
      if (!modalOpen && !typing && ((IS_MAC && e.metaKey && !e.ctrlKey && !e.altKey) || (!IS_MAC && e.ctrlKey && !e.altKey && !e.metaKey))) {
        const k = e.key.toLowerCase();
        if (k === 'o') { e.preventDefault(); openModal('modal-open'); }
        else if (k === 's' && state.file) { e.preventDefault(); runSave3f(); }
        else if (k === 'e' && state.file) { e.preventDefault(); runExport(); }
        else if (k === 'z' && !e.shiftKey && state.file) { e.preventDefault(); historyUndo(); }
        else if ((k === 'y' || (k === 'z' && e.shiftKey)) && state.file) { e.preventDefault(); historyRedo(); }
      }
    });
    document.addEventListener('keyup', (e) => {
      if (e.code === 'Backslash' || e.key === '\\') endCompareHold();
      if (e.code === 'Space' || e.key === ' ') {
        if (state.spacePan) {
          state.spacePan = false;
          document.body.classList.remove('pan-ready');
          if (!state.panDrag) document.body.classList.remove('canvas-panning');
        }
      }
    });

    // 导入路径 / 浏览 / 文件夹 / 上传
    const openGo = () => openFromPath($('#open-path-input').value);
    $('#open-path-go').addEventListener('click', openGo);
    $('#open-path-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') openGo(); });
    $('#open-browse-btn')?.addEventListener('click', pickAndImportFiles);
    $('#open-folder-btn')?.addEventListener('click', pickAndImportFolder);
    $('#open-upload-input')?.addEventListener('change', (e) => {
      const files = Array.from(e.target.files || []);
      e.target.value = '';
      if (files.length) uploadFiles(files);
    });

    // 全局拖放导入：拖入 .fff / .3f / .tif 到窗口任意位置
    let dragDepth = 0;
    const dropOverlay = $('#drop-overlay');
    const isFileDrag = (e) => {
      const dt = e.dataTransfer;
      if (!dt) return false;
      if (dt.types) {
        for (let i = 0; i < dt.types.length; i++) if (dt.types[i] === 'Files') return true;
      }
      return false;
    };
    const showDrop = (on) => dropOverlay?.classList.toggle('hidden', !on);
    window.addEventListener('dragenter', (e) => {
      if (!isFileDrag(e)) return;
      e.preventDefault();
      dragDepth += 1;
      showDrop(true);
    });
    window.addEventListener('dragover', (e) => {
      if (!isFileDrag(e)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
      showDrop(true);
    });
    window.addEventListener('dragleave', (e) => {
      if (!isFileDrag(e)) return;
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) showDrop(false);
    });
    window.addEventListener('drop', async (e) => {
      if (!isFileDrag(e)) return;
      e.preventDefault();
      dragDepth = 0;
      showDrop(false);
      const dt = e.dataTransfer;
      if (!dt) return;
      const files = await collectDroppedFiles(dt);
      if (!files.length) {
        toast('拖入的内容里没有可导入的 .fff / .3f / .tif / .tiff 照片', 'warn', 4200);
        return;
      }
      uploadFiles(files);
    });

    // 右栏标签 & 左栏校正快捷按钮
    $$('.tabs .tab').forEach((btn) => btn.addEventListener('click', () => switchTab(btn.dataset.tab)));
    $$('.corr-btn').forEach((btn) => btn.addEventListener('click', () => switchTab(btn.dataset.gotoTab)));
    $('#corr-auto').addEventListener('click', runAutoLevels);
    $('#corr-reset').addEventListener('click', runReset);

    // 修复 / 裁剪 / 史册 / 同卷 面板事件（4.8.9.1.9+）
    $$('#repair-mode-seg button').forEach((b) => b.addEventListener('click', () => {
      if (!state.file) return;
      state.healMode = b.dataset.repairMode === 'clone' ? 'clone' : 'heal';
      setTool(state.healMode);
    }));
    const repairRad = $('#repair-radius');
    if (repairRad) repairRad.addEventListener('input', () => {
      state.brushRadius = clamp(parseFloat(repairRad.value) || 0.01, 0.002, 0.04);
      renderRepairPanel();
      drawEditOverlay();
    });
    $('#repair-enabled')?.addEventListener('change', (e) => repairToggle(e.target.checked));
    $('#repair-undo-stroke')?.addEventListener('click', () => repairClear('last'));
    $('#repair-clear')?.addEventListener('click', () => {
      const c = Number(((state.flexEdit || {}).heal || {}).count) || 0;
      if (c > 0) repairClear('all');
    });
    $('#history-undo')?.addEventListener('click', historyUndo);
    $('#history-redo')?.addEventListener('click', historyRedo);
    $('#history-list')?.addEventListener('click', (e) => {
      const b = e.target.closest('[data-history-index]');
      if (b) historyJump(Number(b.dataset.historyIndex));
    });
    $('#snapshot-save')?.addEventListener('click', saveSnapshotNow);
    $('#snapshot-name')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); saveSnapshotNow(); } });
    $('#snapshot-list')?.addEventListener('click', (e) => {
      const b = e.target.closest('[data-snap-act]');
      if (!b) return;
      const row = b.closest('[data-snap-id]');
      if (!row) return;
      if (b.dataset.snapAct === 'apply') applySnapshotNow(row.dataset.snapId);
      else deleteSnapshotNow(row.dataset.snapId);
    });
    $('#roll-save')?.addEventListener('click', saveRollPresetNow);
    $('#roll-name')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); saveRollPresetNow(); } });
    $('#roll-list')?.addEventListener('click', (e) => {
      const b = e.target.closest('[data-roll-act]');
      if (!b) return;
      const row = b.closest('[data-roll-id]');
      if (!row) return;
      const act = b.dataset.rollAct;
      if (act === 'delete') deleteRollPresetNow(row.dataset.rollId);
      else applyRollPresetNow(row.dataset.rollId, act);
    });
    $('#crop-tool-toggle')?.addEventListener('click', () => setTool(state.tool === 'crop' ? null : 'crop'));
    $('#crop-reset')?.addEventListener('click', cropReset);
    $('#crop-auto')?.addEventListener('click', async () => {
      if (!state.file || state.editBusy || state.actionBusy) return;
      setStatus('检测黑边 / 画幅边缘…', 'busy');
      await runEditAction(() => apiPost('/api/crop/auto', {}), '自动裁黑边失败');
      setStatus('就绪', 'idle');
    });

    // HSL 颜色混合器 / 黑白胶片 / 特效 / 智能除尘 / 目标调整
    $$('#hsl-bands .hsl-band').forEach((b) => b.addEventListener('click', () => setHslBand(b.dataset.hslBand)));
    $$('#hsl-target-metric button').forEach((b) => b.addEventListener('click', () => {
      state.targetMetric = b.dataset.hslMetric || 's';
      syncFxControls();
    }));
    $('#btn-hsl-target')?.addEventListener('click', () => setTargetMode('hsl'));
    $('#btn-curve-target')?.addEventListener('click', () => setTargetMode('curve'));
    $('#btn-hsl-reset')?.addEventListener('click', resetHslNow);
    $$('#mono-filter-seg button').forEach((b) => b.addEventListener('click', () => {
      if (!state.file) return;
      const flt = b.dataset.monoFilter || 'none';
      fxSetPath('mono.filter', flt);
      if (flt !== 'none') fxSetPath('mono.enabled', true);
      syncFxControls();
      scheduleDevelop(0, '黑白胶片滤镜');
    }));
    $$('input[data-fx-bind]').forEach((inp) => {
      inp.addEventListener('input', () => commitFxSlider(inp, false));
      inp.addEventListener('change', () => commitFxSlider(inp, true));
    });
    $$('[data-fx-toggle]').forEach((cb) => cb.addEventListener('change', () => {
      if (!state.file) return;
      const path = cb.dataset.fxToggle;
      fxSetPath(path, !!cb.checked);
      syncFxControls();
      const label = path.startsWith('mono.') ? '黑白胶片开关' : (path.startsWith('grain.') ? '胶片颗粒开关' : '暗角开关');
      scheduleDevelop(0, label);
    }));
    function stopAiPolling() {
      if (state.aiPollTimer) {
        clearInterval(state.aiPollTimer);
        state.aiPollTimer = null;
      }
    }

    async function pollAiStatusOnce() {
      try {
        const info = await apiGet('/api/dust/ai/status');
        if (info && typeof info === 'object') {
          state.aiDust = info;
          state.aiJob = info.job || null;
          syncAiDustUi();
          const job = info.job || {};
          if (state.aiPollTimer && !job.running && !state.aiBusy) stopAiPolling();
        }
      } catch (e) { /* 轮询失败不打断当前操作 */ }
    }

    function startAiPolling() {
      stopAiPolling();
      state.aiPollTimer = setInterval(() => { pollAiStatusOnce(); }, 450);
    }

    async function runAiComponentAction(endpoint, payload, startMsg, failMsg) {
      if (!state.file || state.aiBusy || state.editBusy || state.actionBusy) return;
      try {
        if (state.cropPending || state.cropResetPending || state.cropBusy) await settlePendingCrop();
        await flushDevelopNow();
      } catch (e) { /* 继续组件操作，组件安装/更新不依赖当前显影结果 */ }
      state.aiBusy = true;
      state.actionBusy = true;
      syncAiDustUi();
      renderEditPanels();
      setStatus(startMsg, 'busy');
      startAiPolling();
      try {
        const st = await apiPost(endpoint, payload);
        state.aiBusy = false;
        state.actionBusy = false;
        await applyActionState(st, { toast: true, toastType: 'ok' });
      } catch (err) {
        toast(err.message || failMsg, 'error', 5600);
        flashError(failMsg);
        await pollAiStatusOnce();
      } finally {
        state.aiBusy = false;
        state.actionBusy = false;
        stopAiPolling();
        await pollAiStatusOnce();
        syncAiDustUi();
        renderEditPanels();
        setStatus('就绪', 'idle');
      }
    }

    async function runAiInstall(force = false) {
      await runAiComponentAction(
        '/api/dust/ai/install',
        { force: !!force },
        force ? '正在修复 / 重装 AI 强力除尘组件…' : '正在安装 AI 强力除尘组件…',
        force ? 'AI 强力除尘组件重装失败' : 'AI 强力除尘组件安装失败',
      );
    }

    async function runAiUpdate() {
      await runAiComponentAction(
        '/api/dust/ai/update',
        {},
        '正在更新 AI 强力除尘组件…',
        'AI 强力除尘组件更新失败',
      );
    }

    async function runAiCheckUpdate() {
      if (state.aiBusy || state.editBusy || state.actionBusy) return;
      state.aiBusy = true;
      state.actionBusy = true;
      syncAiDustUi();
      setStatus('正在检查 AI 组件更新…', 'busy');
      try {
        const st = await apiPost('/api/dust/ai/check-update', { force: true });
        await applyActionState(st, { toast: true, toastType: 'ok' });
        const errText = st && st.ai_dust ? st.ai_dust.last_check_error : '';
        if (errText) toast(`检查更新失败：${errText}`, 'error', 5600);
      } catch (err) {
        toast(err.message || '检查更新失败', 'error', 5600);
      } finally {
        state.aiBusy = false;
        state.actionBusy = false;
        await pollAiStatusOnce();
        syncAiDustUi();
        renderEditPanels();
        setStatus('就绪', 'idle');
      }
    }

    async function runAiDetect() {
      if (!state.file || state.aiBusy || state.editBusy || state.actionBusy) return;
      const cats = $$('.ai-cat:checked').map((cb) => cb.value);
      if (!cats.length) {
        toast('请至少选择一种 AI 除尘识别类型', 'warn', 2600);
        return;
      }
      state.aiBusy = true;
      syncAiDustUi();
      renderEditPanels();
      setStatus('AI 强力除尘检测中…', 'busy');
      startAiPolling();
      try {
        const st = await runEditAction(
          () => apiPost('/api/dust/ai/detect', {
            sensitivity: state.aiDustSens / 100,
            mode: state.aiDustMode,
            categories: cats,
          }),
          'AI 强力除尘失败',
          { toast: true },
        );
        if (!st) await pollAiStatusOnce();
      } finally {
        state.aiBusy = false;
        stopAiPolling();
        await pollAiStatusOnce();
        syncAiDustUi();
        renderEditPanels();
        setStatus('就绪', 'idle');
      }
    }

    $('#ai-dust-sens')?.addEventListener('input', (e) => {
      state.aiDustSens = clamp(parseInt(e.target.value, 10) || 100, 50, 200);
      updateSliderFill(e.target);
      const v = $('#ai-dust-sens-val');
      if (v) v.textContent = `${state.aiDustSens}%`;
    });
    $$('#ai-dust-mode-seg button').forEach((b) => b.addEventListener('click', () => {
      state.aiDustMode = b.dataset.aiMode || 'auto';
      syncAiControls();
    }));
    $$('.ai-cat').forEach((cb) => cb.addEventListener('change', () => {
      state.aiDustCats = $$('.ai-cat:checked').map((x) => x.value);
    }));
    $('#ai-dust-enabled')?.addEventListener('change', (e) => {
      if (!state.file) return;
      fxSetPath('dust.ai.enabled', !!e.target.checked);
      syncFxControls();
      scheduleDevelop(0, 'AI 强力除尘开关');
    });
    $('#btn-ai-install')?.addEventListener('click', () => { runAiInstall(false); });
    $('#btn-ai-reinstall')?.addEventListener('click', () => { runAiInstall(true); });
    $('#btn-ai-update')?.addEventListener('click', () => { runAiUpdate(); });
    $('#btn-ai-check')?.addEventListener('click', () => { runAiCheckUpdate(); });
    setInterval(() => {
      if (!state.aiPollTimer && !state.aiBusy && document.visibilityState !== 'hidden') pollAiStatusOnce();
    }, 10000);
    setTimeout(() => {
      if (!state.aiPollTimer && !state.aiBusy) pollAiStatusOnce();
    }, 3500);
    window.addEventListener('focus', () => {
      if (!state.aiPollTimer && !state.aiBusy) pollAiStatusOnce();
    });
    $('#btn-ai-detect')?.addEventListener('click', () => { runAiDetect(); });
    $('#btn-ai-clear')?.addEventListener('click', async () => {
      if (!state.file || state.editBusy || state.actionBusy || state.aiBusy) return;
      setStatus('清除 AI 强力除尘…', 'busy');
      await runEditAction(() => apiPost('/api/dust/ai/clear', {}), '清除 AI 除尘失败', { toast: true });
      setStatus('就绪', 'idle');
    });
    $('#fx-dust-sens')?.addEventListener('input', (e) => {
      state.fxDustSens = clamp(parseInt(e.target.value, 10) || 50, 1, 100);
      updateSliderFill(e.target);
      const v = $('#fx-dust-sens-val'); if (v) v.textContent = String(state.fxDustSens);
    });
    $$('#dust-mode-seg button').forEach((b) => b.addEventListener('click', () => {
      state.fxDustMode = b.dataset.dustMode || 'both';
      syncFxControls();
    }));
    $('#btn-dust-detect')?.addEventListener('click', async () => {
      if (!state.file || state.editBusy || state.actionBusy) return;
      setStatus('智能除尘检测中…', 'busy');
      await runEditAction(() => apiPost('/api/dust/detect', { sensitivity: state.fxDustSens, mode: state.fxDustMode }), '智能除尘失败');
      setStatus('就绪', 'idle');
    });
    $('#btn-dust-clear')?.addEventListener('click', async () => {
      if (!state.file || state.editBusy || state.actionBusy) return;
      setStatus('清除智能除尘…', 'busy');
      await runEditAction(() => apiPost('/api/dust/clear', {}), '清除智能除尘失败', { toast: true });
      setStatus('就绪', 'idle');
    });
    $('#btn-fx-reset')?.addEventListener('click', async () => {
      if (!state.file || state.editBusy || state.actionBusy) return;
      setStatus('重置特效…', 'busy');
      await runEditAction(() => apiPost('/api/fx/reset', {}), '重置特效失败');
      setStatus('就绪', 'idle');
    });
    const bindCropSlider = (sel, key, labelSel, fmt) => {
      const el = $(sel);
      if (!el) return;
      el.addEventListener('input', () => {
        const num = parseFloat(el.value) || 0;
        updateSliderFill(el);
        const lb = $(labelSel);
        if (lb) lb.textContent = fmt(num);
        scheduleCropApply({ [key]: num }, 220);
      });
      el.addEventListener('change', () => {
        const num = parseFloat(el.value) || 0;
        applyCropNow({ [key]: num });
      });
    };
    bindCropSlider('#crop-angle', 'angle', '#crop-angle-val', (v) => `${v.toFixed(1)}°`);
    bindCropSlider('#crop-pv', 'perspective_v', '#crop-pv-val', (v) => String(Math.round(v)));
    bindCropSlider('#crop-ph', 'perspective_h', '#crop-ph-val', (v) => String(Math.round(v)));

    // 去色罩 / Cineon 密度域面板
    const den = $('#density-enabled');
    if (den) den.addEventListener('change', async () => {
      await runDensityAction('/api/density/enable', { enabled: den.checked },
        den.checked ? '已启用密度域去色罩：逐通道对齐 95–685' : '已切回原 14-bit 管线');
    });
    const denAuto = $('#density-auto');
    if (denAuto) denAuto.addEventListener('click', () => runDensityAction('/api/density/auto', {}, '已自动对齐三通道到 95–685'));
    const denReset = $('#density-reset');
    if (denReset) denReset.addEventListener('click', () => runDensityAction('/api/density/reset', {}, '已重置去色罩参数'));
    $$('.density-pick').forEach((b) => b.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleDensityPicker(b.dataset.densityPick);
    }));
    const densityClearGray = $('#density-pick-clear-gray');
    if (densityClearGray) densityClearGray.addEventListener('click', () => {
      if (state.grayDrag && state.grayDrag.active) return;
      if (state.densityPicker === 'gray') {
        state.densityPicker = null;
        updateDensityPickerUi();
      }
      runDensityAction('/api/density/gray/clear', {}, '已清除灰点校准');
    });
    const canvasWrap = $('#canvas-wrap');
    if (canvasWrap) {
      // 修复 / 裁剪工具优先于灰点与框选放大
      canvasWrap.addEventListener('pointerdown', onEditPointerDown, true);
      canvasWrap.addEventListener('pointermove', onEditPointerMove, true);
      canvasWrap.addEventListener('pointerup', onEditPointerUp, true);
      canvasWrap.addEventListener('pointercancel', onEditPointerCancel, true);
      canvasWrap.addEventListener('pointerleave', () => {
        if (!state.retouchDrag && !state.cropDrag) { state.overlayHover = null; drawEditOverlay(); }
      });
      canvasWrap.addEventListener('click', onDensityCanvasClick, true);
      canvasWrap.addEventListener('pointerdown', onDensityCanvasPointerDown, true);
      canvasWrap.addEventListener('pointermove', onGrayPointerMove, true);
      canvasWrap.addEventListener('pointerup', onGrayPointerUp, true);
      canvasWrap.addEventListener('pointercancel', onGrayPointerCancel, true);
      canvasWrap.addEventListener('pointerdown', onCanvasZoomPointerDown);
      canvasWrap.addEventListener('pointermove', onCanvasZoomPointerMove);
      canvasWrap.addEventListener('pointerup', onCanvasZoomPointerUp);
      canvasWrap.addEventListener('pointercancel', onCanvasZoomPointerCancel);
      canvasWrap.addEventListener('dblclick', onCanvasDblClick);
      canvasWrap.addEventListener('mousedown', (ev) => { if (ev.button === 1 && state.file) ev.preventDefault(); });
    }
    $('#viewport-scroll')?.addEventListener('wheel', onCanvasWheel, { passive: false });
    $$('[data-density-bind]').forEach((inp) => {
      const apply = () => {
        const cfg = densityCfg(true);
        if (!cfg) return;
        const path = inp.dataset.densityBind;
        let v;
        if (inp.type === 'checkbox') v = inp.checked;
        else if (inp.tagName === 'SELECT') v = inp.value;
        else if (inp.type === 'number') v = Number(inp.value) || 0;
        else v = parseFloat(inp.value) || 0;
        densitySet(cfg, path, v);
        if (inp.type === 'range') {
          updateSliderFill(inp);
          const valEl = document.getElementById(inp.id.replace(/^d-/, 'v-'));
          if (valEl) valEl.textContent = densityFmt(path, v);
        }
        scheduleDevelop(inp.type === 'range' ? 60 : 30);
      };
      inp.addEventListener('input', apply);
      inp.addEventListener('change', apply);
    });
    const rollSave = $('#density-roll-save');
    if (rollSave) rollSave.addEventListener('click', async () => {
      const name = ($('#density-roll-name')?.value || '').trim();
      if (!name) { toast('请填写同卷设置名称', 'warn', 2000); return; }
      if (await runDensityAction('/api/density/roll/save', { name })) {
        const inp = $('#density-roll-name'); if (inp) inp.value = '';
      }
    });
    const rollApply = $('#density-roll-apply');
    if (rollApply) rollApply.addEventListener('click', async () => {
      const id = $('#density-roll-select')?.value || '';
      if (!id) { toast('请选择已保存的同卷设置', 'warn', 2000); return; }
      await runDensityAction('/api/density/roll/apply', { id }, '已套用同卷设置');
    });
    const rollDel = $('#density-roll-delete');
    if (rollDel) rollDel.addEventListener('click', async () => {
      const id = $('#density-roll-select')?.value || '';
      if (!id) { toast('请选择要删除的同卷设置', 'warn', 2000); return; }
      await runDensityAction('/api/density/roll/delete', { id }, '已删除同卷设置');
    });
    ['#density-help-btn', '#density-help-btn2', '#about-density-help'].forEach((sel) => {
      const b = $(sel);
      if (b) b.addEventListener('click', () => openModal('modal-density-help'));
    });

    // 左侧下拉与查看控件
    $('#preset-select').addEventListener('change', (e) => {
      const id = e.target.value;
      if (id === 'custom') { updatePresetChips(); return; }
      applyPreset(id);
    });
    $('#mode-select').addEventListener('change', (e) => setModeValue(Number(e.target.value)));
    $('#btn-prev').addEventListener('click', () => navigateRecent(-1));
    $('#btn-next').addEventListener('click', () => navigateRecent(1));
    $('#btn-grid').addEventListener('click', toggleGrid);
    $$('#zoom-seg button').forEach((b) => b.addEventListener('click', () => setZoom(b.dataset.zoom === 'fit' ? 'fit' : 'actual', 1)));
    $('#btn-zoom-in').addEventListener('click', () => zoomBy(1.2));
    $('#btn-zoom-out').addEventListener('click', () => zoomBy(1 / 1.2));
    const zoomSlider = $('#zoom-slider');
    if (zoomSlider) zoomSlider.addEventListener('input', () => {
      if (!state.file) return;
      const v = clamp((parseFloat(zoomSlider.value) || 100) / 100, ZOOM_MIN, ZOOM_MAX);
      updateSliderFill(zoomSlider);
      if (state.zoom === 'actual' && Math.abs(v - currentZoomScale()) < 0.0005) return;
      setZoom('actual', v, viewportAnchor());
    });
    $('#btn-split').addEventListener('click', () => { if (state.file) setCompareMode(state.compareMode === 'split' ? 'developed' : 'split'); });
    $('#btn-before')?.addEventListener('click', () => { if (state.file) setCompareMode(state.compareMode === 'original' ? 'developed' : 'original'); });
    $$('.compare-btn').forEach((b) => b.addEventListener('click', () => { if (state.file) setCompareMode(b.dataset.compare); }));
    setCompareMode(state.compareMode);

    // 胶片条筛选 / 排序 / 滚动 / 右键菜单
    $$('#fs-filter .fs-filter-btn').forEach((b) => b.addEventListener('click', () => setFsFilter(b.dataset.filter)));
    $('#fs-sort')?.addEventListener('change', (e) => setFsSort(e.target.value));
    $('#fs-scroll-left')?.addEventListener('click', () => scrollFilmstrip(-1));
    $('#fs-scroll-right')?.addEventListener('click', () => scrollFilmstrip(1));
    $('#filmstrip-track')?.addEventListener('click', (e) => {
      const reset = e.target.closest('[data-fs-show-all]');
      if (reset) setFsFilter('all');
    });
    $('#filmstrip-track')?.addEventListener('contextmenu', (e) => {
      const item = e.target.closest('.fs-item');
      if (!item) return;
      e.preventDefault();
      const entry = (state.library || []).find((x) => x.id === item.dataset.id);
      if (entry) openContextMenu('thumb', e.clientX, e.clientY, entry);
    });
    $('#canvas-wrap')?.addEventListener('contextmenu', (e) => {
      if (!state.file) return;
      e.preventDefault();
      openContextMenu('canvas', e.clientX, e.clientY, null);
    });
    $('#ctx-menu')?.addEventListener('click', (e) => {
      const mark = e.target.closest('[data-ctx-mark]');
      if (mark) {
        e.preventDefault();
        e.stopPropagation();
        const t = state.ctxTarget;
        if (!t || !t.id) return;
        const kind = mark.dataset.ctxMark;
        const val = mark.dataset.value;
        closeContextMenu();
        if (kind === 'rating') markLibraryItem(t.id, { rating: Number(val) || 0 });
        else if (kind === 'flag') markLibraryItem(t.id, { flag: val });
        else if (kind === 'color_label') markLibraryItem(t.id, { color_label: val });
        return;
      }
      const item = e.target.closest('[data-ctx-act]');
      if (item && !item.disabled) {
        e.preventDefault();
        e.stopPropagation();
        handleCtxAction(item.dataset.ctxAct);
      }
    });
    document.addEventListener('mousedown', (e) => {
      const menu = $('#ctx-menu');
      if (menu && !menu.classList.contains('hidden') && !e.target.closest('#ctx-menu')) closeContextMenu();
    });
    window.addEventListener('resize', closeContextMenu);
    window.addEventListener('blur', () => {
      closeContextMenu();
      endCompareHold();
      if (state.zoomDrag) cancelZoomDrag();
      if (state.targetDrag) endTargetDrag();
      if (state.panDrag) endPanDrag();
      if (state.spacePan) {
        state.spacePan = false;
        document.body.classList.remove('pan-ready');
      }
      document.body.classList.remove('canvas-panning');
      document.body.classList.remove('zoom-dragging');
    });
    window.addEventListener('scroll', closeContextMenu, true);
    const gridWrap = $('#canvas-wrap');
    if (gridWrap) gridWrap.classList.toggle('crop-off', !state.grid);
    const gridBtn = $('#btn-grid');
    if (gridBtn) gridBtn.classList.toggle('active', state.grid);

    // 直方图下方 8-bit 数值框（写回 14-bit 通道数组）
    $$('.lv-input').forEach((inp) => {
      inp.addEventListener('change', () => applyLevelInput(inp));
      inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); inp.blur(); } });
    });

    // 分屏拖拽
    const handle = $('#split-handle');
    let splitDragging = false;
    const splitMove = (ev) => {
      const wrap = $('#canvas-wrap');
      const r = wrap.getBoundingClientRect();
      if (r.width <= 0) return;
      setSplitPct((ev.clientX - r.left) / r.width * 100);
    };
    handle.addEventListener('pointerdown', (ev) => {
      if (!state.split || !state.file) return;
      ev.preventDefault();
      splitDragging = true;
      handle.classList.add('dragging');
      try { handle.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    });
    handle.addEventListener('pointermove', (ev) => { if (splitDragging) splitMove(ev); });
    const endSplit = (ev) => {
      if (!splitDragging) return;
      splitDragging = false;
      handle.classList.remove('dragging');
      try { handle.releasePointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    };
    handle.addEventListener('pointerup', endSplit);
    handle.addEventListener('pointercancel', endSplit);
    handle.addEventListener('keydown', (ev) => {
      if (ev.key === 'ArrowLeft') { ev.preventDefault(); setSplitPct(state.splitPct - 2); }
      if (ev.key === 'ArrowRight') { ev.preventDefault(); setSplitPct(state.splitPct + 2); }
    });

    // 胶片类型 / 预设 / 自动色阶 / 重置
    $$('#film-seg button').forEach((b) => b.addEventListener('click', () => {
      const presetId = { '0': 'positive', '1': 'color_negative', '2': 'bw_negative' }[b.dataset.film];
      applyPreset(presetId);
    }));
    $('#btn-autolevels').addEventListener('click', runAutoLevels);
    $('#btn-reset').addEventListener('click', runReset);

    // 滑块
    $$('input[data-bind]').forEach((inp) => {
      inp.addEventListener('input', () => {
        const c = curCorr();
        if (!c) return;
        const key = inp.dataset.bind;
        const b = BINDINGS[key];
        if (!b) return;
        const v = parseFloat(inp.value);
        if (!Number.isFinite(v)) return;
        b.set(c, v);
        updateSliderFill(inp);
        const valEl = $(`[data-val="${key}"]`);
        if (valEl) valEl.textContent = b.fmt(v);
        syncLevelInputs(c);
        scheduleDevelop(110);
      });
    });

    // 开关
    $$('[data-toggle]').forEach((cb) => {
      cb.addEventListener('change', () => {
        const c = curCorr();
        if (!c) return;
        c[cb.dataset.toggle] = !!cb.checked;
        scheduleDevelop(40);
      });
    });

    // 曲线通道
    $$('#curve-channels button').forEach((b) => b.addEventListener('click', () => {
      state.activeChannel = Number(b.dataset.ch);
      $$('#curve-channels button').forEach((x) => x.classList.toggle('active', x === b));
      loadCurveFromCorr();
    }));
    $('#btn-curve-reset').addEventListener('click', () => {
      state.curve.interior = [];
      state.curve.dragIndex = -1;
      state.curve.hoverIndex = -1;
      drawCurves();
      commitCurve();
      toast('已重置当前通道曲线', 'info', 1800);
    });

    // 曲线画布
    const cv = $('#curve-canvas');
    cv.addEventListener('pointerdown', (ev) => {
      if (!curCorr() || ev.button !== 0) return;
      const pos = curvePointerPos(ev);
      const hit = hitCurvePoint(pos);
      if (hit >= 0) {
        state.curve.dragIndex = hit;
        state.curve.hoverIndex = hit;
        cv.style.cursor = 'grabbing';
        try { cv.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
        drawCurves();
        return;
      }
      if (state.curve.interior.length + 2 >= 10) {
        toast('点曲线最多 10 个点（含两个端点）', 'warn');
        return;
      }
      let nx = Math.round(clamp(pos.x, 1, 254));
      const ny = Math.round(clamp(pos.y, 0, 255));
      if (state.curve.interior.some((p) => p[0] === nx)) {
        let found = -1;
        for (let d = 1; d < 60 && found < 0; d++) {
          for (const cand of [nx + d, nx - d]) {
            if (cand > 0 && cand < 255 && !state.curve.interior.some((p) => p[0] === cand)) { found = cand; break; }
          }
        }
        if (found < 0) { toast('该 X 位置已被占用', 'warn'); return; }
        nx = found;
      }
      state.curve.interior.push([nx, ny]);
      state.curve.interior.sort((a, b) => a[0] - b[0]);
      state.curve.dragIndex = state.curve.interior.findIndex((p) => p[0] === nx);
      state.curve.hoverIndex = state.curve.dragIndex;
      try { cv.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
      drawCurves();
      updateCurvePointList();
    });
    cv.addEventListener('pointermove', (ev) => {
      if (!curCorr()) return;
      const pos = curvePointerPos(ev);
      if (state.curve.dragIndex >= 0) {
        const arr = state.curve.interior;
        const i = state.curve.dragIndex;
        if (i < 0 || i >= arr.length) return;
        const minX = i > 0 ? arr[i - 1][0] + 1 : 1;
        const maxX = i < arr.length - 1 ? arr[i + 1][0] - 1 : 254;
        arr[i][0] = Math.round(clamp(pos.x, Math.min(minX, maxX), Math.max(minX, maxX)));
        arr[i][1] = Math.round(clamp(pos.y, 0, 255));
        drawCurves();
        updateCurvePointList();
      } else {
        const hit = hitCurvePoint(pos);
        if (hit !== state.curve.hoverIndex) {
          state.curve.hoverIndex = hit;
          cv.style.cursor = hit >= 0 ? 'grab' : 'crosshair';
          drawCurves();
        }
      }
    });
    cv.addEventListener('pointerup', (ev) => {
      if (state.curve.dragIndex < 0) return;
      state.curve.dragIndex = -1;
      cv.style.cursor = state.curve.hoverIndex >= 0 ? 'grab' : 'crosshair';
      try { cv.releasePointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
      drawCurves();
      commitCurve();
    });
    cv.addEventListener('pointercancel', () => {
      if (state.curve.dragIndex >= 0) {
        state.curve.dragIndex = -1;
        loadCurveFromCorr();
      }
    });
    cv.addEventListener('pointerleave', () => {
      if (state.curve.dragIndex < 0 && state.curve.hoverIndex >= 0) {
        state.curve.hoverIndex = -1;
        drawCurves();
      }
    });
    cv.addEventListener('dblclick', (ev) => {
      if (!curCorr()) return;
      const pos = curvePointerPos(ev);
      const hit = hitCurvePoint(pos);
      if (hit >= 0) {
        state.curve.interior.splice(hit, 1);
        state.curve.dragIndex = -1;
        state.curve.hoverIndex = -1;
        drawCurves();
        commitCurve();
      }
    });

    // 白平衡重置
    $('#btn-neutral-reset').addEventListener('click', () => {
      const c = curCorr();
      if (!c) return;
      c.NeutralPoint = [8192, 8192, 8192];
      syncControls();
      scheduleDevelop(30);
    });

    // 输出格式 / 位深 / 质量
    $$('#format-seg button').forEach((b) => b.addEventListener('click', () => setExportFormat(b.dataset.format)));
    $$('#bits-seg button').forEach((b) => b.addEventListener('click', () => {
      if (b.disabled) return;
      state.output.bits = Number(b.dataset.bits);
      updateOutputFormatUi();
    }));
    const q = $('#out-quality');
    q.addEventListener('input', () => {
      state.output.quality = parseInt(q.value, 10) || 98;
      updateOutputFormatUi();
    });

    // 扫描弹窗
    $('#scan-frame').addEventListener('change', (e) => { state.scan.frameKey = e.target.value; updateScanEstimate(); });
    $$('#scan-dpi-seg button').forEach((b) => b.addEventListener('click', () => {
      state.scan.dpi = Number(b.dataset.dpi);
      $$('#scan-dpi-seg button').forEach((x) => x.classList.toggle('active', x === b));
      updateScanEstimate();
    }));
    $$('#scan-scene-seg button').forEach((b) => b.addEventListener('click', () => {
      state.scan.scene = b.dataset.scene;
      $$('#scan-scene-seg button').forEach((x) => x.classList.toggle('active', x === b));
    }));
    $('#scan-start').addEventListener('click', startScan);

    // 窗口尺寸变化
    window.addEventListener('resize', onResize);
    if (window.ResizeObserver) {
      const ro = new ResizeObserver(onResize);
      ro.observe($('#viewport-scroll'));
      ro.observe($('#right-panel'));
    }
  }

  function onResize() {
    cancelAnimationFrame(resizeRaf);
    resizeRaf = requestAnimationFrame(() => {
      if (!state.file) return;
      layoutStage();
      drawHistogram();
      drawCurves();
    });
  }

  // ======================================================================
  // 启动
  // ======================================================================
  function localizeShortcutLabels() {
    if (!IS_MAC) return;
    $$('.mi-key').forEach((el) => { el.textContent = el.textContent.replace(/Ctrl\+/g, '⌘'); });
    $$('[title]').forEach((el) => {
      const t = el.getAttribute('title');
      if (t && t.includes('Ctrl+')) el.setAttribute('title', t.replace(/Ctrl\+/g, '⌘'));
    });
  }

  async function init() {
    // 桌面安装版通过 Edge/Chrome/Chromium 应用窗口承载，系统自带原生标题栏，
    // 此时隐藏网页内模拟的 Aero 标题栏，避免出现两层标题栏。
    if (new URLSearchParams(location.search).get('desktop') === '1') {
      document.body.classList.add('desktop-app');
    }
    localizeShortcutLabels();
    initThemeSystem();
    bindStaticEvents();
    updateOutputFormatUi();
    updateBatchFormatUi();
    try {
      const st = await apiGet('/api/state');
      if (window.FCRI18N && st && st.ui_language) {
        window.FCRI18N.setLanguage(st.ui_language, { source: 'server', silent: true, persist: true });
      }
      applyServerState(st, { sync: true });
      if (st.startup_error) toast('启动时载入照片失败：' + st.startup_error, 'warn', 5200);
    } catch (err) {
      toast('无法连接后端：' + (err.message || err), 'error', 6000);
      setStatus('离线', 'error');
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();