// Котормо: интерфейс переводчика. Без сборки и внешних библиотек.
// Контракт API: docs/api.md. Тексты интерфейса: i18n.js (русский и кыргызский).
// История хранится только в IndexedDB этого браузера.
"use strict";

const LANGS = ["ky", "ru", "en", "de"];
const MAX_CHARS = 8000;
const $ = (id) => document.getElementById(id);

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function icon(id) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "#" + id);
  svg.append(use);
  svg.setAttribute("aria-hidden", "true");
  return svg;
}

const S = {
  mode: "text",          // text | doc
  src: "auto",
  tgt: "de",
  detected: null,        // определение языка введённого текста
  textResult: null,      // {source_text, translated_text, source_lang, target_lang, fromHistory?}
  textError: null,
  docId: null,
  doc: null,             // последний ответ GET /api/documents/{id}
  docView: "pick",       // pick | progress | ready
  docError: null,
  file: null,            // {name, size}
  historyKey: null,
  editing: false,
  pollTimer: null,
  clock: null,
  detectTimer: null,
  detectSeq: 0,
};

/* ---------------- API ---------------- */

async function api(method, url, body) {
  const opt = { method, headers: {} };
  if (body instanceof FormData) opt.body = body;
  else if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  let r;
  try { r = await fetch(url, opt); } catch (e) { return { ok: false, status: 0, code: "NETWORK" }; }
  const j = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, data: j.data, code: j.error && j.error.code };
}

const errText = (code) => {
  const key = "err." + (code || "UNKNOWN");
  return t(key) === key ? t("err.UNKNOWN") : t(key);
};

/* ---------------- общее ---------------- */

function toast(text) {
  const box = $("toast");
  box.textContent = text;
  box.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (box.hidden = true), 2400);
}

function showError(code) {     // code - ключ ошибки API или null
  const box = $("error");
  box.hidden = !code;
  box.textContent = code ? errText(code) : "";
}

function fmtSize(bytes) {
  if (bytes < 1024 * 1024) return Math.max(1, Math.round(bytes / 1024)) + " КБ";
  return (bytes / 1024 / 1024).toFixed(1).replace(".", ",") + " МБ";
}

/* ---------------- языки ---------------- */

function detectedLang() {
  if (S.src !== "auto") return null;
  if (S.mode === "doc") return S.doc && S.doc.source_lang;
  return S.detected && S.detected.lang;
}

function renderLangbar() {
  const auto = detectedLang();
  const autoLabel = auto ? t("lang.detected", { lang: langName(auto) }) : t("lang.auto");
  const build = (box, select, values, current, onPick) => {
    box.textContent = "";
    select.textContent = "";
    for (const v of values) {
      const label = v === "auto" ? autoLabel : langName(v);
      const b = el("button", "pill", label);
      b.type = "button";
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(v === current));
      b.addEventListener("click", () => onPick(v));
      box.append(b);
      const o = el("option", null, label);
      o.value = v;
      select.append(o);
    }
    select.value = current;
  };
  build($("src-pills"), $("src"), ["auto", ...LANGS], S.src, setSrc);
  build($("tgt-pills"), $("tgt"), LANGS, S.tgt, setTgt);
}

$("src").addEventListener("change", (e) => setSrc(e.target.value));
$("tgt").addEventListener("change", (e) => setTgt(e.target.value));

function setSrc(v) {
  if (v === S.src) return;
  if (v === S.tgt) S.tgt = S.src === "auto" ? LANGS.find((l) => l !== v) : S.src;   // как в переводчиках: меняем местами
  S.src = v;
  languagesChanged();
}

function setTgt(v) {
  if (v === S.tgt) return;
  if (v === S.src) S.src = S.tgt;
  S.tgt = v;
  languagesChanged();
}

function languagesChanged() {
  renderLangbar();
  if (S.mode === "text") {
    if (S.src === "auto") scheduleDetect();
    renderDetect();
    if (S.textResult) { S.textResult = null; renderTextOut(); }
  } else if (S.docId && S.doc && S.doc.status !== "processing" && S.doc.source_text) {
    recompute();
  }
}

