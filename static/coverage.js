// Coverage view: evidence per accreditation criterion, human review decisions and evidence pack exports.
import { $, api, errorNotice, esc, fileName, plural, scopeLabel, setBusy, state, stateText, store, toast } from "./util.js";

const body = $("#coverage-body");
const button = $("#coverage-btn");
const dialog = $("#review");
const payloads = new Map(); // scope -> coverage payload for the current index
const FILTERS = {
  "": ["All criteria", () => true],
  located: ["Located", (r) => r["Evidence strength"] === "Located"],
  partial: ["Partial match", (r) => r["Evidence strength"] === "Partial match"],
  none: ["No evidence located", (r) => !r.source],
  awaiting: ["Awaiting review", (r) => awaiting(r)],
  followup: ["Needs follow-up", (r) => r.Review === "Needs follow-up"],
};
const DECISION_STATE = { Verified: "done", "Needs follow-up": "partial", Rejected: "bad" };
const STRENGTH_STATE = { Located: "found", "Partial match": "partial" };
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
    body.innerHTML = `<div class="empty"><h2>No review yet for ${esc(scopeLabel())}</h2>
      <p>A review looks for a supporting sentence for each of the ${state.status.criteria} criteria. You then check each one and export the pack.</p></div>`;
    return;
  }
  const { rows, gaps, alerts, scope } = payload;
  const count = (name) => rows.filter(FILTERS[name][1]).length;
  const file = (format) => `/api/coverage/export.${format}?${esc(new URLSearchParams({ scope }))}`;
  body.innerHTML = `
    <p class="summary"><b>${count("located")} of ${rows.length}</b> criteria have a supporting sentence. <b>${rows.length - count("awaiting")} of ${rows.length}</b> have been checked by a person.</p>
    <div class="strip" role="group" aria-label="Go to a criterion">${rows.map((r, i) => {
      const found = STRENGTH_STATE[r["Evidence strength"]] || "none";
      return `<button type="button" class="${found}${awaiting(r) ? "" : " checked"}" data-jump="${i}" title="${esc(r.Criterion)}"
        aria-label="${esc(r.Criterion)}: ${esc(r["Evidence strength"])}, ${esc(r.Review)}">${i + 1}</button>`;
    }).join("")}</div>
    ${gaps.length ? `<p class="notice">${plural(gaps.length, "document")} here cannot be searched because ${gaps.length === 1 ? "it has" : "they have"} no text. A missing sentence may simply be in one of them.</p>` : ""}
    <div class="bar">
      <div class="field inline"><label for="coverage-filter">Show</label>
        <select id="coverage-filter">${Object.entries(FILTERS).map(([key, [label]]) => `<option value="${key}"${key === filter ? " selected" : ""}>${label} (${count(key)})</option>`).join("")}</select></div>
      <div class="actions" role="group" aria-label="Export evidence pack"><span>Export as</span>
        ${["docx", "pdf", "csv"].map((f) => `<button class="btn" type="button" data-download="${file(f)}">${f.toUpperCase()}</button>`).join("")}</div>
    </div>
    <div id="coverage-rows"></div>
    ${alerts.length ? `<details class="alerts"><summary>${plural(alerts.length, "conflict")} to look at</summary>
      <p>Rules that appear with different values inside one institution. They may be separate cases or a real conflict.</p>
      <ul>${alerts.map((a) => `<li><b>${esc(a.institution)}</b><br>${esc(a.message)}</li>`).join("")}</ul></details>` : ""}`;
  $("#coverage-filter").addEventListener("change", (e) => { filter = e.target.value; renderRows(rows); });
  renderRows(rows);
}

function renderRows(rows) {
  const visible = rows.filter(FILTERS[filter][1]);
  $("#coverage-rows").innerHTML = visible.length ? `
    <table class="register stack coverage">
      <thead><tr><th scope="col" class="num">No.</th><th scope="col">Criterion</th><th scope="col">Supporting sentence</th><th scope="col">Checked</th></tr></thead>
      <tbody>${visible.map((r) => rowMarkup(r, rows.indexOf(r))).join("")}</tbody>
    </table>` : '<div class="empty"><h2>No criteria match</h2><p>Choose another option under Show.</p></div>';
}

