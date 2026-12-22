// Corpus view: registered documents, rescanning and adding PDFs.
import { $, api, errorNotice, esc, fileName, plural, publishStatus, request, setBusy, state, stateText, toast } from "./util.js";

const body = $("#corpus-body");
const dialog = $("#upload");
const STATUS_STATE = { ok: "none", partial: "partial", no_text: "bad", error: "bad" };
let documents = null;
let version = null; // index version the list belongs to

export async function show() {
  const wanted = state.status.index_version;
  if (documents && version === wanted) return render();
  body.innerHTML = '<p class="working" role="status">Loading documents…</p>';
  try {
    documents = await api("/api/documents");
    version = wanted;
    render();
  } catch (error) {
    body.innerHTML = errorNotice(error.message);
  }
}

function render() {
  const s = state.status;
  const scans = s.documents - s.searchable;
  $("#corpus-sub").textContent = `${s.searchable} of ${plural(s.documents, "document")} can be searched.`
    + `${scans ? ` The other ${scans} have no text layer; run OCR on them to include them.` : ""}`;
  const text = $("#corpus-filter").value.trim().toLowerCase();
  const status = $("#corpus-status").value;
  const visible = documents.filter((d) =>
    (!text || `${d.source}\n${d.institution}`.toLowerCase().includes(text)) && (!status || d.status === status));
  if (!visible.length) {
    body.innerHTML = documents.length
      ? '<div class="empty"><h2>No documents match</h2><p>Change the filter or the status.</p></div>'
      : '<div class="empty"><h2>No documents yet</h2><p>Add a PDF to start searching.</p></div>';
    return;
  }
  const groups = Map.groupBy(visible.toSorted((a, b) => a.institution.localeCompare(b.institution)), (d) => d.institution);
  body.innerHTML = `
    <p class="sr-only" role="status">Showing ${visible.length} of ${plural(documents.length, "document")}</p>
    <table class="register stack corpus">
      <thead><tr><th scope="col">Document</th><th scope="col">Search</th><th scope="col" class="num">Pages</th><th scope="col" class="num">Pages without text</th></tr></thead>
      ${[...groups].map(([name, docs]) => `<tbody>
        <tr class="group"><th scope="rowgroup" colspan="4">${esc(name)} <span>${docs.length}</span></th></tr>
        ${docs.map(rowMarkup).join("")}</tbody>`).join("")}
    </table>`;
}

function rowMarkup(d) {
  const name = esc(fileName(d.source));
  return `
    <tr class="doc">
      <td>${d.pages ? `<button class="link" type="button" data-open="${esc(d.source)}" data-page="1" title="${esc(d.source)}">${name}</button>` : name}</td>
      <td data-label="Search">${stateText(STATUS_STATE[d.status] || "none", d.status_label)}</td>
      <td data-label="Pages" class="num">${d.pages}</td>
      <td data-label="Without text" class="num">${d.pages_without_text || ""}</td>
    </tr>`;
}

async function rescan() {
  const button = $("#rescan-btn");
  if (button.dataset.busy) return;
  setBusy(button, "Rescanning…");
  try {
    const status = await api("/api/rescan", { method: "POST" });
    documents = null;
    publishStatus(status);
    toast("Corpus rescanned.");
  } catch (error) {
    toast(error.message); // the previous index keeps working
  } finally {
    setBusy(button);
  }
}

// ------------------------------------------------------------------ adding documents

function openUpload() {
  $("#upload-form").reset();
  $("#upload-institution").innerHTML = state.status.upload_institutions.map((name) => `<option>${esc(name)}</option>`).join("");
  $("#upload-hint").textContent = `PDF only, up to ${Math.round(state.status.max_upload_bytes / 1048576)} MB each. Files are saved in this workspace's docs folder.`;
  $("#upload-error").textContent = "";
  $("#upload-results").innerHTML = "";
  dialog.showModal();
}

async function upload(event) {
  event.preventDefault();
  const files = [...$("#upload-files").files];
  const save = $("#upload-save");
  if (save.dataset.busy) return;
  $("#upload-error").textContent = files.length ? "" : "Choose at least one PDF.";
  if (!files.length) return;
  const results = $("#upload-results");
  const report = (kind, file, message) => results.insertAdjacentHTML("beforeend",
    `<li>${stateText(kind, { done: "Added", partial: "Not searchable", bad: "Failed" }[kind])}<span><b>${esc(file.name)}</b> ${esc(message)}</span></li>`);
  const institution = $("#upload-institution").value;
  let status = null;
  results.innerHTML = "";
  for (const [i, file] of files.entries()) { // one at a time: each file is indexed before the next is sent
    setBusy(save, `Adding ${i + 1} of ${files.length}…`);
    try {
      if (file.size > state.status.max_upload_bytes) throw new Error("is larger than the size limit.");
      const response = await request(`/api/documents?${new URLSearchParams({ filename: file.name, institution })}`,
        { method: "POST", headers: { "Content-Type": "application/pdf" }, body: file });
      const added = await response.json();
      status = added.status;
      if (added.document?.passages) report("done", file, `${plural(added.document.pages, "page")}, ${plural(added.document.passages, "passage")}.`);
      else report("partial", file, "was added, but has no text layer. Run OCR on it to make it searchable.");
    } catch (error) {
      report("bad", file, error.message);
    }
  }
  setBusy(save);
  $("#upload-files").value = "";
  if (status) {
    documents = null;
    publishStatus(status);
  }
}

// ------------------------------------------------------------------ wiring

$("#rescan-btn").addEventListener("click", rescan);
$("#upload-btn").addEventListener("click", openUpload);
$("#upload-form").addEventListener("submit", upload);
$("#corpus-filter").addEventListener("input", () => documents && render());
$("#corpus-status").addEventListener("change", () => documents && render());
