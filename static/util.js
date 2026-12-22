// Shared state and helpers for every view module.
export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

export const store = {
  get(key) { try { return localStorage.getItem(`atlas.${key}`); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(`atlas.${key}`, value); } catch { /* private mode: not persisted */ } },
};

export const state = { status: null, scope: store.get("scope") || "" };

export const ready = () => state.status?.state === "ready";
export const canSearch = () => ready() && state.status.passages > 0;
export const scopeLabel = () => state.scope || state.status?.all_institutions || "All institutions";

/** Tell the shell about a new index status (it updates the sidebar, banner and buttons). */
export const publishStatus = (status) => document.dispatchEvent(new CustomEvent("atlas:status", { detail: status }));

// ------------------------------------------------------------------ markup

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
export const icon = (name) => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
export const plural = (n, word, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;
/** File name without its folders; the institution is shown separately. */
export const fileName = (source) => String(source).split("/").pop();
/** "file.pdf, page 3" on one line: a long name is cut, the page number never is. */
export const pageLabel = (source, page) => `<span class="name">${esc(fileName(source))}</span><span>, page ${esc(page)}</span>`;
/** A status in words. Its style repeats the meaning but never carries it alone. */
export const stateText = (kind, text) => `<span class="state ${kind}">${kind === "done" ? icon("tick") : ""}${esc(text)}</span>`;
/** One-of-many filter buttons with counts. filters: { key: [label, test] }. */
export const filterTabs = (filters, current, rows) => `<div class="filters" role="group" aria-label="Show">${Object.entries(filters)
  .map(([key, [label, test]]) => `<button type="button" data-filter="${key}" aria-pressed="${key === current}">${label} <span>${rows.filter(test).length}</span></button>`).join("")}</div>`;
/** Wide enough for the page reader to sit beside the work instead of over it. */
export const wide = matchMedia("(min-width: 1200px)");
export const errorNotice = (message) => `<div class="notice error" role="alert">${esc(message)}</div>`;

/** Escape text and embolden the query terms, splitting on raw text so entities are never matched. */
export function highlight(text, terms = []) {
  if (!terms.length) return esc(text);
  const pattern = new RegExp(`(${terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return String(text).split(pattern).map((part, i) => (i % 2 ? `<mark>${esc(part)}</mark>` : esc(part))).join("");
}

/** Mark a button as working (with a label) or, with no label, restore it. */
export function setBusy(button, label) {
  if (label) {
    button.dataset.label ??= button.innerHTML;
    button.dataset.busy = "true";
    button.textContent = label;
    button.disabled = true;
  } else {
    button.innerHTML = button.dataset.label ?? button.innerHTML;
    delete button.dataset.busy;
    delete button.dataset.label;
    button.disabled = "needsIndex" in button.dataset && !canSearch();
  }
}

// ------------------------------------------------------------------ requests

async function failure(response) {
  let detail;
  try { ({ detail } = await response.json()); } catch { /* not JSON */ }
  const message = Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : detail;
  return new Error(message || `Request failed (${response.status}).`);
}

/** fetch() that throws an Error with a readable message for network and HTTP failures. */
export async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("The Evidence Atlas server could not be reached. Check that it is still running.");
  }
  if (!response.ok) throw await failure(response);
  return response;
}

export async function api(path, { method = "GET", body, signal } = {}) {
  const json = body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  return (await request(path, { method, signal, ...json })).json();
}

/** Fetch a page image, with what is marked on it and how far down (0 to 1). */
export async function pageImage({ source, page, statement, terms }, signal) {
  const query = new URLSearchParams({ source, page });
  if (terms) query.set("terms", terms);
  if (statement) query.set("statement", statement.slice(0, 2000));
  const response = await request(`/api/source/page?${query}`, { signal });
  return {
    url: URL.createObjectURL(await response.blob()),
    highlight: response.headers.get("x-highlight"),
    position: Number(response.headers.get("x-highlight-position")) || 0,
  };
}

/** Download through fetch, so a failure is reported instead of being saved as a broken file. */
export async function download(button) {
  if (button.dataset.busy) return;
  setBusy(button, "Preparing…");
  try {
    const response = await request(button.dataset.download);
    const name = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") || "")?.[1] || "download";
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await response.blob());
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
  } catch (error) {
    toast(error.message);
  } finally {
    setBusy(button);
  }
}

let toastTimer;
export function toast(message) {
  const el = $("#toast");
  // A modal dialog hides everything outside it, so show the message inside the open one.
  ($$("dialog[open]").at(-1) || document.body).append(el);
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4500);
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied with its citation.");
  } catch {
    toast("The browser did not allow copying. Select the text instead.");
  }
}