$("swap").addEventListener("click", () => {
  const from = S.src === "auto" ? detectedLang() : S.src;
  if (!from) { toast(t("swap.need")); return; }
  if (S.mode === "text" && S.textResult) {
    $("text").value = S.textResult.translated_text;
    S.textResult = null;
    onTextInput();
  }
  [S.src, S.tgt] = [S.tgt, from];
  S.detected = null;
  languagesChanged();
});

/* ---------------- текст ---------------- */

const textArea = $("text");

function onTextInput() {
  const n = textArea.value.length;
  $("counter").textContent = n.toLocaleString("ru-RU") + " / 8 000";
  $("clear").hidden = n === 0;
  scheduleDetect();
}
textArea.addEventListener("input", onTextInput);
textArea.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); translateText(); }
});

$("clear").addEventListener("click", () => {
  textArea.value = "";
  S.textResult = null;
  S.detected = null;
  onTextInput();
  renderTextOut();
  renderLangbar();
  renderDetect();
  textArea.focus();
});

function scheduleDetect() {
  clearTimeout(S.detectTimer);
  if (S.src !== "auto") return;
  const text = textArea.value.trim();
  if (text.length < 3) {
    if (S.detected) { S.detected = null; renderLangbar(); renderDetect(); }
    return;
  }
  S.detectTimer = setTimeout(async () => {
    const seq = ++S.detectSeq;
    const r = await api("POST", "/api/detect", { text: text.slice(0, MAX_CHARS) });
    if (seq !== S.detectSeq || !r.ok) return;
    S.detected = r.data;
    renderLangbar();
    renderDetect();
  }, 450);
}

// Неуверенное определение: подсказка и выбор из вариантов (как «Возможно, вы имели в виду»).
function renderUnsure(box, det, onPick) {
  box.textContent = "";
  if (!det || det.confident) return;
  box.append(el("span", null, t("detect.unsure")));
  for (const c of det.candidates.slice(0, 3)) {
    if (c.lang === S.tgt) continue;
    const b = el("button", "chip", langName(c.lang));
    b.type = "button";
    b.addEventListener("click", () => onPick(c.lang));
    box.append(b);
  }
}

function renderDetect() {
  renderUnsure($("detect"), S.src === "auto" ? S.detected : null, setSrc);
}

function renderTextOut() {
  const out = $("out");
  const res = S.textResult;
  out.textContent = "";
  if (res) out.textContent = res.translated_text;
  else out.append(el("span", "placeholder", t("output.placeholder")));
  $("copy").disabled = $("dl").disabled = !res;
  $("out-note").textContent = res && res.fromHistory ? t("from.history") : "";
}

async function translateText() {
  const text = textArea.value.trim();
  showError(null);
  if (!text) { textArea.focus(); return; }
  const go = $("go");
  go.disabled = true;
  go.firstElementChild.textContent = t("translating");
  const r = await api("POST", "/api/translate-text", { text, source_lang: S.src, target_langs: [S.tgt] });
  go.disabled = false;
  go.firstElementChild.textContent = t("translate");
  if (!r.ok) { showError(r.code); return; }

  const d = r.data;
  if (d.detected) { S.detected = d.detected; renderLangbar(); renderDetect(); }
  const tr = d.translations[S.tgt];
  if (!tr) {
    S.textResult = null;
    renderTextOut();
    $("out-note").textContent = t("same.text");
    return;
  }
  if (tr.status !== "ok") { showError("TRANSLATION_FAILED"); return; }
  S.textResult = { source_text: text, translated_text: tr.text, source_lang: d.source_lang, target_lang: S.tgt };
  renderTextOut();
  if (d.detected && !d.detected.confident) $("out-note").textContent = t("unsure.note");
  saveHistory({ kind: "text", ...S.textResult });
}
$("go").addEventListener("click", translateText);

/* ---------------- меню «Скачать», копирование ---------------- */

function bindMenu(buttonId, menuId, getResult) {
  const btn = $(buttonId), menu = $(menuId);
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = menu.hidden;
    closeMenus();
    menu.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
  });
  for (const item of menu.querySelectorAll("[data-fmt]")) {
    item.addEventListener("click", () => { closeMenus(); download(getResult(), item.dataset.fmt); });
  }
}
function closeMenus() {
  for (const m of document.querySelectorAll(".menu")) m.hidden = true;
  for (const b of document.querySelectorAll("[aria-haspopup]")) b.setAttribute("aria-expanded", "false");
}
document.addEventListener("click", closeMenus);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenus(); closeHistory(); } });

