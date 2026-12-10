const $ = (id) => document.getElementById(id);
const state = { items: [], locations: [], manufacturers: [], direction: "in", pending: null, selectedLocationId: null };
let qrScanner = null;
let qrScanBusy = false;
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

function renderLocation(data) {
  state.selectedLocationId = data.location.id;
  $("location-detail").hidden = false;
  $("location-detail-title").textContent = data.location.full_path || data.location.name;
  $("location-detail-items").innerHTML = data.items.length
    ? '<div class="detail-table">' + data.items.map(item => '<div><span>' + esc(item.name) + '<small>' + esc(item.item_type || "Artikel") + '</small></span><strong>' + qty(item.quantity) + ' ' + esc(item.unit || "Stück") + '</strong></div>').join("") + '</div>'
    : '<p class="hint">An diesem Lagerort ist aktuell kein Bestand gebucht.</p>';
  $("location-detail").scrollIntoView({ behavior: "smooth", block: "nearest" });
}
async function showLocation(id) {
  try { renderLocation(await api("api/locations/" + id)); }
  catch (error) { toast("Lagerort konnte nicht geladen werden: " + error.message); }
}
async function stopQrScanner() {
  const scanner = qrScanner;
  qrScanner = null;
  if (!scanner) return;
  try { await scanner.stop(); } catch (_) {}
  try { scanner.clear(); } catch (_) {}
}
async function resolveQrToken(rawValue) {
  const token = String(rawValue || "").trim();
  if (!token) { $("scan-status").textContent = "Bitte eine QR-Kennung eingeben oder scannen."; return; }
  qrScanBusy = true;
  $("scan-status").textContent = "QR-Code erkannt – Lagerort wird gesucht …";
  await stopQrScanner();
  try {
    const data = await api("api/locations/resolve?token=" + encodeURIComponent(token));
    $("scan-dialog").close();
    showView("locations");
    renderLocation(data);
    toast("Lagerort geöffnet: " + (data.location.full_path || data.location.name));
  } catch (error) {
    qrScanBusy = false;
    $("scan-status").textContent = error.message + " Bitte anderen Code scannen oder Kennung prüfen.";
    $("scan-token").focus();
  }
}
async function startQrScanner() {
  qrScanBusy = false;
  $("scan-status").textContent = "Kamera wird vorbereitet …";
  if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    $("scan-status").textContent = "Die Kamera benötigt eine sichere HTTPS-Verbindung. Öffne Home Assistant über seine HTTPS-Adresse oder gib die QR-Kennung unten ein.";
    return;
  }
  if (!window.Html5Qrcode) {
    $("scan-status").textContent = "Der QR-Scanner konnte nicht geladen werden. Prüfe die Internetverbindung oder gib die QR-Kennung unten ein.";
    return;
  }
  try {
    qrScanner = new Html5Qrcode("qr-reader");
    await qrScanner.start(
      { facingMode: "environment" },
      { fps: 10, qrbox: { width: 230, height: 230 }, aspectRatio: 1 },
      decodedText => { if (!qrScanBusy) resolveQrToken(decodedText); },
      () => {}
    );
    $("scan-status").textContent = "Kamera aktiv – QR-Etikett in den Rahmen halten.";
  } catch (error) {
    await stopQrScanner();
    $("scan-status").textContent = "Kamera nicht verfügbar (" + (error.message || error) + "). Bitte Kamerazugriff erlauben oder Kennung manuell eingeben.";
  }
}
$("scan-open").addEventListener("click", () => {
  $("scan-token").value = "";
  $("scan-dialog").showModal();
  startQrScanner();
});
$("scan-close").addEventListener("click", () => $("scan-dialog").close());
$("scan-dialog").addEventListener("close", () => { qrScanBusy = true; stopQrScanner(); });
$("scan-manual-submit").addEventListener("click", () => resolveQrToken($("scan-token").value));
$("scan-token").addEventListener("keydown", event => { if (event.key === "Enter") resolveQrToken($("scan-token").value); });
$("location-book").addEventListener("click", () => {
  if (state.selectedLocationId) $("stock-location").value = String(state.selectedLocationId);
  showView("stock");
  updateCurrentStock();
  $("stock-item").focus();
});
function printLocationQr(id) {
  const loc = state.locations.find(x => x.id === id);
  if (!loc) return;
  const src = new URL("api/locations/" + id + "/qr.svg", document.baseURI).href;
  const win = window.open("", "_blank", "width=440,height=520");
  if (!win) { toast("Bitte Pop-ups für Home Assistant erlauben."); return; }
  win.document.write('<!doctype html><html lang="de"><meta charset="utf-8"><title>WerkstattDB QR-Etikett</title><style>body{font-family:Arial,sans-serif;text-align:center;padding:24px}img{width:260px;height:260px}p{font-size:14px}@media print{button{display:none}}</style><h2>' + esc(loc.full_path || loc.name) + '</h2><img src="' + src + '" onload="setTimeout(()=>window.print(),300)"><p>WerkstattDB · Lagerort</p><button onclick="window.print()">Drucken</button></html>');
  win.document.close();
}
$("print-all-qrs").addEventListener("click", () => {
  if (!state.locations.length) { toast("Noch keine Lagerorte vorhanden."); return; }
  const win = window.open("", "_blank", "width=850,height=700");
  if (!win) { toast("Bitte Pop-ups für Home Assistant erlauben."); return; }
  const labels = state.locations.map(loc => {
    const src = new URL("api/locations/" + loc.id + "/qr.svg", document.baseURI).href;
    return '<article><strong>' + esc(loc.full_path || loc.name) + '</strong><img src="' + src + '"><small>WerkstattDB</small></article>';
  }).join("");
  win.document.write('<!doctype html><html lang="de"><meta charset="utf-8"><title>WerkstattDB QR-Etiketten</title><style>body{font-family:Arial,sans-serif;display:grid;grid-template-columns:repeat(3,1fr);gap:16px}article{text-align:center;border:1px solid #ddd;padding:12px;break-inside:avoid}img{display:block;width:130px;height:130px;margin:8px auto}small{font-size:10px}@media print{button{display:none}}</style>' + labels + '<button onclick="window.print()">Drucken</button></html>');
  win.document.close();
});

