// Recent questions, kept in this browser and listed in the sidebar (and on the start page of small screens).
import { $$, esc, store } from "./util.js";

const LIMIT = 6;

function recent() {
  try {
    const saved = JSON.parse(store.get("recent") || "[]");
    return Array.isArray(saved) ? saved.filter((q) => typeof q === "string").slice(0, LIMIT) : [];
  } catch { return []; }
}

function save(questions) {
  store.set("recent", JSON.stringify(questions.slice(0, LIMIT)));
  renderRecent();
}

export const remember = (question) => save([question, ...recent().filter((q) => q.toLowerCase() !== question.toLowerCase())]);

export function renderRecent() {
  const questions = recent();
  $$("[data-recent]").forEach((section) => {
    section.hidden = !questions.length;
    section.querySelector("ul").innerHTML = questions.map((q) =>
      `<li><a href="#ask?${esc(new URLSearchParams({ q }))}" title="${esc(q)}">${esc(q)}</a></li>`).join("");
  });
}

document.addEventListener("click", (e) => { if (e.target.closest("[data-recent-clear]")) save([]); });