bindMenu("dl", "dl-menu", () => S.textResult);
bindMenu("doc-dl", "doc-dl-menu", () => docResult());

async function download(res, format) {
  if (!res) return;
  let r;
  try {
    r = await fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        translated_text: res.translated_text, source_text: res.source_text,
        source_lang: res.source_lang, target_lang: res.target_lang, format, ui_lang: UI_LANG,
      }),
    });
  } catch (e) { showError("NETWORK"); return; }
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    showError(j.error && j.error.code);
    return;
  }
  const blob = await r.blob();
  const base = S.mode === "doc" && S.file ? S.file.name.replace(/\.[^.]+$/, "") + "_" + res.target_lang : "kotormo_" + res.source_lang + "-" + res.target_lang;
  const a = el("a");
  a.href = URL.createObjectURL(blob);
  a.download = base + "." + format;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

async function copyText(text) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    // По http с другого устройства буфер обмена недоступен - старый способ.
    const ta = el("textarea");
    ta.value = text;
    document.body.append(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
  toast(t("copied"));
}
$("copy").addEventListener("click", () => copyText(S.textResult && S.textResult.translated_text));
$("doc-copy").addEventListener("click", () => copyText(S.doc && S.doc.translated_text));

/* ---------------- документы ---------------- */

function docResult() {
  const d = S.doc;
  if (!d || !d.translated_text) return null;
  return { source_text: d.source_text, translated_text: d.translated_text, source_lang: d.source_lang, target_lang: d.target_lang };
}

function setDocView(view) {
  S.docView = view;
  $("doc-pick").hidden = view !== "pick";
  $("doc-progress").hidden = view !== "progress";
  $("doc-ready").hidden = view !== "ready";
  $("stored-note").hidden = view !== "ready";
  clearInterval(S.clock);
  if (view === "progress") {
    const t0 = Date.now();
    const tick = () => ($("progress-time").textContent = Math.round((Date.now() - t0) / 1000) + " с");
    tick();
    S.clock = setInterval(tick, 1000);
  }
  if (view !== "ready") $("check").hidden = true;
}

function renderProgress(key) {
  $("progress-text").textContent = t(key);
  $("progress-file").textContent = S.file ? S.file.name : "";
  $("progress-size").textContent = S.file ? fmtSize(S.file.size) : "";
}

async function upload(file) {
  if (!file) return;
  showError(null);
  if (file.size > 10 * 1024 * 1024) { showError("FILE_TOO_LARGE"); return; }
  await forgetDoc();
  S.file = { name: file.name || "photo.jpg", size: file.size };
  setDocView("progress");
  renderProgress("uploading");

  const fd = new FormData();
  fd.append("file", file);
  fd.append("source_lang", S.src);
  fd.append("target_lang", S.tgt);
  const r = await api("POST", "/api/documents", fd);
  if (!r.ok) { setDocView("pick"); showError(r.code); return; }
  S.docId = r.data.id;
  renderProgress("processing");
  poll();
}

function poll() {
  clearTimeout(S.pollTimer);
  S.pollTimer = setTimeout(async () => {
    if (!S.docId) return;
    const docId = S.docId;
    const r = await api("GET", "/api/documents/" + docId);
    if (docId !== S.docId) return;
    if (!r.ok) {
      S.docId = S.doc = null;
      setDocView("pick");
      showError(r.status === 404 ? "NOT_FOUND" : r.code);
      return;
    }
    const d = r.data;
    if (d.status === "processing") { poll(); return; }
    S.doc = d;
    if (d.target_lang) S.tgt = d.target_lang;
    if (S.src !== "auto" && d.source_lang) S.src = d.source_lang;
    renderLangbar();

    if (d.status === "failed") {
      showError(d.error_code);
      if (d.source_text) { S.editing = false; setDocView("ready"); renderDocReady(); }
      else setDocView("pick");
      return;
    }
    showError(null);
    S.editing = false;
    setDocView("ready");
    renderDocReady();
    if (d.translated_text) {
      const key = await saveHistory({ kind: "doc", file: S.file && S.file.name, ...docResult() }, S.historyKey);
      if (docId === S.docId && key != null) S.historyKey = key;
    }
  }, 1200);
}

