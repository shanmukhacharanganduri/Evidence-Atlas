// Ask view: start page, question, answer and evidence.
import { remember } from "./recent.js";
import { $, api, canSearch, copyText, errorNotice, esc, fileName, highlight, icon, pageLabel, plural, scopeLabel, setBusy, state, wide } from "./util.js";

let shown = null; // { question, scope } of the answer on screen or on its way
let controller = null;
let answer = null;
let listed = null; // index version of the institutions on the start page

const link = (question, scope) => `#ask?${new URLSearchParams({ q: question, scope })}`;

/** Called by the router. The address holds the question, so back, forward and shared links all work. */
export function show(params) {
  const question = (params.get("q") || "").trim();
  if (!question) {
    if (shown) reset();
    listInstitutions();
    return;
  }
  const wanted = params.get("scope");
  const scope = state.status.institutions.includes(wanted) ? wanted : scopeLabel();
  if (shown?.question === question && shown.scope === scope) return showPage(); // back from another view
  if (scope !== scopeLabel()) {
    state.scope = scope;
    $("#scope").value = scope;
  }
  $("#question").value = question;
  run(question, scope);
}

function submit(event) {
  event?.preventDefault();
  const input = $("#question");
  const question = input.value.trim();
  if (!question) {
    $("#ask-error").textContent = "Enter a question to search the records.";
    input.setAttribute("aria-invalid", "true");
    input.focus();
    return;
  }
  clearError();
  if (!canSearch()) return;
  const target = link(question, scopeLabel());
  if (location.hash === target) run(question, scopeLabel());
  else location.hash = target;
}

function clearError() {
  $("#ask-error").textContent = "";
  $("#question").removeAttribute("aria-invalid");
}

async function run(question, scope) {
  if (!canSearch()) return;
  controller?.abort(); // a newer question replaces one still in progress
  const mine = controller = new AbortController();
  shown = { question, scope };
  $('.nav a[data-view="ask"]').href = link(question, scope);
  const result = $("#result");
  result.setAttribute("aria-busy", "true");
  setStart(false);
  result.innerHTML = `<p class="working" role="status">Searching ${esc(scope === state.status.all_institutions ? "all institutions" : scope)}…</p>`;
  setBusy($("#ask-btn"), "Asking…");
  try {
    const response = await api("/api/ask", { method: "POST", body: { question, scope }, signal: mine.signal });
    if (mine !== controller) return;
    answer = response;
    result.innerHTML = render(answer);
    if (answer.status === "answered") showPage();
    else closePage();
    $("#ask-live").textContent = answer.status === "answered"
      ? `Answer found: ${answer.statement} Source: ${answer.citation.source}, page ${answer.citation.page}.`
      : answer.status === "processing_error" ? "The search failed." : "The records do not answer this.";
    if (answer.status !== "processing_error") remember(question);
  } catch (error) {
    if (mine !== controller || error.name === "AbortError") return;
    shown = null; // so that asking again retries
    result.innerHTML = errorNotice(`Search could not be completed: ${error.message} This is a processing failure, not an absence of evidence.`);
  } finally {
    if (mine === controller) {
      setBusy($("#ask-btn"));
      result.setAttribute("aria-busy", "false");
    }
  }
}

function reset() {
  controller?.abort();
  controller = null;
  shown = answer = null;
  $('.nav a[data-view="ask"]').href = "#ask";
  $("#question").value = "";
  $("#result").innerHTML = "";
  setStart(true);
  closePage();
  $("#result").setAttribute("aria-busy", "false");
  if ($("#ask-btn").dataset.busy) setBusy($("#ask-btn"));
}

// ------------------------------------------------------------------ start page

function setStart(visible) {
  $("#start").hidden = !visible;
  $("#ask-title").classList.toggle("sr-only", !visible);
}

async function listInstitutions() {
  if (listed === state.status.index_version) return markScope();
  try {
    const documents = await api("/api/documents");
    listed = state.status.index_version;
    $("#institutions").innerHTML = state.status.institutions.filter((name) => name !== state.status.all_institutions).map((name) => {
      const held = documents.filter((d) => d.institution === name);
      return `<li><button type="button" data-scope="${esc(name)}"><span>${esc(name)}</span><span>${plural(held.length, "document")}</span></button></li>`;
    }).join("");
    markScope();
  } catch (error) {
    $("#institutions").innerHTML = `<li>${errorNotice(error.message)}</li>`;
  }
}
function markScope() {
  document.querySelectorAll("[data-scope]").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.scope === scopeLabel())));
}

