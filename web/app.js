// Пульт: боковое меню, верхняя панель (часы, общая яркость, «погасить») и страницы.
// Страница — модуль из web/pages с полями id, title, icon и build(root),
// который возвращает { show, hide, draw }; draw зовётся каждый кадр, пока страница открыта.

import { $, connect, element, icon, on, send, state, sectionName, sectionColor } from "/static/core.js";
import consolePage from "/static/pages/console.js";
import directorPage from "/static/pages/director.js";
import stripsPage from "/static/pages/strips.js";
import screenPage from "/static/pages/screen.js";
import tracksPage from "/static/pages/tracks.js";
import workshopPage from "/static/pages/workshop.js";
import labPage from "/static/pages/lab.js";
import analysisPage from "/static/pages/analysis.js";

const PAGES = [consolePage, directorPage, stripsPage, screenPage, tracksPage, workshopPage, labPage, analysisPage];
const pages = new Map();
let current = null;

for (const page of PAGES) {
  const root = element("section", { className: "page", hidden: true, dataset: { page: page.id } });
  $("#pages").append(root);
  const link = element("a", { href: `#/${page.id}`, className: "nav-link", title: page.title });
  link.innerHTML = `${icon(page.icon)}<span>${page.short || page.title}</span>${page.beta ? '<sup class="beta">β</sup>' : ""}`;
  $("#nav-links").append(link);
  pages.set(page.id, { page, root, link, view: page.build(root) });
}

function route() {
  // #/страница или #/страница/параметр (например, #/tracks/<id трека>).
  const [id, arg] = (location.hash.replace(/^#\/?/, "") || "console").split("/");
  const next = pages.get(id) || pages.get("console");
  if (current === next) {
    if (arg) current.view.open?.(decodeURIComponent(arg));
    return;
  }
  if (current) {
    current.root.hidden = true;
    current.link.classList.remove("active");
    current.view.hide?.();
  }
  current = next;
  current.root.hidden = false;
  current.link.classList.add("active");
  $("#page-title").textContent = current.page.title;
  document.title = `${current.page.title} · Chromatica`;
  current.view.show?.();
  if (arg) current.view.open?.(decodeURIComponent(arg));
}
window.addEventListener("hashchange", route);

// ---------- верхняя панель ----------

const brightness = $("#master-brightness");
const blackout = $("#blackout");
brightness.oninput = () => {
  $("#master-percent").textContent = `${brightness.value}%`;
  send({ type: "master", brightness: brightness.value / 100 });
};
blackout.onclick = () => send({ type: "master", blackout: !state.devices?.master.blackout });

on("devices", (message) => {
  const { master } = message;
  if (document.activeElement !== brightness) brightness.value = Math.round(master.brightness * 100);
  $("#master-percent").textContent = `${brightness.value}%`;
  blackout.innerHTML = `${icon("power")}<span>${master.blackout ? "Включить" : "Погасить"}</span>`;
  blackout.classList.toggle("on", master.blackout);
  document.body.classList.toggle("blackout", master.blackout);
});

on("hello", (message) => { $("#audio-source").textContent = message.device; });
on("open", () => { $("#connection").className = "dot on"; $("#connection").title = "На связи"; });
on("close", () => { $("#connection").className = "dot off"; $("#connection").title = "Нет связи с ядром"; });

const dots = [...document.querySelectorAll(".beat-dots i")];
function drawBeat() {
  const clock = state.frame?.clock;
  if (!clock) return;
  const sure = clock.confidence > 0.25;
  $("#bpm").textContent = sure ? `${clock.bpm.toFixed(0)} BPM` : "— BPM";
  $("#beat").classList.toggle("unsure", !sure);
  $("#beat").classList.toggle("track", clock.source === "track");
  const flash = (1 - clock.phase) ** 2;
  dots.forEach((dot, i) => {
    dot.style.opacity = i === clock.bar_beat ? (0.35 + 0.65 * flash).toFixed(2) : i < clock.bar_beat ? "0.3" : "0.12";
  });
  const badge = $("#section-badge");
  badge.textContent = sectionName(clock.section);
  badge.style.background = sectionColor(clock.section, 0.25);
  badge.style.borderColor = sectionColor(clock.section, 0.8);
  $("#fps").textContent = `${state.fps.toFixed(0)} fps`;
}

window.addEventListener("keydown", (event) => {
  if (event.target.closest?.("input, select, textarea, [contenteditable]")) return;
  if (event.code === "KeyB") blackout.click();
  else if (/^Digit[1-8]$/.test(event.code) && !event.ctrlKey && !event.altKey) location.hash = `#/${PAGES[+event.code.slice(5) - 1].id}`;
  else current?.view.key?.(event);
});

function tick() {
  drawBeat();
  current?.view.draw?.();
  requestAnimationFrame(tick);
}

route();
connect();
requestAnimationFrame(tick);