function renderDocReady() {
  const d = S.doc;
  if (!d) return;
  $("ready-file").textContent = S.file ? S.file.name : "";

  // язык документа
  const det = $("doc-detect");
  det.textContent = "";
  if (d.detected && !d.detected.confident) renderUnsure(det, d.detected, (lang) => { S.src = lang; renderLangbar(); recompute(); });
  else if (d.source_lang) det.textContent = t("doc.lang", { lang: langName(d.source_lang) });

  // оригинал: подсветка или редактирование
  $("marked").hidden = $("hl-bar").hidden = S.editing;
  $("doc-text").hidden = $("edit-foot").hidden = !S.editing;
  $("edit").hidden = S.editing;
  renderMarked(d.source_text || "", d.highlights || [], d.mismatches);

  const note = $("ocr-note");
  note.className = "ocr-note";
  if (d.used_ocr) {
    const c = d.confidence == null ? "–" : Math.round(d.confidence);
    const low = d.confidence != null && d.confidence < 70;
    note.classList.toggle("low", low);
    note.textContent = t(low ? "ocr.low" : "ocr.ok", { c });
  } else {
    note.textContent = t("ocr.none");
  }

  // перевод
  const out = $("doc-out");
  out.textContent = "";
  if (d.translated_text) out.textContent = d.translated_text;
  else out.append(el("span", "placeholder", t("output.placeholder")));
  $("doc-copy").disabled = $("doc-dl").disabled = !d.translated_text;

  if (d.translated_text) renderCheck(d.mismatches);
  else $("check").hidden = true;
}

// Подсветка дат, номеров и имён; то, чего нет в переводе, подчёркнуто красной волной.
function renderMarked(text, fields, mismatches) {
  const box = $("marked");
  box.textContent = "";
  box.classList.toggle("marks-on", $("hl-toggle").checked);
  $("legend").hidden = !$("hl-toggle").checked;
  const missing = new Set(((mismatches && mismatches.missing) || []).map((m) => m.type + "|" + m.value));
  let pos = 0;
  for (const f of fields) {
    if (f.start < pos) continue;
    box.append(document.createTextNode(text.slice(pos, f.start)));
    const m = el("mark", f.type, text.slice(f.start, f.end));
    if (missing.has(f.type + "|" + f.value)) { m.classList.add("missing"); m.title = t("hl.missing"); }
    else m.title = t("hl." + f.type);
    box.append(m);
    pos = f.end;
  }
  box.append(document.createTextNode(text.slice(pos)));
}

$("hl-toggle").addEventListener("change", (e) => {
  $("marked").classList.toggle("marks-on", e.target.checked);
  $("legend").hidden = !e.target.checked;
});

function renderCheck(mm) {
  mm = mm || { missing: [], extra: [] };
  const sec = $("check"), body = $("check-body"), ic = $("check-icon");
  const bad = (mm.missing || []).length + (mm.extra || []).length > 0;
  sec.className = "check " + (bad ? "bad" : "ok");
  ic.textContent = "";
  ic.append(icon(bad ? "i-alert" : "i-check"));
  body.textContent = "";
  const list = (items, title) => {
    if (!items.length) return;
    body.append(el("p", null, title));
    const ul = el("ul");
    for (const it of items) ul.append(el("li", null, it.value + " (" + t("type." + it.type) + ")"));
    body.append(ul);
  };
  list(mm.missing || [], t("check.missing"));
  list(mm.extra || [], t("check.extra"));
  if (!bad) body.append(el("p", null, t("check.ok")));
  sec.hidden = false;
}

$("edit").addEventListener("click", () => {
  S.editing = true;
  $("doc-text").value = (S.doc && S.doc.source_text) || "";
  renderDocReady();
  updateDocCounter();
  $("doc-text").focus();
});
$("cancel-edit").addEventListener("click", () => { S.editing = false; renderDocReady(); });
$("doc-text").addEventListener("input", updateDocCounter);
function updateDocCounter() {
  $("doc-counter").textContent = $("doc-text").value.length.toLocaleString("ru-RU") + " / 8 000";
}
$("recalc").addEventListener("click", () => recompute($("doc-text").value));

