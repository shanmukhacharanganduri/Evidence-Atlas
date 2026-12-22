// Coverage view: evidence per accreditation criterion, human review decisions and evidence pack exports.
import { $, api, errorNotice, esc, fileName, filterTabs, pageLabel, plural, scopeLabel, setBusy, state, stateText, store, toast, wide } from "./util.js";

const body = $("#coverage-body");
const button = $("#coverage-btn");
const dialog = $("#review");
const payloads = new Map(); // scope -> coverage payload for the current index
const FILTERS = {
  "": ["All", () => true],
  located: ["Located", (r) => r["Evidence strength"] === "Located"],
  partial: ["Partial", (r) => r["Evidence strength"] === "Partial match"],
  none: ["Not found", (r) => !r.source],
  awaiting: ["Awaiting review", (r) => awaiting(r)],
  followup: ["Needs follow-up", (r) => r.Review === "Needs follow-up"],
};
const DECISION_STATE = { Verified: "done", "Needs follow-up": "partial", Rejected: "bad" };
const STRENGTH_STATE = { Located: "found", "Partial match": "partial" };
const INTRO = $("#coverage-sub").textContent;
let filter = "";
let runningScope = null;
let reviewing = null; // { scope, row }

const awaiting = (row) => row.Review === "Not reviewed" || row.review_stale;

export async function show() {
  const scope = scopeLabel();
  if (runningScope === scope) return renderProgress(scope);
  if (payloads.has(scope)) return render(payloads.get(scope));
  try {
    const payload = await api(`/api/coverage?${new URLSearchParams({ scope })}`);
    if (payload.rows) payloads.set(scope, payload);
    if (scope === scopeLabel() && runningScope !== scope) render(payload.rows ? payload : null);
  } catch (error) {
    if (scope === scopeLabel()) body.innerHTML = errorNotice(error.message);
  }
}

async function run() {
  if (runningScope) return;
  const scope = runningScope = scopeLabel();
  setBusy(button, "Reviewing…");
  renderProgress(scope);
  try {
    const payload = await api("/api/coverage", { method: "POST", body: { scope } });
    if (payload.index_version === state.status.index_version) payloads.set(scope, payload);
    if (scope === scopeLabel()) render(payload);
  } catch (error) {
    if (scope === scopeLabel()) body.innerHTML = errorNotice(`Coverage review failed: ${error.message}`);
  } finally {
    runningScope = null;
    setBusy(button);
  }
}

function renderProgress(scope) {
  body.innerHTML = `<p class="working" role="status">Searching ${esc(scope)} for ${state.status.criteria} criteria…</p>`;
}

function render(payload) {
  if (!payload) {
    $("#coverage-sub").textContent = INTRO;
    body.innerHTML = `<div class="empty"><h2>No review yet for ${esc(scopeLabel())}</h2>
      <p>A review looks for a supporting sentence for each of the ${state.status.criteria} criteria. You then check each one and export the pack.</p></div>`;
    return;
  }
  const { rows, gaps, alerts, scope } = payload;
  const count = (name) => rows.filter(FILTERS[name][1]).length;
  const file = (format) => `/api/coverage/export.${format}?${esc(new URLSearchParams({ scope }))}`;
  $("#coverage-sub").textContent = `${count("located")} of ${rows.length} criteria have a supporting sentence, and ${rows.length - count("awaiting")} of ${rows.length} have been checked by a person.`
    + (gaps.length ? ` ${plural(gaps.length, "document")} could not be searched because ${gaps.length === 1 ? "it has" : "they have"} no text, so missing evidence may be there.` : "");
  body.innerHTML = `
    <div class="bar">${filterTabs(FILTERS, filter, rows)}
      <div class="actions export" role="group" aria-label="Export evidence pack"><span>Export</span>
        ${["docx", "pdf", "csv"].map((f) => `<button class="btn small" type="button" data-download="${file(f)}">${f.toUpperCase()}</button>`).join("")}</div>
    </div>
    <div id="coverage-rows"></div>
    ${alerts.length ? `<details class="alerts"><summary>${plural(alerts.length, "conflict")} to look at</summary>
      <p>Rules that appear with different values inside one institution. They may be separate cases or a real conflict.</p>
      <ul>${alerts.map((a) => `<li><b>${esc(a.institution)}</b><br>${esc(a.message)}</li>`).join("")}</ul></details>` : ""}`;
  renderRows(rows);
}

function renderRows(rows) {
  const visible = rows.filter(FILTERS[filter][1]);
  $("#coverage-rows").innerHTML = visible.length ? `
    <table class="list stack coverage">
      <thead><tr><th scope="col">Criterion</th><th scope="col">Supporting sentence</th><th scope="col">Review</th></tr></thead>
      <tbody>${visible.map(rowMarkup).join("")}</tbody>
    </table>` : '<div class="empty"><h2>No criteria here</h2><p>Choose another filter to see the rest.</p></div>';
}

