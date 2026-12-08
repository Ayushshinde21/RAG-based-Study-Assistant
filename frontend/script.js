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
  themeMode: "system",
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
    result.themeMode = ["dark", "light"].includes(oldTheme) ? oldTheme : "system";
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
  const labels = { dashboard: "Overview", lectures: "My Lectures", workspace: "Study Workspace", settings: "Settings", privacy: "Privacy policy", terms: "Terms and conditions", farms: "Farm data", admin: "Administration" };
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
  if (currentUser.role === "farmer" && page !== "farms") {
    location.hash = "#/farms";
    return;
  }
  if (currentUser.role === "student" && (page === "farms" || page === "admin")) {
    location.hash = "#/dashboard";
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
  $("#nav-count").textContent = lectures.length;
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
    farms: signedIn && currentUser.role === "farmer",
    admin: signedIn && currentUser.role === "admin",
    settings: signedIn && currentUser.role !== "farmer",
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
          ${isRegister ? `<label>Account type<select name="role"><option value="student">Student</option><option value="faculty">Faculty</option></select></label>` : ""}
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
            <div class="settings-row"><div class="settings-row-copy"><strong>Display name</strong><small>${esc(displayName)}</small></div><span class="settings-readonly">${ico("user-round")}</span></div>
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
    : "These terms cover your use of Campus Study Desk, including lecture uploads, generated notes, question answering, quizzes, and evaluation tools. The deployed operator must confirm the details below before making the service public.";
  const privacySections = `
    <section><h2>1. Information the service processes</h2><p>The application can process account details, farm names and manually entered farm readings, audio and video recordings, documents, lecture titles, extracted transcripts, text passages created for search, questions you submit, and generated study materials. Operational logs may also contain request details needed to run and troubleshoot the service.</p></section>
    <section><h2>2. How information is used</h2><p>Material is used to transcribe recordings, build searchable lecture indexes, answer questions, prepare summaries and detailed notes, generate quizzes, and evaluate answers. It may also be used to maintain service security and diagnose failures.</p></section>
    <section><h2>3. External service providers</h2><p>Audio transcription and Hindi-to-English speech translation run locally within the application server using faster-whisper; recording audio is not sent to Sarvam AI by this application. Text prompts and evaluation content may be sent to Google Gemini or Groq when those model-powered features are used. Review the current terms and privacy notices of enabled model providers before deployment and update this section if the configuration changes.</p></section>
    <section><h2>4. Storage and retention</h2><p>Lecture files, transcripts, indexes, and generated material may be stored in the application's configured server storage. This code package does not define a complete automatic retention or deletion schedule. The operator must state how long each data type is kept, how a user can request deletion, and how backups are handled before public release.</p></section>
    <section><h2>5. Browser storage</h2><p>The frontend uses browser local storage for interface preferences and limited navigation state, such as the chosen colour theme and recently selected lecture. The API uses an HttpOnly, SameSite session cookie and a CSRF token for signed-in sessions. Account and farm records are stored in the configured server database. The operator should confirm and document the exact cookie and storage practices of the production hosting setup. The supplied frontend does not include an advertising tracker. Hosting, reverse proxies, or third-party services may apply their own logging or storage, which must be documented for the deployed service.</p></section>
    <section><h2>6. Your choices</h2><p>Do not upload material unless you have the right to use it for this purpose. Avoid including passwords, payment details, or unrelated sensitive personal information. To request access to or deletion of information, contact the operator using the contact details published on the deployed service.</p></section>
    <section><h2>7. Security</h2><p>The operator should restrict access to uploaded material, protect API credentials, configure transport security, maintain dependencies, and define a response process for incidents. No website or storage system can be guaranteed completely secure.</p></section>
    <section><h2>8. Changes to this policy</h2><p>This policy should be updated when data practices, service providers, hosting, or retention rules change. The operator must publish a working contact address and the date of the latest substantive revision.</p></section>`;
  const termsSections = `
    <section><h2>1. Purpose of the service</h2><p>Campus Study Desk provides student lecture tools, administrator account controls, and a farmer workspace for manually managing farm records and readings. Farm records in this release are not live sensor feeds.</p></section>
    <section><h2>2. Your material and permissions</h2><p>You remain responsible for the content you upload and for having the rights or permissions needed to process it. Do not upload material unlawfully, infringe another person's rights, or submit content you are not authorized to share with the service's configured providers.</p></section>
    <section><h2>3. Generated content and accuracy</h2><p>Transcripts, answers, summaries, quizzes, and evaluation results may contain omissions or errors. Check important claims against the original lecture and linked source passages. The service is a study aid, not a substitute for your course instructions, an instructor's judgment, or professional advice.</p></section>
    <section><h2>4. Acceptable use</h2><p>Do not attempt to disrupt the service, bypass access controls, upload malicious files, misuse other people's material, or use the service to violate applicable law. The operator may limit access to protect the service or respond to misuse, subject to applicable law.</p></section>
    <section><h2>5. Third-party services</h2><p>Some functions depend on external transcription or model providers. Their availability, processing, and terms may affect the service. The operator should identify the providers used in the deployed instance and link to their current notices in the privacy policy.</p></section>
    <section><h2>6. Availability and changes</h2><p>Features may be changed, interrupted, or unavailable because of maintenance, provider limits, network issues, or technical failures. The operator should not promise uninterrupted availability unless it can support that commitment.</p></section>
    <section><h2>7. Disclaimers and applicable law</h2><p>To the extent permitted by applicable law, the service is provided without a guarantee that every output will be accurate, complete, or available at all times. The operator must identify the contracting entity, applicable jurisdiction, and any legally required consumer notices before launch. Nothing in these terms removes rights that cannot lawfully be excluded.</p></section>
    <section><h2>8. Updates and contact</h2><p>These terms should be revised when the service or its legal requirements change. The operator must publish a valid contact address and the date of the latest substantive revision.</p></section>`;

  const sections = isPrivacy ? privacySections : termsSections;
  const notice = `<aside class="legal-review-notice" role="note"><strong>Required before public launch</strong><p>Add the real operator or business name, a monitored contact email, the applicable jurisdiction, and confirmed data-retention details. The application now provides student, farmer, and administrator accounts with role-based API checks. Test these controls in the deployed environment and use shared durable storage before exposing real student or farm records publicly. Review this page against the live hosting and API configuration. These details are not inferred or invented in this project.</p></aside>`;
  $("#view").innerHTML = `
    <article class="legal-page">
      <header class="legal-page-header"><p class="eyebrow">CAMPUS STUDY DESK</p><h1>${title}</h1><p class="legal-updated">Last reviewed: 20 October 2026</p><p class="legal-intro">${intro}</p></header>
      ${notice}
      <div class="legal-content">${sections}</div>
      <p class="legal-back"><a href="#/dashboard">Back to portal</a></p>
    </article>`;
}

