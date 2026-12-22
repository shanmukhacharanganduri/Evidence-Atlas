// Evaluation view: runs the labelled benchmark and shows the latest result.
import { $, api, errorNotice, esc, setBusy, state, stateText } from "./util.js";

const body = $("#evaluation-body");
const button = $("#evaluation-btn");
const EMPTY = body.innerHTML;
const percent = (value) => `${(value * 100).toFixed(1)}%`;
const OUTCOME_STATE = { Correct: "done", "Abstained correctly": "done", Abstained: "partial" };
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

function render(result) {
  body.innerHTML = `
    <table class="register compact">
      <thead><tr><th scope="col">Search method</th><th scope="col" class="num">Page found</th><th scope="col" class="num">Correct answer</th><th scope="col" class="num">Correctly refused</th></tr></thead>
      <tbody>${result.summary.map((m) => `<tr><td>${esc(m.method)}</td><td class="num">${percent(m.recall_at_5)}</td>
        <td class="num">${percent(m.answer_correct)}</td><td class="num">${m.correct_abstentions} of ${m.negative_cases}</td></tr>`).join("")}</tbody>
    </table>
    <div class="bar"><h2>Answers from Hybrid + Reranker</h2>
      <button class="btn" type="button" data-download="/api/evaluation.csv">Export CSV</button></div>
    <table class="register stack evaluation">
      <thead><tr><th scope="col">Question</th><th scope="col">Result</th><th scope="col">Answer given</th></tr></thead>
      <tbody>${result.rows.map((r) => `<tr><td>${esc(r["Accreditation query"])}</td>
        <td data-label="Result">${stateText(OUTCOME_STATE[r["Reported Outcome"]] || "bad", r["Reported Outcome"])}</td>
        <td data-label="Answer"><span class="finding">${esc(r["Reported Answer"])}</span></td></tr>`).join("")}</tbody>
    </table>`;
}

button.addEventListener("click", run);
