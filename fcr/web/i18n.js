/* FlexColor Reborn — 八语言界面本地化引擎（无外部依赖）
 * 语言：简体中文 zh-CN（源语言）、繁體中文 zh-TW、English、日本語、العربية、Français、Русский、Español
 * 设计：
 *  - 静态 DOM 文案与动态插入文案共同走“中文源字符串 -> 当前语言”翻译；
 *  - 保留每个文本节点/属性的中文原文，切换语言时无需刷新页面即可重译；
 *  - 同时支持精确词典与 {0}/{1} 模板分段翻译；
 *  - 长帮助文档按 data-i18n-block 整块替换（保留原有 HTML 结构与样式）；
 *  - 阿拉伯语自动切换 html[dir="rtl"]。
 */
(() => {
  'use strict';

  const LANGUAGES = ['zh-CN', 'zh-TW', 'en', 'ja', 'ar', 'fr', 'ru', 'es'];
  const RTL_LANGS = new Set(['ar']);
  const LANGUAGE_NAMES = {
    'zh-CN': '简体中文',
    'zh-TW': '繁體中文',
    en: 'English',
    ja: '日本語',
    ar: 'العربية',
    fr: 'Français',
    ru: 'Русский',
    es: 'Español',
  };
  const CJK_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
  const PH_RE = /\{(\d+)\}/g;
  const ATTRS = ['title', 'placeholder', 'aria-label', 'alt'];
  const SKIP_SELECTOR = 'script, style, noscript, svg, [data-i18n-skip], [data-i18n-block]';
  const DATA = window.FCR_I18N_DATA || { strings: {}, blocks: {} };
  const STORAGE_KEY = 'fcr.lang';

  let current = 'zh-CN';
  let started = false;
  let observer = null;
  let patterns = [];

  /** @type {Map<Node, {src:string, rendered:string}>} */
  const textRecords = new Map();
  /** @type {Set<{el:Element, attr:string, src:string, rendered:string}>} */
  const attrRecords = new Set();
  const blockRecords = new Map();

  function normalizeLang(lang) {
    let s = String(lang || '').trim();
    if (!s) return 'zh-CN';
    if (s === 'zh' || s.toLowerCase() === 'zh-cn' || s === 'zh-Hans' || s.toLowerCase() === 'zh-hans') return 'zh-CN';
    if (s.toLowerCase() === 'zh-tw' || s === 'zh-Hant' || s.toLowerCase() === 'zh-hk' || s.toLowerCase() === 'zh-hant') return 'zh-TW';
    const low = s.toLowerCase();
    const hit = LANGUAGES.find((x) => x.toLowerCase() === low || x.toLowerCase().split('-')[0] === low);
    return hit || 'zh-CN';
  }

  function getStoredLang() {
    try { return localStorage.getItem(STORAGE_KEY); } catch (e) { return null; }
  }

  function saveStoredLang(lang) {
    try { localStorage.setItem(STORAGE_KEY, lang); } catch (e) { /* ignore */ }
  }

  function escapeReg(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  function translateExact(core) {
    if (current === 'zh-CN') return core;
    const tbl = DATA.strings && DATA.strings[current];
    if (!tbl) return core;
    const hit = tbl[core];
    return typeof hit === 'string' ? hit : core;
  }

  function formatTemplate(tpl, vals) {
    return String(tpl).replace(PH_RE, (m, idx) => {
      const i = Number(idx);
      return i >= 0 && i < vals.length ? vals[i] : m;
    });
  }

  function buildPatterns(lang) {
    patterns = [];
    if (lang === 'zh-CN') return;
    const tbl = DATA.strings && DATA.strings[lang];
    if (!tbl) return;
    for (const key of Object.keys(tbl)) {
      if (!/\{\d+\}/.test(key)) continue;
      const tmpl = tbl[key];
      if (typeof tmpl !== 'string') continue;
      const parts = key.split(/(\{\d+\})/g);
      let rx = '^';
      let literalLen = 0;
      let phCount = 0;
      let endsWithPh = false;
      for (let i = 0; i < parts.length; i++) {
        const part = parts[i];
        if (!part) continue;
        if (/^\{\d+\}$/.test(part)) {
          const restHasContent = parts.slice(i + 1).some((x) => x.length > 0);
          rx += restHasContent ? '(.+?)' : '(.*)';
          phCount += 1;
          endsWithPh = !restHasContent;
        } else {
          rx += escapeReg(part);
          literalLen += part.replace(/\s+/g, '').length;
          endsWithPh = false;
        }
      }
      let re;
      try { re = new RegExp(rx, 'u'); } catch (e) { continue; }
      patterns.push({ key, tmpl, re, literalLen, phCount, endsWithPh, keyLen: key.length });
    }
    patterns.sort((a, b) => (b.literalLen - a.literalLen) || (b.keyLen - a.keyLen));
  }

  function translateCore(text, depth = 0) {
    if (current === 'zh-CN' || !text || !CJK_RE.test(text) || depth > 6) return text;
    const exact = translateExact(text);
    if (exact !== text) return exact;
    for (const p of patterns) {
      const m = p.re.exec(text);
      if (!m) continue;
      const consumed = m[0].length;
      if (!consumed) continue;
      const vals = [];
      for (let i = 1; i < m.length; i++) {
        const part = m[i] || '';
        const lead = (part.match(/^\s*/) || [''])[0];
        const trail = (part.match(/\s*$/) || [''])[0];
        const end = Math.max(lead.length, part.length - trail.length);
        const mid = part.slice(lead.length, end);
        vals.push(lead + (mid ? translateCore(mid, depth + 1) : '') + trail);
      }
      let out = formatTemplate(p.tmpl, vals);
      const rest = text.slice(consumed);
      if (rest) out += translateCore(rest, depth + 1);
      if (out === text) return text;
      return out;
    }
    return text;
  }

  /** Translate a raw string preserving leading/trailing whitespace. Returns null if nothing changed. */
  function translateRaw(raw) {
    if (!raw || !CJK_RE.test(raw) || current === 'zh-CN') return null;
    const mLead = raw.match(/^\s*/);
    const mTrail = raw.match(/\s*$/);
    const lead = mLead ? mLead[0] : '';
    const trail = mTrail ? mTrail[0] : '';
    const end = raw.length - trail.length;
    const coreRaw = raw.slice(lead.length, Math.max(lead.length, end));
    if (!coreRaw) return null;
    const core = coreRaw.replace(/\s+/g, ' ').trim();
    if (!core) return null;
    const out = translateCore(core, 0);
    if (out === core) return null;
    return lead + out + trail;
  }

  function macAdjust(text) {
    const s = String(text ?? '');
    return window.FCR_IS_MAC ? s.replace(/Ctrl\+/g, '⌘') : s;
  }

  function applyTextRecord(rec) {
    const { node } = rec;
    if (!node || !node.isConnected) return;
    let val = rec.src;
    if (current !== 'zh-CN' && CJK_RE.test(rec.src)) {
      const tr = translateRaw(rec.src);
      if (tr != null) val = tr;
    }
    val = macAdjust(val);
    rec.rendered = val;
    if (node.nodeValue !== val) node.nodeValue = val;
  }

  function localizeTextNode(node) {
    if (!node) return;
    const parent = node.parentElement;
    if (parent && parent.closest(SKIP_SELECTOR)) return;
    const cur = node.nodeValue || '';
    let rec = textRecords.get(node);
    if (rec && cur === rec.rendered) return;
    if (!CJK_RE.test(cur)) {
      if (rec) textRecords.delete(node);
      return;
    }
    if (rec) {
      rec.src = cur;
    } else {
      rec = { node, src: cur, rendered: cur };
      textRecords.set(node, rec);
    }
    applyTextRecord(rec);
  }

  function applyAttrRecord(rec) {
    const { el, attr } = rec;
    if (!el || !el.isConnected) return;
    let val = rec.src;
    if (current !== 'zh-CN' && CJK_RE.test(rec.src)) {
      const tr = translateRaw(rec.src);
      if (tr != null) val = tr;
    }
    val = macAdjust(val);
    rec.rendered = val;
    if (el.getAttribute(attr) !== val) el.setAttribute(attr, val);
  }

  function localizeAttr(el, attr) {
    if (!el || !el.getAttribute) return;
    if (!ATTRS.includes(attr)) return;
    if (el.closest(SKIP_SELECTOR)) return;
    const cur = el.getAttribute(attr) || '';
    let rec = null;
    for (const r of attrRecords) {
      if (r.el === el && r.attr === attr) { rec = r; break; }
    }
    if (rec && cur === rec.rendered) return;
    if (!CJK_RE.test(cur)) {
      if (rec) {
        if (macAdjust(rec.rendered) === cur) { rec.rendered = cur; return; }
        attrRecords.delete(rec);
      }
      return;
    }
    if (rec) {
      rec.src = cur;
    } else {
      rec = { el, attr, src: cur, rendered: cur };
      attrRecords.add(rec);
    }
    applyAttrRecord(rec);
  }

  function localizeElementAttrs(el) {
    if (!el || el.nodeType !== 1) return;
    for (const a of ATTRS) {
      if (el.hasAttribute && el.hasAttribute(a)) localizeAttr(el, a);
    }
  }

  function localizeTree(root) {
    if (!root) return;
    if (root.nodeType === 3) { localizeTextNode(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
      if (root.closest(SKIP_SELECTOR)) return;
      localizeElementAttrs(root);
    }
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const p = node.parentElement;
        if (p && p.closest(SKIP_SELECTOR)) return NodeFilter.FILTER_REJECT;
        return CJK_RE.test(node.nodeValue || '') ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      },
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const n of nodes) localizeTextNode(n);
    const els = root.querySelectorAll ? root.querySelectorAll('[title],[placeholder],[aria-label],[alt]') : [];
    for (const el of els) localizeElementAttrs(el);
  }

  function applyBlocks() {
    const els = document.querySelectorAll('[data-i18n-block]');
    for (const el of els) {
      const id = el.getAttribute('data-i18n-block');
      if (!id) continue;
      if (!blockRecords.has(id)) blockRecords.set(id, el.innerHTML);
      const orig = blockRecords.get(id);
      let html = orig;
      if (current !== 'zh-CN') {
        const tbl = DATA.blocks && DATA.blocks[current];
        if (tbl && typeof tbl[id] === 'string' && tbl[id]) html = tbl[id];
      }
      if (el.innerHTML !== html) el.innerHTML = html;
    }
  }

  function updateDocumentLanguage() {
    const root = document.documentElement;
    root.lang = current;
    root.dir = RTL_LANGS.has(current) ? 'rtl' : 'ltr';
    root.setAttribute('data-lang', current);
  }

  function updateSelect() {
    const sel = document.getElementById('lang-select');
    if (!sel) return;
    sel.value = current;
    sel.setAttribute('aria-label', t('界面语言'));
  }

  function handleMutations(mutations) {
    for (const mut of mutations) {
      if (mut.type === 'characterData') {
        localizeTextNode(mut.target);
      } else if (mut.type === 'childList') {
        for (const node of mut.addedNodes) {
          if (node.nodeType === 3) localizeTextNode(node);
          else if (node.nodeType === 1) localizeTree(node);
        }
      } else if (mut.type === 'attributes') {
        localizeAttr(mut.target, mut.attributeName);
      }
    }
  }

  function startObserver() {
    if (observer || !window.MutationObserver) return;
    observer = new MutationObserver(handleMutations);
    observer.observe(document.documentElement, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: ATTRS,
    });
  }

  /** Public t(): format a dictionary template, used for canvas / native strings. */
  function t(key, ...args) {
    const src = String(key ?? '');
    let val = src;
    if (current !== 'zh-CN') {
      const tbl = DATA.strings && DATA.strings[current];
      if (tbl && typeof tbl[src] === 'string') val = tbl[src];
      else val = translateCore(src, 0);
    }
    return args.length ? formatTemplate(val, args.map((x) => String(x))) : val;
  }

  function setLanguage(lang, opts = {}) {
    const next = normalizeLang(lang);
    const changed = next !== current;
    current = next;
    updateDocumentLanguage();
    buildPatterns(current);
    // 重译所有已跟踪的静态/动态文本与属性
    for (const [node, rec] of Array.from(textRecords.entries())) {
      if (!node.isConnected) { textRecords.delete(node); continue; }
      applyTextRecord(rec);
    }
    for (const rec of Array.from(attrRecords)) {
      if (!rec.el || !rec.el.isConnected) { attrRecords.delete(rec); continue; }
      applyAttrRecord(rec);
    }
    applyBlocks();
    updateSelect();
    if (opts.persist !== false) saveStoredLang(current);
    if (changed || opts.force) {
      document.dispatchEvent(new CustomEvent('fcr-languagechange', {
        detail: { lang: current, source: opts.source || 'user', silent: !!opts.silent },
      }));
    }
    return current;
  }

  function init() {
    if (started) return;
    started = true;
    const initial = getStoredLang() || document.documentElement.lang || 'zh-CN';
    current = normalizeLang(initial);
    updateDocumentLanguage();
    buildPatterns(current);
    const sel = document.getElementById('lang-select');
    if (sel) {
      sel.addEventListener('change', () => {
        setLanguage(sel.value, { source: 'user', silent: false });
      });
    }
    // 初始化时先扫描静态 DOM 与帮助块，再挂观察器
    localizeTree(document.documentElement);
    applyBlocks();
    updateSelect();
    startObserver();
    document.documentElement.setAttribute('data-i18n-ready', '1');
  }

  window.FCRI18N = {
    LANGUAGES,
    LANGUAGE_NAMES,
    RTL_LANGS: Array.from(RTL_LANGS),
    getLanguage: () => current,
    getStoredLang,
    setLanguage,
    t,
    translateString: (s) => translateCore(String(s ?? ''), 0),
    localizeDom: (root) => localizeTree(root || document.documentElement),
    refreshDom: () => setLanguage(current, { persist: false, force: true, silent: true }),
    isRTL: () => RTL_LANGS.has(current),
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();