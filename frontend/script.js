const configuredApiBase = String(window.API_BASE || "").trim();
const localApiBase = ["5500"].includes(window.location.port)
  ? `${window.location.protocol}//${window.location.hostname || "127.0.0.1"}:8000`
  : "";
const API = configuredApiBase || localApiBase;
const $ = (s) => document.querySelector(s);
// localStorage can throw (private mode, blocked cookies, quota). Never let that break the app.
const store = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch {} },
  remove(key) { try { localStorage.removeItem(key); } catch {} }
};
const SETTINGS_DEFAULTS = {
  themeMode: "dark",
  textSize: "standard",
  reduceMotion: false,
  responseLanguage: "auto",
  responseStyle: "balanced",
  responseLength: "standard",
  showSources: true,
  librarySort: "date",
  quizQuestionCount: 5,
};
const SETTING_OPTIONS = {
  themeMode: ["system", "light", "dark"],
  textSize: ["small", "standard", "large"],
  responseLanguage: ["auto", "English", "Hindi", "Hinglish"],
  responseStyle: ["balanced", "simple", "exam", "step_by_step"],
  responseLength: ["concise", "standard", "detailed"],
  librarySort: ["date", "name", "chunks"],
  quizQuestionCount: [3, 5, 8, 10],
};
function readSettings() {
  let saved = {};
  try {
    const parsed = JSON.parse(store.get("studyPreferences") || "{}");
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) saved = parsed;
  } catch {}
  const result = { ...SETTINGS_DEFAULTS, ...saved };
  if (!SETTING_OPTIONS.themeMode.includes(saved.themeMode)) {
    const oldTheme = store.get("theme");
    result.themeMode = ["dark", "light"].includes(oldTheme) ? oldTheme : "dark";
  }
  for (const key of Object.keys(SETTING_OPTIONS)) {
    if (!SETTING_OPTIONS[key].includes(result[key])) result[key] = SETTINGS_DEFAULTS[key];
  }
  result.reduceMotion = result.reduceMotion === true;
  result.showSources = result.showSources !== false;
  return result;
}
let appSettings = readSettings();

const ICONS = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  library: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 5.5v15A2.5 2.5 0 0 1 6.5 18H20M8 7h8M8 10h8"/>',
  brain: '<path d="M12 18V5.5a3.5 3.5 0 0 0-6.8-1.1A4 4 0 0 0 3.5 11a4 4 0 0 0 2 6.7A3.5 3.5 0 0 0 12 18Z"/><path d="M12 8a3 3 0 0 1 3-3 3.5 3.5 0 0 1 3.8 3.4A4 4 0 0 1 20 15a3.5 3.5 0 0 1-5 3.1A3.5 3.5 0 0 1 12 15M8 8l2 1M7 14l2-1M16 10l-2 1M16 15l-2-1"/>',
  moon: '<path d="M20.9 13A8.5 8.5 0 0 1 11 3.1 8.5 8.5 0 1 0 20.9 13Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/>',
  sparkles: '<path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z"/><path d="m19 14 1.1 2.9L23 18l-2.9 1.1L19 22l-1.1-2.9L15 18l2.9-1.1L19 14ZM5 2l.8 2.2L8 5l-2.2.8L5 8l-.8-2.2L2 5l2.2-.8L5 2Z"/>',
  'arrow-up-right': '<path d="M7 17 17 7M7 7h10v10"/>',
  'arrow-right': '<path d="M5 12h14m-7-7 7 7-7 7"/>',
  search: '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
  'chevron-down': '<path d="m6 9 6 6 6-6"/>',
  'calendar-days': '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 17h.01M12 17h.01"/>',
  upload: '<path d="M12 16V4m-5 5 5-5 5 5"/><path d="M4 16v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
  'book-open': '<path d="M12 7v14M3 5.5A2.5 2.5 0 0 1 5.5 3H12v18H5.5A2.5 2.5 0 0 0 3 23z"/><path d="M21 5.5A2.5 2.5 0 0 0 18.5 3H12v18h6.5A2.5 2.5 0 0 1 21 23z"/>',
  'check-circle': '<circle cx="12" cy="12" r="9"/><path d="m8 12 2.5 2.5L16 9"/>',
  'file-text': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8"/>',
  'clipboard-check': '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4.5V3h6v1.5M8.5 13l2.2 2.2 4.8-4.8"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/>',
  'message-circle': '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5Z"/>',
  compass: '<circle cx="12" cy="12" r="10"/><path d="m16.2 7.8-2.7 5.7-5.7 2.7 2.7-5.7 5.7-2.7Z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  'external-link': '<path d="M14 3h7v7M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5"/><path d="M4 17v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
  'book-mark': '<path d="M6 3h12a2 2 0 0 1 2 2v16l-8-4-8 4V5a2 2 0 0 1 2-2Z"/>',
  lightbulb: '<path d="M9 18h6M10 22h4M8 14c-1.2-1-2-2.4-2-4a6 6 0 1 1 12 0c0 1.6-.8 3-2 4-.6.5-1 1.2-1 2h-6c0-.8-.4-1.5-1-2Z"/>',
  'circle-help': '<circle cx="12" cy="12" r="10"/><path d="M9.5 9a2.6 2.6 0 1 1 4.7 1.5c-1.2 1.1-2.2 1.4-2.2 3M12 17h.01"/>',
  'file-check': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6m-12 5 2 2 4-4"/>',
  'panel-right': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
  'play-circle': '<circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4z"/>',
  sprout: '<path d="M12 21v-9"/><path d="M12 12C5 12 3 8 3 4c6 0 9 3 9 8Z"/><path d="M12 16c0-6 3-10 9-10 0 5-2 10-9 10Z"/>',
  'user-round': '<circle cx="12" cy="8" r="4"/><path d="M5 21a7 7 0 0 1 14 0"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="10" cy="7" r="4"/><path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  settings: '<path d="M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z"/><path d="m19.4 15 .1.1 1.2.9-1.4 2.4-1.4-.6a7.9 7.9 0 0 1-1.7 1l-.2 1.5h-2.8l-.2-1.5a7.9 7.9 0 0 1-1.7-1l-1.4.6-1.4-2.4 1.2-.9a7.2 7.2 0 0 1 0-2l-1.2-.9 1.4-2.4 1.4.6a7.9 7.9 0 0 1 1.7-1L13 7h2.8l.2 1.5a7.9 7.9 0 0 1 1.7 1l1.4-.6 1.4 2.4-1.2.9a7.2 7.2 0 0 1 .1 2.8Z"/>',
  'shield-check': '<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z"/><path d="m9 12 2 2 4-4"/>',
};
const ico = (name, cls = "") => `<svg${cls ? ` class="${cls}"` : ""} viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.sparkles}</svg>`;
const paintIcons = (scope = document) => scope.querySelectorAll("[data-icon]").forEach((el) => { el.innerHTML = ico(el.dataset.icon); });
paintIcons();
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function renderInline(source) {
  let html = esc(source);
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/__(.+?)__/g, "<strong>$1</strong>");
  html = html.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  html = html.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  return html;
}

// ---- Markdown table helpers ----
function splitTableRow(line) {
  let text = line.trim();
  if (text.startsWith("|")) text = text.slice(1);
  if (text.endsWith("|") && !text.endsWith("\\|")) text = text.slice(0, -1);
  const cells = [];
  let cell = "", inCode = false;
  for (let k = 0; k < text.length; k++) {
    const ch = text[k];
    if (ch === "\\" && text[k + 1] === "|") { cell += "|"; k++; continue; }
    if (ch === "`") inCode = !inCode;
    if (ch === "|" && !inCode) { cells.push(cell.trim()); cell = ""; continue; }
    cell += ch;
  }
  cells.push(cell.trim());
  return cells;
}
const isTableSeparator = (line) => line.includes("|") && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(line);
const looksLikeTableRow = (line) => line.includes("|") && line.trim().length > 1;

function normalizeChatWhitespace(source) {
  return String(source ?? "")
    // Some model responses contain encoded spaces. Normalize only whitespace
    // entities before Markdown parsing so they do not appear as literal text.
    .replace(/&amp;#(?:x0*20|0*32|0*160);|&amp;nbsp;/gi, " ")
    .replace(/&#(?:x0*20|0*32|0*160);|&(?:nbsp|ensp|emsp|thinsp);/gi, " ")
    .replace(/[\u200B\u200C\u200D\uFEFF]/g, "")
    .replace(/\u00A0/g, " ");
}

function renderRichText(source, options = {}) {
  const lines = normalizeChatWhitespace(source).replace(/\r\n?/g, "\n").split("\n");
  const output = [];
  let paragraph = [];
  let listItems = [];
  let codeLines = [];
  let inCode = false;
  let codeLanguage = "";
  let inMathBlock = false;
  let mathDelimiter = "";
  let mathLines = [];
  let sectionNumber = 0;

  const flushParagraph = () => {
    if (!paragraph.length) return;
    const text = paragraph.join(" ").trim();
    if (text) output.push(`<p class="rich-paragraph">${renderInline(text)}</p>`);
    paragraph = [];
  };

  const flushList = () => {
    if (!listItems.length) return;
    const ordered = listItems[0].ordered;
    const tag = ordered ? "ol" : "ul";
    const items = listItems.map((item) => {
      const depth = Math.min(3, item.depth);
      const id = options.headingPrefix && options.listItemAnchors !== false && depth === 0 ? ` id="${options.headingPrefix}-section-${++sectionNumber}"` : "";
      return `<li class="rich-list-item depth-${depth}"${id}>${renderInline(item.text)}</li>`;
    }).join("");
    output.push(`<${tag} class="rich-list${ordered ? " is-ordered" : ""}">${items}</${tag}>`);
    listItems = [];
  };

  const flushCode = () => {
    const lang = codeLanguage ? ` data-language="${esc(codeLanguage)}"` : "";
    output.push(`<pre class="rich-code"${lang}><code>${esc(codeLines.join("\n"))}</code></pre>`);
    codeLines = [];
    codeLanguage = "";
  };

  const flushMathBlock = () => {
    const body = mathLines.join("\n").trim();
    output.push(`<div class="rich-math-block">${esc(`${mathDelimiter[0]}${body}${mathDelimiter[1]}`)}</div>`);
    mathLines = [];
    mathDelimiter = "";
    inMathBlock = false;
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (inMathBlock) {
      if (line.trim() === mathDelimiter[1]) {
        flushMathBlock();
      } else {
        mathLines.push(line);
      }
      continue;
    }
    if (inCode) {
      if (/^\s*```/.test(line)) {
        flushCode();
        inCode = false;
      } else {
        codeLines.push(line);
      }
      continue;
    }

    const fence = line.match(/^\s*```([\w.+-]*)\s*$/);
    if (fence) {
      flushParagraph();
      flushList();
      inCode = true;
      codeLanguage = fence[1] || "";
      continue;
    }

    const trimmedLine = line.trim();
    const singleLineMath = trimmedLine.match(/^(\$\$)(.+)\1$|^(\\\[)(.+)\\\]$/);
    if (singleLineMath) {
      flushParagraph();
      flushList();
      const delimiters = singleLineMath[1] ? ["$$", "$$"] : ["\\[", "\\]"];
      const formula = singleLineMath[2] || singleLineMath[4] || "";
      output.push(`<div class="rich-math-block">${esc(`${delimiters[0]}${formula}${delimiters[1]}`)}</div>`);
      continue;
    }
    if (trimmedLine === "$$" || trimmedLine === "\\[") {
      flushParagraph();
      flushList();
      inMathBlock = true;
      mathDelimiter = trimmedLine === "$$" ? ["$$", "$$"] : ["\\[", "\\]"];
      mathLines = [];
      continue;
    }

    if (looksLikeTableRow(line) && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const head = splitTableRow(line);
      const aligns = splitTableRow(lines[i + 1]).map((c) => (c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : c.startsWith(":") ? "left" : ""));
      if (head.length === aligns.length) {
        flushParagraph();
        flushList();
        const cellTag = (tag, text, idx) => `<${tag}${aligns[idx] ? ` style="text-align:${aligns[idx]}"` : ""}>${renderInline(text)}</${tag}>`;
        const bodyRows = [];
        let r = i + 2;
        while (r < lines.length && lines[r].trim() && looksLikeTableRow(lines[r])) {
          const cells = splitTableRow(lines[r]);
          bodyRows.push(`<tr>${head.map((_, idx) => cellTag("td", cells[idx] ?? "", idx)).join("")}</tr>`);
          r++;
        }
        output.push(`<div class="rich-table-wrap" tabindex="0" role="region" aria-label="Table"><table class="rich-table"><thead><tr>${head.map((h, idx) => cellTag("th", h, idx)).join("")}</tr></thead><tbody>${bodyRows.join("")}</tbody></table></div>`);
        i = r - 1;
        continue;
      }
    }

    const heading = line.match(/^\s*(#{1,6})\s+(.+?)\s*$/);
    const standaloneLabel = line.trim().match(/^\*\*([^*\n]{2,60})\*\*:?$|^__([^_\n]{2,60})__:?$/);
    if (heading || (standaloneLabel && !options.headingPrefix)) {
      flushParagraph();
      flushList();
      const level = heading ? heading[1].length : 3;
      const label = heading ? heading[2] : (standaloneLabel[1] || standaloneLabel[2]).replace(/:$/, "");
      const isSectionHeading = heading ? heading[1].length >= 2 : true;
      const id = options.headingPrefix && isSectionHeading ? ` id="${options.headingPrefix}-section-${++sectionNumber}"` : "";
      output.push(`<h${level} class="rich-heading"${id}>${renderInline(label)}</h${level}>`);
      continue;
    }

    if (/^\s*(?:---+|\*\*\*+)\s*$/.test(line)) {
      flushParagraph();
      flushList();
      output.push('<hr class="rich-divider">');
      continue;
    }

    const listMatch = line.match(/^(\s*)([-*•▪◦]|\d+[.)])\s+(.+)$/);
    if (listMatch) {
      flushParagraph();
      const ordered = /^\d/.test(listMatch[2]);
      if (listItems.length && listItems[0].ordered !== ordered) flushList();
      listItems.push({
        ordered,
        depth: Math.floor(listMatch[1].replace(/\t/g, "  ").length / 2),
        text: listMatch[3]
      });
      continue;
    }

    const quote = line.match(/^\s*>\s?(.*)$/);
    if (quote) {
      flushParagraph();
      flushList();
      output.push(`<blockquote class="rich-quote">${renderInline(quote[1])}</blockquote>`);
      continue;
    }

    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }

    flushList();
    paragraph.push(line.trim());
  }

  if (inCode) flushCode();
  if (inMathBlock) {
    output.push(`<div class="rich-math-block">${esc(mathLines.join("\n"))}</div>`);
  }
  flushParagraph();
  flushList();
  return output.join("") || '<p class="rich-paragraph">No content available yet.</p>';
}

function extractSummarySections(source) {
  const lines = String(source ?? "").replace(/\r\n?/g, "\n").split("\n");
  const sections = [];
  let inFence = false;
  for (const line of lines) {
    if (/^\s*```/.test(line)) { inFence = !inFence; continue; }
    if (inFence) continue;
    const heading = line.match(/^\s*(#{2,6})\s+(.+)$/);
    if (!heading) continue;
    const label = heading[2].replace(/\*\*/g, "").replace(/`/g, "").trim();
    if (label) sections.push(label);
  }
  return sections.slice(0, 8);
}

function typesetMath(container) {
  if (!container || !window.MathJax) return;
  const mathJax = window.MathJax;
  const run = () => {
    if (typeof mathJax.typesetPromise !== "function") return;
    try { mathJax.typesetClear?.([container]); } catch {}
    mathJax.typesetPromise([container]).catch(() => {});
  };
  if (mathJax.startup?.promise) mathJax.startup.promise.then(run).catch(() => {});
  else run();
}

async function copyText(text, successMessage = "Copied to clipboard") {
  try {
    await navigator.clipboard.writeText(String(text ?? ""));
    toast(successMessage);
  } catch {
    const field = document.createElement("textarea");
    field.value = String(text ?? "");
    field.style.position = "fixed";
    field.style.opacity = "0";
    document.body.append(field);
    field.select();
    const copied = document.execCommand("copy");
    field.remove();
    toast(copied ? successMessage : "Copy is unavailable in this browser");
  }
}
const fmt = (d) => (d ? new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
const sid = store.get("sid") || (() => { const v = Math.random().toString(36).slice(2, 14); store.set("sid", v); return v; })();
const chatSessionKey = (lectureId) => `chat-session:${currentUser?.id || "guest"}:${lectureId}`;
const createChatSessionId = () => {
  try { if (window.crypto?.randomUUID) return window.crypto.randomUUID(); } catch {}
  return `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
};
const getChatSessionId = (lectureId) => {
  const key = chatSessionKey(lectureId);
  let value = store.get(key);
  if (!value) { value = sid; store.set(key, value); }
  return value;
};
let current = store.get("lecture") || null;
let lectures = [];
let serverOnline = false;
let currentUser = null;
let csrfToken = "";
let authLoaded = false;
let authMode = "login";
let pendingWorkspaceTab = null;
let pendingSearch = "";
let pendingChatPrompt = null;
const chats = {};
const personalLectures = () => lectures.filter((lecture) => !lecture.is_shared_classroom_resource);

async function api(path, opts = {}) {
  const method = String(opts.method || "GET").toUpperCase();
  const headers = new Headers(opts.headers || {});
  if (csrfToken && ["POST", "PATCH", "DELETE", "PUT"].includes(method) && !path.startsWith("/auth/login") && !path.startsWith("/auth/register")) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const res = await fetch(API + "/api" + path, { credentials: "include", ...opts, method, headers });
  if (!res.ok) {
    let d = res.statusText;
    try { const j = await res.json(); d = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail || d); } catch {}
    if (res.status === 401 && currentUser && !path.startsWith("/auth/")) {
      currentUser = null;
      csrfToken = "";
      authLoaded = true;
      updateShell();
      renderAuthScreen("login", "Your session expired. Sign in again.");
    }
    const error = new Error(d);
    error.status = res.status;
    const retryAfter = Number(res.headers.get("Retry-After"));
    error.retryAfterMs = Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter * 1000 : 0;
    throw error;
  }
  return res.json();
}
const send = (method, path, body) => api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
const post = (p, b) => send("POST", p, b);
const makeSubmissionId = () => {
  try { if (window.crypto?.randomUUID) return window.crypto.randomUUID(); } catch {}
  return `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
};
const recordStudyActivity = (lectureId, eventType) => {
  if (currentUser?.role !== "student" || !lectureId) return;
  post("/activity/events", {
    lecture_id: String(lectureId),
    event_type: eventType,
    event_key: `${eventType}:${makeSubmissionId()}`,
  }).catch(() => {});
};

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const isTransientGenerationError = (error) =>
  !Number.isInteger(error?.status) || [408, 425, 500, 502, 503, 504].includes(error.status);
const generationRetryDelay = (error, attempt) =>
  Math.max(error?.retryAfterMs || 0, Math.min(8000, 750 * (2 ** Math.min(attempt, 4))));

async function startGenerationJobWithRetry(startPath, body) {
  let lastError;
  for (let attempt = 0; attempt < 7; attempt += 1) {
    try {
      return await post(startPath, body || {});
    } catch (error) {
      lastError = error;
      if (!isTransientGenerationError(error) || attempt === 6) throw error;
      await wait(generationRetryDelay(error, attempt));
    }
  }
  throw lastError || new Error("Could not submit the generation job.");
}

async function runGenerationJob(startPath, body, { onProgress = () => {}, alive = () => true } = {}) {
  // Job creation is deduplicated by the API, so retrying a lost 503 response
  // cannot create multiple active jobs for the same lecture and feature.
  const started = await startGenerationJobWithRetry(startPath, body);
  const jobId = started.job_id;
  if (!jobId) throw new Error("The server did not return a generation job ID.");

  const deadline = Date.now() + 60 * 60 * 1000;
  let delay = 1200;
  let statusFailures = 0;
  let partialOffset = 0;
  let partialBuffer = "";
  while (Date.now() < deadline && alive()) {
    await wait(delay);
    if (!alive()) return null;

    let job;
    try {
      job = await api(`/generation-jobs/${encodeURIComponent(jobId)}?partial_after=${partialOffset}`);
      statusFailures = 0;
      if (job.partial_reset) {
        partialBuffer = "";
        partialOffset = 0;
      }
      if (typeof job.partial_delta === "string" && job.partial_delta) {
        partialBuffer += job.partial_delta;
      }
      if (Number.isFinite(Number(job.partial_length))) {
        partialOffset = Math.max(0, Number(job.partial_length));
      }
      job.partial = partialBuffer;
    } catch (error) {
      if (!isTransientGenerationError(error)) throw error;
      statusFailures += 1;
      // A transient local API restart or short SQLite lock must not make the
      // browser abandon a valid background generation job after five polls.
      if (statusFailures >= 60) {
        throw new Error(`The local API has not responded for several minutes. Your generation job ${jobId} remains saved; reopen this feature to resume checking it.`);
      }
      delay = generationRetryDelay(error, statusFailures);
      continue;
    }

    onProgress(job);
    if (job.status === "done") return job.result || {};
    if (job.status === "error") throw new Error(job.error || "The AI generation job failed. Please retry.");
    if (!new Set(["queued", "running"]).has(job.status)) {
      throw new Error("The server returned an unknown generation-job status.");
    }
    delay = job.status === "queued" ? 2500 : 1500;
  }
  if (!alive()) return null;
  throw new Error(`Generation is still running (job ${jobId}). Reopen this feature to check its status; completed sections will be reused.`);
}

function updateGenerationProgress(el, job) {
  if (!el || !el.isConnected) return;
  const stage = el.querySelector("[data-generation-stage]");
  const bar = el.querySelector("[data-generation-progress]");
  const percent = el.querySelector("[data-generation-percent]");
  if (stage) stage.textContent = job.stage || (job.status === "queued" ? "Waiting in the AI queue" : "Generating study material");
  if (bar) bar.style.width = `${Math.max(2, Math.min(100, Number(job.progress) || 0))}%`;
  if (percent) percent.textContent = job.status === "queued" ? "Queued" : `${Math.max(0, Math.min(100, Number(job.progress) || 0))}%`;
  const partial = el.querySelector("[data-generation-partial]");
  if (partial && typeof job.partial === "string" && job.partial.trim()) {
    partial.hidden = false;
    partial.textContent = job.partial;
    partial.scrollTop = partial.scrollHeight;
  }
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove("show"), 3500);
}

// Theme and persistent display preferences
const root = document.documentElement;
const themeBtn = $("#theme");
const themeBtnMobile = $("#themeMobile");
const syncTheme = () => {
  const dark = root.classList.contains("dark");
  const next = dark ? "Light appearance" : "Dark appearance";
  $(".theme-label").textContent = next;
  themeBtn.querySelector("[data-icon]").innerHTML = ico(dark ? "sun" : "moon");
  themeBtn.setAttribute("aria-pressed", dark ? "true" : "false");
  themeBtnMobile.querySelector("[data-icon]").innerHTML = ico(dark ? "sun" : "moon");
  themeBtnMobile.setAttribute("aria-pressed", dark ? "true" : "false");
  themeBtnMobile.setAttribute("aria-label", "Switch to " + next.toLowerCase());
};
function applySettingsToDocument() {
  const prefersDark = Boolean(window.matchMedia?.("(prefers-color-scheme: dark)")?.matches);
  const dark = appSettings.themeMode === "dark" || (appSettings.themeMode === "system" && prefersDark);
  root.classList.toggle("dark", dark);
  root.dataset.textSize = appSettings.textSize;
  root.classList.toggle("reduce-motion", appSettings.reduceMotion);
  store.set("theme", dark ? "dark" : "light");
  syncTheme();
}
function persistSettings() {
  store.set("studyPreferences", JSON.stringify(appSettings));
  applySettingsToDocument();
}
applySettingsToDocument();
const systemThemeQuery = window.matchMedia?.("(prefers-color-scheme: dark)");
systemThemeQuery?.addEventListener?.("change", () => {
  if (appSettings.themeMode === "system") applySettingsToDocument();
});
const toggleTheme = () => {
  appSettings.themeMode = root.classList.contains("dark") ? "light" : "dark";
  persistSettings();
  const selector = document.querySelector('[data-setting="themeMode"]');
  if (selector) selector.value = appSettings.themeMode;
};
themeBtn.onclick = toggleTheme;
themeBtnMobile.onclick = toggleTheme;
$("#year").textContent = new Date().getFullYear();
$("#notify").onclick = () => toast("You're all caught up. Your latest study materials appear here after processing.");
const searchBox = $(".global-search");
const searchInput = $("#globalSearch");
const searchToggle = $("#searchToggle");
const closeSearch = () => searchBox.classList.remove("open");
// On phones the input is collapsed to an icon; tapping the icon opens it as an overlay.
searchToggle.addEventListener("click", () => {
  searchBox.classList.add("open");
  searchInput.focus();
});
searchInput.addEventListener("blur", () => setTimeout(closeSearch, 150));
searchInput.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeSearch(); searchToggle.focus(); return; }
  if (e.key !== "Enter" || e.isComposing) return;
  pendingSearch = e.currentTarget.value.trim();
  closeSearch();
  e.currentTarget.blur();
  if (location.hash.startsWith("#/lectures")) viewLibrary();
  else location.hash = "#/lectures";
});