// Пересчёт перевода документа: после правки текста или смены языков.
async function recompute(newText) {
  if (!S.docId || !S.doc) return;
  const text = (newText != null ? newText : S.doc.source_text || "").trim();
  if (!text) { showError("EMPTY_TEXT"); return; }
  const body = { source_text: text, target_lang: S.tgt };
  if (S.src !== "auto") body.source_lang = S.src;
  else if (S.doc.source_lang && S.doc.source_lang !== S.tgt) body.source_lang = S.doc.source_lang;
  if (body.source_lang === body.target_lang) { showError("SAME_LANGUAGE"); return; }
  showError(null);
  const r = await api("PATCH", "/api/documents/" + S.docId + "/text", body);
  if (!r.ok) { showError(r.status === 404 ? "NOT_FOUND" : r.code); return; }
  S.doc = { ...S.doc, status: "processing" };
  S.editing = false;
  setDocView("progress");
  renderProgress("doc.retranslating");
  poll();
}

async function forgetDoc() {
  clearTimeout(S.pollTimer);
  const id = S.docId;
  S.docId = S.doc = null;
  S.historyKey = null;
  S.editing = false;
  if (id) await api("DELETE", "/api/documents/" + id);
}

function resetDoc() {
  showError(null);
  for (const id of ["file", "gallery", "camera"]) $(id).value = "";
  setDocView("pick");
  renderLangbar();
}

$("another").addEventListener("click", async () => { await forgetDoc(); resetDoc(); });
$("delete").addEventListener("click", async () => { await forgetDoc(); resetDoc(); toast(t("doc.deleted")); });

for (const id of ["file", "gallery", "camera"]) $(id).addEventListener("change", (e) => upload(e.target.files[0]));

const drop = $("doc-pick");
["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("over")));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  const f = e.dataTransfer.files && e.dataTransfer.files[0];
  if (f) upload(f);
});

// Уходя со страницы, просим сервер сразу удалить документ.
window.addEventListener("pagehide", () => {
  if (S.docId) fetch("/api/documents/" + S.docId, { method: "DELETE", keepalive: true }).catch(() => {});
});

/* ---------------- журнал (IndexedDB, только в браузере) ---------------- */

const HISTORY_LIMIT = 200;
const keepBox = $("keep-history");
keepBox.checked = localStorage.getItem("keepHistory") !== "0";
keepBox.addEventListener("change", () => localStorage.setItem("keepHistory", keepBox.checked ? "1" : "0"));

let dbPromise = null;
function db() {
  if (!dbPromise) {
    dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open("translation-app", 1);
      req.onupgradeneeded = () => req.result.createObjectStore("history", { keyPath: "id", autoIncrement: true });
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }
  return dbPromise;
}
async function store(mode) { return (await db()).transaction("history", mode).objectStore("history"); }
const done = (req) => new Promise((resolve, reject) => {
  req.onsuccess = () => resolve(req.result);
  req.onerror = () => reject(req.error);
});

// id - обновить запись (пересчёт того же документа), иначе добавить новую.
async function saveHistory(entry, id) {
  if (!keepBox.checked) return null;
  try {
    const record = { ...entry, ts: Date.now() };
    delete record.fromHistory;
    if (id != null) record.id = id;
    const s = await store("readwrite");
    const key = await done(id != null ? s.put(record) : s.add(record));
    const keys = await done((await store("readonly")).getAllKeys());
    if (keys.length > HISTORY_LIMIT) {
      const s2 = await store("readwrite");
      for (const k of keys.slice(0, keys.length - HISTORY_LIMIT)) s2.delete(k);
    }
    return key;
  } catch (e) { return null; }      // приватный режим браузера и т.п.: просто без журнала
}

async function loadHistory() {
  try { return (await done((await store("readonly")).getAll())).reverse(); }
  catch (e) { return []; }
}

