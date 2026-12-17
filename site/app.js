/* NYE map: loads data/events.json, renders clustered price pins + a synced, filterable list. */
(function () {
  "use strict";

  const TYPE_LABELS = {
    club: "Clubs", bar: "Bars & lounges", concert_venue: "Concert venues", hotel: "Hotels",
    boat: "Boats", restaurant: "Restaurants", other: "Other spaces",
  };
  const STATUS_LABELS = {
    available: "On sale", few_left: "Few left", sold_out: "Sold out", waitlist: "Sold out · waitlist",
    sold_out_door: "Sold out · door tickets", free_rsvp: "Free RSVP", door_only: "Pay at door", unknown: "Check site",
  };
  // Pin colour = availability. The pin label carries the price.
  const STATUS_GROUP = {
    available: "onsale", free_rsvp: "onsale", door_only: "onsale", few_left: "few",
    sold_out: "sold", waitlist: "sold", sold_out_door: "door", unknown: "unknown",
  };
  const GROUP_VAR = { onsale: "--c-onsale", few: "--c-few", door: "--c-door", sold: "--c-sold", unknown: "--c-unknown" };
  const GROUP_LABEL = { onsale: "On sale", few: "Few tickets left", door: "Sold out online · tickets at door", sold: "Sold out", unknown: "Availability unknown" };
  const SOURCE_LABELS = {
    eventbrite: "Eventbrite", ra: "Resident Advisor", "19hz": "19hz", dice: "DICE", posh: "Posh", tixr: "Tixr",
    "venue site": "Venue site", ticketmaster: "Ticketmaster", axs: "AXS", seetickets: "See Tickets",
  };

  const state = { city: "all", price: "all", types: new Set(), hideSold: false, sort: "time", q: "" };
  let events = [];
  let markers = new Map();
  let activeId = null;
  const css = getComputedStyle(document.documentElement);
  const group = (e) => STATUS_GROUP[e.status] || "unknown";
  const color = (e) => css.getPropertyValue(GROUP_VAR[group(e)]).trim();

  const isSold = (e) => e.status === "sold_out" || e.status === "waitlist";
  function tier(e) {
    const p = e.price || {};
    if (p.is_free || (p.min === 0 && (p.max === 0 || p.max == null))) return "free";
    if (p.min == null) return "tba";
    if (p.min < 25) return "lt25";
    if (p.min < 75) return "25-75";
    if (p.min < 150) return "75-150";
    return "150+";
  }
  function pinLabel(e) {
    const p = e.price || {};
    if (tier(e) === "free") return "Free";
    if (p.min == null) return "?";
    if (p.min === 0) return "Free+";
    return "$" + Math.round(p.min) + (p.max != null && p.max > p.min ? "+" : "");
  }
  function fmtTime(iso) {
    if (!iso || iso.length < 16) return "";
    let h = +iso.slice(11, 13), m = iso.slice(14, 16);
    const ap = h >= 12 ? "PM" : "AM";
    h = h % 12 || 12;
    return h + (m !== "00" ? ":" + m : "") + " " + ap;
  }
  function timeRange(e) {
    const s = fmtTime(e.start), en = fmtTime(e.end);
    if (!s) return "Time TBA";
    return en ? `${s} – ${en}` : s;
  }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
  function ago(iso) {
    const mins = Math.round((Date.now() - new Date(iso)) / 60000);
    if (mins < 2) return "just now";
    if (mins < 90) return mins + " min ago";
    const h = Math.round(mins / 60);
    return h < 36 ? h + " h ago" : Math.round(h / 24) + " days ago";
  }

  // ---- Map ----
  const map = L.map("map", { zoomControl: false, attributionControl: true }).setView([37.785, -122.33], 12);
  L.control.zoom({ position: "topright" }).addTo(map);
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/";
  L.tileLayer(ESRI + "World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
    maxZoom: 16, attribution: 'Tiles &copy; <a href="https://www.esri.com/">Esri</a> &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors',
  }).addTo(map);
  L.tileLayer(ESRI + "World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", { maxZoom: 16, pane: "shadowPane" }).addTo(map);
  map.setMaxZoom(18);
  const cluster = L.markerClusterGroup({
    showCoverageOnHover: false, maxClusterRadius: 38, spiderfyOnMaxZoom: true, disableClusteringAtZoom: 17,
    iconCreateFunction: (c) => L.divIcon({ html: `<div class="cluster">${c.getChildCount()}</div>`, className: "cluster-wrap", iconSize: [40, 40] }),
  });
  map.addLayer(cluster);

  const legend = L.control({ position: "bottomright" });
  legend.onAdd = () => {
    const d = L.DomUtil.create("div", "legend");
    d.innerHTML = `<b>Pin colour = tickets</b>` + ["onsale", "few", "door", "sold", "unknown"]
      .map((g) => `<div><i class="dot" style="background:var(${GROUP_VAR[g]})"></i>${GROUP_LABEL[g]}</div>`).join("") +
      `<div class="lg-note">Pin label = lowest ticket price</div>`;
    return d;
  };
  legend.addTo(map);

  function popupHtml(e) {
    const sold = isSold(e);
    const alts = (e.links || []).slice(1).map((l) => `<a href="${esc(safeUrl(l.url))}" target="_blank" rel="noopener">${esc(SOURCE_LABELS[l.source] || l.source)}</a>`).join(" · ");
    const primarySrc = (e.links && e.links[0] && (SOURCE_LABELS[e.links[0].source] || e.links[0].source)) || "event page";
    return `<div class="pop">
      ${e.image ? `<img src="${esc(safeUrl(e.image))}" alt="" loading="lazy" onerror="this.remove()">` : ""}
      <h4>${esc(e.title)}</h4>
      <div class="venue">${esc(e.venue.name)}${e.venue.address ? " · " + esc(e.venue.address.replace(/, (CA|California).*$/, "")) : ""}<br>${esc(timeRange(e))} · ${esc(e.venue.city)}</div>
      <div class="pr"><span class="price">${esc(e.price.display || "Price TBA")}</span>
        <span class="badge" style="background:${color(e)}">${esc(STATUS_LABELS[e.status] || e.status)}</span></div>
      ${e.status === "sold_out_door" ? `<div class="note door">Online tickets are sold out, but the listing says some tickets/entry will be sold at the door. Arrive early.</div>` : ""}
      <a class="cta ${sold || e.status === "sold_out_door" ? "sold" : ""}" href="${esc(safeUrl(e.url))}" target="_blank" rel="noopener">${sold || e.status === "sold_out_door" ? "View event" : "Get tickets"} on ${esc(primarySrc)} →</a>
      ${alts ? `<div class="alts">Also listed on: ${alts}</div>` : ""}
      ${e.price.text && e.price.text !== e.price.display ? `<div class="note">Listed as: ${esc(e.price.text)}</div>` : ""}
    </div>`;
  }

  function buildMarkers() {
    events.forEach((e) => {
      if (e.venue.lat == null) return;
      const icon = L.divIcon({
        className: "pin-wrap", iconSize: [0, 0],
        html: `<div class="pin g-${group(e)}" data-id="${esc(e.id)}" style="background:${color(e)}">${esc(pinLabel(e))}</div>`,
      });
      const m = L.marker([e.venue.lat, e.venue.lng], { icon, title: e.title, riseOnHover: true });
      m.bindPopup(() => popupHtml(e), { maxWidth: 320, autoPanPadding: [40, 40] });
      m.on("popupopen", () => highlight(e.id, true));
      markers.set(e.id, m);
    });
  }

  // ---- Filters / list ----
  function matches(e) {
    if (state.city !== "all" && e.venue.city !== state.city) return false;
    if (state.price !== "all" && tier(e) !== state.price) return false;
    if (state.types.size && !state.types.has(e.venue.type || "other")) return false;
    if (state.hideSold && isSold(e)) return false;
    if (state.q) {
      const hay = [e.title, e.venue.name, e.venue.address, (e.genres || []).join(" "), e.venue.city].join(" ").toLowerCase();
      if (!state.q.split(/\s+/).every((w) => hay.includes(w))) return false;
    }
    return true;
  }
  function sorted(list) {
    const pmin = (e) => (e.price.min == null ? Infinity : e.price.min);
    const by = {
      time: (a, b) => ((a.start || "").length < 16) - ((b.start || "").length < 16) ||
        (a.start || "").localeCompare(b.start || "") || a.title.localeCompare(b.title),
      "price-asc": (a, b) => pmin(a) - pmin(b),
      "price-desc": (a, b) => (b.price.min ?? -1) - (a.price.min ?? -1),
      name: (a, b) => a.venue.name.localeCompare(b.venue.name),
    }[state.sort];
    return list.slice().sort((a, b) => isSold(a) - isSold(b) || by(a, b));
  }

  function render() {
    const vis = sorted(events.filter(matches));
    cluster.clearLayers();
    cluster.addLayers(vis.map((e) => markers.get(e.id)).filter(Boolean));
    const sold = vis.filter(isSold).length, door = vis.filter((e) => e.status === "sold_out_door").length;
    document.getElementById("count").textContent =
      `${vis.length} of ${events.length} events${sold ? ` · ${sold} sold out` : ""}${door ? ` · ${door} sold out w/ door tickets` : ""}`;
    const ol = document.getElementById("list");
    ol.innerHTML = vis.map((e) => {
      const s = isSold(e);
      return `<li class="card ${s ? "sold" : ""} ${e.id === activeId ? "active" : ""}" data-id="${esc(e.id)}" tabindex="0" style="border-left-color:${color(e)}">
        <h3>${esc(e.title)}</h3>
        <div class="meta">${esc(e.venue.name)} · ${esc(e.venue.city === "San Francisco" ? "SF" : e.venue.city)} · ${esc(timeRange(e))}</div>
        <div class="right"><span class="price">${esc(e.price.display || "TBA")}</span>
        <span class="badge" style="background:${color(e)}">${esc(STATUS_LABELS[e.status] || e.status)}</span></div></li>`;
    }).join("") || `<li class="count">No events match these filters.</li>`;
  }

  function highlight(id, fromMap) {
    activeId = id;
    document.querySelectorAll(".pin.hl").forEach((p) => p.classList.remove("hl"));
    document.querySelectorAll(".card.active").forEach((c) => c.classList.remove("active"));
    const card = document.querySelector(`.card[data-id="${CSS.escape(id)}"]`);
    if (card) {
      card.classList.add("active");
      if (fromMap) card.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    const pin = document.querySelector(`.pin[data-id="${CSS.escape(id)}"]`);
    if (pin) pin.classList.add("hl");
  }

  function focusEvent(id) {
    const m = markers.get(id);
    if (!m) return;
    document.body.classList.remove("panel-open");
    cluster.zoomToShowLayer(m, () => { m.openPopup(); highlight(id, false); });
  }

  function wire() {
    document.querySelectorAll("[data-city]").forEach((b) => b.addEventListener("click", () => {
      state.city = b.dataset.city;
      document.querySelectorAll("[data-city]").forEach((x) => x.classList.toggle("on", x === b));
      render();
    }));
    document.querySelectorAll("[data-price]").forEach((b) => b.addEventListener("click", () => {
      state.price = b.dataset.price;
      document.querySelectorAll("[data-price]").forEach((x) => x.classList.toggle("on", x === b));
      render();
    }));
    document.getElementById("hideSold").addEventListener("change", (ev) => { state.hideSold = ev.target.checked; render(); });
    document.getElementById("sort").addEventListener("change", (ev) => { state.sort = ev.target.value; render(); });
    let t;
    document.getElementById("q").addEventListener("input", (ev) => {
      clearTimeout(t);
      t = setTimeout(() => { state.q = ev.target.value.trim().toLowerCase(); render(); }, 120);
    });
    const list = document.getElementById("list");
    list.addEventListener("click", (ev) => { const c = ev.target.closest(".card"); if (c) focusEvent(c.dataset.id); });
    list.addEventListener("keydown", (ev) => { const c = ev.target.closest(".card"); if (c && ev.key === "Enter") focusEvent(c.dataset.id); });
    document.getElementById("openPanel").addEventListener("click", () => document.body.classList.add("panel-open"));
    document.getElementById("closePanel").addEventListener("click", () => document.body.classList.remove("panel-open"));
  }

  function typeChips() {
    const counts = {};
    events.forEach((e) => { const k = e.venue.type || "other"; counts[k] = (counts[k] || 0) + 1; });
    const wrap = document.getElementById("typeChips");
    wrap.innerHTML = Object.keys(TYPE_LABELS).filter((k) => counts[k])
      .map((k) => `<button class="chip" data-type="${k}">${TYPE_LABELS[k]} <span style="opacity:.6">${counts[k]}</span></button>`).join("");
    wrap.querySelectorAll("[data-type]").forEach((b) => b.addEventListener("click", () => {
      const k = b.dataset.type;
      state.types.has(k) ? state.types.delete(k) : state.types.add(k);
      b.classList.toggle("on", state.types.has(k));
      render();
    }));
  }

  fetch("data/events.json", { cache: "no-cache" }).then((r) => r.json()).then((data) => {
    events = data.events.filter((e) => e.venue && e.venue.lat != null);
    const m = data.meta || {};
    const sold = events.filter(isSold).length;
    const sf = events.filter((e) => e.venue.city === "San Francisco").length;
    document.getElementById("summary").innerHTML =
      `<b>${events.length}</b> parties · <b>${sf}</b> SF · <b>${events.length - sf}</b> Oakland · <b>${sold}</b> sold out` +
      (m.last_updated ? `<br>Updated ${ago(m.last_updated)}` : "");
    if (m.last_updated) document.getElementById("updated").textContent = `Last updated ${new Date(m.last_updated).toLocaleString()}.`;
    buildMarkers();
    typeChips();
    wire();
    render();
    const pts = events.map((e) => [e.venue.lat, e.venue.lng]);
    if (pts.length) map.fitBounds(pts, { padding: [30, 30], maxZoom: 13 });
  }).catch((err) => {
    document.getElementById("summary").textContent = "Couldn't load events: " + err;
  });
})();