// Router
let routeSeq = 0;
async function route() {
  const seq = ++routeSeq;
  const routeParts = location.hash.replace(/^#\/?/, "").split("/");
  const page = routeParts[0] || "dashboard";
  const id = routeParts[1] ? decodeURIComponent(routeParts[1]) : null;
  document.querySelector(".app")?.classList.toggle("workspace-mode", page === "workspace");
  document.querySelector(".app")?.classList.toggle("settings-mode", page === "settings");
  const isLegalPage = page === "privacy" || page === "terms";
  document.querySelector(".app")?.classList.toggle("legal-mode", isLegalPage);
  const labels = { dashboard: "Overview", lectures: "My Lectures", workspace: "Study Workspace", classrooms: "My Classrooms", settings: "Settings", privacy: "Privacy policy", terms: "Terms and conditions", farms: "Farm data", admin: "Administration" };
  $("#top-page").textContent = labels[page] || "Overview";
  if (isLegalPage) {
    updateShell();
    viewLegalPage(page);
    return;
  }
  if (!authLoaded) return;
  if (!currentUser) {
    updateShell();
    renderAuthScreen(authMode);
    return;
  }
  if (currentUser.role === "farmer" && page !== "farms" && page !== "settings") {
    location.hash = "#/farms";
    return;
  }
  if (currentUser.role === "student" && (page === "farms" || page === "admin")) {
    location.hash = "#/dashboard";
    return;
  }
  if (currentUser.role === "admin" && page === "classrooms") {
    location.hash = "#/admin";
    return;
  }
  if (currentUser.role === "farmer" && page === "classrooms") {
    location.hash = "#/farms";
    return;
  }
  if (currentUser.role === "admin" && page === "farms") {
    location.hash = "#/admin";
    return;
  }
  if (currentUser.role !== "admin" && page === "admin") {
    location.hash = currentUser.role === "farmer" ? "#/farms" : "#/dashboard";
    return;
  }
  updateShell();
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.r === page));
  if (page === "farms") {
    await viewFarms();
    return;
  }
  if (page === "admin") {
    await viewAdmin();
    return;
  }
  if (page === "settings") {
    viewSettings();
    return;
  }
  if (page === "classrooms") {
    await viewClassrooms(id);
    return;
  }
  if (id) { current = id; store.set("lecture", id); }
  let loadError = null;
  try {
    const data = await api("/lectures");
    if (seq !== routeSeq) return;
    lectures = data;
    serverOnline = true;
  } catch (e) {
    if (seq !== routeSeq) return;
    lectures = [];
    serverOnline = false;
    loadError = e.message || "Unknown error";
  }
  if (loadError) {
    if (!currentUser) return;
    $("#view").innerHTML = `<section class="load-error" role="alert"><h2>We couldn't load your lectures</h2><p>${esc(loadError)}</p><button type="button" class="btn" id="retry-load">Try again</button></section>`;
    $("#retry-load").onclick = () => route();
    renderInfo();
    $("#nav-count").textContent = "–";
    return;
  }
  const views = { dashboard: viewDashboard, lectures: viewLibrary, workspace: viewWorkspace };
  (views[page] || viewDashboard)();
  renderInfo();
  $("#nav-count").textContent = personalLectures().length;
}
window.addEventListener("hashchange", route);
const newLectureNav = document.querySelector(".new-lecture-nav");
newLectureNav?.addEventListener("click", (event) => {
  if (location.hash === "#/dashboard" || location.hash === "") {
    event.preventDefault();
    document.querySelector("#choose-file")?.click();
  }
});

function updateShell() {
  const signedIn = Boolean(currentUser);
  document.body.classList.toggle("auth-screen", !signedIn);
  const links = {
    dashboard: signedIn && currentUser.role !== "farmer",
    lectures: signedIn && currentUser.role !== "farmer",
    workspace: signedIn && currentUser.role !== "farmer",
    classrooms: signedIn && ["student", "faculty"].includes(currentUser.role),
    farms: signedIn && currentUser.role === "farmer",
    admin: signedIn && currentUser.role === "admin",
    settings: signedIn,
  };
  Object.entries(links).forEach(([name, visible]) => {
    const node = document.querySelector(`#nav [data-r="${name}"]`);
    if (node) node.hidden = !visible;
  });
  $("#logout").hidden = !signedIn;
  $(".global-search").hidden = signedIn && currentUser.role === "farmer";
  $("#notify").hidden = signedIn && currentUser.role === "farmer";
  if (signedIn) {
    $("#profile-name").textContent = currentUser.display_name;
    $("#profile-role").textContent = currentUser.role.charAt(0).toUpperCase() + currentUser.role.slice(1);
    $("#profile-avatar").textContent = (currentUser.display_name || currentUser.email || "U").trim().charAt(0).toUpperCase();
    $(".topbar-context > span:nth-of-type(2)").textContent = currentUser.role === "admin" ? "ADMIN PORTAL" : currentUser.role === "faculty" ? "FACULTY PORTAL" : currentUser.role === "farmer" ? "FARMER PORTAL" : "STUDENT PORTAL";
  }
}

function renderAuthScreen(mode = "login", message = "") {
  authMode = mode === "register" ? "register" : "login";
  document.body.classList.add("auth-screen");
  const isRegister = authMode === "register";
  $("#view").innerHTML = `
    <section class="auth-layout">
      <a class="auth-brand" href="#/dashboard"><span class="auth-brand-mark">C</span><span><strong>Campus Study Desk</strong><small>STUDY ASSISTANT</small></span></a>
      <div class="auth-card">
        <h1>${isRegister ? "Create your account" : "Welcome back"}</h1>
        <p class="auth-intro">${isRegister ? "Create an account to get started." : "Sign in to continue to your study space."}</p>
        <div class="auth-switch" role="group" aria-label="Authentication option"><button type="button" data-auth-mode="login" class="${!isRegister ? "active" : ""}">Sign in</button><button type="button" data-auth-mode="register" class="${isRegister ? "active" : ""}">Create account</button></div>
        <form id="auth-form" class="auth-form">
          ${isRegister ? `<label>Full name<input name="display_name" required maxlength="100" autocomplete="name" placeholder="Your name"></label>` : ""}
          <label>Email address<input name="email" type="email" required maxlength="254" autocomplete="email" placeholder="you@example.com"></label>
          <label>Password<input name="password" type="password" required minlength="${isRegister ? 12 : 1}" maxlength="256" autocomplete="${isRegister ? "new-password" : "current-password"}" placeholder="${isRegister ? "At least 12 characters" : "Your password"}"></label>
          ${isRegister ? `<label>Account type<select name="role" id="register-role"><option value="student">Student</option><option value="faculty">Faculty</option></select></label><div id="registration-classroom-code-wrap"><label>Classroom invitation code (optional)<input name="classroom_code" maxlength="32" autocomplete="off" placeholder="CSD-ABCDE-FGHIJ"></label><small class="form-help">Join a faculty classroom now, or leave this blank and join later.</small></div>` : ""}
          <p class="auth-message" id="auth-message" role="alert" ${message ? "" : "hidden"}>${esc(message)}</p>
          <button class="btn auth-submit" type="submit">${isRegister ? "Create account" : "Sign in"}</button>
        </form>
        <p class="auth-footnote">Admin accounts are created by the site operator.</p>
        <p class="auth-legal"><a href="#/privacy">Privacy policy</a><a href="#/terms">Terms and conditions</a></p>
      </div>
      
    </section>`;
  document.querySelectorAll("[data-auth-mode]").forEach((button) => {
    button.onclick = () => renderAuthScreen(button.dataset.authMode);
  });
  const registerRole = $("#register-role");
  if (registerRole) {
    const syncClassroomCodeVisibility = () => {
      const wrapper = $("#registration-classroom-code-wrap");
      if (wrapper) wrapper.hidden = registerRole.value !== "student";
    };
    registerRole.addEventListener("change", syncClassroomCodeVisibility);
    syncClassroomCodeVisibility();
  }
  $("#auth-form").onsubmit = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector("button[type=submit]");
    const messageNode = $("#auth-message");
    submit.disabled = true;
    submit.textContent = isRegister ? "Creating account..." : "Signing in...";
    messageNode.hidden = true;
    try {
      const fd = new FormData(form);
      const payload = {
        email: String(fd.get("email") || "").trim(),
        password: String(fd.get("password") || ""),
      };
      if (isRegister) {
        payload.display_name = String(fd.get("display_name") || "").trim();
        payload.role = String(fd.get("role") || "student");
        const classroomCode = String(fd.get("classroom_code") || "").trim();
        if (payload.role === "student" && classroomCode) payload.classroom_code = classroomCode;
      }
      const result = await api(isRegister ? "/auth/register" : "/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      currentUser = result.user;
      csrfToken = result.csrf_token;
      authLoaded = true;
      authMode = "login";
      updateShell();
      location.hash = currentUser.role === "farmer" ? "#/farms" : "#/dashboard";
      route();
      if (result.classroom && !result.classroom.already_member) {
        toast(`Joined ${result.classroom.classroom_name}.`);
      }
    } catch (error) {
      messageNode.textContent = error.message || "Unable to authenticate. Please try again.";
      messageNode.hidden = false;
    } finally {
      submit.disabled = false;
      submit.textContent = isRegister ? "Create account" : "Sign in";
    }
  };
}

async function bootstrapAuth() {
  try {
    const result = await api("/auth/me");
    currentUser = result.user;
    csrfToken = result.csrf_token;
  } catch {
    currentUser = null;
    csrfToken = "";
  }
  authLoaded = true;
  updateShell();
  if (!location.hash) location.hash = currentUser?.role === "farmer" ? "#/farms" : "#/dashboard";
  await route();
}

$("#logout").onclick = async () => {
  try { await api("/auth/logout", { method: "POST" }); } catch {}
  currentUser = null;
  csrfToken = "";
  authLoaded = true;
  authMode = "login";
  updateShell();
  location.hash = "#/dashboard";
  renderAuthScreen("login", "You have signed out.");
};

function farmMetric(label, value, suffix = "") {
  const shown = value === null || value === undefined || value === "" ? "Not recorded" : `${esc(value)}${suffix}`;
  return `<div class="farm-metric"><span>${label}</span><strong>${shown}</strong></div>`;
}

async function viewFarms() {
  if (!currentUser || currentUser.role !== "farmer") {
    location.hash = currentUser?.role === "admin" ? "#/admin" : "#/dashboard";
    return;
  }
  document.querySelector(".app")?.classList.remove("workspace-mode");
  $("#info").innerHTML = "";
  $("#view").innerHTML = `
    <div class="page-head"><div><div class="eyebrow">PRIVATE FARM SPACE</div><h1>Your farm data</h1><p>Only your account's farm records are returned by the server. Add or update readings as your data changes.</p></div></div>
    <section class="farm-create-card"><h2>Add farm record</h2><p class="farm-form-intro">Enter the values you have. Blank readings remain marked as not recorded.</p>
      <form id="farm-create-form" class="farm-form">
        <label>Farm name<input name="name" required maxlength="120" placeholder="North field"></label>
        <label>Location<input name="location" maxlength="200" placeholder="Village or area"></label>
        <label>Crop<input name="crop" maxlength="120" placeholder="Current crop"></label>
        <label>Soil moisture (%)<input name="soil_moisture" type="number" min="0" max="100" step="0.1" placeholder="0 to 100"></label>
        <label>Temperature (°C)<input name="temperature_c" type="number" min="-50" max="80" step="0.1" placeholder="Recorded value"></label>
        <label>Humidity (%)<input name="humidity_pct" type="number" min="0" max="100" step="0.1" placeholder="0 to 100"></label>
        <label class="farm-notes-field">Notes<textarea name="notes" rows="2" maxlength="5000" placeholder="Optional observations"></textarea></label>
        <div class="farm-form-actions"><button class="btn" type="submit">Save farm record</button><span id="farm-form-status" role="status"></span></div>
      </form>
    </section>
    <section class="farm-records-section"><div class="section-head"><div class="section-title-wrap"><h2>Saved farm records</h2><p>Records available to this signed-in account.</p></div></div><div id="farm-list"><p class="empty">Loading farm data...</p></div></section>`;
  const seqAtStart = routeSeq;
  try {
    const items = await api("/farms");
    if (seqAtStart !== routeSeq || !$("#farm-list")) return;
    renderFarmCards(items);
  } catch (error) {
    if (seqAtStart !== routeSeq) return;
    $("#farm-list").innerHTML = `<p class="err">${esc(error.message)}</p>`;
  }
  $("#farm-create-form").onsubmit = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector("button[type=submit]");
    const status = $("#farm-form-status");
    submit.disabled = true;
    status.textContent = "Saving...";
    try {
      await api("/farms", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(farmPayload(new FormData(form))) });
      toast("Farm record saved.");
      await viewFarms();
    } catch (error) {
      status.textContent = error.message;
      submit.disabled = false;
    }
  };
}

function farmPayload(formData) {
  const payload = {};
  for (const field of ["name", "location", "crop", "notes"]) payload[field] = String(formData.get(field) || "").trim();
  for (const field of ["soil_moisture", "temperature_c", "humidity_pct"]) {
    const value = String(formData.get(field) || "").trim();
    payload[field] = value === "" ? null : Number(value);
  }
  return payload;
}

