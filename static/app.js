// Evidence Atlas shell: navigation, index status and appearance. Plain ES modules, no build step.
// Each view lives in its own module, loaded the first time it is opened.
import { renderRecent } from "./recent.js";
import { $, $$, api, canSearch, download, esc, publishStatus, ready, scopeLabel, state, store } from "./util.js";

const VIEWS = {
  ask: () => import("./ask.js"),
  coverage: () => import("./coverage.js"),
  corpus: () => import("./corpus.js"),
  evaluation: () => import("./evaluation.js"),
};
let currentView = "";
let focusQuestion = false; // set by the "/" shortcut until the Ask view is visible

// ------------------------------------------------------------------ navigation

/** Hashes look like #coverage or #ask?q=...&scope=..., so every answer has a link. */
function parseHash() {
  const [name, query = ""] = location.hash.slice(1).split("?");
  return { view: name in VIEWS ? name : "ask", params: new URLSearchParams(query) };
}

async function route() {
  const { view, params } = parseHash();
  if (view !== currentView) {
    currentView = view;
    if ($("#viewer").open) $("#viewer").close(); // its page belongs to the view being left
    $$(".view").forEach((section) => { section.hidden = section.dataset.view !== view; });
    $$(".nav a").forEach((link) => {
      if (link.dataset.view === view) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    document.title = view === "ask" ? "Evidence Atlas" : `${view[0].toUpperCase()}${view.slice(1)} · Evidence Atlas`;
    window.scrollTo(0, 0); // small screens scroll the page, larger ones the work area
    $("#main").scrollTop = 0;
  }
  if (focusQuestion) $("#question").focus();
  focusQuestion = false;
  const module = await VIEWS[view]();
  if (ready() && currentView === view) module.show(params);
}

// ------------------------------------------------------------------ status

let pollTimer;
async function loadStatus() {
  clearTimeout(pollTimer);
  try {
    publishStatus(await api("/api/status"));
  } catch (error) {
    publishStatus({ state: "error", error: error.message });
  }
}

function renderStatus(s) {
  const banner = $("#banner");
  if (s.state === "loading") {
    banner.className = "banner";
    banner.textContent = 'Reading the PDFs and building the index. This is slow the first time only.';
  } else if (s.state === "error") {
    banner.className = "banner error";
    banner.innerHTML = `<span>The evidence index could not be loaded: ${esc(s.error)}</span><button class="btn" type="button" id="retry-btn">Try again</button>`;
    $("#retry-btn").addEventListener("click", retry);
  } else {
    banner.className = "banner error";
    banner.textContent = "None of the PDFs contain searchable text. Add some on the Corpus page.";
  }
  banner.hidden = canSearch();
  $("#index-status").textContent = s.state === "ready" ? `${s.searchable} of ${s.documents} documents searchable` : s.state === "loading" ? "Building the index…" : "Index unavailable";
}

async function retry() {
  publishStatus({ state: "loading" });
  try {
    publishStatus(await api("/api/rescan", { method: "POST" }));
  } catch (error) {
    publishStatus({ state: "error", error: error.message });
  }
}

document.addEventListener("atlas:status", ({ detail }) => {
  state.status = detail;
  renderStatus(detail);
  if (ready()) {
    if (!detail.institutions.includes(state.scope)) state.scope = detail.all_institutions;
    const select = $("#scope");
    select.innerHTML = detail.institutions.map((name) => `<option>${esc(name)}</option>`).join("");
    select.value = state.scope;
    select.disabled = false;
    route();
  }
  $$("[data-needs-index]").forEach((button) => { button.disabled = !canSearch() || "busy" in button.dataset; });
  if (detail.state === "loading") pollTimer = setTimeout(loadStatus, 1500);
});

// ------------------------------------------------------------------ appearance

const THEMES = { system: "auto", light: "sun", dark: "moon" };
function applyTheme(theme) {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  $("#theme-btn use").setAttribute("href", `#i-${THEMES[theme]}`);
  const label = `Appearance: ${theme}`;
  $("#theme-btn").setAttribute("aria-label", `${label}. Change it.`);
  $("#theme-btn").title = label;
}
function savedTheme() {
  const theme = store.get("theme");
  return theme in THEMES ? theme : "system";
}
function cycleTheme() {
  const names = Object.keys(THEMES);
  const next = names[(names.indexOf(savedTheme()) + 1) % names.length];
  store.set("theme", next);
  applyTheme(next);
}

// ------------------------------------------------------------------ wiring

applyTheme(savedTheme());
renderRecent();
$("#theme-btn").addEventListener("click", cycleTheme);
window.addEventListener("hashchange", route);
$(".skip").addEventListener("click", (e) => { e.preventDefault(); $("#main").focus(); }); // the hash belongs to the router

$("#scope").addEventListener("change", (e) => {
  state.scope = e.target.value;
  store.set("scope", scopeLabel());
  document.dispatchEvent(new CustomEvent("atlas:scope"));
});

document.addEventListener("keydown", (e) => {
  if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.closest("input, textarea, select, dialog")) {
    e.preventDefault();
    if (currentView === "ask") return $("#question").focus();
    focusQuestion = true;
    location.hash = $('.nav a[data-view="ask"]').hash;
  }
});

// Actions shared by every view.
document.addEventListener("click", async (e) => {
  const open = e.target.closest("[data-open]");
  if (open) {
    const { openViewer } = await import("./viewer.js");
    openViewer(open.dataset);
    return;
  }
  const file = e.target.closest("[data-download]");
  if (file) download(file);
  const close = e.target.closest("[data-close]");
  if (close || (e.target instanceof HTMLDialogElement && e.target.open)) (close || e.target).closest("dialog").close();
});

route();
loadStatus();
