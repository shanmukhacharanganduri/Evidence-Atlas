// Ask view: question, answer, evidence, recent questions.
import { $, api, canSearch, copyText, errorNotice, esc, fileName, highlight, pageImage, scopeLabel, setBusy, state, store } from "./util.js";

const RECENT_LIMIT = 6;
let shown = null; // { question, scope } of the answer on screen or on its way
let controller = null;
let answer = null;
let sheetUrl = ""; // object URL of the page shown beside the answer

const link = (question, scope) => `#ask?${new URLSearchParams({ q: question, scope })}`;

/** Called by the router. The address holds the question, so back, forward and shared links all work. */
export function show(params) {
  const question = (params.get("q") || "").trim();
  if (!question) {
    if (shown) reset();
    return;
  }
  const wanted = params.get("scope");
  const scope = state.status.institutions.includes(wanted) ? wanted : scopeLabel();
  if (shown?.question === question && shown.scope === scope) return;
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
  $('.tabs a[data-view="ask"]').href = link(question, scope);
  const result = $("#result");
  result.setAttribute("aria-busy", "true");
  $("#starters").hidden = true;
  result.innerHTML = `<p class="working" role="status">Searching ${esc(scope === state.status.all_institutions ? "all institutions" : scope)}…</p>`;
  setBusy($("#ask-btn"), "Asking…");
  try {
    const response = await api("/api/ask", { method: "POST", body: { question, scope }, signal: mine.signal });
    if (mine !== controller) return;
    answer = response;
    result.innerHTML = render(answer);
    if (answer.status === "answered") showSheet(answer, mine.signal);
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
  $('.tabs a[data-view="ask"]').href = "#ask";
  $("#question").value = "";
  $("#result").innerHTML = "";
  $("#starters").hidden = false;
  $("#result").setAttribute("aria-busy", "false");
  if ($("#ask-btn").dataset.busy) setBusy($("#ask-btn"));
}

// ------------------------------------------------------------------ recent questions

function recent() {
  try {
    const saved = JSON.parse(store.get("recent") || "[]");
    return Array.isArray(saved) ? saved.filter((q) => typeof q === "string").slice(0, RECENT_LIMIT) : [];
  } catch { return []; }
}
function remember(question) {
  store.set("recent", JSON.stringify([question, ...recent().filter((q) => q.toLowerCase() !== question.toLowerCase())].slice(0, RECENT_LIMIT)));
  renderRecent();
}
function renderRecent() {
  const questions = recent();
  $("#recent").hidden = !questions.length;
  $("#recent-list").innerHTML = questions.map((q) => `<li><button type="button" class="question">${esc(q)}</button></li>`).join("");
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
      <h2 id="passages-title">${found ? "Also found, not used" : "Closest passages"}</h2>
      ${others.map((item) => passage(item, a.terms)).join("")}
    </section>` : "";
  if (!found) {
    return `${notices}
      <div class="no-answer">
        <h2>The records do not answer this</h2>
        <p>${a.reason ? `Reason: ${esc(a.reason)}.` : ""} Try a narrower question or another institution. Scanned files cannot be searched; the Corpus page lists them.</p>
        <button class="btn" type="button" id="clear-btn">Ask something else</button>
      </div>${passages}`;
  }
  const c = a.citation;
  return `
    <div class="finding-split">
      <div>
        <blockquote class="answer-text"><mark>${esc(a.statement)}</mark></blockquote>
        <p class="source"><b>${esc(fileName(c.source))}</b>, page ${c.page}<br>${esc(c.institution)}${c.synthetic ? ". Demonstration document, not a real record." : ""}</p>
        <div class="actions">
          <button class="btn primary" ${openAttributes(c.source, c.page, a.terms, a.statement)}>Open cited page</button>
          <button class="btn" type="button" id="copy-btn">Copy with citation</button>
          <button class="btn plain" type="button" id="clear-btn">Clear</button>
        </div>
        ${notices}
      </div>
      <figure class="sheet-figure">
        <button class="sheet" id="sheet" ${openAttributes(c.source, c.page, a.terms, a.statement)} aria-label="Open page ${c.page} of ${esc(fileName(c.source))}"></button>
        <figcaption id="sheet-caption">Read it in context before relying on it.</figcaption>
      </figure>
      ${passages}
    </div>`;
}

/** Put the cited page beside the answer, moved so the marked sentence is in view. */
async function showSheet(a, signal) {
  const { source, page } = a.citation;
  try {
    const shot = await pageImage({ source, page, statement: a.statement, terms: a.terms.join(",") }, signal);
    URL.revokeObjectURL(sheetUrl);
    sheetUrl = shot.url;
    const image = new Image();
    image.alt = "";
    image.src = shot.url;
    await image.decode();
    const sheet = $("#sheet");
    if (signal.aborted || !sheet) return;
    sheet.replaceChildren(image);
    sheet.scrollTop = shot.position * image.offsetHeight - sheet.clientHeight * 0.3;
  } catch (error) {
    if (!signal.aborted && $("#sheet-caption")) $("#sheet-caption").textContent = `The page could not be shown. ${error.message}`;
  }
}

function passage(item, terms) {
  return `
    <article class="passage">
      <p class="passage-text">${highlight(item.text, terms)}</p>
      <div class="passage-foot">
        <button class="link" ${openAttributes(item.source, item.page, terms)}>${esc(fileName(item.source))}, page ${item.page}</button>
        ${item.text.length > 260 ? '<button class="link quiet" type="button" data-expand aria-expanded="false">Show more</button>' : ""}
      </div>
    </article>`;
}

// ------------------------------------------------------------------ wiring

$("#ask-form").addEventListener("submit", submit);
$("#question").addEventListener("input", clearError);
$("#view-ask").addEventListener("click", (e) => {
  const chip = e.target.closest(".question");
  if (chip) {
    $("#question").value = chip.textContent;
    submit();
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
  } else if (e.target.closest("#recent-clear")) {
    store.set("recent", "[]");
    renderRecent();
    $("#question").focus();
  }
});
renderRecent();