function renderFarmCards(items) {
  const target = $("#farm-list");
  if (!items.length) {
    target.innerHTML = `<div class="farm-empty"><h3>No farm records yet</h3><p>Save a farm record above to begin tracking its available readings.</p></div>`;
    return;
  }
  target.innerHTML = `<div class="farm-cards">${items.map((farm) => `
    <article class="farm-card">
      <div class="farm-card-head"><div><div class="eyebrow">YOUR FARM</div><h3>${esc(farm.name)}</h3><p>${esc(farm.location || "Location not recorded")}${farm.crop ? ` · ${esc(farm.crop)}` : ""}</p></div><button type="button" class="ghost danger" data-farm-delete="${esc(farm.id)}">Delete</button></div>
      <div class="farm-metrics">${farmMetric("Soil moisture", farm.soil_moisture, "%")}${farmMetric("Temperature", farm.temperature_c, " °C")}${farmMetric("Humidity", farm.humidity_pct, "%")}</div>
      <details class="farm-edit-details"><summary>Edit this record</summary><form class="farm-form farm-edit-form" data-farm-edit="${esc(farm.id)}">
        <label>Farm name<input name="name" required maxlength="120" value="${esc(farm.name)}"></label>
        <label>Location<input name="location" maxlength="200" value="${esc(farm.location || "")}"></label>
        <label>Crop<input name="crop" maxlength="120" value="${esc(farm.crop || "")}"></label>
        <label>Soil moisture (%)<input name="soil_moisture" type="number" min="0" max="100" step="0.1" value="${farm.soil_moisture ?? ""}"></label>
        <label>Temperature (°C)<input name="temperature_c" type="number" min="-50" max="80" step="0.1" value="${farm.temperature_c ?? ""}"></label>
        <label>Humidity (%)<input name="humidity_pct" type="number" min="0" max="100" step="0.1" value="${farm.humidity_pct ?? ""}"></label>
        <label class="farm-notes-field">Notes<textarea name="notes" rows="2" maxlength="5000">${esc(farm.notes || "")}</textarea></label>
        <div class="farm-form-actions"><button class="btn btn-sm" type="submit">Save changes</button><span role="status"></span></div>
      </form></details>
    </article>`).join("")}</div>`;
  target.querySelectorAll("form[data-farm-edit]").forEach((form) => {
    form.onsubmit = async (event) => {
      event.preventDefault();
      const submit = form.querySelector("button[type=submit]");
      const status = form.querySelector("[role=status]");
      submit.disabled = true;
      status.textContent = "Saving...";
      try {
        await api(`/farms/${encodeURIComponent(form.dataset.farmEdit)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(farmPayload(new FormData(form))) });
        toast("Farm record updated.");
        await viewFarms();
      } catch (error) {
        status.textContent = error.message;
        submit.disabled = false;
      }
    };
  });
  target.querySelectorAll("[data-farm-delete]").forEach((button) => {
    button.onclick = async () => {
      if (!confirm("Delete this farm record? This cannot be undone.")) return;
      button.disabled = true;
      try {
        await api(`/farms/${encodeURIComponent(button.dataset.farmDelete)}`, { method: "DELETE" });
        toast("Farm record deleted.");
        await viewFarms();
      } catch (error) {
        toast(error.message);
        button.disabled = false;
      }
    };
  });
}

async function viewAdmin() {
  $("#info").innerHTML = "";
  $("#view").innerHTML = `<div class="page-head"><div><div class="eyebrow">SITE CONTROL</div><h1>Administration</h1><p>Review registered accounts and disable accounts that should no longer have access.</p></div></div><section class="admin-note"><strong>Admin access is provisioned from the server environment.</strong><p>Set <code>ADMIN_EMAIL</code> and <code>ADMIN_PASSWORD</code> before starting the API. Never create administrator accounts through public registration.</p></section><section class="admin-users-section"><h2>Registered accounts</h2><div id="admin-user-list"><p class="empty">Loading accounts...</p></div></section>`;
  const seqAtStart = routeSeq;
  try {
    const users = await api("/admin/users");
    if (seqAtStart !== routeSeq || !$("#admin-user-list")) return;
    if (!users.length) {
      $("#admin-user-list").innerHTML = `<p class="empty">No accounts found.</p>`;
      return;
    }
    $("#admin-user-list").innerHTML = `<div class="admin-user-list">${users.map((user) => `<article class="admin-user-row"><div class="admin-user-avatar">${esc((user.display_name || user.email).charAt(0).toUpperCase())}</div><div class="admin-user-copy"><strong>${esc(user.display_name)}</strong><span>${esc(user.email)}</span><small>${esc(user.role)} · Created ${esc(fmt(user.created_at))}</small></div><div class="admin-user-action"><span class="account-status ${user.is_active ? "active" : "disabled"}">${user.is_active ? "Active" : "Disabled"}</span>${user.id === currentUser.id ? `<span class="current-account-label">You</span>` : `<button type="button" class="ghost sm" data-user-active="${user.id}" data-next-active="${user.is_active ? "false" : "true"}">${user.is_active ? "Disable" : "Enable"}</button>`}</div></article>`).join("")}</div>`;
    $("#admin-user-list").querySelectorAll("[data-user-active]").forEach((button) => {
      button.onclick = async () => {
        const isActive = button.dataset.nextActive === "true";
        const action = isActive ? "enable" : "disable";
        if (!confirm(`Are you sure you want to ${action} this account?`)) return;
        button.disabled = true;
        try {
          await api(`/admin/users/${button.dataset.userActive}/active`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ is_active: isActive }) });
          toast(`Account ${isActive ? "enabled" : "disabled"}.`);
          await viewAdmin();
        } catch (error) {
          toast(error.message);
          button.disabled = false;
        }
      };
    });
  } catch (error) {
    if (seqAtStart !== routeSeq) return;
    $("#admin-user-list").innerHTML = `<p class="err">${esc(error.message)}</p>`;
  }
}


async function viewClassrooms(classroomId = null) {
  if (currentUser?.role === "faculty") {
    if (classroomId) {
      await viewFacultyClassroomDetail(classroomId);
    } else {
      await viewFacultyClassrooms();
    }
    return;
  }
  if (currentUser?.role === "student") {
    if (classroomId) {
      await viewStudentClassroomDetail(classroomId);
    } else {
      await viewStudentClassrooms();
    }
    return;
  }
  location.hash = currentUser?.role === "admin" ? "#/admin" : "#/dashboard";
}

async function viewFacultyClassrooms() {
  const startedAt = routeSeq;
  updateShell();
  $("#view").innerHTML = `
    <section class="classrooms-page">
      <header class="page-head"><div><div class="eyebrow">FACULTY WORKSPACE</div><h1>My Classrooms</h1><p>Create classrooms, invite students, and manage your enrolled learners.</p></div></header>
      <section class="classroom-create-panel">
        <div class="classroom-section-heading"><div><h2>Create a classroom</h2><p>Set up a subject group for your students.</p></div></div>
        <form id="classroom-create-form" class="classroom-form">
          <label>Classroom name<input name="name" maxlength="100" required placeholder="e.g. Data Structures – Semester 3"></label>
          <label>Subject<input name="subject" maxlength="100" required placeholder="e.g. Data Structures and Algorithms"></label>
          <label>Department<input name="department" maxlength="100" placeholder="e.g. Data Science"></label>
          <label>Semester<input name="semester" maxlength="30" placeholder="e.g. Semester 3"></label>
          <label>Academic year<input name="academic_year" maxlength="30" placeholder="e.g. 2026–2027"></label>
          <div class="classroom-form-actions"><button class="btn" type="submit">Create classroom</button><span id="classroom-create-status" role="status"></span></div>
        </form>
      </section>
      <section class="classroom-list-section"><div class="classroom-section-heading"><div><h2>Your classrooms</h2><p>Only classrooms created by your faculty account appear here.</p></div></div><div id="faculty-classroom-list"><p class="empty">Loading classrooms...</p></div></section>
    </section>`;

  $("#classroom-create-form").onsubmit = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector('button[type="submit"]');
    const status = $("#classroom-create-status");
    const payload = Object.fromEntries(new FormData(form).entries());
    submit.disabled = true;
    status.textContent = "Creating...";
    try {
      const created = await post("/faculty/classrooms", payload);
      toast("Classroom created.");
      location.hash = `#/classrooms/${encodeURIComponent(created.id)}`;
    } catch (error) {
      status.textContent = error.message || "Could not create classroom.";
      submit.disabled = false;
    }
  };

  try {
    const classrooms = await api("/classrooms");
    if (startedAt !== routeSeq) return;
    const target = $("#faculty-classroom-list");
    if (!classrooms.length) {
      target.innerHTML = `<div class="classroom-empty"><div class="classroom-empty-icon">${ico("users")}</div><strong>No classrooms yet</strong><p>Create your first classroom, then generate an invitation code for students.</p></div>`;
      return;
    }
    target.innerHTML = `<div class="classroom-card-grid">${classrooms.map((item) => `
      <article class="classroom-card">
        <div class="classroom-card-top"><span class="classroom-card-icon">${ico("book-open")}</span><span class="classroom-status">${item.is_active ? "Active" : "Inactive"}</span></div>
        <h3>${esc(item.name)}</h3><p class="classroom-subject">${esc(item.subject)}</p>
        <div class="classroom-meta">${[item.department, item.semester, item.academic_year].filter(Boolean).map((value) => `<span>${esc(value)}</span>`).join("")}</div>
        <div class="classroom-stats"><span><strong>${Number(item.student_count) || 0}</strong> students</span><span><strong>${Number(item.active_invite_count) || 0}</strong> active codes</span></div>
        <a class="btn btn-sm" href="#/classrooms/${encodeURIComponent(item.id)}">Manage classroom ${ico("arrow-right")}</a>
      </article>`).join("")}</div>`;
  } catch (error) {
    if (startedAt !== routeSeq) return;
    $("#faculty-classroom-list").innerHTML = `<p class="classroom-error" role="alert">${esc(error.message)}</p>`;
  }
}

async function viewFacultyClassroomDetail(classroomId, generatedInvite = null) {
  const startedAt = routeSeq;
  updateShell();
  $("#view").innerHTML = `<section class="classrooms-page"><a class="classroom-back-link" href="#/classrooms">${ico("arrow-right")} All classrooms</a><p class="empty">Loading classroom...</p></section>`;
  try {
    const classroom = await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}`);
    if (startedAt !== routeSeq) return;
    const inviteNotice = generatedInvite ? `
      <div class="classroom-generated-code" role="status">
        <div><strong>New invitation code</strong><p>Copy and share this code with your students. It is shown only now; generate a new one if you lose it.</p></div>
        <div class="classroom-code-row"><code>${esc(generatedInvite.code)}</code><button type="button" class="btn btn-sm" data-copy-classroom-code="${esc(generatedInvite.code)}">${ico("copy")} Copy code</button></div>
      </div>` : "";
    const inviteRows = classroom.invites.length ? classroom.invites.map((invite) => `
      <div class="classroom-invite-row"><div><strong>${esc(invite.status.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()))}</strong><small>${Number(invite.uses_count) || 0}${invite.max_uses == null ? " uses" : ` / ${invite.max_uses} uses`} · Expires ${esc(fmt(invite.expires_at) || "Never")}</small></div>${invite.status === "active" ? `<button type="button" class="ghost sm danger" data-revoke-invite="${esc(invite.id)}">Revoke</button>` : ""}</div>`).join("") : `<p class="empty">No invitation codes have been generated.</p>`;
    const studentRows = classroom.students.length ? classroom.students.map((student) => `
      <div class="classroom-student-row"><span class="classroom-student-avatar">${esc((student.display_name || student.email).trim().charAt(0).toUpperCase())}</span><div class="classroom-student-copy"><strong>${esc(student.display_name)}</strong><small>${esc(student.email)} · Joined ${esc(fmt(student.joined_at))}</small></div><button type="button" class="ghost sm danger" data-remove-student="${Number(student.id)}">Remove</button></div>`).join("") : `<p class="empty">No students have joined this classroom yet.</p>`;

    $("#view").innerHTML = `
      <section class="classrooms-page">
        <a class="classroom-back-link" href="#/classrooms">${ico("arrow-left")} All classrooms</a>
        <header class="classroom-detail-head"><div><div class="eyebrow">FACULTY CLASSROOM</div><h1>${esc(classroom.name)}</h1><p>${esc(classroom.subject)}${classroom.department ? ` · ${esc(classroom.department)}` : ""}</p><div class="classroom-meta">${[classroom.semester, classroom.academic_year].filter(Boolean).map((value) => `<span>${esc(value)}</span>`).join("")}</div></div><div class="classroom-detail-count"><strong>${Number(classroom.student_count) || 0}</strong><span>Enrolled students</span></div></header>
        ${inviteNotice}
        <div class="classroom-detail-grid">
          <section class="classroom-panel"><div class="classroom-section-heading"><div><h2>Invitation codes</h2><p>Generate a code students can use during signup or later.</p></div></div>
            <form id="classroom-invite-form" class="classroom-form classroom-invite-form"><label>Expires in days<input type="number" name="expires_in_days" min="1" max="365" value="30" required></label><label>Maximum uses<input type="number" name="max_uses" min="1" max="5000" value="100" required></label><button type="submit" class="btn">${ico("plus")} Generate code</button></form>
            <div class="classroom-invite-list">${inviteRows}</div>
          </section>
          <section class="classroom-panel"><div class="classroom-section-heading"><div><h2>Enrolled students</h2><p>Only students in this classroom are visible here.</p></div></div><div class="classroom-student-list">${studentRows}</div></section>
          <section class="classroom-panel classroom-content-panel"><div class="classroom-section-heading"><div><h2>Shared learning materials</h2><p>Share one of your processed lectures with enrolled students. They can open it in the existing RAG study workspace.</p></div></div>
            <form id="classroom-resource-form" class="classroom-form classroom-resource-form"><label>Choose your lecture<select name="lecture_id" id="classroom-resource-lecture" required><option value="">Loading your lectures...</option></select></label><button type="submit" class="btn">${ico("share-2")} Share lecture</button></form>
            <div class="classroom-resource-list">${(classroom.resources || []).length ? classroom.resources.map((resource) => `<div class="classroom-resource-row"><div><strong>${esc(resource.lecture_title)}</strong><small>${esc(resource.content_type || "lecture")} · ${Number(resource.num_chunks) || 0} indexed chunks · Shared ${esc(fmt(resource.shared_at))}</small></div><a class="ghost sm" href="#/workspace/${encodeURIComponent(resource.lecture_id)}">Open</a><button type="button" class="ghost sm danger" data-unshare-resource="${esc(resource.id)}">Unshare</button></div>`).join("") : `<p class="empty">No learning materials have been shared with this classroom.</p>`}</div>
          </section>
          <section class="classroom-panel classroom-content-panel"><div class="classroom-section-heading"><div><h2>Classroom announcements</h2><p>Post updates and important information for enrolled students.</p></div></div>
            <form id="classroom-announcement-form" class="classroom-form classroom-announcement-form"><label>Announcement title<input name="title" maxlength="120" required placeholder="e.g. Transformer lecture uploaded"></label><label class="classroom-full-row">Message<textarea name="body" maxlength="5000" rows="4" required placeholder="Write your announcement..."></textarea></label><label class="classroom-pin-label"><input type="checkbox" name="is_pinned"> Pin this announcement</label><button type="submit" class="btn">${ico("megaphone")} Publish announcement</button></form>
            <div class="classroom-announcement-list">${(classroom.announcements || []).length ? classroom.announcements.map((item) => `<article class="classroom-announcement-row"><div class="classroom-announcement-top"><strong>${esc(item.title)}</strong><span>${item.is_pinned ? "Pinned · " : ""}${esc(fmt(item.created_at))}</span></div><p>${esc(item.body)}</p><div class="classroom-row-actions"><button type="button" class="ghost sm" data-edit-announcement="${esc(item.id)}">Edit</button><button type="button" class="ghost sm danger" data-delete-announcement="${esc(item.id)}">Delete</button></div></article>`).join("") : `<p class="empty">No announcements have been published.</p>`}</div>
          </section>
          <section class="classroom-panel classroom-phase3-panel"><div class="classroom-section-heading"><div><h2>Student learning activity</h2><p>Recent activity on shared classroom lectures. Private uploads and Chat content are not shown.</p></div></div><div id="classroom-activity-feed"><p class="empty">Loading activity...</p></div></section>
          <section class="classroom-panel classroom-phase3-panel"><div class="classroom-section-heading"><div><h2>Quiz attempts</h2><p>Scores are calculated and saved by the server after students submit their answers.</p></div></div><div id="classroom-quiz-attempts"><p class="empty">Loading quiz attempts...</p></div></section>
          <section class="classroom-panel classroom-phase4-panel"><div class="classroom-section-heading"><div><h2>Classroom performance overview</h2><p>Analytics are calculated from saved classroom activity and server-graded quiz attempts. Activity counts reflect recorded actions, not time spent or proof of completion.</p></div><a class="btn btn-sm" href="${API}/api/faculty/classrooms/${encodeURIComponent(classroomId)}/reports/progress.csv">${ico("download")} Export class report</a></div><div id="classroom-analytics"><p class="empty">Loading classroom analytics...</p></div></section>
          <section id="classroom-student-report-panel" class="classroom-panel classroom-phase4-panel classroom-student-report" hidden><div class="classroom-section-heading"><div><h2 id="classroom-student-report-title">Student progress</h2><p id="classroom-student-report-subtitle">Individual activity and quiz performance.</p></div><div class="classroom-report-actions"><a id="classroom-student-report-download" class="btn btn-sm" href="#">${ico("download")} Export student report</a><button type="button" id="classroom-student-report-close" class="ghost sm">Close</button></div></div><div id="classroom-student-report-content"></div></section>
          <section class="classroom-panel classroom-phase5-panel"><div class="classroom-section-heading"><div><h2>AI weak-topic identification</h2><p>Classifies quiz questions into topics and highlights topics with at least three recorded answers and below 70% accuracy. Scores remain based on server-graded quiz results.</p></div><button type="button" id="classroom-analyze-weak-topics" class="btn btn-sm">${ico("sparkles")} Analyze topics</button></div><div id="classroom-weak-topics"><p class="empty">Loading topic analysis...</p></div></section>
          <section class="classroom-panel classroom-phase5-panel"><div class="classroom-section-heading"><div><h2>AI question paper generator</h2><p>Generate a faculty-only draft grounded in a lecture already shared with this classroom.</p></div></div>
            <form id="classroom-question-paper-form" class="classroom-form classroom-question-paper-form"><label>Source lecture<select name="lecture_id" required>${(classroom.resources || []).map((resource) => `<option value="${esc(resource.lecture_id)}">${esc(resource.lecture_title)}</option>`).join("") || `<option value="">Share a lecture first</option>`}</select></label><label>Paper title<input name="title" maxlength="160" value="${esc(`${classroom.subject || classroom.name} – Practice Paper`)}" required></label><label>Difficulty<select name="difficulty"><option value="mixed">Mixed</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label><label>Question type<select name="question_type"><option value="mixed">Mixed</option><option value="mcq">MCQ</option><option value="short_answer">Short answer</option><option value="long_answer">Long answer</option></select></label><label>Number of questions<input name="num_questions" type="number" min="1" max="12" value="5" required></label><label>Marks per question<input name="marks_per_question" type="number" min="1" max="20" value="2" required></label><button type="submit" class="btn" ${(classroom.resources || []).length ? "" : "disabled"}>${ico("file-text")} Generate draft</button></form>
            <div id="classroom-question-paper-result" class="classroom-phase5-output"></div><div id="classroom-question-paper-history"><p class="empty">Loading saved question papers...</p></div>
          </section>
          <section class="classroom-panel classroom-phase5-panel"><div class="classroom-section-heading"><div><h2>Classroom doubts and questions</h2><p>Student questions linked to this classroom. Faculty responses are visible to enrolled students.</p></div></div><div id="classroom-doubts-list"><p class="empty">Loading student questions...</p></div></section>
          <section class="classroom-panel classroom-phase5-panel"><div class="classroom-section-heading"><div><h2>Faculty intervention suggestions</h2><p>Transparent review prompts based on recorded quiz performance and tracked shared-resource activity. These are not diagnoses or attendance records.</p></div><button type="button" id="classroom-refresh-interventions" class="btn btn-sm">${ico("refresh-cw")} Refresh suggestions</button></div><div id="classroom-interventions"><p class="empty">Loading intervention suggestions...</p></div></section>
        </div>
      </section>`;

    const inviteForm = $("#classroom-invite-form");
    inviteForm.onsubmit = async (event) => {
      event.preventDefault();
      const submit = inviteForm.querySelector('button[type="submit"]');
      const formData = new FormData(inviteForm);
      const maxUses = Number(formData.get("max_uses"));
      submit.disabled = true;
      try {
        const invite = await post(`/faculty/classrooms/${encodeURIComponent(classroomId)}/invites`, {
          expires_in_days: Number(formData.get("expires_in_days")),
          max_uses: maxUses,
        });
        toast("Invitation code generated.");
        await viewFacultyClassroomDetail(classroomId, invite);
      } catch (error) {
        toast(error.message || "Could not generate invitation code.");
        submit.disabled = false;
      }
    };

    const resourceForm = $("#classroom-resource-form");
    const resourceSelect = $("#classroom-resource-lecture");
    const ownLectures = await api("/lectures");
    if (resourceSelect) {
      const existingLectureIds = new Set((classroom.resources || []).map((resource) => String(resource.lecture_id)));
      const available = ownLectures.filter((lecture) => !existingLectureIds.has(String(lecture.id)));
      resourceSelect.innerHTML = `<option value="">Select a lecture to share</option>${available.map((lecture) => `<option value="${esc(lecture.id)}">${esc(lecture.title)}</option>`).join("")}`;
      if (!available.length) resourceSelect.innerHTML = `<option value="">No unshared lectures available</option>`;
    }
    try {
      const activity = await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/activity?event_limit=60&attempt_limit=40`);
      if (startedAt !== routeSeq) return;
      const eventLabels = {
        lecture_opened: "Opened shared lecture",
        summary_accessed: "Accessed summary",
        detailed_notes_accessed: "Accessed detailed notes",
        quiz_generated: "Generated quiz",
        quiz_attempted: "Submitted quiz",
      };
      const eventFeed = $("#classroom-activity-feed");
      const attemptsFeed = $("#classroom-quiz-attempts");
      if (eventFeed) {
        const events = Array.isArray(activity.events) ? activity.events : [];
        eventFeed.innerHTML = events.length ? `<div class="classroom-phase3-list">${events.map((item) => {
          const title = item.metadata?.lecture_title || item.lecture_id || "Classroom lecture";
          const result = item.event_type === "quiz_attempted" && Number.isFinite(Number(item.metadata?.score))
            ? ` · ${Number(item.metadata.score)}/${Number(item.metadata.total) || 0}` : "";
          return `<article class="classroom-phase3-row"><div><strong>${esc(item.student_name || "Student")}</strong><small>${esc(eventLabels[item.event_type] || item.event_type)} · ${esc(title)}${result}</small></div><time>${esc(fmt(item.occurred_at))}</time></article>`;
        }).join("")}</div>` : `<p class="empty">No learning activity recorded yet. Activity appears when enrolled students use shared classroom lectures.</p>`;
      }
      if (attemptsFeed) {
        const attempts = Array.isArray(activity.quiz_attempts) ? activity.quiz_attempts : [];
        attemptsFeed.innerHTML = attempts.length ? `<div class="classroom-phase3-list">${attempts.map((item) => `<article class="classroom-phase3-row"><div><strong>${esc(item.student_name || "Student")}</strong><small>${esc(item.lecture_title || item.lecture_id || "Lecture")} · ${Number(item.question_count) || 0} questions</small></div><span class="classroom-score-value">${Number(item.score) || 0}/${Number(item.question_count) || 0} · ${Math.round(Number(item.percentage) || 0)}%</span><time>${esc(fmt(item.attempted_at))}</time></article>`).join("")}</div>` : `<p class="empty">No quiz attempts have been submitted yet.</p>`;
      }
    } catch (activityError) {
      const eventFeed = $("#classroom-activity-feed");
      const attemptsFeed = $("#classroom-quiz-attempts");
      if (eventFeed) eventFeed.innerHTML = `<p class="classroom-error">${esc(activityError.message || "Could not load activity.")}</p>`;
      if (attemptsFeed) attemptsFeed.innerHTML = `<p class="classroom-error">${esc(activityError.message || "Could not load quiz attempts.")}</p>`;
    }
    // Phase 4: read-only class and individual student analytics.
    try {
      const analytics = await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/analytics`);
      if (startedAt !== routeSeq) return;
      const target = $("#classroom-analytics");
      const overview = analytics.overview || {};
      const avg = overview.average_quiz_percentage == null ? "—" : `${Number(overview.average_quiz_percentage).toFixed(1)}%`;
      const kpis = [
        ["Enrolled students", overview.total_students || 0],
        ["Active in last 7 days", overview.active_students_7d || 0],
        ["Learning activity events", overview.total_activity_events || 0],
        ["Quiz attempts", overview.total_quiz_attempts || 0],
        ["Average quiz score", avg],
      ];
      const students = Array.isArray(analytics.students) ? analytics.students : [];
      const trend = Array.isArray(analytics.weekly_quiz_trend) ? analytics.weekly_quiz_trend : [];
      const distribution = Array.isArray(overview.score_distribution) ? overview.score_distribution : [];
      const activityByType = overview.activity_by_type || {};
      const activityLabels = {
        lecture_opened: "Opened shared lecture",
        summary_accessed: "Accessed Summary",
        detailed_notes_accessed: "Accessed Detailed Notes",
        quiz_generated: "Generated quiz",
        quiz_attempted: "Submitted quiz",
      };
      const activityBreakdown = Object.entries(activityByType).sort((a, b) => Number(b[1]) - Number(a[1]));
      const maxDistribution = Math.max(1, ...distribution.map((item) => Number(item.attempts) || 0));
      target.innerHTML = `
        <div class="classroom-analytics-kpis">${kpis.map(([label, value]) => `<article class="classroom-analytics-kpi"><small>${esc(label)}</small><strong>${esc(value)}</strong></article>`).join("")}</div>
        <div class="classroom-analytics-columns">
          <section class="classroom-analytics-subpanel"><h3>Weekly quiz performance</h3><p>Average score by the week of submission. Empty weeks mean no quiz attempts were recorded.</p>
            <div class="classroom-trend-list">${trend.map((item) => `<div class="classroom-trend-row"><span>${esc(fmt(`${item.week_start}T12:00:00`))}</span><div class="classroom-trend-track"><i style="width:${item.average_percentage == null ? 0 : Math.max(0, Math.min(100, Number(item.average_percentage)))}%"></i></div><strong>${item.average_percentage == null ? "—" : `${Number(item.average_percentage).toFixed(1)}%`}</strong><small>${Number(item.attempts) || 0} attempts</small></div>`).join("")}</div>
          </section>
          <section class="classroom-analytics-subpanel"><h3>Quiz score distribution</h3><p>Distribution of submitted quiz attempts, not student completion.</p>
            <div class="classroom-distribution-list">${distribution.map((item) => `<div class="classroom-distribution-row"><span>${esc(item.range)}</span><div class="classroom-distribution-track"><i style="width:${Math.max(0, Math.min(100, (Number(item.attempts) || 0) / maxDistribution * 100))}%"></i></div><strong>${Number(item.attempts) || 0}</strong></div>`).join("")}</div>
          </section>
          <section class="classroom-analytics-subpanel"><h3>Learning activity breakdown</h3><p>Tracked actions across currently enrolled students.</p>
            ${activityBreakdown.length ? `<div class="classroom-activity-breakdown">${activityBreakdown.map(([type, count]) => `<div><span>${esc(activityLabels[type] || type.replaceAll("_", " "))}</span><strong>${Number(count) || 0}</strong></div>`).join("")}</div>` : `<p class="empty">No tracked learning activity yet.</p>`}
          </section>
        </div>
        <section class="classroom-performance-table-wrap"><div class="classroom-section-heading"><div><h3>Student performance</h3><p>Open a student to view their individual report.</p></div></div>
          ${students.length ? `<div class="classroom-table-scroll"><table class="classroom-performance-table"><thead><tr><th>Student</th><th>Activity</th><th>Lectures</th><th>Quiz attempts</th><th>Average score</th><th>Latest score</th><th>Last active</th><th></th></tr></thead><tbody>${students.map((student) => `<tr><td><strong>${esc(student.display_name || "Student")}</strong><small>${esc(student.email || "")}</small></td><td>${Number(student.activity_count) || 0}</td><td>${Number(student.lectures_accessed) || 0}</td><td>${Number(student.quiz_attempts) || 0}</td><td>${student.average_quiz_percentage == null ? "—" : `${Number(student.average_quiz_percentage).toFixed(1)}%`}</td><td>${student.latest_quiz_percentage == null ? "—" : `${Number(student.latest_quiz_percentage).toFixed(1)}%`}</td><td>${student.last_active_at ? esc(fmt(student.last_active_at)) : "Never"}</td><td><button type="button" class="ghost sm" data-open-student-performance="${Number(student.id)}">View report</button></td></tr>`).join("")}</tbody></table></div>` : `<p class="empty">No enrolled students are available for analytics yet.</p>`}
        </section>`;

      target.querySelectorAll("[data-open-student-performance]").forEach((button) => {
        button.onclick = async () => {
          const studentId = Number(button.dataset.openStudentPerformance);
          const reportPanel = $("#classroom-student-report-panel");
          const reportTarget = $("#classroom-student-report-content");
          if (!studentId || !reportPanel || !reportTarget) return;
          button.disabled = true;
          reportTarget.innerHTML = `<p class="empty">Loading student report...</p>`;
          reportPanel.hidden = false;
          try {
            const report = await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/students/${studentId}/performance`);
            if (startedAt !== routeSeq) return;
            const profile = report.student || {};
            const performance = report.performance || {};
            $("#classroom-student-report-title").textContent = `${profile.display_name || "Student"} – Progress report`;
            $("#classroom-student-report-subtitle").textContent = `${profile.email || ""} · Joined ${fmt(profile.joined_at)}`;
            $("#classroom-student-report-download").href = `${API}/api/faculty/classrooms/${encodeURIComponent(classroomId)}/students/${studentId}/report.csv`;
            const activityRows = (report.recent_activity || []).map((event) => {
              const title = event.metadata?.lecture_title || event.lecture_id || "Shared lecture";
              return `<article class="classroom-phase3-row"><div><strong>${esc((event.event_type || "").replaceAll("_", " "))}</strong><small>${esc(title)}</small></div><time>${esc(fmt(event.occurred_at))}</time></article>`;
            }).join("");
            const quizRows = (report.quiz_attempts || []).map((attempt) => `<tr><td>${esc(attempt.lecture_title || attempt.lecture_id || "Lecture")}</td><td>${Number(attempt.score) || 0}/${Number(attempt.question_count) || 0}</td><td>${Number(attempt.percentage).toFixed(1)}%</td><td>${esc(fmt(attempt.attempted_at))}</td></tr>`).join("");
            reportTarget.innerHTML = `
              <div class="classroom-analytics-kpis classroom-student-kpis">
                <article class="classroom-analytics-kpi"><small>Activity events</small><strong>${Number(performance.activity_count) || 0}</strong></article>
                <article class="classroom-analytics-kpi"><small>Shared lectures accessed</small><strong>${Number(performance.lectures_accessed) || 0}</strong></article>
                <article class="classroom-analytics-kpi"><small>Quiz attempts</small><strong>${Number(performance.quiz_attempts) || 0}</strong></article>
                <article class="classroom-analytics-kpi"><small>Average quiz score</small><strong>${performance.average_quiz_percentage == null ? "—" : `${Number(performance.average_quiz_percentage).toFixed(1)}%`}</strong></article>
                <article class="classroom-analytics-kpi"><small>Activity in last 7 days</small><strong>${Number(performance.activity_count_7d) || 0}</strong></article>
                <article class="classroom-analytics-kpi"><small>Latest quiz score</small><strong>${performance.latest_quiz_percentage == null ? "—" : `${Number(performance.latest_quiz_percentage).toFixed(1)}%`}</strong></article>
              </div>
              <div class="classroom-analytics-columns">
                <section class="classroom-analytics-subpanel"><h3>Recent learning activity</h3>${activityRows ? `<div class="classroom-phase3-list">${activityRows}</div>` : `<p class="empty">No activity recorded for this student.</p>`}</section>
                <section class="classroom-analytics-subpanel"><h3>Quiz history</h3>${quizRows ? `<div class="classroom-table-scroll"><table class="classroom-performance-table"><thead><tr><th>Lecture</th><th>Score</th><th>Percentage</th><th>Date</th></tr></thead><tbody>${quizRows}</tbody></table></div>` : `<p class="empty">No quiz attempts recorded.</p>`}</section>
              </div>`;
            reportPanel.scrollIntoView({ behavior: "smooth", block: "start" });
          } catch (reportError) {
            reportTarget.innerHTML = `<p class="classroom-error">${esc(reportError.message || "Could not load student report.")}</p>`;
          } finally {
            button.disabled = false;
          }
        };
      });
    } catch (analyticsError) {
      const target = $("#classroom-analytics");
      if (target) target.innerHTML = `<p class="classroom-error">${esc(analyticsError.message || "Could not load classroom analytics.")}</p>`;
    }
    $("#classroom-student-report-close")?.addEventListener("click", () => {
      const panel = $("#classroom-student-report-panel");
      if (panel) panel.hidden = true;
    });

    const weakTopicsTarget = $("#classroom-weak-topics");
    const renderWeakTopics = (report = {}) => {
      const topics = Array.isArray(report.topics) ? report.topics : [];
      const unclassified = Number(report.unclassified_responses) || 0;
      const hasPending = Boolean(report.has_pending_classification ?? report.pending_classification_batch_remaining);
      if (!weakTopicsTarget) return;
      const statusNote = hasPending
        ? `<p class="classroom-phase5-footnote">Older quiz questions remain without a topic label. Select Analyze topics again to process the next small batch.</p>`
        : (unclassified ? `<p class="classroom-phase5-footnote">${unclassified} response(s) could not be reliably assigned to a topic and are excluded from topic accuracy.</p>` : "");
      weakTopicsTarget.innerHTML = topics.length ? `<div class="classroom-table-scroll"><table class="classroom-performance-table"><thead><tr><th>Topic</th><th>Accuracy</th><th>Correct / responses</th><th>Students affected</th><th>Review</th></tr></thead><tbody>${topics.map((item) => `<tr><td><strong>${esc(item.topic)}</strong><small>${esc((item.lecture_titles || []).slice(0, 2).join(", "))}</small></td><td>${Number(item.accuracy).toFixed(1)}%</td><td>${Number(item.correct_answers) || 0}/${Number(item.responses) || 0}</td><td>${Number(item.students_impacted) || 0}</td><td>${item.needs_attention ? `<span class="classroom-phase5-flag">Needs review</span>` : `<span class="classroom-phase5-muted">On track</span>`}</td></tr>`).join("")}</tbody></table></div><p class="classroom-phase5-footnote">A class topic is flagged only after at least 3 answers. Accuracy is calculated from saved quiz submissions; older unlabelled questions are classified by AI from the question content, not by changing their scores.</p>${statusNote}` : `<div class="classroom-empty"><strong>No topic-level quiz data yet</strong><p>Students need to submit quizzes. Select Analyze topics to classify legacy questions that were generated before topic labels were added.</p></div>${statusNote}`;
    };
    const loadWeakTopics = async () => {
      try { renderWeakTopics(await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/weak-topics`)); }
      catch (error) { if (weakTopicsTarget) weakTopicsTarget.innerHTML = `<p class="classroom-error">${esc(error.message || "Could not load topic analysis.")}</p>`; }
    };
    await loadWeakTopics();
    $("#classroom-analyze-weak-topics")?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "Analyzing...";
      try {
        const report = await post(`/faculty/classrooms/${encodeURIComponent(classroomId)}/weak-topics/analyze`, {});
        renderWeakTopics(report);
        toast(`${Number(report.newly_classified_questions) || 0} older quiz question(s) classified.`);
      } catch (error) {
        toast(error.message || "Could not analyze quiz topics.");
      } finally {
        button.disabled = false;
        button.innerHTML = `${ico("sparkles")} Analyze topics`;
      }
    });

    const paperResultTarget = $("#classroom-question-paper-result");
    const renderQuestionPaper = (paper) => {
      if (!paperResultTarget || !paper) return;
      const questions = Array.isArray(paper.questions) ? paper.questions : [];
      paperResultTarget.innerHTML = `<article class="classroom-paper-preview"><div class="classroom-section-heading"><div><h3>${esc(paper.title || "Question Paper")}</h3><p>${esc(paper.lecture_title || "Lecture")} · ${Number(paper.question_count) || questions.length} questions · ${Number(paper.total_marks) || 0} marks</p></div><span class="classroom-phase5-muted">Faculty-only draft</span></div><p>${esc(paper.instructions || "Answer all questions.")}</p>${questions.map((item) => `<section class="classroom-paper-question"><div><strong>Q${Number(item.number) || 0}. ${esc(item.question)}</strong><small>${esc(item.topic || "Topic") } · ${esc((item.type || "").replaceAll("_", " "))} · ${Number(item.marks) || 0} marks</small></div>${item.type === "mcq" ? `<div class="classroom-paper-options">${Object.entries(item.options || {}).map(([key, value]) => `<span><b>${esc(key)}.</b> ${esc(value)}</span>`).join("")}</div><details><summary>Answer and marking guide</summary><p><strong>Correct option:</strong> ${esc(item.correct_answer || "—")}</p><p>${esc(item.answer_guide || "")}</p></details>` : `<details><summary>Model answer / marking guide</summary><p>${esc(item.answer_guide || "")}</p></details>`}</section>`).join("")}</article>`;
    };
    const loadQuestionPaperHistory = async () => {
      const target = $("#classroom-question-paper-history");
      if (!target) return;
      try {
        const data = await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/question-papers`);
        const papers = data.papers || [];
        target.innerHTML = papers.length ? `<div class="classroom-paper-history"><h3>Saved drafts</h3>${papers.map((paper) => `<button type="button" class="classroom-paper-history-row" data-open-question-paper="${esc(paper.id)}"><span><strong>${esc(paper.title)}</strong><small>${esc(paper.lecture_title)} · ${Number(paper.question_count) || 0} questions · ${Number(paper.total_marks) || 0} marks</small></span><time>${esc(fmt(paper.created_at))}</time></button>`).join("")}</div>` : `<p class="empty">No question papers generated yet.</p>`;
        target.querySelectorAll("[data-open-question-paper]").forEach((button) => {
          button.onclick = async () => {
            button.disabled = true;
            try { renderQuestionPaper(await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/question-papers/${encodeURIComponent(button.dataset.openQuestionPaper)}`)); }
            catch (error) { toast(error.message || "Could not open this question paper."); }
            finally { button.disabled = false; }
          };
        });
      } catch (error) { target.innerHTML = `<p class="classroom-error">${esc(error.message || "Could not load question-paper history.")}</p>`; }
    };
    await loadQuestionPaperHistory();
    const questionPaperForm = $("#classroom-question-paper-form");
    questionPaperForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const formData = new FormData(form);
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      if (paperResultTarget) paperResultTarget.innerHTML = `<p class="empty">Generating a lecture-grounded question paper...</p>`;
      try {
        const paper = await post(`/faculty/classrooms/${encodeURIComponent(classroomId)}/question-papers`, {
          lecture_id: String(formData.get("lecture_id") || ""),
          title: String(formData.get("title") || "Question Paper").trim(),
          difficulty: String(formData.get("difficulty") || "mixed"),
          question_type: String(formData.get("question_type") || "mixed"),
          num_questions: Number(formData.get("num_questions") || 5),
          marks_per_question: Number(formData.get("marks_per_question") || 2),
        });
        renderQuestionPaper(paper);
        await loadQuestionPaperHistory();
        toast("Question paper draft generated.");
      } catch (error) {
        if (paperResultTarget) paperResultTarget.innerHTML = `<p class="classroom-error">${esc(error.message || "Could not generate the question paper.")}</p>`;
      } finally { submit.disabled = false; }
    });

    const doubtsTarget = $("#classroom-doubts-list");
    const loadFacultyDoubts = async () => {
      if (!doubtsTarget) return;
      try {
        const data = await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/doubts`);
        const doubts = data.doubts || [];
        doubtsTarget.innerHTML = doubts.length ? `<div class="classroom-phase5-list">${doubts.map((item) => `<article class="classroom-doubt-card"><div class="classroom-phase5-card-head"><div><strong>${esc(item.title)}</strong><small>Asked by ${esc(item.student_name || "Student")} · ${esc(fmt(item.created_at))}${item.lecture_id ? ` · Lecture ${esc(item.lecture_id)}` : ""}</small></div><span class="classroom-status">${esc(item.status)}</span></div><p>${esc(item.body)}</p>${item.faculty_response ? `<div class="classroom-doubt-response"><strong>Faculty response</strong><p>${esc(item.faculty_response)}</p></div>` : ""}<form class="classroom-doubt-reply-form" data-doubt-reply-form="${esc(item.id)}"><label>Faculty response<textarea name="response" rows="2" maxlength="5000" required>${esc(item.faculty_response || "")}</textarea></label><label>Status<select name="status"><option value="answered" ${item.status === "answered" ? "selected" : ""}>Answered</option><option value="resolved" ${item.status === "resolved" ? "selected" : ""}>Resolved</option></select></label><button class="btn btn-sm" type="submit">Save response</button></form></article>`).join("")}</div>` : `<div class="classroom-empty"><strong>No student questions yet</strong><p>Questions submitted from the student classroom will appear here.</p></div>`;
        doubtsTarget.querySelectorAll("[data-doubt-reply-form]").forEach((form) => {
          form.onsubmit = async (event) => {
            event.preventDefault();
            const data = new FormData(form);
            const button = form.querySelector('button[type="submit"]');
            button.disabled = true;
            try {
              await send("PATCH", `/faculty/classrooms/${encodeURIComponent(classroomId)}/doubts/${encodeURIComponent(form.dataset.doubtReplyForm)}`, { response: String(data.get("response") || "").trim(), status: String(data.get("status") || "answered") });
              toast("Faculty response saved.");
              await loadFacultyDoubts();
            } catch (error) { toast(error.message || "Could not save this response."); button.disabled = false; }
          };
        });
      } catch (error) { doubtsTarget.innerHTML = `<p class="classroom-error">${esc(error.message || "Could not load classroom questions.")}</p>`; }
    };
    await loadFacultyDoubts();

    const interventionsTarget = $("#classroom-interventions");
    const loadInterventions = async () => {
      if (!interventionsTarget) return;
      try {
        const data = await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/interventions`);
        const items = data.interventions || [];
        const statusOptions = (value) => ["open", "in_progress", "resolved", "dismissed"].map((status) => `<option value="${status}" ${value === status ? "selected" : ""}>${status.replaceAll("_", " ")}</option>`).join("");
        interventionsTarget.innerHTML = items.length ? `<p class="classroom-phase5-footnote">${esc(data.notice || "Review each suggestion before taking action.")}</p><div class="classroom-phase5-list">${items.map((item, index) => `<article class="classroom-intervention-card"><div class="classroom-phase5-card-head"><div><strong>${esc(item.student_name)}</strong><small>${esc(item.student_email || "")} · ${esc(item.reason_code.replaceAll("_", " "))}</small></div><span class="classroom-phase5-severity ${esc(item.severity)}">${esc(item.severity)} priority</span></div><p>${esc(item.summary)}</p>${item.recommended_actions?.length ? `<ul>${item.recommended_actions.map((action) => `<li>${esc(action)}</li>`).join("")}</ul>` : ""}<form class="classroom-intervention-form" data-intervention-index="${index}"><label>Follow-up status<select name="status">${statusOptions(item.status)}</select></label><label>Faculty note<textarea name="faculty_note" rows="2" maxlength="2000">${esc(item.faculty_note || "")}</textarea></label><button class="btn btn-sm" type="submit">Save follow-up</button></form></article>`).join("")}</div>` : `<div class="classroom-empty"><strong>No intervention suggestions right now</strong><p>Suggestions appear when enough quiz or recorded classroom activity data is available.</p></div>`;
        interventionsTarget.querySelectorAll("[data-intervention-index]").forEach((form) => {
          form.onsubmit = async (event) => {
            event.preventDefault();
            const item = items[Number(form.dataset.interventionIndex)];
            if (!item) return;
            const data = new FormData(form);
            const button = form.querySelector('button[type="submit"]');
            button.disabled = true;
            try {
              await send("PATCH", `/faculty/classrooms/${encodeURIComponent(classroomId)}/interventions/${item.student_user_id}/${encodeURIComponent(item.reason_code)}`, { status: String(data.get("status") || "open"), faculty_note: String(data.get("faculty_note") || "").trim() });
              toast("Intervention follow-up saved.");
              await loadInterventions();
            } catch (error) { toast(error.message || "Could not save intervention follow-up."); button.disabled = false; }
          };
        });
      } catch (error) { interventionsTarget.innerHTML = `<p class="classroom-error">${esc(error.message || "Could not load intervention suggestions.")}</p>`; }
    };
    await loadInterventions();
    $("#classroom-refresh-interventions")?.addEventListener("click", loadInterventions);

    if (resourceForm) resourceForm.onsubmit = async (event) => {
      event.preventDefault();
      const submit = resourceForm.querySelector('button[type="submit"]');
      const lectureId = String(new FormData(resourceForm).get("lecture_id") || "");
      if (!lectureId) return;
      submit.disabled = true;
      try {
        await post(`/faculty/classrooms/${encodeURIComponent(classroomId)}/resources`, { lecture_id: lectureId });
        toast("Lecture shared with this classroom.");
        await viewFacultyClassroomDetail(classroomId);
      } catch (error) {
        toast(error.message || "Could not share this lecture.");
        submit.disabled = false;
      }
    };
    $("#view").querySelectorAll("[data-unshare-resource]").forEach((button) => {
      button.onclick = async () => {
        if (!confirm("Remove this learning material from the classroom? Students will lose access through this classroom.")) return;
        button.disabled = true;
        try {
          await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/resources/${encodeURIComponent(button.dataset.unshareResource)}`, { method: "DELETE" });
          toast("Learning material removed from classroom.");
          await viewFacultyClassroomDetail(classroomId);
        } catch (error) {
          toast(error.message);
          button.disabled = false;
        }
      };
    });

    const announcementForm = $("#classroom-announcement-form");
    if (announcementForm) announcementForm.onsubmit = async (event) => {
      event.preventDefault();
      const submit = announcementForm.querySelector('button[type="submit"]');
      const formData = new FormData(announcementForm);
      submit.disabled = true;
      try {
        await post(`/faculty/classrooms/${encodeURIComponent(classroomId)}/announcements`, {
          title: String(formData.get("title") || "").trim(),
          body: String(formData.get("body") || "").trim(),
          is_pinned: formData.has("is_pinned"),
        });
        toast("Announcement published.");
        await viewFacultyClassroomDetail(classroomId);
      } catch (error) {
        toast(error.message || "Could not publish announcement.");
        submit.disabled = false;
      }
    };
    $("#view").querySelectorAll("[data-edit-announcement]").forEach((button) => {
      button.onclick = async () => {
        const item = (classroom.announcements || []).find((entry) => entry.id === button.dataset.editAnnouncement);
        if (!item) return;
        const title = prompt("Edit announcement title", item.title);
        if (title === null) return;
        const body = prompt("Edit announcement message", item.body);
        if (body === null) return;
        const isPinned = confirm("Keep this announcement pinned? Choose Cancel for not pinned.");
        button.disabled = true;
        try {
          await send("PATCH", `/faculty/classrooms/${encodeURIComponent(classroomId)}/announcements/${encodeURIComponent(item.id)}`, {
            title: title.trim(), body: body.trim(), is_pinned: isPinned,
          });
          toast("Announcement updated.");
          await viewFacultyClassroomDetail(classroomId);
        } catch (error) {
          toast(error.message);
          button.disabled = false;
        }
      };
    });
    $("#view").querySelectorAll("[data-delete-announcement]").forEach((button) => {
      button.onclick = async () => {
        if (!confirm("Delete this classroom announcement?")) return;
        button.disabled = true;
        try {
          await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/announcements/${encodeURIComponent(button.dataset.deleteAnnouncement)}`, { method: "DELETE" });
          toast("Announcement deleted.");
          await viewFacultyClassroomDetail(classroomId);
        } catch (error) {
          toast(error.message);
          button.disabled = false;
        }
      };
    });

    $("#view").querySelector("[data-copy-classroom-code]")?.addEventListener("click", (event) => {
      copyText(event.currentTarget.dataset.copyClassroomCode, "Invitation code copied");
    });
    $("#view").querySelectorAll("[data-revoke-invite]").forEach((button) => {
      button.onclick = async () => {
        if (!confirm("Revoke this invitation code? Students will no longer be able to use it.")) return;
        button.disabled = true;
        try {
          await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/invites/${encodeURIComponent(button.dataset.revokeInvite)}`, { method: "DELETE" });
          toast("Invitation code revoked.");
          await viewFacultyClassroomDetail(classroomId);
        } catch (error) {
          toast(error.message);
          button.disabled = false;
        }
      };
    });
    $("#view").querySelectorAll("[data-remove-student]").forEach((button) => {
      button.onclick = async () => {
        if (!confirm("Remove this student from the classroom?")) return;
        button.disabled = true;
        try {
          await api(`/faculty/classrooms/${encodeURIComponent(classroomId)}/students/${button.dataset.removeStudent}`, { method: "DELETE" });
          toast("Student removed from classroom.");
          await viewFacultyClassroomDetail(classroomId);
        } catch (error) {
          toast(error.message);
          button.disabled = false;
        }
      };
    });
  } catch (error) {
    if (startedAt !== routeSeq) return;
    $("#view").innerHTML = `<section class="classrooms-page"><a class="classroom-back-link" href="#/classrooms">${ico("arrow-left")} All classrooms</a><p class="classroom-error" role="alert">${esc(error.message)}</p></section>`;
  }
}

