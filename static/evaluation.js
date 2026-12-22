// Evaluation view: runs the labelled benchmark and shows the latest result.
import { $, api, errorNotice, esc, filterTabs, setBusy, state, stateText } from "./util.js";

const body = $("#evaluation-body");
const button = $("#evaluation-btn");
const EMPTY = body.innerHTML;
const percent = (value) => `${(value * 100).toFixed(1)}%`;
const OUTCOME_STATE = { Correct: "done", "Abstained correctly": "done", Abstained: "partial" };
const RIGHT = ["Correct", "Abstained correctly"];
const FILTERS = {
  wrong: ["Wrong", (r) => !RIGHT.includes(r["Reported Outcome"])],
  "": ["All questions", () => true],
};
let rows = [];
let filter = "wrong";
let version = null; // index version of the information on screen

export async function show() {
  if (button.dataset.busy || version === state.status.index_version) return;
  try {
    const info = await api("/api/evaluation");
    version = state.status.index_version;
    $("#evaluation-sub").textContent = `${info.positives} questions the records answer and ${info.controls} they do not, asked four ways. Uses ${info.scope || "all institutions"}.`;
    if (info.run) render(info.run);
    else body.innerHTML = EMPTY;
  } catch (error) {
    body.innerHTML = errorNotice(error.message);
  }
}

async function run() {
  if (button.dataset.busy) return;
  setBusy(button, "Running…");
  body.innerHTML = '<p class="working" role="status">Asking every test question. This can take a minute…</p>';
  try {
    render(await api("/api/evaluation", { method: "POST" }));
  } catch (error) {
    body.innerHTML = errorNotice(`Evaluation failed: ${error.message}`);
  } finally {
    setBusy(button);
  }
}

const bar = (value) => `<span class="meter"><span>${percent(value)}</span><i style="--value:${value}"></i></span>`;

function render(result) {
  rows = result.rows;
  filter = rows.some(FILTERS.wrong[1]) ? "wrong" : "";
  body.innerHTML = `
    <table class="list metrics">
      <thead><tr><th scope="col">Search method</th><th scope="col">Page found</th><th scope="col">Correct answer</th><th scope="col">Correctly refused</th></tr></thead>
      <tbody>${result.summary.map((m) => `<tr><td>${esc(m.method)}</td><td>${bar(m.recall_at_5)}</td>
        <td>${bar(m.answer_correct)}</td><td>${m.correct_abstentions} of ${m.negative_cases}</td></tr>`).join("")}</tbody>
    </table>
    <h2 class="section">Answers from Hybrid + Reranker</h2>
    <div class="bar">${filterTabs(FILTERS, filter, rows)}
      <button class="btn small" type="button" data-download="/api/evaluation.csv">Export CSV</button></div>
    <div id="evaluation-rows"></div>`;
  renderRows();
}

function renderRows() {
  const visible = rows.filter(FILTERS[filter][1]);
  $("#evaluation-rows").innerHTML = visible.length ? `
    <table class="list stack evaluation">
      <thead><tr><th scope="col">Question</th><th scope="col">Answer given</th><th scope="col">Result</th></tr></thead>
      <tbody>${visible.map((r) => `<tr><td>${esc(r["Accreditation query"])}</td>
        <td><span class="finding">${esc(r["Reported Answer"])}</span></td>
        <td>${stateText(OUTCOME_STATE[r["Reported Outcome"]] || "bad", r["Reported Outcome"])}</td></tr>`).join("")}</tbody>
    </table>` : '<div class="empty"><p>No wrong answers in this run.</p></div>';
}

body.addEventListener("click", (e) => {
  const tab = e.target.closest("[data-filter]");
  if (!tab) return;
  filter = tab.dataset.filter;
  body.querySelectorAll("[data-filter]").forEach((el) => el.setAttribute("aria-pressed", String(el === tab)));
  renderRows();
});
button.addEventListener("click", run);
