// Source page viewer: a drawer showing the cited page with its supporting statement marked.
import { $, api, fileName, pageImage, toast } from "./util.js";

const dialog = $("#viewer");
const image = $("#viewer-img");
const CAPTIONS = {
  statement: "The cited sentence is highlighted.",
  terms: "The exact sentence could not be located on this page, so matching words are highlighted.",
};
let view = null; // { source, page, total, statement, terms }: statement and terms belong to the page first opened
let controller = null;

export async function openViewer({ open: source, page, statement = "", terms = "" }) {
  const mine = view = { source, page: Number(page) || 1, first: Number(page) || 1, total: null, statement, terms };
  $("#viewer-title").textContent = fileName(source);
  $("#viewer-download").href = `/api/source/pdf?${new URLSearchParams({ source })}`;
  $("#viewer-text").open = false;
  if (!dialog.open) dialog.showModal();
  render();
  try {
    const info = await api(`/api/source/info?${new URLSearchParams({ source })}`);
    if (view !== mine) return;
    view.total = info.pages;
    updateMeta();
  } catch (error) {
    if (view === mine) $("#viewer-caption").textContent = error.message;
  }
}

function updateMeta() {
  const input = $("#viewer-page");
  input.value = view.page;
  input.max = view.total ?? "";
  $("#viewer-total").textContent = view.total ? `of ${view.total}` : "";
  $("#viewer-prev").disabled = view.page <= 1;
  $("#viewer-next").disabled = !view.total || view.page >= view.total;
}

function releaseImage() {
  if (image.src) URL.revokeObjectURL(image.src);
  image.removeAttribute("src");
  image.hidden = true;
}

async function render() {
  controller?.abort(); // paging quickly must not show an earlier page late
  const mine = controller = new AbortController();
  const { source, page, first, statement, terms } = view;
  const caption = $("#viewer-caption");
  updateMeta();
  releaseImage();
  $("#viewer-skeleton").hidden = false;
  caption.textContent = "";
  $(".viewer-body").scrollTop = 0;
  if ($("#viewer-text").open) loadText();
  try {
    const shot = await pageImage({ source, page, terms, statement: page === first ? statement : "" }, mine.signal);
    if (mine !== controller) return URL.revokeObjectURL(shot.url);
    image.src = shot.url;
    image.alt = `${fileName(source)}, page ${page}`;
    await image.decode();
    if (mine !== controller) return;
    image.hidden = false;
    caption.textContent = CAPTIONS[shot.highlight] || "";
    const area = $(".viewer-body");
    if (shot.highlight !== "none") area.scrollTop = shot.position * image.offsetHeight - area.clientHeight * 0.3;
  } catch (error) {
    if (mine === controller && error.name !== "AbortError") caption.textContent = error.message;
  } finally {
    if (mine === controller) $("#viewer-skeleton").hidden = true;
  }
}

async function loadText() {
  const { source, page } = view;
  const current = () => view?.source === source && view.page === page;
  const target = $("#viewer-text-body");
  target.textContent = "Loading…";
  let text;
  try {
    text = (await api(`/api/source/text?${new URLSearchParams({ source, page })}`)).text.trim()
      || "No extractable text on this page (it may be a scan).";
  } catch (error) {
    text = error.message;
  }
  if (current()) target.textContent = text;
}

function goTo(page) {
  if (!view || page === view.page) return;
  if (!Number.isInteger(page) || page < 1 || (view.total && page > view.total)) {
    toast(view.total ? `Enter a page from 1 to ${view.total}.` : "Enter a page number.");
    updateMeta();
    return;
  }
  view.page = page;
  render();
}

$("#viewer-prev").addEventListener("click", () => goTo(view.page - 1));
$("#viewer-next").addEventListener("click", () => goTo(view.page + 1));
$("#viewer-page").addEventListener("change", (e) => goTo(Number(e.target.value)));
$("#viewer-text").addEventListener("toggle", (e) => { if (e.target.open && view) loadText(); });
dialog.addEventListener("keydown", (e) => {
  if (!view || e.target.closest("input, summary, pre")) return;
  if (e.key === "ArrowLeft" && view.page > 1) goTo(view.page - 1);
  if (e.key === "ArrowRight" && view.total && view.page < view.total) goTo(view.page + 1);
});
dialog.addEventListener("close", () => {
  controller?.abort();
  controller = view = null;
  releaseImage();
});