async function viewStudentClassrooms() {
  const startedAt = routeSeq;
  updateShell();
  $("#view").innerHTML = `
    <section class="classrooms-page">
      <header class="page-head"><div><div class="eyebrow">STUDENT WORKSPACE</div><h1>My Classrooms</h1><p>Join a faculty classroom to connect with its shared learning space.</p></div></header>
      <section class="classroom-create-panel classroom-join-panel"><div class="classroom-section-heading"><div><h2>Join a classroom</h2><p>Enter the invitation code provided by your faculty member.</p></div></div>
        <form id="classroom-join-form" class="classroom-join-form"><label>Invitation code<input name="code" maxlength="32" required autocomplete="off" placeholder="CSD-ABCDE-FGHIJ"></label><button type="submit" class="btn">Join classroom</button></form><p id="classroom-join-status" class="classroom-form-status" role="status"></p>
      </section>
      <section class="classroom-list-section"><div class="classroom-section-heading"><div><h2>Your enrolled classrooms</h2><p>These classrooms are linked to your student account.</p></div></div><div id="student-classroom-list"><p class="empty">Loading classrooms...</p></div></section>
    </section>`;

  $("#classroom-join-form").onsubmit = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector('button[type="submit"]');
    const status = $("#classroom-join-status");
    submit.disabled = true;
    status.textContent = "Joining...";
    try {
      const result = await post("/classrooms/join", { code: String(new FormData(form).get("code") || "").trim() });
      status.textContent = result.already_member ? `You are already enrolled in ${result.classroom_name}.` : `You joined ${result.classroom_name}.`;
      toast(result.already_member ? "Already enrolled." : "Classroom joined.");
      form.reset();
      await viewStudentClassrooms();
      const nextStatus = $("#classroom-join-status");
      if (nextStatus) nextStatus.textContent = status.textContent;
    } catch (error) {
      status.textContent = error.message || "Could not join classroom.";
    } finally {
      submit.disabled = false;
    }
  };

  try {
    const classrooms = await api("/classrooms");
    if (startedAt !== routeSeq) return;
    const target = $("#student-classroom-list");
    if (!classrooms.length) {
      target.innerHTML = `<div class="classroom-empty"><div class="classroom-empty-icon">${ico("users")}</div><strong>You haven't joined a classroom</strong><p>Ask your faculty member for an invitation code to get started.</p></div>`;
      return;
    }
    target.innerHTML = `<div class="classroom-card-grid">${classrooms.map((item) => `
      <article class="classroom-card student-classroom-card"><div class="classroom-card-top"><span class="classroom-card-icon">${ico("book-open")}</span><span class="classroom-status">Enrolled</span></div><h3>${esc(item.name)}</h3><p class="classroom-subject">${esc(item.subject)}</p><div class="classroom-meta">${[item.department, item.semester, item.academic_year].filter(Boolean).map((value) => `<span>${esc(value)}</span>`).join("")}</div><div class="classroom-faculty-label">Faculty: <strong>${esc(item.faculty_name)}</strong></div><small class="classroom-joined-date">Joined ${esc(fmt(item.joined_at))}</small><a class="btn btn-sm" href="#/classrooms/${encodeURIComponent(item.id)}">Open classroom ${ico("arrow-right")}</a></article>`).join("")}</div>`;
  } catch (error) {
    if (startedAt !== routeSeq) return;
    $("#student-classroom-list").innerHTML = `<p class="classroom-error" role="alert">${esc(error.message)}</p>`;
  }
}

async function viewStudentClassroomDetail(classroomId) {
  const startedAt = routeSeq;
  updateShell();
  $("#view").innerHTML = `<section class="classrooms-page"><a class="classroom-back-link" href="#/classrooms">${ico("arrow-left")} My classrooms</a><p class="empty">Loading classroom resources...</p></section>`;
  try {
    const classroom = await api(`/classrooms/${encodeURIComponent(classroomId)}`);
    if (startedAt !== routeSeq) return;
    const resources = classroom.resources || [];
    const announcements = classroom.announcements || [];
    const resourceRows = resources.length ? resources.map((resource) => `
      <article class="classroom-resource-card"><div class="classroom-resource-card-icon">${ico("file-text")}</div><div class="classroom-resource-card-copy"><strong>${esc(resource.lecture_title)}</strong><small>${esc(resource.content_type || "lecture")} · ${Number(resource.num_chunks) || 0} indexed chunks · Shared ${esc(fmt(resource.shared_at))}</small></div><a class="btn btn-sm" href="#/workspace/${encodeURIComponent(resource.lecture_id)}">Open study space ${ico("arrow-right")}</a></article>`).join("") : `<div class="classroom-empty"><strong>No shared learning materials yet</strong><p>Your faculty member has not shared any lectures with this classroom.</p></div>`;
    const announcementRows = announcements.length ? announcements.map((item) => `
      <article class="classroom-student-announcement ${item.is_pinned ? "is-pinned" : ""}"><div class="classroom-announcement-top"><strong>${esc(item.title)}</strong><span>${item.is_pinned ? "Pinned · " : ""}${esc(fmt(item.created_at))}</span></div><p>${esc(item.body)}</p><small>Posted by ${esc(item.faculty_name || classroom.faculty_name || "Faculty")}</small></article>`).join("") : `<div class="classroom-empty"><strong>No announcements yet</strong><p>New classroom updates from your faculty member will appear here.</p></div>`;
    $("#view").innerHTML = `
      <section class="classrooms-page">
        <a class="classroom-back-link" href="#/classrooms">${ico("arrow-left")} My classrooms</a>
        <header class="classroom-detail-head"><div><div class="eyebrow">CLASSROOM LEARNING SPACE</div><h1>${esc(classroom.name)}</h1><p>${esc(classroom.subject)}${classroom.department ? ` · ${esc(classroom.department)}` : ""}</p><div class="classroom-meta">${[classroom.semester, classroom.academic_year].filter(Boolean).map((value) => `<span>${esc(value)}</span>`).join("")}</div><div class="classroom-faculty-label">Faculty: <strong>${esc(classroom.faculty_name || "Faculty")}</strong></div></div><div class="classroom-detail-count"><strong>${resources.length}</strong><span>Shared resources</span></div></header>
        <aside class="classroom-activity-notice" role="note"><strong>Classroom learning activity and questions</strong><p>For shared classroom lectures, your faculty can see when you open the lecture, access Summary or Detailed Notes, generate a quiz, and submit quiz scores. These records also appear in classroom analytics and your individual progress report for the faculty member who owns this classroom. Questions you post in Classroom doubts, including your name and any faculty response, are visible to faculty and currently enrolled classmates. AI topic labels may be generated from quiz questions to group results; saved correctness and scores are not changed. These records describe recorded actions and submitted quizzes, not time spent, attendance, or proof of completion. Private uploads and Chat conversation text are not included in faculty reporting. Your Chat questions and answers are saved privately to your account and are not visible to faculty or classmates.</p></aside>
        <section class="classroom-panel classroom-student-content-panel"><div class="classroom-section-heading"><div><h2>Shared learning materials</h2><p>Open any resource to use the existing Summary, Detailed Notes, Chat and Quiz tools.</p></div></div><div class="classroom-student-resource-list">${resourceRows}</div></section>
        <section class="classroom-panel classroom-student-content-panel"><div class="classroom-section-heading"><div><h2>Announcements</h2><p>Updates and information published by your faculty member.</p></div></div><div class="classroom-student-announcement-list">${announcementRows}</div></section>
        <section class="classroom-panel classroom-student-content-panel classroom-phase5-panel"><div class="classroom-section-heading"><div><h2>Classroom doubts and questions</h2><p>Ask a question about a shared lecture. Your question and the faculty response are visible to enrolled classmates.</p></div></div>
          <form id="student-classroom-doubt-form" class="classroom-form classroom-student-doubt-form"><label>Question title<input name="title" maxlength="160" required placeholder="e.g. Difference between BFS and DFS"></label><label>Related shared lecture<select name="lecture_id"><option value="">General classroom question</option>${resources.map((resource) => `<option value="${esc(resource.lecture_id)}">${esc(resource.lecture_title)}</option>`).join("")}</select></label><label class="classroom-full-row">Describe your doubt<textarea name="body" rows="4" maxlength="5000" required placeholder="Explain what you are finding difficult..."></textarea></label><button type="submit" class="btn">${ico("message-circle")} Submit question</button></form>
          <div id="student-classroom-doubts"><p class="empty">Loading classroom questions...</p></div>
        </section>
      </section>`;

    const studentDoubtsTarget = $("#student-classroom-doubts");
    const loadStudentDoubts = async () => {
      if (!studentDoubtsTarget) return;
      try {
        const data = await api(`/classrooms/${encodeURIComponent(classroomId)}/doubts`);
        const doubts = data.doubts || [];
        studentDoubtsTarget.innerHTML = doubts.length ? `<div class="classroom-phase5-list">${doubts.map((item) => `<article class="classroom-doubt-card"><div class="classroom-phase5-card-head"><div><strong>${esc(item.title)}</strong><small>Asked by ${esc(item.student_name || "Student")} · ${esc(fmt(item.created_at))}</small></div><span class="classroom-status">${esc(item.status)}</span></div><p>${esc(item.body)}</p>${item.faculty_response ? `<div class="classroom-doubt-response"><strong>Faculty response${item.faculty_name ? ` · ${esc(item.faculty_name)}` : ""}</strong><p>${esc(item.faculty_response)}</p></div>` : `<p class="classroom-phase5-footnote">Waiting for a faculty response.</p>`}</article>`).join("")}</div>` : `<div class="classroom-empty"><strong>No questions have been posted yet</strong><p>Be the first to ask a classroom question.</p></div>`;
      } catch (error) { studentDoubtsTarget.innerHTML = `<p class="classroom-error">${esc(error.message || "Could not load classroom questions.")}</p>`; }
    };
    const studentDoubtForm = $("#student-classroom-doubt-form");
    studentDoubtForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = new FormData(form);
      const button = form.querySelector('button[type="submit"]');
      button.disabled = true;
      try {
        await post(`/classrooms/${encodeURIComponent(classroomId)}/doubts`, {
          title: String(data.get("title") || "").trim(),
          body: String(data.get("body") || "").trim(),
          lecture_id: String(data.get("lecture_id") || "") || null,
        });
        toast("Your classroom question was submitted.");
        form.reset();
        await loadStudentDoubts();
      } catch (error) { toast(error.message || "Could not submit your question."); }
      finally { button.disabled = false; }
    });
    await loadStudentDoubts();
  } catch (error) {
    if (startedAt !== routeSeq) return;
    $("#view").innerHTML = `<section class="classrooms-page"><a class="classroom-back-link" href="#/classrooms">${ico("arrow-left")} My classrooms</a><p class="classroom-error" role="alert">${esc(error.message || "Could not load this classroom.")}</p></section>`;
  }
}