// ------------------------------------------------------------------ cited page

/** On wide screens the cited page opens beside the answer without being asked for. */
async function showPage() {
  if (!wide.matches || answer?.status !== "answered") return;
  const mine = answer;
  const { openViewer } = await import("./viewer.js");
  if (mine !== answer || $("#view-ask").hidden) return;
  const { source, page } = mine.citation;
  openViewer({ open: source, page, statement: mine.statement, terms: mine.terms.join(",") }, { quiet: true });
}
function closePage() {
  if ($("#viewer").open) $("#viewer").close();
}

// ------------------------------------------------------------------ rendering

const openAttributes = (source, page, terms, statement = "") =>
  `type="button" data-open="${esc(source)}" data-page="${page}" data-terms="${esc(terms.join(","))}" data-statement="${esc(statement)}"`;

function render(a) {
  const notices = a.notices.map((n) => `<p class="notice">${esc(n)}</p>`).join("");
  if (a.status === "processing_error") {
    return `${notices}${errorNotice(`The search failed: ${a.error}. This does not mean the evidence is missing.`)}`;
  }
  const found = a.status === "answered";
  const others = a.candidates.filter((c) => !c.used).slice(0, found ? 3 : 4);
  const passages = others.length ? `
    <section class="passages" aria-labelledby="passages-title">
      <h2 id="passages-title">${found ? "Other passages found" : "Closest passages"}</h2>
      ${others.map((item) => passage(item, a.terms)).join("")}
    </section>` : "";
  if (!found) {
    return `
      <div class="answer">
        <h2>The records do not answer this</h2>
        <p>${a.reason ? `Reason: ${esc(a.reason)}.` : ""} Try a narrower question or another institution. Scanned files cannot be searched; the Corpus page lists them.</p>
        <div class="actions"><button class="btn" type="button" id="clear-btn">New question</button></div>
        ${notices}
      </div>${passages}`;
  }
  const c = a.citation;
  return `
    <div class="answer">
      <blockquote class="answer-text">${esc(a.statement)}</blockquote>
      <button class="cite" ${openAttributes(c.source, c.page, a.terms, a.statement)} aria-label="Open cited page: ${esc(fileName(c.source))}, page ${c.page}">
        ${icon("file")}<span><b>${esc(fileName(c.source))}</b><span>Page ${c.page}, ${esc(c.institution)}</span></span></button>
      ${c.synthetic ? '<p class="notice">This is a demonstration document, not a real record.</p>' : ""}
      ${notices}
      <div class="actions">
        <button class="btn" type="button" id="copy-btn">Copy with citation</button>
        <button class="btn" type="button" id="clear-btn">New question</button>
      </div>
    </div>${passages}`;
}

function passage(item, terms) {
  return `
    <article class="passage">
      <button class="link page-link" title="${esc(item.source)}" ${openAttributes(item.source, item.page, terms)}>${pageLabel(item.source, item.page)}</button>
      <p class="passage-text">${highlight(item.text, terms)}</p>
      ${item.text.length > 260 ? '<button class="link quiet" type="button" data-expand aria-expanded="false">Show more</button>' : ""}
    </article>`;
}

// ------------------------------------------------------------------ wiring

$("#ask-form").addEventListener("submit", submit);
$("#question").addEventListener("input", clearError);
$("#view-ask").addEventListener("click", (e) => {
  const example = e.target.closest("[data-question]");
  if (example) {
    $("#question").value = example.dataset.question;
    submit();
    return;
  }
  const institution = e.target.closest("[data-scope]");
  if (institution) { // choosing the selected institution again returns to all of them
    const name = institution.dataset.scope;
    $("#scope").value = name === scopeLabel() ? state.status.all_institutions : name;
    $("#scope").dispatchEvent(new Event("change"));
    $("#question").focus();
    return;
  }
  const expand = e.target.closest("[data-expand]");
  if (expand) {
    const expanded = expand.closest(".passage").classList.toggle("expanded");
    expand.textContent = expanded ? "Show less" : "Show more";
    expand.setAttribute("aria-expanded", String(expanded));
  } else if (e.target.closest("#copy-btn")) {
    const c = answer.citation;
    copyText(`${answer.statement}\n[Source: ${c.source}, Page: ${c.page}, ${c.institution}${c.synthetic ? ", synthetic demonstration record" : ""}]`);
  } else if (e.target.closest("#clear-btn")) {
    location.hash = "#ask";
    $("#question").focus();
  }
});
document.addEventListener("atlas:scope", markScope);
