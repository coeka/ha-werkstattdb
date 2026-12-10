const $ = (id) => document.getElementById(id);
const state = { items: [], locations: [], manufacturers: [], direction: "in", pending: null };
const api = async (path, options = {}) => {
  const url = new URL(path.replace(/^\//, ""), document.baseURI);
  const response = await fetch(url, { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) } });
  const raw = await response.text();
  let data;
  try { data = JSON.parse(raw); } catch { throw new Error("Ungültige Serverantwort (HTTP " + response.status + ")."); }
  if (!response.ok) throw new Error(data.error || "Serverfehler " + response.status);
  return data;
};
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
const qty = value => new Intl.NumberFormat("de-DE", { maximumFractionDigits: 2 }).format(Number(value || 0));
function toast(message) {
  $("toast").textContent = message; $("toast").classList.add("show");
  window.clearTimeout(toast.timer); toast.timer = window.setTimeout(() => $("toast").classList.remove("show"), 2800);
}
function setConnection(online, label) {
  const el = $("connection"); el.className = "connection " + (online ? "online" : "offline");
  el.lastChild.textContent = " " + label;
}
function showView(name) {
  document.querySelectorAll(".view").forEach(el => el.classList.toggle("active", el.id === "view-" + name));
  document.querySelectorAll("[data-view]").forEach(el => el.classList.toggle("active", el.dataset.view === name));
  if (name === "stock") updateCurrentStock();
}
document.querySelectorAll("[data-view]").forEach(el => el.addEventListener("click", () => showView(el.dataset.view)));
function renderItems() {
  const term = $("search").value.trim().toLocaleLowerCase("de");
  const matches = state.items.filter(item => [item.name, item.manufacturer, item.part_number, item.model].join(" ").toLocaleLowerCase("de").includes(term));
  $("item-list").innerHTML = matches.length ? matches.map(item => `
    <article class="item-card">
      <div class="item-mark">▦</div>
      <div class="item-main"><strong>${esc(item.name)}</strong><small>${esc([item.manufacturer, item.part_number].filter(Boolean).join(" · ") || item.item_type || "Artikel")}</small></div>
      <div class="stock-pill"><strong>${qty(item.stock)}</strong><small>${esc(item.unit || "Stück")}</small></div>
    </article>`).join("") : '<div class="empty">Keine passenden Artikel gefunden.</div>';
}
function fillSelect(id, rows, label) {
  const el = $(id); const old = el.value;
  el.innerHTML = rows.length ? rows.map(row => `<option value="${row.id}">${esc(label(row))}</option>`).join("") : '<option value="">Keine Einträge vorhanden</option>';
  if (rows.some(row => String(row.id) === old)) el.value = old;
}
function updateCurrentStock() {
  const item = state.items.find(x => String(x.id) === $("stock-item").value);
  $("current-stock").textContent = item ? qty(item.stock) + " " + (item.unit || "Stück") : "–";
}
async function loadData() {
  setConnection(false, "Verbinde …");
  try {
    const [items, locations, manufacturers] = await Promise.all([api("api/items"), api("api/locations"), api("api/manufacturers")]);
    state.items = items; state.locations = locations; state.manufacturers = manufacturers;
    $("stat-items").textContent = items.length; $("stat-makers").textContent = manufacturers.length; $("stat-locations").textContent = locations.length;
    renderItems();
    fillSelect("stock-item", items, item => item.name + " · " + qty(item.stock) + " " + (item.unit || "Stück"));
    fillSelect("stock-location", locations, loc => loc.full_path || loc.name);
    $("location-list").innerHTML = locations.length ? locations.map(loc => `<div class="location-row"><span>⌂</span><div>${esc(loc.full_path || loc.name)}</div></div>`).join("") : '<div class="empty">Noch keine Lagerorte angelegt.</div>';
    updateCurrentStock(); setConnection(true, "Verbunden");
  } catch (error) {
    setConnection(false, "Nicht verbunden");
    $("item-list").innerHTML = '<div class="empty">Backend nicht erreichbar.<br>' + esc(error.message) + '</div>';
    toast(error.message);
  }
}
$("search").addEventListener("input", renderItems);
$("refresh").addEventListener("click", loadData);
$("stock-item").addEventListener("change", updateCurrentStock);
document.querySelectorAll("[data-direction]").forEach(button => button.addEventListener("click", () => {
  state.direction = button.dataset.direction;
  document.querySelectorAll("[data-direction]").forEach(el => el.classList.toggle("selected", el === button));
}));
$("stock-form").addEventListener("submit", event => {
  event.preventDefault();
  const amount = Number($("stock-delta").value);
  const item = state.items.find(x => String(x.id) === $("stock-item").value);
  const location = state.locations.find(x => String(x.id) === $("stock-location").value);
  if (!item || !location || !Number.isFinite(amount) || amount <= 0) { $("stock-message").textContent = "Bitte Artikel, Lagerort und eine Menge größer 0 angeben."; return; }
  const delta = state.direction === "in" ? amount : -amount;
  const currentAtLocation = item.stock; // Backend prüft den tatsächlichen Lagerortbestand verbindlich.
  state.pending = { item, location, delta, reason: $("stock-reason").value.trim() };
  $("confirm-copy").textContent = (delta > 0 ? "Zugang von " : "Entnahme von ") + qty(amount) + " " + (item.unit || "Stück") + " für „" + item.name + "“ am Lagerort „" + (location.full_path || location.name) + "“ buchen?";
  $("confirm-dialog").showModal();
});
$("confirm-dialog").addEventListener("close", async () => {
  if ($("confirm-dialog").returnValue !== "confirm" || !state.pending) { state.pending = null; return; }
  const p = state.pending; state.pending = null;
  try {
    const result = await api("api/stock", { method: "POST", body: JSON.stringify({ item_id: p.item.id, location_id: p.location.id, delta: p.delta, reason: p.reason }) });
    $("stock-message").textContent = "Gebucht. Bestand an diesem Lagerort: " + qty(result.quantity) + " " + (p.item.unit || "Stück") + ".";
    $("stock-form").reset(); state.direction = "in";
    document.querySelectorAll("[data-direction]").forEach(el => el.classList.toggle("selected", el.dataset.direction === "in"));
    await loadData(); toast("Bestandsbewegung gespeichert.");
  } catch (error) { $("stock-message").textContent = "Nicht gebucht: " + error.message; }
});
$("voice").addEventListener("click", () => {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition) { $("voice-status").textContent = "Sprachsuche wird von diesem Browser nicht unterstützt. Bitte die Suche eintippen."; return; }
  const recognition = new Recognition(); recognition.lang = "de-DE"; recognition.interimResults = false; recognition.maxAlternatives = 1;
  $("voice-status").textContent = "Ich höre zu …";
  recognition.onresult = event => { $("search").value = event.results[0][0].transcript; renderItems(); $("voice-status").textContent = "Gesucht nach: „" + $("search").value + "“"; };
  recognition.onerror = event => { $("voice-status").textContent = "Spracherkennung: " + event.error; };
  recognition.onend = () => { if ($("voice-status").textContent === "Ich höre zu …") $("voice-status").textContent = ""; };
  recognition.start();
});
if ("serviceWorker" in navigator) window.addEventListener("load", () => navigator.serviceWorker.register("./sw.js").catch(() => {}));
loadData();