function viewSettings() {
  const selected = (key, value) => appSettings[key] === value ? "selected" : "";
  const checked = (key) => appSettings[key] ? "checked" : "";
  const role = String(currentUser?.role || "user");
  const roleLabel = role.charAt(0).toUpperCase() + role.slice(1);
  const email = currentUser?.email || "Not available";
  const displayName = currentUser?.display_name || "Account";
  $("#view").innerHTML = `
    <section class="settings-page">
      <header class="settings-page-head">
        <div><p class="eyebrow">YOUR WORKSPACE</p><h1>Settings</h1><p>Personalize how Campus Study Desk looks and how your study assistant responds.</p></div>
        <div class="settings-page-actions"><button type="button" class="ghost" id="export-settings">Export settings</button><button type="button" class="ghost" id="reset-settings">Reset defaults</button></div>
      </header>
      <p class="settings-save-status" id="settings-save-status" role="status">Preferences are saved automatically in this browser.</p>
      <div class="settings-sections">
        <section class="settings-card" aria-labelledby="settings-appearance-title">
          <header class="settings-card-head"><span class="settings-icon">${ico("sun")}</span><div><h2 id="settings-appearance-title">Appearance & display</h2><p>Make the interface comfortable to use.</p></div></header>
          <div class="settings-rows">
            <div class="settings-row"><div class="settings-row-copy"><strong>Colour theme</strong><small>Choose the theme used across the application.</small></div><label class="settings-field"><span class="sr-only">Colour theme</span><select data-setting="themeMode"><option value="system" ${selected("themeMode", "system")}>Use device setting</option><option value="light" ${selected("themeMode", "light")}>Light</option><option value="dark" ${selected("themeMode", "dark")}>Dark</option></select></label></div>
            <div class="settings-row"><div class="settings-row-copy"><strong>Reading text size</strong><small>Adjust text in chat answers and generated notes.</small></div><label class="settings-field"><span class="sr-only">Reading text size</span><select data-setting="textSize"><option value="small" ${selected("textSize", "small")}>Small</option><option value="standard" ${selected("textSize", "standard")}>Standard</option><option value="large" ${selected("textSize", "large")}>Large</option></select></label></div>
            <label class="settings-row settings-toggle-row"><span class="settings-row-copy"><strong>Reduce motion</strong><small>Reduce non-essential animations and transitions.</small></span><span class="settings-switch"><input type="checkbox" data-setting="reduceMotion" ${checked("reduceMotion")}><i aria-hidden="true"></i></span></label>
          </div>
        </section>
        <section class="settings-card" aria-labelledby="settings-study-title">
          <header class="settings-card-head"><span class="settings-icon">${ico("brain")}</span><div><h2 id="settings-study-title">Study preferences</h2><p>Set defaults for future study assistant answers.</p></div></header>
          <div class="settings-rows">
            <div class="settings-row"><div class="settings-row-copy"><strong>Answer language</strong><small>Auto follows the language of your question.</small></div><label class="settings-field"><span class="sr-only">Answer language</span><select data-setting="responseLanguage"><option value="auto" ${selected("responseLanguage", "auto")}>Follow my question</option><option value="English" ${selected("responseLanguage", "English")}>English</option><option value="Hindi" ${selected("responseLanguage", "Hindi")}>Hindi</option><option value="Hinglish" ${selected("responseLanguage", "Hinglish")}>Hinglish</option></select></label></div>
            <div class="settings-row"><div class="settings-row-copy"><strong>Explanation style</strong><small>Choose how an answer is explained.</small></div><label class="settings-field"><span class="sr-only">Explanation style</span><select data-setting="responseStyle"><option value="balanced" ${selected("responseStyle", "balanced")}>Balanced</option><option value="simple" ${selected("responseStyle", "simple")}>Beginner friendly</option><option value="exam" ${selected("responseStyle", "exam")}>Exam-oriented</option><option value="step_by_step" ${selected("responseStyle", "step_by_step")}>Step by step</option></select></label></div>
            <div class="settings-row"><div class="settings-row-copy"><strong>Answer length</strong><small>Control the default level of detail.</small></div><label class="settings-field"><span class="sr-only">Answer length</span><select data-setting="responseLength"><option value="concise" ${selected("responseLength", "concise")}>Concise</option><option value="standard" ${selected("responseLength", "standard")}>Standard</option><option value="detailed" ${selected("responseLength", "detailed")}>Detailed</option></select></label></div>
            <label class="settings-row settings-toggle-row"><span class="settings-row-copy"><strong>Show lecture sources in chat</strong><small>Show supporting passages attached to assistant answers.</small></span><span class="settings-switch"><input type="checkbox" data-setting="showSources" ${checked("showSources")}><i aria-hidden="true"></i></span></label>
          </div>
        </section>
        <section class="settings-card" aria-labelledby="settings-library-title">
          <header class="settings-card-head"><span class="settings-icon">${ico("library")}</span><div><h2 id="settings-library-title">Lecture library & quizzes</h2><p>Choose the defaults used when you open your study tools.</p></div></header>
          <div class="settings-rows">
            <div class="settings-row"><div class="settings-row-copy"><strong>Default lecture sorting</strong><small>Applied when you open My Lectures.</small></div><label class="settings-field"><span class="sr-only">Default lecture sorting</span><select data-setting="librarySort"><option value="date" ${selected("librarySort", "date")}>Newest first</option><option value="name" ${selected("librarySort", "name")}>Name (A–Z)</option><option value="chunks" ${selected("librarySort", "chunks")}>Most chunks first</option></select></label></div>
            <div class="settings-row"><div class="settings-row-copy"><strong>Default quiz size</strong><small>Choose the initial question count in Quiz.</small></div><label class="settings-field"><span class="sr-only">Default quiz size</span><select data-setting="quizQuestionCount"><option value="3" ${selected("quizQuestionCount", 3)}>3 questions</option><option value="5" ${selected("quizQuestionCount", 5)}>5 questions</option><option value="8" ${selected("quizQuestionCount", 8)}>8 questions</option><option value="10" ${selected("quizQuestionCount", 10)}>10 questions</option></select></label></div>
          </div>
        </section>
        <section class="settings-card" aria-labelledby="settings-account-title">
          <header class="settings-card-head"><span class="settings-icon">${ico("shield-check")}</span><div><h2 id="settings-account-title">Account & privacy</h2><p>Review your signed-in account and important data information.</p></div></header>
          <div class="settings-rows">
            <form class="settings-display-name-form" id="display-name-form">
              <div class="settings-row-copy"><label for="display-name-input"><strong>Display name</strong></label><small>Change the name shown across your account, classrooms and reports.</small></div>
              <div class="settings-display-name-controls"><input id="display-name-input" name="display_name" type="text" value="${esc(displayName)}" minlength="1" maxlength="100" autocomplete="name" required aria-describedby="display-name-help"><button type="submit" class="btn btn-sm" id="save-display-name">Save name</button></div>
              <small class="settings-display-name-help" id="display-name-help">Use 1–100 characters. Extra spaces at the beginning or end are removed.</small>
            </form>
            <div class="settings-row"><div class="settings-row-copy"><strong>Email address</strong><small>${esc(email)}</small></div><span class="settings-readonly">${ico("mail")}</span></div>
            <div class="settings-row"><div class="settings-row-copy"><strong>Account role</strong><small>${esc(roleLabel)}</small></div><span class="settings-role">${esc(roleLabel)}</span></div>
            <div class="settings-links"><a href="#/privacy">Privacy policy ${ico("arrow-up-right")}</a><a href="#/terms">Terms and conditions ${ico("arrow-up-right")}</a>${role === "admin" ? '<a href="#/admin">Administration ' + ico("arrow-up-right") + '</a>' : ""}</div>
          </div>
          <p class="settings-footnote">These preferences are stored in this browser. They do not change your account credentials or server configuration.</p>
        </section>
      </div>
    </section>`;

  const status = $("#settings-save-status");
  const setStatus = (message = "Saved in this browser") => { if (status) status.textContent = message; };
  const displayNameForm = $("#display-name-form");
  displayNameForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#display-name-input");
    const button = $("#save-display-name");
    const display_name = String(input?.value || "").trim();
    if (!display_name || display_name.length > 100) {
      input?.setCustomValidity("Enter a display name containing 1 to 100 characters.");
      input?.reportValidity();
      return;
    }
    input?.setCustomValidity("");
    if (button) button.disabled = true;
    setStatus("Updating your display name…");
    try {
      const result = await send("PATCH", "/auth/profile", { display_name });
      currentUser = result.user;
      updateShell();
      if (input) input.value = currentUser.display_name;
      setStatus("Display name updated successfully.");
      toast("Display name updated");
    } catch (error) {
      setStatus(error.message || "Could not update your display name.");
      toast(error.message || "Could not update your display name.");
    } finally {
      if (button) button.disabled = false;
    }
  });
  document.querySelectorAll("[data-setting]").forEach((control) => {
    control.addEventListener("change", () => {
      const key = control.dataset.setting;
      let value = control.type === "checkbox" ? control.checked : control.value;
      if (key === "quizQuestionCount") value = Number(value);
      if (Object.prototype.hasOwnProperty.call(SETTING_OPTIONS, key) && !SETTING_OPTIONS[key].includes(value)) return;
      if (["reduceMotion", "showSources"].includes(key) && typeof value !== "boolean") return;
      if (!Object.prototype.hasOwnProperty.call(SETTINGS_DEFAULTS, key)) return;
      appSettings[key] = value;
      persistSettings();
      setStatus("Saved in this browser");
    });
  });
  $("#export-settings").onclick = () => {
    const payload = { application: "Campus Study Desk", exported_at: new Date().toISOString(), preferences: appSettings };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "campus-study-desk-settings.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast("Settings export created");
  };
  $("#reset-settings").onclick = () => {
    if (!confirm("Reset all preferences to their default values?")) return;
    appSettings = { ...SETTINGS_DEFAULTS };
    persistSettings();
    viewSettings();
    toast("Settings reset to defaults");
  };
}

function viewLegalPage(page) {
  const isPrivacy = page === "privacy";
  const title = isPrivacy ? "Privacy policy" : "Terms and conditions";
  const intro = isPrivacy
    ? "This policy explains how Campus Study Desk handles information when you upload lecture material or use its study tools. The deployed operator must confirm the details below before making the service public."
    : "These terms cover your use of Campus Study Desk, including student study tools, faculty classroom management, classroom questions, AI-generated study and assessment drafts, progress analytics, and evaluation tools. The deployed operator must confirm the details below before making the service public.";
  const privacySections = `
    <section><h2>1. Information the service processes</h2><p>The application can process account details, classroom names and subject details, classroom membership records, invitation-code usage metadata, classroom resource-sharing records, classroom announcements, student classroom learning activity events (shared lecture opens, Summary and Detailed Notes access, quiz generation and submitted quiz scores), server-graded quiz attempt records, faculty classroom performance aggregates and CSV progress reports derived from those activity and quiz records, student classroom doubt posts and faculty responses, faculty-only AI-generated question-paper drafts based on shared faculty lecture material, AI-assigned topic labels derived from quiz questions, and faculty intervention follow-up statuses and notes, per-user saved Summary and Detailed Notes versions, private Chat conversation sessions and turns, generated quiz sessions and prior quiz attempts, farm names and manually entered farm readings, audio and video recordings, documents, lecture titles, extracted transcripts, text passages created for search, questions you submit, and generated study materials. Faculty who own a classroom can view the names, email addresses, and enrollment dates of students enrolled in that classroom. Faculty can share their own processed lectures with enrolled classroom members; those members can use the shared lecture's study tools while access remains active. Operational logs may also contain request details needed to run and troubleshoot the service.</p></section>
    <section><h2>2. How information is used</h2><p>Material is used to transcribe recordings, build searchable lecture indexes, answer questions, prepare summaries and detailed notes, generate quizzes, and evaluate answers. Classroom details and membership records are used to connect students with faculty-created classrooms and to let faculty manage their own class rosters. Faculty can share an existing processed lecture with a classroom, and can publish announcements visible to enrolled students. Faculty who own a classroom can view analytics and progress reports for currently enrolled students, derived from the classroom activity events and server-graded quiz attempts already described here; these reports do not include private uploads or Chat conversation text. Students may post classroom questions linked to shared lectures; these posts and faculty responses are visible to the classroom faculty member and currently enrolled classmates. Faculty may generate question-paper drafts from their own lecture material shared with the classroom; drafts and answer guides are faculty-only. AI topic classification groups quiz questions for reporting and does not change the saved, server-graded correctness results. Faculty intervention suggestions are review prompts based on recorded quiz results and shared-classroom activity; they are not diagnoses or attendance evidence. A student can use shared lecture study tools while they remain enrolled and the resource remains shared. Invitation codes are stored as hashes and are used to validate enrollment. Information is also used to maintain service security and diagnose failures.</p></section>
    <section><h2>3. External service providers</h2><p>Audio transcription and Hindi-to-English speech translation run locally within the application server using faster-whisper; recording audio is not sent to Sarvam AI by this application. Text prompts and evaluation content may be sent to Google Gemini or Groq when those model-powered features are used. Review the current terms and privacy notices of enabled model providers before deployment and update this section if the configuration changes.</p></section>
    <section><h2>4. Storage and retention</h2><p>Lecture files, transcripts, indexes, and generated material may be stored in the application's configured server storage. This code package does not define a complete automatic retention or deletion schedule. The operator must state how long each data type is kept, how a user can request deletion, and how backups are handled before public release.</p></section>
    <section><h2>5. Browser storage</h2><p>The frontend uses browser local storage for interface preferences and limited navigation state, such as the chosen colour theme and recently selected lecture. Classroom doubt posts and faculty responses, faculty question-paper drafts, AI topic labels derived from submitted quiz questions, faculty intervention follow-up status/notes, saved Summary and Detailed Notes versions, private Chat conversations, saved quiz sessions, and quiz attempts are stored in the configured database. Saved study materials and Chat conversations are available only to the account owner through authenticated, user-scoped API routes; Chat content is not shown to faculty or classmates. Classroom doubt posts are visible to the faculty member and currently enrolled classmates. The API uses an HttpOnly, SameSite session cookie and a CSRF token for signed-in sessions. Account, classroom, membership, invitation metadata, and farm records are stored in the configured server database. The operator should confirm and document the exact cookie and storage practices of the production hosting setup. The supplied frontend does not include an advertising tracker. Hosting, reverse proxies, or third-party services may apply their own logging or storage, which must be documented for the deployed service.</p></section>
    <section><h2>6. Your choices</h2><p>Do not upload material unless you have the right to use it for this purpose. Avoid including passwords, payment details, or unrelated sensitive personal information. To request access to or deletion of information, contact the operator using the contact details published on the deployed service.</p></section>
    <section><h2>7. Security</h2><p>The operator should restrict access to uploaded material, protect API credentials, configure transport security, maintain dependencies, and define a response process for incidents. No website or storage system can be guaranteed completely secure.</p></section>
    <section><h2>8. Changes to this policy</h2><p>This policy should be updated when data practices, service providers, hosting, or retention rules change. The operator must publish a working contact address and the date of the latest substantive revision.</p></section>`;
  const termsSections = `
    <section><h2>1. Purpose of the service</h2><p>Campus Study Desk provides student lecture tools, faculty classroom creation and roster management, student classroom enrollment, classroom resource sharing and announcements, faculty classroom activity analytics and student progress reports, classroom doubt Q&A, faculty-only lecture-grounded question-paper drafts, AI-assisted quiz-topic classification, faculty intervention review suggestions, administrator account controls, and a farmer workspace for manually managing farm records and readings. Faculty may share their own processed lectures with enrolled students. Farm records in this release are not live sensor feeds.</p></section>
    <section><h2>2. Your material and permissions</h2><p>You remain responsible for the content you upload and for having the rights or permissions needed to process it. Do not upload material unlawfully, infringe another person's rights, or submit content you are not authorized to share with the service's configured providers.</p></section>
    <section><h2>3. Generated content and accuracy</h2><p>Transcripts, answers, summaries, quizzes, and evaluation results may contain omissions or errors. Check important claims against the original lecture and linked source passages. Saved Summary and Detailed Notes versions, Chat conversations, generated quizzes, and quiz attempts are kept in the configured database and are available to the account owner as study history. Chat conversation text is not included in faculty classroom analytics or progress reports. The service is a study aid, not a substitute for your course instructions, an instructor's judgment, or professional advice.</p></section>
    <section><h2>4. Acceptable use</h2><p>Do not attempt to disrupt the service, bypass access controls, upload malicious files, misuse other people's material, or use the service to violate applicable law. Treat classroom invitation codes as private enrollment credentials and share them only with intended students. Faculty may manage only classrooms created by their own account and may share only lectures they own. Shared lecture access is limited to enrolled classroom members and ends when the resource is unshared or the student's membership ends. Classroom doubt posts are visible to the classroom faculty member and currently enrolled classmates; students should not include passwords or unrelated sensitive information. Question-paper drafts and answer guides are faculty-only and must be reviewed by faculty for accuracy and suitability before use. Intervention suggestions are review prompts, not diagnoses or attendance determinations. The operator may limit access to protect the service or respond to misuse, subject to applicable law.</p></section>
    <section><h2>5. Third-party services</h2><p>Some functions depend on external transcription or model providers. Their availability, processing, and terms may affect the service. The operator should identify the providers used in the deployed instance and link to their current notices in the privacy policy.</p></section>
    <section><h2>6. Availability and changes</h2><p>Features may be changed, interrupted, or unavailable because of maintenance, provider limits, network issues, or technical failures. The operator should not promise uninterrupted availability unless it can support that commitment.</p></section>
    <section><h2>7. Disclaimers and applicable law</h2><p>To the extent permitted by applicable law, the service is provided without a guarantee that every output will be accurate, complete, or available at all times. The operator must identify the contracting entity, applicable jurisdiction, and any legally required consumer notices before launch. Nothing in these terms removes rights that cannot lawfully be excluded.</p></section>
    <section><h2>8. Updates and contact</h2><p>These terms should be revised when the service or its legal requirements change. The operator must publish a valid contact address and the date of the latest substantive revision.</p></section>`;

  const sections = isPrivacy ? privacySections : termsSections;
  const notice = `<aside class="legal-review-notice" role="note"><strong>Required before public launch</strong><p>Add the real operator or business name, a monitored contact email, the applicable jurisdiction, and confirmed data-retention details. The application provides student, faculty, legacy farmer, and administrator accounts with role-based API checks. Faculty classroom rosters, invitation-code access, learning activity, quiz-attempt records, classroom analytics, and progress-report exports are restricted to the classroom owner. Student activity tracking covers only shared classroom lectures and does not include private uploads or Chat conversation text. Saved study materials and Chat histories are private to the account owner and are excluded from faculty reporting. Classroom doubt posts are visible to currently enrolled classmates; question-paper drafts are faculty-only. Test these controls in the deployed environment and use shared durable storage before exposing real student or farm records publicly. Review this page against the live hosting and API configuration. These details are not inferred or invented in this project.</p></aside>`;
  $("#view").innerHTML = `
    <article class="legal-page">
      <header class="legal-page-header"><p class="eyebrow">CAMPUS STUDY DESK</p><h1>${title}</h1><p class="legal-updated">Last reviewed: 10 December 2026</p><p class="legal-intro">${intro}</p></header>
      ${notice}
      <div class="legal-content">${sections}</div>
      <p class="legal-back"><a href="#/dashboard">Back to portal</a></p>
    </article>`;
}

function renderInfo() {
  const lec = lectures.find((l) => l.id === current);
  const personal = personalLectures();
  const totalChunks = personal.reduce((sum, l) => sum + (Number(l.num_chunks) || 0), 0);
  const date = new Date().toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
  $("#info").innerHTML = `
    <div class="info-head"><h2>Your study space</h2><span class="info-date">${esc(date)}</span></div>
    <section class="info-card">
      <div class="info-label">Current session</div>
      ${lec ? `
        <div class="info-lecture-title">${esc(lec.title)}</div>
        <div class="info-lecture-stats">
          <span class="info-pill">${ico("layers")} ${Number(lec.num_chunks) || 0} chunks</span>
          <span class="info-pill">${ico("calendar-days")} ${esc(fmt(lec.created_at) || "Saved lecture")}</span>
        </div>
        <a class="btn btn-sm" href="#/workspace/${encodeURIComponent(lec.id)}">Open workspace ${ico("arrow-right")}</a>
      ` : `
        <div class="current-lecture-empty"><div class="blank-art">${ico("book-open")}</div><div><strong>No lecture selected yet</strong><p>Choose a lecture to start chatting, revising or practising.</p></div></div>
        <a class="text-link" href="#/lectures" style="margin-top:13px">Browse my lectures ${ico("arrow-right")}</a>
      `}
    </section>
    <section class="info-card">
      <div class="info-kicker"><span class="info-kicker-icon">${ico("compass")}</span><span><strong>A simple study flow</strong><small>Make the most of each lecture</small></span></div>
      <div class="study-steps">
        <div class="study-step"><span class="step-no">01</span><div><strong>Review the key ideas</strong><p>Start with a lecture summary to see the big picture.</p></div></div>
        <div class="study-step"><span class="step-no">02</span><div><strong>Ask better questions</strong><p>Use AI chat to clarify concepts from your material.</p></div></div>
        <div class="study-step"><span class="step-no">03</span><div><strong>Test your memory</strong><p>Finish with a short quiz and revisit weak topics.</p></div></div>
      </div>
    </section>
    <section class="info-card tip-card">
      <div class="tip-top">${ico("lightbulb")} Study tip</div>
      <p>Try explaining one idea in your own words before checking the summary. It helps reveal what you understand and what to review next.</p>
    </section>
    <section class="info-card">
      <div class="info-label">Your lecture library</div>
      <div class="library-health"><div><strong>${personal.length}</strong><div><span>saved lecture${personal.length === 1 ? "" : "s"}</span></div></div><div style="text-align:right"><strong>${totalChunks}</strong><div><span>indexed chunks</span></div></div></div>
      <div class="server-status ${serverOnline ? "" : "offline"}" style="margin-top:13px"><span class="status-dot"></span><span>${serverOnline ? "Study library connected" : "Waiting for API connection"}</span></div>
    </section>`;
}

function lectureList(items, manage = false) {
  if (!items.length) return `<p class="empty">No lectures here yet. Upload one from the dashboard to get started.</p>`;
  return `<ul class="lecs">${items.map((l) => `<li class="lec"><div><b>${esc(l.title)}</b><small>${l.num_chunks} chunk${l.num_chunks === 1 ? "" : "s"}, added ${fmt(l.created_at)}</small></div><div class="acts"><a class="btn sm" href="#/workspace/${esc(l.id)}">Open</a>${manage ? `<button class="ghost sm" data-ren="${esc(l.id)}">Rename</button><button class="ghost sm danger" data-del="${esc(l.id)}">Delete</button>` : ""}</div></li>`).join("")}</ul>`;
}