function rowMarkup(r) {
  const strength = stateText(STRENGTH_STATE[r["Evidence strength"]] || "none", r["Evidence strength"]);
  const sentence = r.source ? `<q class="finding">${esc(r.Finding)}</q>
    <button class="link page-link" type="button" title="${esc(r.source)}" data-open="${esc(r.source)}" data-page="${esc(r.page)}" data-statement="${esc(r.Finding)}"
      aria-label="Open page ${esc(r.page)} of ${esc(fileName(r.source))} for ${esc(r.Criterion)}">${pageLabel(r.source, r.page)}</button>
    <span class="sub">${esc(r.Institution)}${r.synthetic && !/synthetic/i.test(r.Institution) ? " (synthetic)" : ""}</span>` : `<span class="sub">${esc(r.Finding)}</span>`;
  const decided = r.review_stale ? stateText("partial", "Evidence changed") : r.Review === "Not reviewed" ? "" : stateText(DECISION_STATE[r.Review], r.Review);
  return `
    <tr>
      <td><b class="crit">${esc(r.Criterion)}</b>${strength}</td>
      <td>${sentence}</td>
      <td class="review-cell">${decided}<button class="btn small" type="button" data-review="${esc(r.Criterion)}" aria-label="${decided ? "Change review of" : "Review"} ${esc(r.Criterion)}">${decided ? "Change" : "Review"}</button></td>
    </tr>`;
}

// ------------------------------------------------------------------ review dialog

async function openReview(criterion) {
  const scope = scopeLabel();
  const row = payloads.get(scope)?.rows.find((r) => r.Criterion === criterion);
  if (!row) return;
  reviewing = { scope, row };
  $("#review-title").textContent = row.Criterion;
  $("#review-finding").textContent = row.Finding;
  $("#review-finding").classList.toggle("none", !row.source);
  $("#review-source").innerHTML = row.source ? `<button class="link page-link" type="button" title="${esc(row.source)}" data-open="${esc(row.source)}" data-page="${esc(row.page)}"
    data-statement="${esc(row.Finding)}">${pageLabel(row.source, row.page)}</button>` : "";
  $("#review-stale").hidden = !row.review_stale;
  $("#review-decisions").innerHTML = state.status.decisions.map((decision) => {
    const blocked = !row.source && ["Verified", "Rejected"].includes(decision);
    return `<label class="radio${blocked ? " off" : ""}"><input type="radio" name="decision" value="${esc(decision)}"
      ${decision === row.Review ? "checked" : ""} ${blocked ? "disabled" : ""}><span>${esc(decision)}</span></label>`;
  }).join("");
  $("#review-note").value = row.review_note;
  $("#reviewer").value = row.reviewer || store.get("reviewer") || "";
  $("#review-error").textContent = "";
  // Beside the form, show the page the decision is about.
  if (wide.matches && row.source) {
    const { openViewer } = await import("./viewer.js");
    openViewer({ open: row.source, page: row.page, statement: row.Finding }, { quiet: true });
  }
  dialog.showModal();
}

async function saveReview(event) {
  event.preventDefault();
  const { scope, row } = reviewing;
  const decision = new FormData(event.target).get("decision");
  const reviewer = $("#reviewer").value.trim();
  const save = $("#review-save");
  if (save.dataset.busy) return;
  setBusy(save, "Saving…");
  try {
    const updated = await api("/api/reviews", {
      method: "PUT", body: { scope, criterion: row.Criterion, decision, note: $("#review-note").value, reviewer },
    });
    store.set("reviewer", reviewer);
    const payload = payloads.get(scope);
    if (payload) payload.rows = payload.rows.map((r) => (r.Criterion === updated.Criterion ? updated : r));
    dialog.close();
    if (payload && scope === scopeLabel()) render(payload);
    // The table was redrawn, so return the keyboard focus to the same row (or the filter, if the row left it).
    ($(`[data-review="${CSS.escape(row.Criterion)}"]`) || $("[data-filter][aria-pressed=true]"))?.focus();
    toast("Review saved.");
  } catch (error) {
    $("#review-error").textContent = error.message;
  } finally {
    setBusy(save);
  }
}

// ------------------------------------------------------------------ wiring

button.addEventListener("click", run);
body.addEventListener("click", (e) => {
  const review = e.target.closest("[data-review]");
  if (review) openReview(review.dataset.review);
  const tab = e.target.closest("[data-filter]");
  if (tab) {
    filter = tab.dataset.filter;
    body.querySelectorAll("[data-filter]").forEach((el) => el.setAttribute("aria-pressed", String(el === tab)));
    renderRows(payloads.get(scopeLabel()).rows);
  }
});
$("#review-form").addEventListener("submit", saveReview);
document.addEventListener("atlas:scope", () => { if (!$("#view-coverage").hidden) show(); });
document.addEventListener("atlas:status", ({ detail }) => {
  for (const [scope, payload] of payloads) if (payload.index_version !== detail.index_version) payloads.delete(scope);
});