async function renderHistory() {
  const list = $("history-list");
  list.textContent = "";
  const items = await loadHistory();
  $("history-empty").hidden = items.length > 0;
  $("clear-history").hidden = !items.length;
  const locale = UI_LANG === "ky" ? "ky-KG" : "ru-RU";
  const fmt = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  for (const it of items) {
    const li = el("li");
    const item = el("button", "hist-item");
    item.type = "button";
    const meta = el("div", "hist-meta");
    meta.append(icon(it.kind === "doc" ? "i-doc" : "i-text"),
                el("b", null, langName(it.source_lang) + " → " + langName(it.target_lang)),
                el("span", null, fmt.format(new Date(it.ts))));
    item.append(meta, el("div", "hist-src", it.kind === "doc" && it.file ? it.file : it.source_text),
                el("div", "hist-out", it.translated_text));
    item.addEventListener("click", () => openHistory(it));
    const del = el("button", "icon-btn hist-del");
    del.type = "button";
    del.title = t("hist.delete");
    del.setAttribute("aria-label", t("hist.delete"));
    del.append(icon("i-trash"));
    del.addEventListener("click", async () => {
      await done((await store("readwrite")).delete(it.id));
      renderHistory();
    });
    li.append(item, del);
    list.append(li);
  }
}

function openHistory(it) {
  closeHistory();
  setMode("text");
  S.src = it.source_lang;
  S.tgt = it.target_lang;
  S.detected = null;
  textArea.value = it.source_text;
  onTextInput();
  S.textResult = { source_text: it.source_text, translated_text: it.translated_text,
                   source_lang: it.source_lang, target_lang: it.target_lang, fromHistory: true };
  renderLangbar();
  renderDetect();
  renderTextOut();
}

function openHistory_() {
  $("history").hidden = $("scrim").hidden = false;
  renderHistory();
  $("close-history").focus();
}
function closeHistory() {
  if ($("history").hidden) return;
  $("history").hidden = $("scrim").hidden = true;
  $("open-history").focus();
}
$("open-history").addEventListener("click", openHistory_);
$("close-history").addEventListener("click", closeHistory);
$("scrim").addEventListener("click", closeHistory);
$("clear-history").addEventListener("click", async () => {
  if (!confirm(t("hist.confirm"))) return;
  await done((await store("readwrite")).clear());
  renderHistory();
});

/* ---------------- режимы и язык интерфейса ---------------- */

function setMode(mode) {
  if (S.mode === mode) return;
  S.mode = mode;
  $("tab-text").setAttribute("aria-selected", String(mode === "text"));
  $("tab-doc").setAttribute("aria-selected", String(mode === "doc"));
  $("view-text").hidden = mode !== "text";
  $("view-doc").hidden = mode !== "doc";
  showError(null);
  if (mode === "doc") setDocView(S.docView);
  else { $("check").hidden = true; $("stored-note").hidden = true; clearInterval(S.clock); }
  if (mode === "doc" && S.docView === "ready") renderDocReady();
  if (mode === "doc" && S.docView === "progress") setDocView("progress");
  renderLangbar();
}
$("tab-text").addEventListener("click", () => setMode("text"));
$("tab-doc").addEventListener("click", () => setMode("doc"));
document.querySelector(".tabs").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
  const next = S.mode === "text" ? "doc" : "text";
  $("tab-" + next).focus();
  setMode(next);
});

function setUiLang(lang) {
  UI_LANG = lang;
  localStorage.setItem("uiLang", lang);
  for (const b of document.querySelectorAll(".ui-lang button")) b.setAttribute("aria-pressed", String(b.dataset.ui === lang));
  applyStaticI18n();
  renderLangbar();
  renderDetect();
  renderTextOut();
  onTextInput();
  if (S.docView === "ready") renderDocReady();
  if (S.docView === "progress") renderProgress(S.doc ? "doc.retranslating" : "processing");
  if (!$("history").hidden) renderHistory();
  if (!$("error").hidden) $("error").hidden = true;
}
for (const b of document.querySelectorAll(".ui-lang button")) b.addEventListener("click", () => setUiLang(b.dataset.ui));

/* ---------------- старт ---------------- */

(async () => {
  setUiLang(UI_LANG);
  setDocView("pick");
  $("view-doc").hidden = true;
  const r = await api("GET", "/api/health");
  if (r.ok && r.data.mock) $("mock-banner").hidden = false;
  if (!r.ok) showError("NETWORK");
})();