// Dashboard + processing
function viewDashboard() {
  const personal = personalLectures();
  const ordered = [...personal].sort((a, b) => new Date(b.created_at || 0) - new Date(a.created_at || 0));
  const latest = ordered[0];
  const totalChunks = personal.reduce((sum, l) => sum + (Number(l.num_chunks) || 0), 0);
  const today = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  const recent = ordered.slice(0, 3);
  const continueBlock = latest ? `
    <article class="continue-card">
      <div class="continue-main">
        <div class="lecture-cover">${ico("book-open")}</div>
        <div class="lecture-info">
          <div class="lecture-kicker">PICK UP WHERE YOU LEFT OFF</div>
          <h3>${esc(latest.title)}</h3>
          <div class="lecture-meta"><span>${Number(latest.num_chunks) || 0} indexed chunks</span><span class="bullet"></span><span>Added ${esc(fmt(latest.created_at) || "recently")}</span></div>
        </div>
      </div>
      <div class="continue-actions"><a class="btn btn-sm" href="#/workspace/${encodeURIComponent(latest.id)}">Continue learning ${ico("arrow-right")}</a></div>
    </article>` : `
    <div class="empty-state">
      <div class="empty-icon">${ico("book-open")}</div>
      <div><h3>Your next learning session starts here</h3><p>Add your first lecture to unlock AI chat, summaries and practice quizzes.</p></div>
      <button type="button" class="btn btn-sm" id="empty-upload">${ico("plus")} Add a lecture</button>
    </div>`;
  const recentBlock = recent.length ? `<div class="recent-list">${recent.map((l) => `
    <a class="recent-row" href="#/workspace/${encodeURIComponent(l.id)}">
      <span class="recent-mini-icon">${ico("file-text")}</span>
      <span class="recent-row-copy"><strong>${esc(l.title)}</strong><small>${Number(l.num_chunks) || 0} chunks · Added ${esc(fmt(l.created_at) || "recently")}</small></span>
      <span class="recent-open">${ico("arrow-up-right")}</span>
    </a>`).join("")}</div>` : `<div class="recent-empty">Your saved lectures will appear here after you process one.</div>`;

  $("#view").innerHTML = `
    <section class="study-home">
      <div class="home-welcome">
        <h1>What would you like to study?</h1>
        <p>Add a lecture to chat with it, make notes, or practise.</p>
      </div>
      <section class="study-upload-area" aria-label="Add study material">
        <div class="study-composer" data-drop-target="media">
          <div class="study-composer-label">Start with a lecture</div>
          <input type="file" id="file" accept="video/*,audio/*" hidden>
          <div class="study-composer-actions">
            <button type="button" class="btn study-upload-button" id="choose-file">${ico("plus")} <span>Upload audio or video</span></button>
            <button type="button" id="youtube-toggle" class="study-link-button" hidden>Use YouTube</button>
          </div>
          <div class="study-upload-note" id="hint">Audio and video files supported. You can also drop one file here.</div>
        </div>
        <div id="ytrow" class="youtube-row" hidden><input id="yt" type="url" placeholder="Paste a YouTube URL" aria-label="YouTube lecture URL"><button type="button" class="btn btn-sm" id="ytb">Add link ${ico("arrow-up-right")}</button></div>
        <section id="picked-card" class="picked-upload" hidden>
          <div class="picked-file-icon">${ico("file-text")}</div><div class="picked-file-copy"><strong id="fname">Selected lecture</strong><small id="file-detail">Ready to process</small></div>
          <button type="button" id="up" class="btn btn-sm">Process ${ico("arrow-right")}</button><button type="button" id="cancel-file" class="ghost">Cancel</button>
        </section>
        <section id="reference-card" class="reference-upload-card" data-drop-target="references" hidden>
          <div class="reference-upload-copy"><div class="reference-upload-heading"><strong>Add lecturer notes</strong> <span>Optional</span></div><p>Attach slides or handouts to ground answers in class material. You can also drop files here.</p><small id="reference-files-detail">PDF, DOCX, PPTX, TXT or Markdown</small></div>
          <input type="file" id="reference-files" accept=".pdf,.docx,.pptx,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation,text/plain,text/markdown" multiple hidden>
          <button type="button" class="btn btn-sm" id="choose-reference-files">Add files</button>
        </section>
        <section id="document-upload-card" class="reference-upload-card document-upload-card" data-drop-target="documents">
          <div class="reference-upload-copy"><div class="reference-upload-heading"><strong>Start with documents</strong></div><p>Build a study workspace directly from PDFs, Word files, PowerPoint slides, text files or Markdown. No audio or video is required. You can also drop files here.</p><small id="document-files-detail">PDF, DOCX, PPTX, TXT or Markdown · Up to 5 files, 15 MB each</small></div>
          <input type="file" id="document-files" accept=".pdf,.docx,.pptx,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation,text/plain,text/markdown" multiple hidden>
          <button type="button" class="btn btn-sm" id="choose-documents">Choose documents</button>
        </section>
        <section id="document-picked-card" class="picked-upload" hidden>
          <div class="picked-file-icon">${ico("file-text")}</div><div class="picked-file-copy"><strong id="document-fname">Selected documents</strong><small id="document-file-detail">Ready to process</small></div>
          <button type="button" id="process-documents" class="btn btn-sm">Build study space ${ico("arrow-right")}</button><button type="button" id="cancel-documents" class="ghost">Cancel</button>
        </section>
        <section id="prog" class="processing-card" aria-live="polite" hidden><div class="processing-heading"><span class="processing-spinner" aria-hidden="true"></span><div><strong>Preparing your study space</strong><p id="stage" role="status" aria-live="polite">Uploading...</p></div></div><div class="bar" role="progressbar" aria-label="Study material processing" aria-valuemin="0" aria-valuemax="100" aria-valuenow="3"><i id="barfill"></i></div></section>
      </section>
      <section class="recent-study-section">
        <div class="recent-study-heading"><h2>Recent lectures</h2><a href="#/lectures" class="text-link">View all ${ico("arrow-right")}</a></div>
        ${recent.length ? `<div class="recent-list">${recent.map((l) => `
          <a class="recent-row" href="#/workspace/${encodeURIComponent(l.id)}"><span class="recent-mini-icon">${ico("file-text")}</span><span class="recent-row-copy"><strong>${esc(l.title)}</strong><small>Added ${esc(fmt(l.created_at) || "recently")}</small></span><span class="recent-open">${ico("arrow-up-right")}</span></a>`).join("")}</div>` : `<p class="recent-study-empty">Your lectures will appear here.</p>`}
      </section>
    </section>`

  const fileInput = $("#file");
  const referenceInput = $("#reference-files");
  const documentInput = $("#document-files");
  const pickedCard = $("#picked-card");
  const referenceCard = $("#reference-card");
  const documentPickedCard = $("#document-picked-card");
  const choose = () => fileInput.click();
  const assignDroppedFiles = (input, files) => {
    if (typeof DataTransfer === "undefined") {
      toast("Drag-and-drop is unavailable in this browser. Use the file selection button instead.");
      return;
    }
    const transfer = new DataTransfer();
    Array.from(files || []).forEach((file) => transfer.items.add(file));
    input.files = transfer.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const bindDropTarget = (target, input, multiple = false) => {
    if (!target || !input) return;
    const carriesFiles = (event) => Array.from(event.dataTransfer?.types || []).includes("Files");
    target.addEventListener("dragenter", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      target.classList.add("is-dragover");
    });
    target.addEventListener("dragover", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
      target.classList.add("is-dragover");
    });
    target.addEventListener("dragleave", (event) => {
      if (!target.contains(event.relatedTarget)) target.classList.remove("is-dragover");
    });
    target.addEventListener("drop", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      target.classList.remove("is-dragover");
      const files = Array.from(event.dataTransfer?.files || []);
      if (!files.length) return;
      if (!multiple && files.length !== 1) {
        toast("Drop one audio or video file at a time.");
        return;
      }
      assignDroppedFiles(input, multiple ? files : files.slice(0, 1));
    });
  };
  bindDropTarget(document.querySelector('[data-drop-target="media"]'), fileInput, false);
  bindDropTarget(document.querySelector('[data-drop-target="documents"]'), documentInput, true);
  bindDropTarget(document.querySelector('[data-drop-target="references"]'), referenceInput, true);
  let maxReferenceMB = 15;
  let maxReferenceFiles = 5;
  let maxDocumentMB = 15;
  let maxDocumentFiles = 5;
  const syncReferenceCard = () => {
    referenceCard.hidden = !fileInput.files.length && $("#ytrow").hidden;
  };
  const selectedReferenceFiles = () => Array.from(referenceInput.files || []);
  const addReferencesToForm = (form) => selectedReferenceFiles().forEach((item) => form.append("reference_files", item));
  $("#choose-file").onclick = choose;
  $("#empty-upload")?.addEventListener("click", choose);
  fileInput.onchange = (e) => {
    const file = e.target.files[0];
    if (!file) { pickedCard.hidden = true; syncReferenceCard(); return; }
    const allowedMediaExtensions = new Set(["mp4", "mkv", "avi", "mov", "webm", "mp3", "wav", "m4a", "ogg", "flac"]);
    const extension = file.name.split(".").pop().toLowerCase();
    if (!(file.type.startsWith("audio/") || file.type.startsWith("video/") || allowedMediaExtensions.has(extension))) {
      fileInput.value = "";
      pickedCard.hidden = true;
      syncReferenceCard();
      return toast("Choose a supported audio or video file.");
    }
    $("#fname").textContent = file.name;
    $("#file-detail").textContent = `${(file.size / 1048576).toFixed(1)} MB · Ready to process`;
    pickedCard.hidden = false;
    syncReferenceCard();
    pickedCard.scrollIntoView({ behavior: "auto", block: "nearest" });
  };
  $("#cancel-file").onclick = () => {
    fileInput.value = "";
    pickedCard.hidden = true;
    if ($("#ytrow").hidden) { referenceInput.value = ""; $("#reference-files-detail").textContent = "PDF, DOCX, PPTX, TXT or Markdown · Up to 5 files"; }
    syncReferenceCard();
  };
  $("#choose-reference-files").onclick = () => referenceInput.click();
  referenceInput.onchange = () => {
    const files = selectedReferenceFiles();
    const allowedReferenceExtensions = new Set(["pdf", "docx", "pptx", "txt", "md"]);
    const unsupported = files.find((item) => !allowedReferenceExtensions.has(item.name.split(".").pop().toLowerCase()));
    if (unsupported) {
      referenceInput.value = "";
      $("#reference-files-detail").textContent = `Unsupported file format: ${unsupported.name}`;
      return toast(`Unsupported lecturer file format: ${unsupported.name}`);
    }
    if (files.length > maxReferenceFiles) {
      referenceInput.value = "";
      $("#reference-files-detail").textContent = `Choose at most ${maxReferenceFiles} files.`;
      return toast(`Add no more than ${maxReferenceFiles} lecturer files.`);
    }
    const tooLarge = files.find((item) => item.size > maxReferenceMB * 1048576);
    if (tooLarge) {
      referenceInput.value = "";
      $("#reference-files-detail").textContent = `Each lecturer file must be ${maxReferenceMB} MB or smaller.`;
      return toast(`"${tooLarge.name}" is larger than ${maxReferenceMB} MB.`);
    }
    const totalSize = files.reduce((total, item) => total + item.size, 0);
    const sourceSize = $("#ytrow").hidden ? (fileInput.files[0]?.size || 0) : 0;
    if (sourceSize + totalSize > maxMB * 1048576) {
      referenceInput.value = "";
      $("#reference-files-detail").textContent = `The combined upload must be ${maxMB} MB or smaller.`;
      return toast(`The lecture and lecturer files together must stay under ${maxMB} MB.`);
    }
    $("#reference-files-detail").textContent = files.length
      ? `${files.length} file${files.length === 1 ? "" : "s"} selected · ${(totalSize / 1048576).toFixed(1)} MB · ${files.map((item) => item.name).join(", ")}`
      : "PDF, DOCX, PPTX, TXT or Markdown · Up to 5 files";
  };

  const selectedDocumentFiles = () => Array.from(documentInput.files || []);
  const allowedDocumentExtensions = new Set(["pdf", "docx", "pptx", "txt", "md"]);
  $("#choose-documents").onclick = () => documentInput.click();
  documentInput.onchange = () => {
    const files = selectedDocumentFiles();
    if (files.length > maxDocumentFiles) {
      documentInput.value = "";
      $("#document-files-detail").textContent = `Choose at most ${maxDocumentFiles} documents.`;
      documentPickedCard.hidden = true;
      return toast(`Choose no more than ${maxDocumentFiles} documents.`);
    }
    const unsupported = files.find((item) => !allowedDocumentExtensions.has(item.name.split(".").pop().toLowerCase()));
    if (unsupported) {
      documentInput.value = "";
      documentPickedCard.hidden = true;
      return toast(`Unsupported file format: ${unsupported.name}`);
    }
    const tooLarge = files.find((item) => item.size > maxDocumentMB * 1048576);
    if (tooLarge) {
      documentInput.value = "";
      documentPickedCard.hidden = true;
      return toast(`"${tooLarge.name}" is larger than ${maxDocumentMB} MB.`);
    }
    const totalSize = files.reduce((total, item) => total + item.size, 0);
    if (totalSize > maxMB * 1048576) {
      documentInput.value = "";
      documentPickedCard.hidden = true;
      return toast(`The combined document upload must stay under ${maxMB} MB.`);
    }
    if (!files.length) {
      documentPickedCard.hidden = true;
      return;
    }
    $("#document-fname").textContent = files.length === 1 ? files[0].name : `${files.length} documents selected`;
    $("#document-file-detail").textContent = `${(totalSize / 1048576).toFixed(1)} MB total · ${files.map((item) => item.name).join(", ")}`;
    documentPickedCard.hidden = false;
    documentPickedCard.scrollIntoView({ behavior: "auto", block: "nearest" });
  };
  $("#cancel-documents").onclick = () => {
    documentInput.value = "";
    documentPickedCard.hidden = true;
  };
  $("#process-documents").onclick = () => {
    const files = selectedDocumentFiles();
    if (!files.length) return toast("Choose at least one document first.");
    const fd = new FormData();
    files.forEach((item) => fd.append("files", item));
    track(fetch(API + "/api/lectures/documents", {
      method: "POST",
      body: fd,
      credentials: "include",
      headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {}
    }));
  };

  let maxMB = 200;
  api("/health").then((h) => {
    maxMB = h.max_upload_mb || maxMB;
    maxReferenceMB = h.max_reference_file_mb || maxReferenceMB;
    maxReferenceFiles = h.max_reference_files || maxReferenceFiles;
    maxDocumentMB = h.max_document_file_mb || maxDocumentMB;
    maxDocumentFiles = h.max_document_files || maxDocumentFiles;
    const yt = h.youtube_enabled !== false || h.youtube_captions_enabled === true;
    $("#youtube-toggle").hidden = !yt;
    $("#reference-files-detail").textContent = `PDF, DOCX, PPTX, TXT or Markdown · Up to ${maxReferenceFiles} files, ${maxReferenceMB} MB each`;
    $("#document-files-detail").textContent = `PDF, DOCX, PPTX, TXT or Markdown · Up to ${maxDocumentFiles} files, ${maxDocumentMB} MB each`;
    $("#hint").textContent = h.youtube_enabled === false && h.youtube_captions_enabled === true
      ? "Audio/video uploads or YouTube links with English captions."
      : yt ? "Audio, video, or YouTube link." : "Audio and video files supported.";
  }).catch(() => {});
  $("#youtube-toggle").onclick = () => {
    $("#ytrow").hidden = !$("#ytrow").hidden;
    syncReferenceCard();
    if (!$("#ytrow").hidden) $("#yt").focus();
  };
  $("#up").onclick = () => {
    const f = fileInput.files[0];
    if (!f) return toast("Choose a file first");
    if (f.size > maxMB * 1048576) return toast(`That file is over ${maxMB} MB. Extract the audio (MP3) and upload that instead.`);
    const fd = new FormData();
    fd.append("file", f);
    const references = selectedReferenceFiles();
    if (references.some((item) => item.size > maxReferenceMB * 1048576)) return toast(`Each lecturer file must be ${maxReferenceMB} MB or smaller.`);
    if (f.size + references.reduce((total, item) => total + item.size, 0) > maxMB * 1048576) return toast(`The lecture and lecturer files together must stay under ${maxMB} MB.`);
    addReferencesToForm(fd);
    track(fetch(API + "/api/lectures/upload", { method: "POST", body: fd, credentials: "include", headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {} }));
  };
  $("#ytb").onclick = () => {
    const url = $("#yt").value.trim();
    if (!url) return toast("Paste a YouTube link first");
    const references = selectedReferenceFiles();
    if (references.some((item) => item.size > maxReferenceMB * 1048576)) return toast(`Each lecturer file must be ${maxReferenceMB} MB or smaller.`);
    if (references.reduce((total, item) => total + item.size, 0) > maxMB * 1048576) return toast(`Lecturer files together must stay under ${maxMB} MB.`);
    const fd = new FormData();
    fd.append("url", url);
    addReferencesToForm(fd);
    track(fetch(API + "/api/lectures/youtube", { method: "POST", body: fd, credentials: "include", headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {} }));
  };
  document.querySelectorAll("[data-tool-tab]").forEach((button) => {
    button.onclick = () => {
      const tab = button.dataset.toolTab;
      const target = lectures.find((l) => l.id === current) || latest;
      if (!target) return toast("Add or choose a lecture first to use this study tool.");
      pendingWorkspaceTab = tab;
      const targetHash = `#/workspace/${encodeURIComponent(target.id)}`;
      if (location.hash === targetHash) route();
      else location.hash = targetHash;
    };
  });
}

async function track(request) {
  $("#prog").hidden = false;
  $("#stage").className = "";
  $("#stage").textContent = "Uploading...";
  $("#barfill").style.width = "3%";
  const progressBar = $("#prog .bar");
  progressBar?.setAttribute("aria-valuenow", "3");
  const uploadArea = $(".study-upload-area");
  uploadArea?.setAttribute("aria-busy", "true");
  const btns = document.querySelectorAll("#picked-card .btn, #cancel-file, #ytb, #youtube-toggle, #choose-file, #choose-reference-files, #choose-documents, #process-documents, #cancel-documents");
  btns.forEach((b) => (b.disabled = true));
  let finished = false;
  try {
    const res = await request;
    if (!res.ok) {
      let d = res.statusText;
      try { const j = await res.json(); if (typeof j.detail === "string") d = j.detail; } catch {}
      throw new Error(res.status === 413 ? "That file is too large for this server. Upload a smaller or audio-only file." : d);
    }
    // The server keeps this request open and streams one JSON line per progress update.
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const lines = buf.split("\n");
      buf = lines.pop();
      for (const ln of lines.filter(Boolean)) {
        const j = JSON.parse(ln);
        if (!$("#stage")) return; // user left the page; the server keeps going
        $("#stage").textContent = j.status === "queued" ? "Waiting for the server to start..." : `${j.stage} · step ${j.step} of ${j.total}`;
        const percent = j.status === "done" ? 100 : Math.max(0, Math.min(100, (Number(j.step) / Math.max(1, Number(j.total))) * 100));
        $("#barfill").style.width = percent + "%";
        progressBar?.setAttribute("aria-valuenow", String(Math.round(percent)));
        if (j.status === "error") throw new Error(j.error);
        if (j.status === "done") {
          finished = true;
          const warnings = Array.isArray(j.warnings) ? j.warnings : [];
          toast(warnings.length ? `Workspace ready with ${warnings.length} processing warning${warnings.length === 1 ? "" : "s"}: ${String(warnings[0]).slice(0, 110)}` : "Workspace ready");
          location.hash = "#/workspace/" + j.lecture_id;
          return;
        }
      }
    }
    if (!finished) throw new Error("The connection closed before processing finished. Check My Lectures in a minute, or try again.");
  } catch (e) {
    if ($("#stage")) { $("#stage").textContent = e.message; $("#stage").className = "err"; }
  } finally {
    btns.forEach((b) => (b.disabled = false));
    uploadArea?.setAttribute("aria-busy", "false");
  }
}

// Library
function viewLibrary() {
  $("#view").innerHTML = `<h1>My lectures</h1><div class="lecture-library-controls"><input id="q" class="search" placeholder="Search by title" aria-label="Search lectures"><label class="sort-control" for="sortLectures"><span>Sort by</span><select id="sortLectures" aria-label="Sort lectures"><option value="date" ${appSettings.librarySort === "date" ? "selected" : ""}>Date added (newest first)</option><option value="name" ${appSettings.librarySort === "name" ? "selected" : ""}>Name (A–Z)</option><option value="chunks" ${appSettings.librarySort === "chunks" ? "selected" : ""}>Chunks (most first)</option></select></label></div><div id="list"></div>`;
  if (pendingSearch) { $("#q").value = pendingSearch; pendingSearch = ""; }
  const draw = () => {
    const q = $("#q").value.trim().toLocaleLowerCase();
    const sortBy = $("#sortLectures").value;
    const filtered = personalLectures().filter((l) => String(l.title || "").toLocaleLowerCase().includes(q));
    const timestamp = (lecture) => {
      const parsed = Date.parse(lecture.created_at || "");
      return Number.isFinite(parsed) ? parsed : 0;
    };
    filtered.sort((a, b) => {
      if (sortBy === "name") {
        return String(a.title || "").localeCompare(String(b.title || ""), undefined, { sensitivity: "base", numeric: true });
      }
      if (sortBy === "chunks") {
        return (Number(b.num_chunks) || 0) - (Number(a.num_chunks) || 0)
          || String(a.title || "").localeCompare(String(b.title || ""), undefined, { sensitivity: "base", numeric: true });
      }
      return timestamp(b) - timestamp(a)
        || String(a.title || "").localeCompare(String(b.title || ""), undefined, { sensitivity: "base", numeric: true });
    });
    $("#list").innerHTML = lectureList(filtered, true);
  };
  $("#q").oninput = draw;
  $("#sortLectures").onchange = () => {
    appSettings.librarySort = $("#sortLectures").value;
    persistSettings();
    draw();
  };
  draw();
  $("#list").onclick = async (e) => {
    const action = e.target.closest?.("[data-ren], [data-del]");
    if (!action || !$("#list").contains(action)) return;
    const { ren, del } = action.dataset;

    try {
      if (ren) {
        const t = prompt("New title", lectures.find((l) => l.id === ren)?.title);
        if (t && t.trim()) {
          await send("PATCH", "/lectures/" + encodeURIComponent(ren), { title: t.trim() });
          await route();
        }
        return;
      }

      if (del) {
        if (!confirm("Delete this lecture and its search index? This can't be undone.")) return;
        const originalLabel = action.textContent;
        action.disabled = true;
        action.textContent = "Deleting…";

        try {
          await api("/lectures/" + encodeURIComponent(del), { method: "DELETE" });
          lectures = lectures.filter((lecture) => lecture.id !== del);
          store.remove(chatKey(del));
          delete chats[chatStateKey(del)];
          if (current === del) {
            current = null;
            store.remove("lecture");
          }
          toast("Lecture deleted successfully");
          await route();
        } catch (err) {
          if (action.isConnected) {
            action.disabled = false;
            action.textContent = originalLabel;
          }
          throw err;
        }
      }
    } catch (err) {
      toast(err.message || "The requested action could not be completed.");
    }
  };
}

// Workspace
function viewWorkspace() {
  const lec = lectures.find((l) => l.id === current);
  if (!lec) {
    $("#view").innerHTML = `<div class="workspace-empty"><h1>Choose a lecture</h1><p>Open a lecture to start chatting.</p><a class="btn" href="#/lectures">Browse lectures ${ico("arrow-right")}</a></div>`;
    return;
  }
  recordStudyActivity(current, "lecture_opened");
  const tabs = { Chat: tabChat, Summary: tabSummary, "Detailed Notes": tabDetailedNotes, Quiz: tabQuiz };
  if (currentUser?.role === "admin") tabs.Evaluation = tabEval;
  const tabIcons = { Chat: "message-circle", Summary: "file-text", "Detailed Notes": "book-open", Quiz: "clipboard-check", Evaluation: "file-check" };
  $("#view").innerHTML = `
    <div class="workspace-page-head">
      <div class="workspace-title-group">
        <div class="eyebrow">YOUR LEARNING SPACE</div>
        <h1>${esc(lec.title)}</h1>
        <p>Ask questions about this lecture.</p>
      </div>
      <a class="workspace-back" href="#/lectures">${ico("library")} <span>All lectures</span></a>
    </div>
    <div class="tabs workspace-tabs" role="tablist" aria-label="Study tools">${Object.keys(tabs).map((t) => { const tabId = `workspace-tab-${t.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`; return `<button id="${tabId}" role="tab" aria-controls="tab" aria-selected="false" tabindex="-1" data-tab="${t}"><span class="workspace-tab-icon">${ico(tabIcons[t])}</span><span>${t === "Evaluation" ? "Answer evaluation" : t}</span></button>`; }).join("")}</div>
    <div id="tab" class="workspace-tab-panel" role="tabpanel" tabindex="0"></div>`;
  const panel = $("#tab");
  let tabSeq = 0;
  const show = (t) => {
    const token = ++tabSeq;
    const tabButtons = Array.from(document.querySelectorAll(".workspace-tabs button"));
    tabButtons.forEach((b) => {
      const active = b.dataset.tab === t;
      b.classList.toggle("on", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
      b.tabIndex = active ? 0 : -1;
    });
    const activeButton = tabButtons.find((b) => b.dataset.tab === t);
    if (activeButton) panel.setAttribute("aria-labelledby", activeButton.id);
    // Tabs call alive() after any await; it is false once the user switched tab or left the page.
    const alive = () => token === tabSeq && panel.isConnected;
    tabs[t](panel, alive);
  };
  const tabList = document.querySelector(".workspace-tabs");
  tabList.onclick = (e) => {
    const button = e.target.closest("[data-tab]");
    if (button) show(button.dataset.tab);
  };
  tabList.addEventListener("keydown", (event) => {
    const currentButton = event.target.closest("[data-tab]");
    if (!currentButton) return;
    const tabButtons = Array.from(tabList.querySelectorAll("[data-tab]"));
    const currentIndex = tabButtons.indexOf(currentButton);
    let nextIndex = currentIndex;
    if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % tabButtons.length;
    else if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + tabButtons.length) % tabButtons.length;
    else if (event.key === "Home") nextIndex = 0;
    else if (event.key === "End") nextIndex = tabButtons.length - 1;
    else return;
    event.preventDefault();
    const nextButton = tabButtons[nextIndex];
    show(nextButton.dataset.tab);
    nextButton.focus();
  });
  const initialTab = pendingWorkspaceTab || "Chat";
  pendingWorkspaceTab = null;
  show(initialTab);
}

// ---------------------------------------------------------------------------
// Chat
// ---------------------------------------------------------------------------
const CHAT_STORE_LIMIT = 40;          // recent messages kept as a local fallback
const chatStateKey = (id) => `${currentUser?.id || "guest"}:${id}`;
const chatKey = (id, sessionId) => `chat:${currentUser?.id || "guest"}:${id}:${sessionId}`;
const streams = {};                   // lectureId -> { controller, answer } while an answer is streaming
const chatViews = {};                 // lectureId -> currently mounted chat view
const liveView = (id) => { const v = chatViews[id]; return v && v.box.isConnected ? v : null; };

function loadChat(id, sessionId) {
  let list = [];
  try {
    const raw = store.get(chatKey(id, sessionId)) || "[]";
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      list = parsed.filter((m) => m && (m.role === "you" || m.role === "ai")).map((m) => ({
        role: m.role,
        text: String(m.text || ""),
        sources: Array.isArray(m.sources) ? m.sources : [],
        error: m.error || null,
        status: m.status || "done",
        question: m.question || ""
      }));
    }
  } catch {}
  list.forEach((m) => {
    if (m.role === "ai" && m.status === "streaming") {
      if (m.text) m.status = "stopped";
      else { m.status = "error"; m.error = "This answer was interrupted. Try again."; }
    }
  });
  chats[chatStateKey(id)] = list;
  return list;
}