function rowMarkup(r, index) {
  const strength = stateText(STRENGTH_STATE[r["Evidence strength"]] || "none", r["Evidence strength"]);
  const sentence = r.source ? `<q class="finding">${esc(r.Finding)}</q>
    <button class="link" type="button" data-open="${esc(r.source)}" data-page="${esc(r.page)}" data-statement="${esc(r.Finding)}"
      aria-label="Open page ${esc(r.page)} of ${esc(fileName(r.source))} for ${esc(r.Criterion)}">${esc(fileName(r.source))}, page ${esc(r.page)}</button>
    <span class="sub">${esc(r.Institution)}${r.synthetic && !/synthetic/i.test(r.Institution) ? " (synthetic)" : ""}</span>` : `<span class="sub">${esc(r.Finding)}</span>`;
  const decided = r.review_stale ? stateText("partial", "Evidence changed") : r.Review === "Not reviewed" ? "" : stateText(DECISION_STATE[r.Review], r.Review);
  return `
    <tr id="criterion-${index}" tabindex="-1">
      <td class="num">${index + 1}</td>
      <td><b class="crit">${esc(r.Criterion)}</b>${strength}</td>
      <td>${sentence}</td>
      <td class="review-cell">${decided}
        <button class="btn" type="button" data-review="${esc(r.Criterion)}" aria-label="${decided ? "Change review of" : "Review"} ${esc(r.Criterion)}">${decided ? "Change" : "Review"}</button></td>
    </tr>`;
}

function jumpTo(index) {
  if (!$(`#criterion-${index}`)) { // hidden by the filter
    filter = "";
    $("#coverage-filter").value = "";
    renderRows(payloads.get(scopeLabel()).rows);
  }
  $(`#criterion-${index}`).scrollIntoView({ block: "center" });
  $(`#criterion-${index}`).focus({ preventScroll: true });
}

// ------------------------------------------------------------------ review dialog

function openReview(criterion) {
  const scope = scopeLabel();
  const row = payloads.get(scope)?.rows.find((r) => r.Criterion === criterion);
  if (!row) return;
  reviewing = { scope, row };
  $("#review-title").textContent = row.Criterion;
  $("#review-finding").textContent = row.Finding;
  $("#review-finding").classList.toggle("none", !row.source);
  $("#review-source").innerHTML = row.source ? `<button class="link" type="button" data-open="${esc(row.source)}" data-page="${esc(row.page)}"
    data-statement="${esc(row.Finding)}">${esc(fileName(row.source))}, page ${esc(row.page)}</button>` : "";
  $("#review-stale").hidden = !row.review_stale;
  $("#review-decisions").innerHTML = state.status.decisions.map((decision) => {
    const blocked = !row.source && ["Verified", "Rejected"].includes(decision);
    return `<label class="radio${blocked ? " off" : ""}"><input type="radio" name="decision" value="${esc(decision)}"
      ${decision === row.Review ? "checked" : ""} ${blocked ? "disabled" : ""}><span>${esc(decision)}</span></label>`;
  }).join("");
  $("#review-note").value = row.review_note;
  $("#reviewer").value = row.reviewer || store.get("reviewer") || "";
  $("#review-error").textContent = "";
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
    ($(`[data-review="${CSS.escape(row.Criterion)}"]`) || $("#coverage-filter"))?.focus();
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
  const jump = e.target.closest("[data-jump]");
  if (jump) jumpTo(jump.dataset.jump);
});
$("#review-form").addEventListener("submit", saveReview);
document.addEventListener("atlas:scope", () => { if (!$("#view-coverage").hidden) show(); });
document.addEventListener("atlas:status", ({ detail }) => {
  for (const [scope, payload] of payloads) if (payload.index_version !== detail.index_version) payloads.delete(scope);
});