async function loadData() {
  setConnection(false, "Verbinde …");
  try {
    const [items, locations, manufacturers] = await Promise.all([api("api/items"), api("api/locations"), api("api/manufacturers")]);
    state.items = items; state.locations = locations; state.manufacturers = manufacturers;
    $("stat-items").textContent = items.length; $("stat-makers").textContent = manufacturers.length; $("stat-locations").textContent = locations.length;
    renderItems();
    fillSelect("stock-item", items, item => item.name + " · " + qty(item.stock) + " " + (item.unit || "Stück"));
    fillSelect("stock-location", locations, loc => loc.full_path || loc.name);
    $("location-list").innerHTML = locations.length ? locations.map(loc => '<div class="location-row"><span>⌂</span><div class="location-name">' + esc(loc.full_path || loc.name) + '</div><button class="small-action" data-location-detail="' + loc.id + '">Bestand</button></div>').join("") : '<div class="empty">Noch keine Lagerorte angelegt.</div>';
    $("location-qrs").innerHTML = locations.length ? locations.map(loc => '<article class="qr-card"><strong>' + esc(loc.full_path || loc.name) + '</strong><img loading="lazy" src="' + new URL("api/locations/" + loc.id + "/qr.svg", document.baseURI) + '" alt="QR-Code"><small>' + esc(loc.qr_token || "") + '</small><button class="small-action" data-print-qr="' + loc.id + '">Etikett drucken</button></article>').join("") : '<div class="empty">Lege zuerst einen Lagerort an.</div>';
    document.querySelectorAll("[data-location-detail]").forEach(button => button.addEventListener("click", () => showLocation(Number(button.dataset.locationDetail))));
    document.querySelectorAll("[data-print-qr]").forEach(button => button.addEventListener("click", () => printLocationQr(Number(button.dataset.printQr))));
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