function saveChat(id, sessionId) {
  const log = chats[chatStateKey(id)];
  if (!log || !sessionId) return;
  const key = chatKey(id, sessionId);
  if (!log.length) { store.remove(key); return; }
  let tail = log.slice(-CHAT_STORE_LIMIT);
  if (tail[0] && tail[0].role === "ai") tail = tail.slice(1);
  store.set(key, JSON.stringify(tail.map(({ role, text, sources, error, status, question }) => ({ role, text, sources, error, status, question }))));
}

const plainText = (md) => String(md || "").replace(/```[\s\S]*?```/g, " code block ").replace(/[`*_#>|]/g, "").replace(/\s+/g, " ").trim();

const THINKING_HTML = '<div class="thinking-state"><span></span><span></span><span></span><em>Finding an answer in your lecture…</em></div>';
// ---- Citation chips ----
// The assistant cites lecture passages as [1], [2]. Turn each marker that matches a real source
// into a button that opens and highlights that passage. Code, links and words such as arr[1]
// are left alone, and a marker with no matching source stays plain text.
function linkCitations(html, sourceCount) {
  if (!sourceCount) return html;
  let skip = 0;
  return html.replace(/<[^>]*>|[^<]+/g, (token) => {
    if (token.startsWith("<")) {
      const tag = /^<(\/?)(pre|code|a|button)\b/i.exec(token);
      if (tag) skip = Math.max(0, skip + (tag[1] ? -1 : 1));
      return token;
    }
    if (skip) return token;
    return token.replace(/\[(\d{1,2})\]/g, (match, digits, offset, text) => {
      const number = Number(digits);
      if (number < 1 || number > sourceCount || /\w/.test(text[offset - 1] || "")) return match;
      return `<button type="button" class="cite-chip" data-cite="${number - 1}" title="Show passage ${number}" aria-label="Show source passage ${number}">${number}</button>`;
    });
  });
}

(() => {
  if (document.getElementById("cite-chip-style")) return;
  const style = document.createElement("style");
  style.id = "cite-chip-style";
  style.textContent = ".cite-chip{display:inline-flex;align-items:center;justify-content:center;min-width:1.5em;height:1.5em;padding:0 .35em;margin:0 .12em;border:1px solid var(--primary,#176b63);border-radius:999px;background:var(--primary-soft,#e7f2f0);color:var(--primary-dark,#10564f);font-family:inherit;font-size:.74em;font-weight:700;line-height:1;vertical-align:.1em;cursor:pointer}"
    + ".cite-chip:hover{background:var(--primary,#176b63);color:#fff}"
    + ".source-item.is-cited{outline:2px solid var(--primary,#176b63);outline-offset:3px;border-radius:12px}";
  document.head.appendChild(style);
})();

const messageContentHtml = (m) => m.text
  ? linkCitations(renderRichText(m.text), appSettings.showSources ? (m.sources?.length || 0) : 0)
  : (m.status === "streaming" ? THINKING_HTML : "");
const messageSourcesHtml = (m) => appSettings.showSources && m.sources?.length ? `
  <details class="source-panel">
    <summary><span class="source-summary-icon">${ico("book-open")}</span><span><strong>Sources from your lecture</strong><small>${m.sources.length} supporting passage${m.sources.length === 1 ? "" : "s"}</small></span><span class="source-chevron">${ico("chevron-down")}</span></summary>
    <div class="source-list">${m.sources.map((source, sourceIndex) => {
      const sourceType = source.source_type === "lecturer_material"
        ? "LECTURER MATERIAL"
        : source.source_type === "lecture_transcript" ? "LECTURE TRANSCRIPT" : "SOURCE PASSAGE";
      const filename = source.filename || source.source || "";
      const location = [
        filename,
        source.page_number != null ? `Page ${source.page_number}` : "",
        source.slide_number != null ? `Slide ${source.slide_number}` : "",
        source.chunk_id != null ? `Chunk ${source.chunk_id}` : ""
      ].filter(Boolean).join(" · ");
      return `<article class="source-item">
        <div class="source-item-head"><span>PASSAGE ${String(sourceIndex + 1).padStart(2, "0")} · ${sourceType}</span>${source.time ? `<b>${ico("clock")} ${esc(source.time)}</b>` : ""}</div>
        ${location ? `<div class="source-item-provenance">${esc(location)}</div>` : ""}
        <p>${esc(source.text)}</p>
        <div class="source-item-actions"><button type="button" class="source-copy-button" data-copy-source="${sourceIndex}">${ico("clipboard-check")} Copy passage</button></div>
      </article>`;
    }).join("")}</div>
  </details>` : "";
const messageErrorHtml = (m, index, canRetry) => {
  if (m.role !== "ai" || (m.status !== "error" && m.status !== "stopped")) return "";
  const stopped = m.status === "stopped";
  const note = stopped ? (m.text ? "Answer stopped. What you see is only part of the answer." : "Stopped before an answer arrived.") : (m.error || "Something went wrong while generating the answer.");
  const retry = canRetry ? `<button type="button" class="message-retry" data-retry="${index}">Try again</button>` : "";
  return `<div class="message-error${stopped ? " is-note" : ""}" role="${stopped ? "status" : "alert"}">${ico("circle-help")}<span>${esc(note)}</span>${retry}</div>`;
};
const messageToolsHtml = (m, index) => m.role === "ai" && m.text && m.status !== "streaming"
  ? `<div class="message-tools"><button type="button" class="message-tool" data-copy-answer="${index}">${ico("clipboard-check")} Copy answer</button></div>` : "";

const msgHtml = (m, index, log) => {
  const isUser = m.role === "you";
  const canRetry = index === log.length - 1;
  return `<article class="chat-message ${isUser ? "is-user" : "is-assistant"}" data-i="${index}">
    <div class="chat-avatar ${isUser ? "user-avatar" : "assistant-avatar"}">${isUser ? '<span class="chat-user-mark">Y</span>' : ico("sparkles")}</div>
    <div class="chat-message-main">
      <div class="chat-message-meta"><strong>${isUser ? "You" : "Study assistant"}</strong>${!isUser ? '<span class="assistant-label">LECTURE-GROUNDED</span>' : ""}</div>
      <div class="chat-bubble ${isUser ? "user-bubble" : "assistant-bubble"}"><div class="rich-content">${messageContentHtml(m)}</div><div class="js-error">${messageErrorHtml(m, index, canRetry)}</div></div>
      <div class="js-sources">${messageSourcesHtml(m)}</div><div class="js-tools">${messageToolsHtml(m, index)}</div>
    </div>
  </article>`;
};

// Streams one answer into `answer`. Lives outside the tab so switching tabs doesn't cancel it.
async function streamAnswer(lectureId, answer, sessionId) {
  const controller = new AbortController();
  streams[lectureId] = { controller, answer };
  answer.status = "streaming";
  answer.error = null;
  answer.text = "";
  answer.sources = [];
  liveView(lectureId)?.setBusy(true);

  let frame = 0;
  const paintText = () => {
    if (frame) return;
    frame = requestAnimationFrame(() => { frame = 0; liveView(lectureId)?.update(answer, { text: true }); });
  };
  let sawDone = false;
  const handle = (line) => {
    const ev = JSON.parse(line);
    if (ev.type === "sources") { answer.sources = ev.data || []; liveView(lectureId)?.update(answer, { sources: true }); }
    else if (ev.type === "token") { answer.text += ev.data; paintText(); }
    else if (ev.type === "error") throw new Error(ev.data);
    else if (ev.type === "history_warning") toast(ev.data || "Chat history could not be saved.");
    else if (ev.type === "done") sawDone = true;
  };

  try {
    const response = await fetch(`${API}/api/lectures/${lectureId}/chat`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", "Accept": "application/x-ndjson", ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}) },
      body: JSON.stringify({ question: answer.question, session_id: sessionId, turn_id: answer.turnId || (answer.turnId = makeSubmissionId()), response_language: appSettings.responseLanguage, response_style: appSettings.responseStyle, response_length: appSettings.responseLength }),
      signal: controller.signal
    });
    if (!response.ok) {
      const j = await response.json().catch(() => ({}));
      throw new Error(typeof j.detail === "string" ? j.detail : response.statusText || "Request failed");
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      lines.filter(Boolean).forEach(handle);
    }
    if (buffer.trim()) handle(buffer);
    if (!sawDone) throw new Error("The connection closed before the answer finished.");
    answer.status = "done";
  } catch (error) {
    if (error.name === "AbortError" || controller.signal.aborted) {
      answer.status = "stopped";
    } else {
      answer.status = "error";
      answer.error = error.message || "Something went wrong while generating the answer.";
    }
  } finally {
    if (frame) cancelAnimationFrame(frame);
    if (streams[lectureId]?.controller === controller) delete streams[lectureId];
    saveChat(lectureId, sessionId);
    const view = liveView(lectureId);
    if (view) {
      view.update(answer, { text: true, sources: true, footer: true });
      view.setBusy(false);
      view.announce(answer);
    }
  }
}

function tabChat(el) {
  const lectureId = current;
  let sessionId = getChatSessionId(lectureId);
  let log = loadChat(lectureId, sessionId);
  const lec = lectures.find((l) => l.id === lectureId);
  el.innerHTML = `
    <section class="chat-workspace">
      <header class="chat-workspace-header">
        <div class="chat-header-copy"><h2>${esc(lec.title)}</h2><p>Ask a question about this lecture.</p></div>
      </header>
      <div id="chat-history-panel" class="chat-history-panel" hidden></div>
      <div id="log" class="log polished-chat-log" role="log" aria-live="off" aria-label="Conversation"></div>
      <div id="chatStatus" class="sr-only" role="status" aria-live="polite"></div>
      <form id="ask" class="ask polished-composer">
        <div class="composer-box">
          <textarea id="q" rows="1" placeholder="Ask anything about this lecture…" autocomplete="off" maxlength="2000" aria-label="Your question"></textarea>
          <div class="composer-footer"><span>Lecture grounded</span><span class="question-counter" id="questionCounter" aria-live="off">0 / 2000</span><div class="composer-actions"><button type="button" class="ghost stop-message" id="stopAnswer" hidden>Stop</button><button class="btn send-message" id="sendQuestion" type="submit" aria-label="Send message">${ico("arrow-up-right")}</button></div></div>
        </div>
        <div class="chat-session-actions"><button type="button" id="chat-history-button" class="ghost chat-history-button">${ico("clock")} History</button><button type="button" id="reset" class="new-chat-button">${ico("plus")} <span>New chat</span></button></div>
      </form>
      <p class="chat-disclaimer">Check important answers against your lecture.</p>
    </section>`;

  const box = el.querySelector("#log");
  const input = el.querySelector("#q");
  const form = el.querySelector("#ask");
  const sendButton = el.querySelector("#sendQuestion");
  const stopButton = el.querySelector("#stopAnswer");
  const statusEl = el.querySelector("#chatStatus");

  const nearBottom = () => box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  const toBottom = () => { box.scrollTop = box.scrollHeight; };
  const articleFor = (m) => { const i = log.indexOf(m); return i < 0 ? null : box.querySelector(`article[data-i="${i}"]`); };

  const emptyState = () => `
    <div class="chat-empty-state">
      <h3>Ask anything about this lecture</h3>
      <div class="prompt-suggestions">
        <button type="button" data-prompt="Explain the main idea in simple terms.">Explain a concept</button>
        <button type="button" data-prompt="Give me a practical example from this lecture.">Show an example</button>
        <button type="button" data-prompt="Summarize the key points I should remember.">Summarize key points</button>
      </div>
    </div>`;

  // Full render: only on mount and "New chat". Streaming never goes through here.
  const drawAll = () => {
    box.innerHTML = log.length ? log.map((m, i) => msgHtml(m, i, log)).join("") : emptyState();
    toBottom();
  };

  // The view other code (streamAnswer) talks to. It touches only the parts of the DOM that changed.
  const view = {
    box,
    update(m, parts) {
      const art = articleFor(m);
      if (!art) return;
      const i = log.indexOf(m);
      const stick = nearBottom();
      if (parts.text) art.querySelector(".rich-content").innerHTML = messageContentHtml(m);
      if (parts.sources) {
        const slot = art.querySelector(".js-sources");
        const count = String(m.sources?.length || 0);
        // Only rebuild when the set of sources changed, so an opened <details> stays open while streaming.
        if (slot.dataset.count !== count) { slot.innerHTML = messageSourcesHtml(m); slot.dataset.count = count; }
      }
      if (parts.footer) {
        art.querySelector(".js-error").innerHTML = messageErrorHtml(m, i, i === log.length - 1);
        art.querySelector(".js-tools").innerHTML = messageToolsHtml(m, i);
      }
      if (stick) toBottom();
    },
    replace(m) {
      const art = articleFor(m);
      if (!art) return;
      const i = log.indexOf(m);
      art.outerHTML = msgHtml(m, i, log);
    },
    refreshFooter(index) {
      const m = log[index];
      if (m) this.update(m, { footer: true });
    },
    setBusy(busy) {
      sendButton.hidden = busy;
      stopButton.hidden = !busy;
      box.setAttribute("aria-busy", busy ? "true" : "false");
    },
    // Screen readers hear one short message when an answer finishes, not every streamed token.
    announce(m) {
      let text = "";
      if (m.status === "done") text = "Answer ready. " + plainText(m.text).slice(0, 300);
      else if (m.status === "error") text = "The answer could not be completed. " + (m.error || "");
      else if (m.status === "stopped") text = "Answer stopped.";
      statusEl.textContent = "";
      setTimeout(() => { statusEl.textContent = text; }, 60);
    }
  };
  chatViews[lectureId] = view;

  drawAll();
  if (streams[lectureId]) view.setBusy(true); // an answer started before the tab was re-opened is still streaming

  const resize = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 150)}px`; };
  if (pendingChatPrompt) { input.value = pendingChatPrompt; pendingChatPrompt = null; resize(); }
  const updateQuestionCounter = () => {
    const counter = el.querySelector("#questionCounter");
    if (counter) counter.textContent = `${input.value.length} / 2000`;
  };
  input.addEventListener("input", () => { resize(); updateQuestionCounter(); });
  updateQuestionCounter();

  const touchDevice = window.matchMedia("(pointer: coarse)").matches;
  input.addEventListener("keydown", (event) => {
    // Ignore Enter that confirms an IME composition (Japanese, Chinese, Korean, etc.).
    if (event.isComposing || event.keyCode === 229) return;
    // On phones Enter inserts a newline; the Send button submits.
    if (event.key === "Enter" && !event.shiftKey && !touchDevice) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  // One delegated handler for everything clickable inside the log.
  box.addEventListener("click", (event) => {
    const cite = event.target.closest("[data-cite]");
    if (cite) {
      const panel = cite.closest("article[data-i]")?.querySelector("details.source-panel");
      const item = panel?.querySelectorAll(".source-item")[Number(cite.dataset.cite)];
      if (panel && item) {
        panel.open = true;
        item.scrollIntoView({ behavior: appSettings.reduceMotion ? "auto" : "smooth", block: "nearest" });
        item.classList.add("is-cited");
        setTimeout(() => item.classList.remove("is-cited"), 1800);
      }
      return;
    }
    const sourceCopy = event.target.closest("[data-copy-source]");
    if (sourceCopy) {
      const article = sourceCopy.closest("article[data-i]");
      const message = article ? log[Number(article.dataset.i)] : null;
      const source = message?.sources?.[Number(sourceCopy.dataset.copySource)];
      if (source?.text) copyText(source.text, "Source passage copied");
      return;
    }
    const copy = event.target.closest("[data-copy-answer]");
    if (copy) { copyText(log[Number(copy.dataset.copyAnswer)]?.text || "", "Answer copied"); return; }
    const retry = event.target.closest("[data-retry]");
    if (retry) {
      const i = Number(retry.dataset.retry);
      const m = log[i];
      if (!m || m.role !== "ai" || streams[lectureId] || i !== log.length - 1 || !m.question) return;
      m.text = ""; m.sources = []; m.error = null; m.status = "streaming";
      view.replace(m);
      toBottom();
      saveChat(lectureId, sessionId);
      streamAnswer(lectureId, m, sessionId);
      return;
    }
    const prompt = event.target.closest("[data-prompt]");
    if (prompt) { input.value = prompt.dataset.prompt; form.requestSubmit(); }
  });

  stopButton.onclick = () => { streams[lectureId]?.controller.abort(); };

  el.querySelector("#reset").onclick = () => {
    streams[lectureId]?.controller.abort();
    saveChat(lectureId, sessionId);
    sessionId = createChatSessionId();
    store.set(chatSessionKey(lectureId), sessionId);
    log = [];
    chats[chatStateKey(lectureId)] = log;
    view.setBusy(false);
    drawAll();
    const panel = el.querySelector("#chat-history-panel");
    if (panel) panel.hidden = true;
    input.focus();
  };

  const historyButton = el.querySelector("#chat-history-button");
  const historyPanel = el.querySelector("#chat-history-panel");
  const refreshChatHistory = async () => {
    historyPanel.innerHTML = `<p class="sub">Loading saved conversations…</p>`;
    try {
      const data = await api(`/lectures/${encodeURIComponent(lectureId)}/chat-history`);
      const items = data.conversations || [];
      historyPanel.innerHTML = items.length ? `<div class="chat-history-list">${items.map((item) => `<button type="button" class="chat-history-item" data-chat-session="${esc(item.session_id)}"><strong>${esc(item.title || "Chat conversation")}</strong><span>${esc(fmt(item.updated_at))} · ${Number(item.message_count || 0)} messages</span></button>`).join("")}</div>` : `<p class="empty">No saved chats yet. Completed conversations will appear here.</p>`;
    } catch (error) {
      historyPanel.innerHTML = `<p class="err">${esc(error.message || "Could not load chat history.")}</p>`;
    }
  };
  historyButton.onclick = async () => {
    historyPanel.hidden = !historyPanel.hidden;
    if (!historyPanel.hidden) await refreshChatHistory();
  };
  historyPanel.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-chat-session]");
    if (!button) return;
    if (streams[lectureId]) { toast("Stop the current response before switching chats."); return; }
    const nextSessionId = button.dataset.chatSession;
    try {
      const data = await api(`/lectures/${encodeURIComponent(lectureId)}/chat-history/${encodeURIComponent(nextSessionId)}`);
      sessionId = nextSessionId;
      store.set(chatSessionKey(lectureId), sessionId);
      const turns = data.turns || [];
      log = turns.flatMap((turn) => [
        { role: "you", text: String(turn.question || ""), status: "done" },
        { role: "ai", text: String(turn.answer || ""), sources: Array.isArray(turn.sources) ? turn.sources : [], status: "done", question: String(turn.question || "") },
      ]);
      chats[chatStateKey(lectureId)] = log;
      saveChat(lectureId, sessionId);
      drawAll();
      historyPanel.hidden = true;
      input.focus();
    } catch (error) { toast(error.message || "Could not open this chat."); }
  });

  // Restore completed server-side turns after reload or on another device.
  (async () => {
    try {
      const data = await api(`/lectures/${encodeURIComponent(lectureId)}/chat-history/${encodeURIComponent(sessionId)}`);
      if (!el.isConnected || getChatSessionId(lectureId) !== sessionId || !(data.turns || []).length) return;
      log = (data.turns || []).flatMap((turn) => [
        { role: "you", text: String(turn.question || ""), status: "done" },
        { role: "ai", text: String(turn.answer || ""), sources: Array.isArray(turn.sources) ? turn.sources : [], status: "done", question: String(turn.question || "") },
      ]);
      chats[chatStateKey(lectureId)] = log;
      saveChat(lectureId, sessionId);
      drawAll();
    } catch { /* Local fallback remains available if the server history is unavailable. */ }
  })();

  form.onsubmit = (event) => {
    event.preventDefault();
    if (streams[lectureId]) return;
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    input.style.height = "auto";
    updateQuestionCounter();
    const previousLast = log.length - 1;
    const userMsg = { role: "you", text: q };
    const answer = { role: "ai", text: "", sources: [], question: q, status: "streaming" };
    log.push(userMsg, answer);
    if (previousLast >= 0) view.refreshFooter(previousLast); // older failed answers lose their Retry button
    if (previousLast < 0) box.innerHTML = "";               // clear the empty-state prompts
    box.insertAdjacentHTML("beforeend", msgHtml(userMsg, log.length - 2, log) + msgHtml(answer, log.length - 1, log));
    toBottom();                                              // your own message always scrolls into view
    saveChat(lectureId, sessionId);
    streamAnswer(lectureId, answer, sessionId);
    input.focus();
  };
}

function addSavedMaterialHistory(el, lectureId, kind, items, activeId, onSelect, stale = () => false) {
  if (!Array.isArray(items) || !items.length) return;
  const anchor = el.querySelector(".summary-hero-card");
  if (!anchor) return;
  const rows = items.map((item) => {
    const date = item.created_at ? new Date(item.created_at).toLocaleString() : "Saved version";
    const current = item.is_current ? " · Current lecture" : "";
    const selected = item.id === activeId ? " is-selected" : "";
    return `<button type="button" class="saved-material-version${selected}" data-saved-material-id="${esc(item.id)}"><strong>${esc(date)}</strong><span>${Number(item.content_chars || 0).toLocaleString()} characters${esc(current)}</span></button>`;
  }).join("");
  anchor.insertAdjacentHTML("afterend", `<details class="saved-material-history"><summary>${ico("clock")} Saved versions (${items.length})</summary><div class="saved-material-version-list">${rows}</div></details>`);
  el.querySelectorAll("[data-saved-material-id]").forEach((button) => {
    button.addEventListener("click", async () => {
      const id = button.dataset.savedMaterialId;
      button.disabled = true;
      try {
        const material = await api(`/lectures/${encodeURIComponent(lectureId)}/saved-materials/${encodeURIComponent(id)}`);
        if (stale()) return;
        await onSelect(material);
        el.querySelectorAll("[data-saved-material-id]").forEach((candidate) => {
          candidate.classList.toggle("is-selected", candidate.dataset.savedMaterialId === id);
        });
      } catch (error) {
        toast(error.message || "Could not open the saved version.");
      } finally { button.disabled = false; }
    });
  });
}