function renderInfo() {
  const lec = lectures.find((l) => l.id === current);
  const totalChunks = lectures.reduce((sum, l) => sum + (Number(l.num_chunks) || 0), 0);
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
      <div class="library-health"><div><strong>${lectures.length}</strong><div><span>saved lecture${lectures.length === 1 ? "" : "s"}</span></div></div><div style="text-align:right"><strong>${totalChunks}</strong><div><span>indexed chunks</span></div></div></div>
      <div class="server-status ${serverOnline ? "" : "offline"}" style="margin-top:13px"><span class="status-dot"></span><span>${serverOnline ? "Study library connected" : "Waiting for API connection"}</span></div>
    </section>`;
}

function lectureList(items, manage = false) {
  if (!items.length) return `<p class="empty">No lectures here yet. Upload one from the dashboard to get started.</p>`;
  return `<ul class="lecs">${items.map((l) => `<li class="lec"><div><b>${esc(l.title)}</b><small>${l.num_chunks} chunk${l.num_chunks === 1 ? "" : "s"}, added ${fmt(l.created_at)}</small></div><div class="acts"><a class="btn sm" href="#/workspace/${esc(l.id)}">Open</a>${manage ? `<button class="ghost sm" data-ren="${esc(l.id)}">Rename</button><button class="ghost sm danger" data-del="${esc(l.id)}">Delete</button>` : ""}</div></li>`).join("")}</ul>`;
}

// Dashboard + processing
function viewDashboard() {
  const ordered = [...lectures].sort((a, b) => new Date(b.created_at || 0) - new Date(a.created_at || 0));
  const latest = ordered[0];
  const totalChunks = lectures.reduce((sum, l) => sum + (Number(l.num_chunks) || 0), 0);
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
    const filtered = lectures.filter((l) => String(l.title || "").toLocaleLowerCase().includes(q));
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
          delete chats[del];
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
const CHAT_STORE_LIMIT = 40;          // messages kept per lecture in the browser
const chatKey = (id) => "chat:" + id;
const streams = {};                   // lectureId -> { controller, answer } while an answer is streaming
const chatViews = {};                 // lectureId -> currently mounted chat view
const liveView = (id) => { const v = chatViews[id]; return v && v.box.isConnected ? v : null; };

function loadChat(id) {
  if (chats[id]) return chats[id];
  let list = [];
  try {
    const parsed = JSON.parse(store.get(chatKey(id)) || "[]");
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
  // A page refresh mid-answer leaves a "streaming" message that can never finish.
  list.forEach((m) => {
    if (m.role === "ai" && m.status === "streaming") {
      if (m.text) m.status = "stopped";
      else { m.status = "error"; m.error = "This answer was interrupted. Try again."; }
    }
  });
  return (chats[id] = list);
}

function saveChat(id) {
  const log = chats[id];
  if (!log) return;
  if (!log.length) { store.remove(chatKey(id)); return; }
  let tail = log.slice(-CHAT_STORE_LIMIT);
  if (tail[0] && tail[0].role === "ai") tail = tail.slice(1); // never start mid-exchange
  store.set(chatKey(id), JSON.stringify(tail.map(({ role, text, sources, error, status, question }) => ({ role, text, sources, error, status, question }))));
}

const plainText = (md) => String(md || "").replace(/```[\s\S]*?```/g, " code block ").replace(/[`*_#>|]/g, "").replace(/\s+/g, " ").trim();

const THINKING_HTML = '<div class="thinking-state"><span></span><span></span><span></span><em>Finding an answer in your lecture…</em></div>';
const messageContentHtml = (m) => m.text ? renderRichText(m.text) : (m.status === "streaming" ? THINKING_HTML : "");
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
async function streamAnswer(lectureId, answer) {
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
    else if (ev.type === "done") sawDone = true;
  };

  try {
    const response = await fetch(`${API}/api/lectures/${lectureId}/chat`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", "Accept": "application/x-ndjson", ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}) },
      body: JSON.stringify({ question: answer.question, session_id: sid, response_language: appSettings.responseLanguage, response_style: appSettings.responseStyle, response_length: appSettings.responseLength }),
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
    saveChat(lectureId);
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
  const log = loadChat(lectureId);
  const lec = lectures.find((l) => l.id === lectureId);
  el.innerHTML = `
    <section class="chat-workspace">
      <header class="chat-workspace-header">
        <div class="chat-header-copy"><h2>${esc(lec.title)}</h2><p>Ask a question about this lecture.</p></div>
      </header>
      <div id="log" class="log polished-chat-log" role="log" aria-live="off" aria-label="Conversation"></div>
      <div id="chatStatus" class="sr-only" role="status" aria-live="polite"></div>
      <form id="ask" class="ask polished-composer">
        <div class="composer-box">
          <textarea id="q" rows="1" placeholder="Ask anything about this lecture…" autocomplete="off" maxlength="2000" aria-label="Your question"></textarea>
          <div class="composer-footer"><span>Lecture grounded</span><span class="question-counter" id="questionCounter" aria-live="off">0 / 2000</span><div class="composer-actions"><button type="button" class="ghost stop-message" id="stopAnswer" hidden>Stop</button><button class="btn send-message" id="sendQuestion" type="submit" aria-label="Send message">${ico("arrow-up-right")}</button></div></div>
        </div>
        <button type="button" id="reset" class="new-chat-button">${ico("plus")} <span>New chat</span></button>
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
      saveChat(lectureId);
      streamAnswer(lectureId, m);
      return;
    }
    const prompt = event.target.closest("[data-prompt]");
    if (prompt) { input.value = prompt.dataset.prompt; form.requestSubmit(); }
  });

  stopButton.onclick = () => { streams[lectureId]?.controller.abort(); };

  el.querySelector("#reset").onclick = async () => {
    streams[lectureId]?.controller.abort();
    log.length = 0;
    saveChat(lectureId);
    view.setBusy(false);
    drawAll();
    try { await post(`/lectures/${lectureId}/chat/reset?session_id=${sid}`); } catch {}
    input.focus();
  };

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
    saveChat(lectureId);
    streamAnswer(lectureId, answer);
    input.focus();
  };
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
      const result = await runGenerationJob(
        `/lectures/${lectureId}/summary/jobs`,
        { refresh },
        { alive: () => !stale(), onProgress: (job) => updateGenerationProgress(el, job) },
      );
      if (stale() || !result) return;
      const text = String(result.summary || "").trim();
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
      const result = await runGenerationJob(
        `/lectures/${lectureId}/detailed-notes/jobs`,
        { refresh },
        { alive: () => !stale(), onProgress: (job) => updateGenerationProgress(el, job) },
      );
      if (stale() || !result) return;
      const text = String(result.detailed_notes || "").trim();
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
  el.innerHTML = `<div class="row"><label>Questions <select id="n">${[3, 5, 8, 10].map((n) => `<option ${n === 5 ? "selected" : ""}>${n}</option>`).join("")}</select></label><button class="btn" id="gen">Generate quiz</button></div><div id="qz"></div>`;
  const out = el.querySelector("#qz");
  const gen = el.querySelector("#gen");
  const count = el.querySelector("#n");
  count.value = String(appSettings.quizQuestionCount);
  count.onchange = () => {
    const nextCount = Number(count.value);
    if (SETTING_OPTIONS.quizQuestionCount.includes(nextCount)) { appSettings.quizQuestionCount = nextCount; persistSettings(); }
  };
  gen.onclick = async () => {
    gen.disabled = true;
    out.innerHTML = `<section class="summary-loading-card"><div class="summary-loading-icon"><span class="processing-spinner"></span></div><div><strong>Generating your quiz</strong><p data-generation-stage>Submitting quiz to the background generation queue…</p><div class="generation-progress-track"><div data-generation-progress></div></div><span class="generation-progress-label" data-generation-percent>Queued</span></div></section>`;
    try {
      const result = await runGenerationJob(
        `/lectures/${lectureId}/quiz/jobs`,
        { num_questions: +count.value, refresh: false },
        { alive, onProgress: (job) => updateGenerationProgress(out, job) },
      );
      if (!alive() || !result) return;
      const questions = result.questions || [];
      renderQuiz(out, questions.filter((q) => q.question && q.options && q.answer));
    } catch (e) {
      if (alive()) out.innerHTML = `<p class="err">${esc(e.message)}</p>`;
    } finally { gen.disabled = false; }
  };
}

function renderQuiz(out, qs) {
  if (!out || !out.isConnected) return;
  if (!qs.length) { out.innerHTML = `<p class="err">No usable questions came back. Generate the quiz again.</p>`; return; }
  out.innerHTML = `<form id="qf">${qs.map((q, i) => `<fieldset class="card"><legend>${i + 1}. ${esc(q.question)}</legend>${Object.entries(q.options).map(([k, v]) => `<label class="opt"><input type="radio" name="q${i}" value="${esc(k)}"> <b>${esc(k)}.</b> ${esc(v)}</label>`).join("")}<p class="why" hidden></p></fieldset>`).join("")}<button class="btn">Check answers</button> <span id="score"></span></form>`;
  const form = out.querySelector("#qf");
  form.onsubmit = (e) => {
    e.preventDefault();
    let ok = 0;
    const sets = form.querySelectorAll("fieldset");
    qs.forEach((q, i) => {
      const pick = sets[i].querySelector("input:checked")?.value;
      const right = pick === q.answer;
      ok += right;
      sets[i].classList.toggle("right", right);
      sets[i].classList.toggle("wrong", !right);
      const w = sets[i].querySelector(".why");
      w.hidden = false;
      w.textContent = (right ? "Correct. " : `Answer: ${q.answer}. `) + (q.explanation || "");
    });
    const score = form.querySelector("#score");
    if (score) score.textContent = `You got ${ok} of ${qs.length}.`;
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