function tabSummary(el, alive = () => true) {
  const lectureId = current;
  const lec = lectures.find((l) => l.id === lectureId);
  let loadSeq = 0;
  const load = async (refresh) => {
    const mine = ++loadSeq;
    const stale = () => mine !== loadSeq || !alive();
    el.innerHTML = `
      <section class="summary-loading-card">
        <div class="summary-loading-icon"><span class="processing-spinner"></span></div>
        <div><strong>${refresh ? "Refreshing your study notes" : "Preparing your study notes"}</strong><p data-generation-stage>Submitting your summary to the background generation queue…</p><div class="generation-progress-track"><div data-generation-progress></div></div><span class="generation-progress-label" data-generation-percent>Queued</span></div>
        <pre class="generation-partial-output" data-generation-partial hidden aria-live="polite"></pre>
        <div class="summary-skeleton"><i></i><i></i><i></i><i></i></div>
      </section>`;
    try {
      let savedItems = [];
      let selectedSavedId = null;
      let result = null;
      if (!refresh) {
        try {
          const history = await api(`/lectures/${encodeURIComponent(lectureId)}/saved-materials?kind=summary`);
          savedItems = history.items || [];
          const currentSaved = savedItems.find((item) => item.is_current);
          if (currentSaved) {
            const saved = await api(`/lectures/${encodeURIComponent(lectureId)}/saved-materials/${encodeURIComponent(currentSaved.id)}`);
            selectedSavedId = currentSaved.id;
            result = { summary: saved.content };
          }
        } catch { /* Fall back to the existing cache-backed generation route. */ }
      }
      if (!result) {
        result = await runGenerationJob(
          `/lectures/${lectureId}/summary/jobs`,
          { refresh },
          { alive: () => !stale(), onProgress: (job) => updateGenerationProgress(el, job) },
        );
      }
      if (stale() || !result) return;
      if (result.history_saved === false) toast("Your notes are ready, but the saved copy could not be stored. Please retry after checking your connection.");
      if (!savedItems.length || refresh || !selectedSavedId) {
        try {
          const history = await api(`/lectures/${encodeURIComponent(lectureId)}/saved-materials?kind=summary`);
          savedItems = history.items || [];
          selectedSavedId = savedItems.find((item) => item.is_current)?.id || selectedSavedId;
        } catch {}
      }
      let text = String(result.summary || "").trim();
      const words = text ? text.match(/\S+/g).length : 0;
      const readingMinutes = Math.max(1, Math.ceil(words / 220));
      const sections = extractSummarySections(text);
      const outline = sections.length ? sections.map((name, index) => `<a href="#summary-section-${index + 1}" data-summary-target="summary-section-${index + 1}"><span>${String(index + 1).padStart(2, "0")}</span><b>${esc(name)}</b></a>`).join("") : `<a href="#summary-document" data-summary-target="summary-document"><span>01</span><b>Key ideas</b></a>`;
      el.innerHTML = `
        <section class="summary-page">
          <header class="summary-hero-card">
            <div class="summary-title-row">
              <div class="summary-title-icon">${ico("file-text")}</div>
              <div class="summary-title-copy"><div class="summary-kicker"><span></span> YOUR REVISION NOTES</div><h2>Lecture summary</h2><p>The key concepts, explained in a format that is easy to scan and revise.</p></div>
            </div>
            <div class="summary-actions"><button type="button" class="summary-action-button" id="copy-summary">${ico("clipboard-check")}<span>Copy notes</span></button><button type="button" class="summary-action-button" id="download-summary">${ico("download")}<span>Download .md</span></button><button type="button" class="btn" id="re">${ico("sparkles")} Refresh</button></div>
            <div class="summary-meta-row"><span>${ico("clock")} About ${readingMinutes} min read</span><i></i><span>${ico("layers")} ${words.toLocaleString()} words</span><i></i><span>${ico("book-open")} Lecture-based notes</span></div>
          </header>
          <div class="summary-reading-layout">
            <aside class="summary-outline-card"><div class="summary-outline-heading">IN THIS SUMMARY</div><nav class="summary-outline">${outline}</nav><div class="summary-outline-tip"><span>${ico("lightbulb")}</span><div><strong>Study tip</strong><p>Read one section, then try to explain the idea without looking at your notes.</p></div></div></aside>
            <article id="summary-document" class="summary-document">${renderRichText(text, { headingPrefix: "summary", listItemAnchors: false })}</article>
          </div>
          <footer class="summary-bottom-card"><div class="summary-bottom-icon">${ico("message-circle")}</div><div class="summary-bottom-copy"><strong>Want to understand a concept more deeply?</strong><p>Ask the study assistant to explain a point or walk through an example from this lecture.</p></div><button type="button" class="ghost" id="discuss-summary">Discuss with AI ${ico("arrow-up-right")}</button></footer>
        </section>`;
      addSavedMaterialHistory(el, lectureId, "summary", savedItems, selectedSavedId, async (material) => {
        text = String(material.content || "");
        const documentEl = el.querySelector("#summary-document");
        if (documentEl) documentEl.innerHTML = renderRichText(text, { headingPrefix: "summary", listItemAnchors: false });
        const sectionNames = extractSummarySections(text);
        const nav = el.querySelector(".summary-outline");
        if (nav) nav.innerHTML = sectionNames.length
          ? sectionNames.map((name, index) => `<a href="#summary-section-${index + 1}" data-summary-target="summary-section-${index + 1}"><span>${String(index + 1).padStart(2, "0")}</span><b>${esc(name)}</b></a>`).join("")
          : `<a href="#summary-document" data-summary-target="summary-document"><span>01</span><b>Key ideas</b></a>`;
        const wordsNow = text ? text.match(/\S+/g).length : 0;
        const minutesNow = Math.max(1, Math.ceil(wordsNow / 220));
        const meta = el.querySelector(".summary-meta-row");
        if (meta) meta.innerHTML = `<span>${ico("clock")} About ${minutesNow} min read</span><i></i><span>${ico("layers")} ${wordsNow.toLocaleString()} words</span><i></i><span>${ico("book-open")} Saved lecture summary</span>`;
        typesetMath(documentEl);
        el.querySelectorAll("[data-summary-target]").forEach((link) => link.addEventListener("click", (event) => {
          event.preventDefault();
          el.querySelector(`[id="${link.dataset.summaryTarget}"]`)?.scrollIntoView({ behavior: "auto", block: "start" });
        }));
      }, stale);
      typesetMath(el.querySelector("#summary-document"));
      el.querySelectorAll("[data-summary-target]").forEach((link) => {
        link.addEventListener("click", (event) => {
          event.preventDefault();
          const target = el.querySelector(`[id="${link.dataset.summaryTarget}"]`);
          target?.scrollIntoView({ behavior: "auto", block: "start" });
        });
      });
      el.querySelector("#copy-summary").onclick = () => copyText(text, "Summary copied");
      el.querySelector("#download-summary").onclick = () => {
        const safeTitle = String(lec?.title || "lecture").replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase() || "lecture";
        const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${safeTitle}-summary.md`;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        toast("Summary download started");
      };
      el.querySelector("#re").onclick = () => load(true);
      el.querySelector("#discuss-summary").onclick = () => {
        pendingWorkspaceTab = null;
        pendingChatPrompt = "Help me understand the main ideas in the lecture summary. Explain them step by step and use examples where useful.";
        const chatTab = document.querySelector('.workspace-tabs [data-tab="Chat"]');
        if (chatTab) chatTab.click();
      };
    } catch (error) {
      if (stale()) return;
      el.innerHTML = `<section class="summary-error-card"><div class="summary-error-icon">${ico("circle-help")}</div><div><h3>We couldn't prepare your summary</h3><p>${esc(error.message)}</p><button type="button" class="btn" id="re">Try again</button></div></section>`;
      el.querySelector("#re").onclick = () => load(false);
    }
  };
  load(false);
}

function tabDetailedNotes(el, alive = () => true) {
  const lectureId = current;
  const lec = lectures.find((l) => l.id === lectureId);
  let loadSeq = 0;
  const load = async (refresh) => {
    const mine = ++loadSeq;
    const stale = () => mine !== loadSeq || !alive();
    el.innerHTML = `
      <section class="summary-loading-card">
        <div class="summary-loading-icon"><span class="processing-spinner"></span></div>
        <div><strong>${refresh ? "Refreshing detailed notes" : "Building detailed lecture notes"}</strong><p data-generation-stage>Submitting detailed notes to the background generation queue…</p><div class="generation-progress-track"><div data-generation-progress></div></div><span class="generation-progress-label" data-generation-percent>Queued</span></div>
        <pre class="generation-partial-output" data-generation-partial hidden aria-live="polite"></pre>
        <div class="summary-skeleton"><i></i><i></i><i></i><i></i></div>
      </section>`;
    try {
      let savedItems = [];
      let selectedSavedId = null;
      let result = null;
      if (!refresh) {
        try {
          const history = await api(`/lectures/${encodeURIComponent(lectureId)}/saved-materials?kind=detailed_notes`);
          savedItems = history.items || [];
          const currentSaved = savedItems.find((item) => item.is_current);
          if (currentSaved) {
            const saved = await api(`/lectures/${encodeURIComponent(lectureId)}/saved-materials/${encodeURIComponent(currentSaved.id)}`);
            selectedSavedId = currentSaved.id;
            result = { detailed_notes: saved.content };
          }
        } catch { /* Fall back to the existing cache-backed generation route. */ }
      }
      if (!result) {
        result = await runGenerationJob(
          `/lectures/${lectureId}/detailed-notes/jobs`,
          { refresh },
          { alive: () => !stale(), onProgress: (job) => updateGenerationProgress(el, job) },
        );
      }
      if (stale() || !result) return;
      if (result.history_saved === false) toast("Your notes are ready, but the saved copy could not be stored. Please retry after checking your connection.");
      if (!savedItems.length || refresh || !selectedSavedId) {
        try {
          const history = await api(`/lectures/${encodeURIComponent(lectureId)}/saved-materials?kind=detailed_notes`);
          savedItems = history.items || [];
          selectedSavedId = savedItems.find((item) => item.is_current)?.id || selectedSavedId;
        } catch {}
      }
      let text = String(result.detailed_notes || "").trim();
      const words = text ? text.match(/\S+/g).length : 0;
      const readingMinutes = Math.max(1, Math.ceil(words / 220));
      const sections = extractSummarySections(text);
      const outline = sections.length
        ? sections.map((name, index) => `<a href="#detailed-section-${index + 1}" data-detailed-target="detailed-section-${index + 1}"><span>${String(index + 1).padStart(2, "0")}</span><b>${esc(name)}</b></a>`).join("")
        : `<a href="#detailed-notes-document" data-detailed-target="detailed-notes-document"><span>01</span><b>Detailed notes</b></a>`;
      el.innerHTML = `
        <section class="summary-page detailed-notes-page">
          <header class="summary-hero-card">
            <div class="summary-title-row">
              <div class="summary-title-icon">${ico("book-open")}</div>
              <div class="summary-title-copy"><div class="summary-kicker"><span></span> IN-DEPTH STUDY GUIDE</div><h2>Detailed lecture notes</h2><p>Step-by-step explanations, definitions, examples, and revision checkpoints drawn from your lecture material.</p></div>
            </div>
            <div class="summary-actions"><button type="button" class="summary-action-button" id="copy-detailed-notes">${ico("clipboard-check")}<span>Copy notes</span></button><button type="button" class="summary-action-button" id="download-detailed-notes">${ico("download")}<span>Download .md</span></button><button type="button" class="btn" id="refresh-detailed-notes">${ico("sparkles")} Refresh</button></div>
            <div class="summary-meta-row"><span>${ico("clock")} About ${readingMinutes} min read</span><i></i><span>${ico("layers")} ${words.toLocaleString()} words</span><i></i><span>${ico("book-open")} Lecture-grounded guide</span></div>
          </header>
          <div class="summary-reading-layout">
            <aside class="summary-outline-card"><div class="summary-outline-heading">IN THESE NOTES</div><nav class="summary-outline">${outline}</nav><div class="summary-outline-tip"><span>${ico("lightbulb")}</span><div><strong>Study tip</strong><p>Pause after each section and explain the concept without looking at the notes.</p></div></div></aside>
            <article id="detailed-notes-document" class="summary-document">${renderRichText(text, { headingPrefix: "detailed", listItemAnchors: false })}</article>
          </div>
          <footer class="summary-bottom-card"><div class="summary-bottom-icon">${ico("message-circle")}</div><div class="summary-bottom-copy"><strong>Need help with a difficult section?</strong><p>Ask the study assistant to explain it step by step or create a worked example based on this lecture.</p></div><button type="button" class="ghost" id="discuss-detailed-notes">Discuss with AI ${ico("arrow-up-right")}</button></footer>
        </section>`;
      addSavedMaterialHistory(el, lectureId, "detailed_notes", savedItems, selectedSavedId, async (material) => {
        text = String(material.content || "");
        const documentEl = el.querySelector("#detailed-notes-document");
        if (documentEl) documentEl.innerHTML = renderRichText(text, { headingPrefix: "detailed", listItemAnchors: false });
        const sectionNames = extractSummarySections(text);
        const nav = el.querySelector(".summary-outline");
        if (nav) nav.innerHTML = sectionNames.length
          ? sectionNames.map((name, index) => `<a href="#detailed-section-${index + 1}" data-detailed-target="detailed-section-${index + 1}"><span>${String(index + 1).padStart(2, "0")}</span><b>${esc(name)}</b></a>`).join("")
          : `<a href="#detailed-notes-document" data-detailed-target="detailed-notes-document"><span>01</span><b>Detailed notes</b></a>`;
        const wordsNow = text ? text.match(/\S+/g).length : 0;
        const minutesNow = Math.max(1, Math.ceil(wordsNow / 220));
        const meta = el.querySelector(".summary-meta-row");
        if (meta) meta.innerHTML = `<span>${ico("clock")} About ${minutesNow} min read</span><i></i><span>${ico("layers")} ${wordsNow.toLocaleString()} words</span><i></i><span>${ico("book-open")} Saved detailed notes</span>`;
        typesetMath(documentEl);
        el.querySelectorAll("[data-detailed-target]").forEach((link) => link.addEventListener("click", (event) => {
          event.preventDefault();
          el.querySelector(`[id="${link.dataset.detailedTarget}"]`)?.scrollIntoView({ behavior: "auto", block: "start" });
        }));
      }, stale);
      typesetMath(el.querySelector("#detailed-notes-document"));
      el.querySelectorAll("[data-detailed-target]").forEach((link) => {
        link.addEventListener("click", (event) => {
          event.preventDefault();
          const target = el.querySelector(`[id="${link.dataset.detailedTarget}"]`);
          target?.scrollIntoView({ behavior: "auto", block: "start" });
        });
      });
      el.querySelector("#copy-detailed-notes").onclick = () => copyText(text, "Detailed notes copied");
      el.querySelector("#download-detailed-notes").onclick = () => {
        const safeTitle = String(lec?.title || "lecture").replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase() || "lecture";
        const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${safeTitle}-detailed-notes.md`;
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        toast("Detailed-notes download started");
      };
      el.querySelector("#refresh-detailed-notes").onclick = () => load(true);
      el.querySelector("#discuss-detailed-notes").onclick = () => {
        pendingChatPrompt = "Walk me through the detailed lecture notes step by step. Start with the hardest or most important concepts, use only the lecture material, and give examples where supported.";
        const chatTab = document.querySelector('.workspace-tabs [data-tab="Chat"]');
        if (chatTab) chatTab.click();
      };
    } catch (error) {
      if (stale()) return;
      el.innerHTML = `<section class="summary-error-card"><div class="summary-error-icon">${ico("circle-help")}</div><div><h3>We couldn't prepare detailed notes</h3><p>${esc(error.message)}</p><button type="button" class="btn" id="retry-detailed-notes">Try again</button></div></section>`;
      el.querySelector("#retry-detailed-notes").onclick = () => load(false);
    }
  };
  load(false);
}

function tabQuiz(el, alive = () => true) {
  const lectureId = current;
  el.innerHTML = `<div class="row"><label>Questions <select id="n">${[3, 5, 8, 10].map((n) => `<option ${n === 5 ? "selected" : ""}>${n}</option>`).join("")}</select></label><button class="btn" id="gen">Generate quiz</button></div><p class="saved-quiz-status" id="saved-quiz-status" role="status"></p><section class="saved-quiz-history"><header><h3>Previous quizzes</h3><p>Open a saved quiz without generating it again.</p></header><div id="saved-quiz-list"><p class="sub">Loading saved quizzes…</p></div></section><div id="qz"></div>`;
  const out = el.querySelector("#qz");
  const gen = el.querySelector("#gen");
  const count = el.querySelector("#n");
  const historyList = el.querySelector("#saved-quiz-list");
  const status = el.querySelector("#saved-quiz-status");
  count.value = String(appSettings.quizQuestionCount);
  let quizHistory = [];
  let currentQuizSession = null;

  const refreshQuizHistory = async () => {
    if (!historyList || !alive()) return [];
    try {
      const data = await api(`/lectures/${encodeURIComponent(lectureId)}/quiz-history`);
      quizHistory = data.quizzes || [];
      historyList.innerHTML = quizHistory.length ? `<div class="saved-quiz-list">${quizHistory.map((item) => {
        const score = item.latest_score == null ? "Not attempted" : `${Number(item.latest_score).toFixed(0)}% latest score`;
        const currentLabel = item.is_current ? " · Current lecture version" : " · Previous lecture version";
        return `<button type="button" class="saved-quiz-item" data-saved-quiz-id="${esc(item.id)}"><strong>${esc(fmt(item.created_at) || "Saved quiz")}</strong><span>${Number(item.question_count || 0)} questions · ${Number(item.attempt_count || 0)} attempts · ${esc(score)}${esc(currentLabel)}</span></button>`;
      }).join("")}</div>` : `<p class="empty">No saved quizzes yet. Your first completed quiz will be saved here.</p>`;
      return quizHistory;
    } catch (error) {
      historyList.innerHTML = `<p class="err">${esc(error.message || "Could not load quiz history.")}</p>`;
      return [];
    }
  };

  const openSavedQuiz = async (quizId, { automatic = false } = {}) => {
    const saved = await api(`/lectures/${encodeURIComponent(lectureId)}/quiz-history/${encodeURIComponent(quizId)}`);
    if (!alive()) return;
    currentQuizSession = { id: saved.quiz_id, question_count: (saved.questions || []).length };
    if ([3, 5, 8, 10].includes(currentQuizSession.question_count)) {
      count.value = String(currentQuizSession.question_count);
    }
    gen.textContent = "Generate new quiz";
    if (status) status.textContent = automatic
      ? "Your saved quiz has been reopened. It will not be generated again unless you choose Generate new quiz."
      : "Saved quiz reopened. Your previous attempts are shown below.";
    renderQuiz(out, saved.questions || [], saved.quiz_id, lectureId, alive, saved.attempts || [], async () => {
      await refreshQuizHistory();
    });
  };

  historyList.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-saved-quiz-id]");
    if (!button) return;
    button.disabled = true;
    try {
      await openSavedQuiz(button.dataset.savedQuizId);
    } catch (error) { if (alive()) toast(error.message || "Could not open saved quiz."); }
    finally { button.disabled = false; }
  });

  count.onchange = () => {
    const nextCount = Number(count.value);
    if (SETTING_OPTIONS.quizQuestionCount.includes(nextCount)) { appSettings.quizQuestionCount = nextCount; persistSettings(); }
    currentQuizSession = null;
    const matching = quizHistory.find((item) => item.is_current && Number(item.question_count) === nextCount);
    if (matching) {
      gen.textContent = "Open saved quiz";
      if (status) status.textContent = "A saved quiz with this question count is available. Select it from Previous quizzes to reopen it.";
    } else {
      gen.textContent = "Generate quiz";
      if (status) status.textContent = "No saved quiz matches this question count and current lecture version.";
    }
  };

  gen.onclick = async () => {
    const selectedCount = Number(count.value);
    const existing = quizHistory.find((item) => item.is_current && Number(item.question_count) === selectedCount);
    if (existing && !currentQuizSession) {
      try { await openSavedQuiz(existing.id); }
      catch (error) { if (alive()) toast(error.message || "Could not open saved quiz."); }
      return;
    }
    gen.disabled = true;
    out.innerHTML = `<section class="summary-loading-card"><div class="summary-loading-icon"><span class="processing-spinner"></span></div><div><strong>Preparing your quiz</strong><p data-generation-stage>${currentQuizSession ? "Creating a fresh quiz version…" : "Checking saved quiz content and preparing your quiz…"}</p><div class="generation-progress-track"><div data-generation-progress></div></div><span class="generation-progress-label" data-generation-percent>Queued</span></div></section>`;
    try {
      const result = await runGenerationJob(
        `/lectures/${encodeURIComponent(lectureId)}/quiz/jobs`,
        { num_questions: selectedCount, refresh: Boolean(existing || currentQuizSession) },
        { alive, onProgress: (job) => updateGenerationProgress(out, job) },
      );
      if (!alive() || !result) return;
      currentQuizSession = { id: result.quiz_id, question_count: (result.questions || []).length };
      gen.textContent = "Generate new quiz";
      if (status) status.textContent = "Your quiz has been saved. Reopen it from Previous quizzes whenever you return.";
      renderQuiz(out, (result.questions || []).filter((q) => q.question && q.options), result.quiz_id, lectureId, alive, [], async () => {
        await refreshQuizHistory();
      });
      await refreshQuizHistory();
    } catch (error) {
      if (alive()) out.innerHTML = `<p class="err">${esc(error.message)}</p>`;
    } finally { gen.disabled = false; }
  };

  (async () => {
    const items = await refreshQuizHistory();
    if (!alive()) return;
    const preferredCount = Number(count.value);
    const current = items.find((item) => item.is_current && Number(item.question_count) === preferredCount)
      || items.find((item) => item.is_current);
    if (current) {
      try { await openSavedQuiz(current.id, { automatic: true }); }
      catch (error) { if (alive()) toast(error.message || "Could not reopen the saved quiz."); }
    }
  })();
}

function renderQuiz(out, qs, quizId, lectureId, alive = () => true, attempts = [], onAttemptSaved = () => {}) {
  if (!out || !out.isConnected) return;
  if (!qs.length) { out.innerHTML = `<p class="err">No usable questions came back. Generate the quiz again.</p>`; return; }
  if (!quizId) { out.innerHTML = `<p class="err">This quiz could not be prepared for score tracking. Generate it again.</p>`; return; }
  const attemptHistory = attempts.length ? `<section class="saved-quiz-attempts"><h3>Previous attempts</h3>${attempts.map((item) => {
    const result = item.result || {};
    return `<div class="saved-quiz-attempt"><strong>${Number(result.score || 0)} / ${Number(result.total || 0)} (${Number(result.percentage || 0).toFixed(0)}%)</strong><span>${esc(fmt(item.attempted_at) || "Saved attempt")}</span></div>`;
  }).join("")}</section>` : "";
  out.innerHTML = `${attemptHistory}<form id="qf">${qs.map((q, i) => `<fieldset class="card"><legend>${i + 1}. ${esc(q.question)}</legend>${Object.entries(q.options).map(([k, v]) => `<label class="opt"><input type="radio" name="q${i}" value="${esc(k)}"> <b>${esc(k)}.</b> ${esc(v)}</label>`).join("")}<p class="why" hidden></p></fieldset>`).join("")}<button class="btn" type="submit">Check answers</button> <span id="score" role="status"></span></form>`;
  const form = out.querySelector("#qf");
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (!alive()) return;
    const submitButton = form.querySelector('button[type="submit"]');
    const score = form.querySelector("#score");
    const sets = form.querySelectorAll("fieldset");
    const answers = qs.map((q, i) => sets[i].querySelector("input:checked")?.value || null);
    submitButton.disabled = true;
    if (score) score.textContent = "Saving and checking your answers...";
    try {
      const scored = await post(`/lectures/${encodeURIComponent(lectureId)}/quiz/attempts`, {
        quiz_id: quizId,
        submission_id: makeSubmissionId(),
        answers,
      });
      if (!alive()) return;
      (scored.results || []).forEach((result, index) => {
        const fieldset = sets[index];
        if (!fieldset) return;
        fieldset.classList.toggle("right", Boolean(result.is_correct));
        fieldset.classList.toggle("wrong", !result.is_correct);
        const explanation = fieldset.querySelector(".why");
        if (explanation) {
          explanation.hidden = false;
          explanation.textContent = (result.is_correct ? "Correct. " : `Correct answer: ${result.correct_answer}. `) + (result.explanation || "");
        }
      });
      if (score) score.textContent = `You got ${scored.score} of ${scored.total} (${Math.round(Number(scored.percentage) || 0)}%). Result saved.`;
      form.querySelectorAll('input[type="radio"]').forEach((input) => { input.disabled = true; });
      submitButton.textContent = "Attempt saved";
      onAttemptSaved();
    } catch (error) {
      if (!alive()) return;
      if (score) score.textContent = error.message || "Your attempt could not be saved.";
      submitButton.disabled = false;
    }
  };
}

function tabEval(el, alive = () => true) {
  const lectureId = current;
  el.innerHTML = `<p class="sub">Add test questions with the answer you expect. Rows missing either part are ignored.</p><div id="rows"></div><div class="row"><button class="ghost" id="add" type="button">Add row</button><button class="btn" id="run">Run evaluation</button></div><div id="res"></div>`;
  const rows = el.querySelector("#rows");
  const res = el.querySelector("#res");
  const run = el.querySelector("#run");
  const addRow = () => {
    const d = document.createElement("div");
    d.className = "erow";
    d.innerHTML = `<input placeholder="Question" aria-label="Question"><input placeholder="Expected answer" aria-label="Expected answer">`;
    rows.append(d);
  };
  addRow(); addRow();
  el.querySelector("#add").onclick = addRow;
  run.onclick = async () => {
    const items = [...rows.querySelectorAll(".erow")].map((r) => { const [a, b] = r.querySelectorAll("input"); return { question: a.value.trim(), ground_truth: b.value.trim() }; }).filter((i) => i.question && i.ground_truth);
    if (!items.length) return toast("Add at least one question with an expected answer");
    run.disabled = true;
    res.innerHTML = `<p class="empty">Running the evaluation. This can take a few minutes.</p>`;
    try {
      const { scores, n } = await post(`/lectures/${lectureId}/evaluate`, { items });
      if (!alive()) return;
      const tiles = [["Faithfulness", "faithfulness"], ["Answer relevancy", "answer_relevancy"], ["Context precision", "context_precision"], ["Context recall", "context_recall"]];
      res.innerHTML = `<p class="sub">Calculated from ${n} question${n === 1 ? "" : "s"}.</p><div class="tiles">${tiles.map(([l, k]) => `<div class="tile"><b>${Number.isFinite(scores[k]) ? Math.round(scores[k] * 100) + "%" : "N/A"}</b><span>${l}</span></div>`).join("")}</div>`;
    } catch (e) {
      if (alive()) res.innerHTML = `<p class="err">${esc(e.message)}</p>`;
    } finally { run.disabled = false; }
  };
}
bootstrapAuth();