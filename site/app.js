/* NYE map: loads data/events.json, renders clustered price pins + a synced, filterable list. */
(function () {
  "use strict";

  const TYPE_LABELS = {
    club: "clubs", bar: "bars", concert_venue: "venues", comedy: "comedy", event_space: "event spaces",
    hotel: "hotels", boat: "boats", restaurant: "restaurants", other: "other",
  };
  // Music filter: source tags are free text ("tech house", "Hip-Hop"), so each chip matches a family of them.
  const GENRES = [
    ["house/techno", /house|techno|trance|edm|electro|hard (dance|bounce)|hardcore|dubstep|bass|breaks|drum|dnb|garage|downtempo|jersey club|rave/],
    ["hip hop/r&b", /hip[- ]?hop|r&b|rnb|rap\b|trap/],
    ["top 40/pop", /top 40|pop|open format|club hits|throwback|mash/],
    ["disco/funk", /disco|funk|soul|motown/],
    ["live", /live|jazz|swing|band|blues|rock|indie/],
    ["latin", /latin|reggaeton|cumbia|baile|salsa|bachata|dembow|banda/],
    ["afro/caribbean", /afro|amapiano|dancehall|soca|reggae(?!ton)|caribbean/],
    ["lgbtq+", /lgbt|queer|drag|gay/],
  ];
  const STATUS_LABELS = {
    available: "on sale", few_left: "few left", sold_out: "sold out", waitlist: "waitlist",
    sold_out_door: "door tickets", free_rsvp: "free rsvp", door_only: "pay at door", unknown: "check site",
  };
  // Pin treatment = availability (purple: you can get in; grey: you can't, or unknown). The label carries the price.
  const STATUS_GROUP = {
    available: "onsale", free_rsvp: "onsale", door_only: "onsale", few_left: "few",
    sold_out: "sold", waitlist: "sold", sold_out_door: "door", unknown: "unknown",
  };
  const GROUP_LABEL = { onsale: "on sale", few: "few left", door: "door tickets", sold: "sold out", unknown: "unknown" };
  const GROUP_KEY = { onsale: "$45", few: "$45!", door: "$45 d", sold: "$45", unknown: "?" };
  const SOURCE_LABELS = {
    eventbrite: "Eventbrite", ra: "Resident Advisor", "19hz": "19hz", dice: "DICE", posh: "Posh", tixr: "Tixr",
    "venue site": "Venue site", ticketmaster: "Ticketmaster", axs: "AXS", seetickets: "See Tickets",
  };

  // Where "suggest an event / report a correction" goes. Swap for a form URL to take reports without a GitHub login.
  const FEEDBACK_URL = "https://github.com/nathanlmeyers/bay-nye-events-2026/issues/new";
  const STALE_DAYS = 5; // hand-checked listings older than this are flagged
  const phone = window.matchMedia("(max-width: 820px)");

  const state = { city: "all", price: "all", types: new Set(), genres: new Set(), hideSold: false, sort: "random", q: "" };
  let events = [];
  let markers = new Map();
  let activeId = null;
  let openId = null; // listing without a pin whose details are open in the list
  const group = (e) => STATUS_GROUP[e.status] || "unknown";
  // A bar with no cover has nothing to pay at the door.
  const statusLabel = (e) => (e.status === "door_only" && tier(e) === "free" ? "walk in" : STATUS_LABELS[e.status] || e.status);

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
  function priceLabel(e) {
    const p = e.price || {};
    if (tier(e) === "free") return "free";
    if (p.min == null) return "?";
    if (p.min === 0) return "free+";
    return "$" + Math.round(p.min) + (p.max != null && p.max > p.min ? "+" : "");
  }
  // "!" marks few left, " d" marks sold out online with tickets at the door.
  const pinLabel = (e) => priceLabel(e) + ({ few: "!", door: " d" }[group(e)] || "");
  function fmtTime(iso) {
    if (!iso || iso.length < 16) return "";
    let h = +iso.slice(11, 13), m = iso.slice(14, 16);
    const ap = h >= 12 ? "pm" : "am";
    h = h % 12 || 12;
    return h + (m !== "00" ? ":" + m : "") + ap;
  }
  function timeRange(e) {
    const s = fmtTime(e.start), en = fmtTime(e.end);
    if (!s) return "time tba";
    return en ? `${s}–${en}` : s;
  }
  const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  // "2026-12-17" (a person checked that day) or a full timestamp (the scraper read the source).
  function checkedLine(e) {
    if (!e.last_checked) return "";
    if (e.refresh === "auto") return "checked " + ago(e.last_checked);
    const day = MONTHS[+e.last_checked.slice(5, 7) - 1] + " " + +e.last_checked.slice(8, 10);
    if (e.refresh === "stale") return `source unreachable · last read ${day}`;
    const old = (Date.now() - new Date(e.last_checked.slice(0, 10) + "T12:00:00")) / 864e5 > STALE_DAYS;
    return `checked by hand ${day}` + (old ? " · may have changed" : "");
  }
  // Short caveats shown under the price, so a guess never reads as a fact.
  function caveats(e) {
    const x = e.extra || {}, out = [];
    if (e.venue.lat == null) out.push("location not announced · see event page");
    if (x.price_note) out.push(x.price_note);
    if (x.note) out.push(x.note);
    if (x.age) out.push(String(x.age).toLowerCase());
    if (x.end_suspect) out.push(`listed end ${fmtTime(e.end)} · page mentions midnight`);
    else if (!fmtTime(e.end) && fmtTime(e.start)) out.push("end time not posted");
    if (x.time_corrected) out.push("listed as am · shown as pm");
    return out;
  }
  const shareUrl = (e) => location.origin + location.pathname + "#e=" + encodeURIComponent(e.id);
  function reportUrl(e) {
    const body = `Listing: ${e.title} @ ${e.venue.name}\nLink: ${shareUrl(e)}\n\nWhat's wrong or what changed:\n\nWhere you saw it (link):\n`;
    return FEEDBACK_URL + "?title=" + encodeURIComponent("Correction: " + e.title) + "&body=" + encodeURIComponent(body);
  }
  // Links keep working when a rebuild merges a listing into another: old ids stay in merged_ids.
  // The venue leads; the title says what the night is, unless it only says "New Year's Eve".
  const GENERIC_TITLE = /^(?:new year'?s eve|nye)(?: (?:party|celebration))?(?: 20\d\d)?!?$/i;
  const subtitle = (e) => (GENERIC_TITLE.test(e.title.trim()) ? "" : e.title);
  const findEvent = (id) => events.find((e) => e.id === id) || events.find((e) => (e.merged_ids || []).includes(id));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
  function ago(iso) {
    const mins = Math.round((Date.now() - new Date(iso)) / 60000);
    if (mins < 2) return "now";
    if (mins < 90) return mins + "m ago";
    const h = Math.round(mins / 60);
    return h < 36 ? h + "h ago" : Math.round(h / 24) + "d ago";
  }

  // ---- Map ----
  // Quarter-step zoom, so the first view can fit the parties snugly instead of rounding down a whole level.
  const map = L.map("map", { zoomControl: false, attributionControl: true, zoomSnap: 0.25 }).setView([37.785, -122.33], 12);
  L.control.zoom({ position: "topright" }).addTo(map);
  map.attributionControl.setPrefix('<a href="https://leafletjs.com/" target="_blank" rel="noopener">Leaflet</a>');
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/";
  L.tileLayer(ESRI + "World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
    maxNativeZoom: 16, maxZoom: 18, attribution: 'Tiles &copy; <a href="https://www.esri.com/">Esri</a> &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors',
  }).addTo(map);
  L.tileLayer(ESRI + "World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", { maxNativeZoom: 16, maxZoom: 18, pane: "shadowPane" }).addTo(map);
  map.setMaxZoom(18);
  const cluster = L.markerClusterGroup({
    showCoverageOnHover: false, maxClusterRadius: 38, spiderfyOnMaxZoom: true, disableClusteringAtZoom: 17,
    iconCreateFunction: (c) => L.divIcon({ html: `<div class="cluster">(${c.getChildCount()})</div>`, className: "cluster-wrap", iconSize: [0, 0] }),
  });
  map.addLayer(cluster);

  const legend = L.control({ position: "bottomright" });
  legend.onAdd = () => {
    const d = L.DomUtil.create("div", "legend");
    // Folded on phones, where the open key would cover a fifth of the map.
    d.innerHTML = `<details${phone.matches ? "" : " open"}><summary>[ key ]</summary>` + ["onsale", "few", "door", "sold", "unknown"]
      .map((g) => `<div><span class="key g-${g}">${GROUP_KEY[g]}</span>${GROUP_LABEL[g]}</div>`).join("") + "</details>";
    L.DomEvent.disableClickPropagation(d);
    return d;
  };
  legend.addTo(map);

  // Google Maps search link for the venue (no API key needed) and RA's "attending" count when the event is listed there.
  function venueLine(e) {
    const v = e.venue, x = e.extra || {}, out = [];
    if (v.name && v.lat != null && !/\b(tba|tbd|secret|undisclosed)\b/i.test(v.name)) {
      const q = [v.name, v.address || v.city].filter(Boolean).join(", ");
      out.push(`<a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}" target="_blank" rel="noopener">[ google reviews ]</a>`);
    }
    const ra = (e.links || []).find((l) => l.source === "ra");
    if (x.ra_attending > 0) out.push(ra ? `<a href="${esc(safeUrl(ra.url))}" target="_blank" rel="noopener">${x.ra_attending} going on ra</a>` : `${x.ra_attending} going on ra`);
    return out.length ? `<div class="vq">${out.join(" · ")}</div>` : "";
  }

  function popupHtml(e) {
    const sold = isSold(e), noBuy = sold || e.status === "sold_out_door";
    const alts = (e.links || []).slice(1).map((l) => `<a href="${esc(safeUrl(l.url))}" target="_blank" rel="noopener">${esc((SOURCE_LABELS[l.source] || l.source).toLowerCase())}</a>`).join(" · ");
    const primarySrc = ((e.links && e.links[0] && (SOURCE_LABELS[e.links[0].source] || e.links[0].source)) || "event page").toLowerCase();
    const quote = (e.extra || {}).door_quote;
    return `<div class="pop g-${group(e)}">
      ${e.image ? `<img src="${esc(safeUrl(e.image))}" alt="" loading="lazy">` : ""}
      <h4>${esc(e.venue.name)}</h4>
      ${subtitle(e) ? `<div class="ttl">${esc(subtitle(e))}</div>` : ""}
      <div class="venue">${esc(e.venue.address ? e.venue.address.replace(/, (CA|California).*$/, "") : e.venue.city)} · ${esc(timeRange(e))}</div>
      ${venueLine(e)}
      <div class="pr"><span class="price">${esc(e.price.display || "price tba")}</span>
        <span class="badge">${esc(statusLabel(e))}</span></div>
      ${e.status === "sold_out_door" ? `<div class="note door">sold out online · ${quote ? `listing says “${esc(quote.toLowerCase())}”` : "door tickets reported"} · arrive early</div>` : ""}
      <a class="cta ${sold ? "sold" : ""}" href="${esc(safeUrl(e.url))}" target="_blank" rel="noopener">[ ${noBuy ? "event" : "tickets"} → ${esc(primarySrc)} ]</a>
      ${alts ? `<div class="alts">also: ${alts}</div>` : ""}
      ${e.price.text && e.price.text !== e.price.display ? `<div class="note">listed: ${esc(e.price.text)}</div>` : ""}
      ${caveats(e).map((c) => `<div class="note warn">${esc(c)}</div>`).join("")}
      <div class="note tools"><span>${esc(checkedLine(e))}</span>
        <span><button type="button" class="lnk" data-copy="${esc(e.id)}">[ ${navigator.share ? "share" : "copy link"} ]</button>
        <a href="${esc(reportUrl(e))}" target="_blank" rel="noopener">[ fix ]</a></span></div>
    </div>`;
  }

  function buildMarkers() {
    events.forEach((e) => {
      if (e.venue.lat == null) return;
      const icon = L.divIcon({
        className: "pin-wrap", iconSize: [0, 0],
        html: `<div class="pin g-${group(e)}" data-id="${esc(e.id)}">${esc(pinLabel(e))}</div>`,
      });
      const m = L.marker([e.venue.lat, e.venue.lng], { icon, title: `${e.venue.name}: ${e.title}`, riseOnHover: true });
      m.bindPopup(() => popupHtml(e), { maxWidth: 320, autoPanPadding: phone.matches ? [12, 12] : [40, 40] });
      m.on("popupopen", () => { highlight(e.id, true); setHash(e.id); });
      m.on("popupclose", () => { if (activeId === e.id) setHash(null); });
      markers.set(e.id, m);
    });
  }

  // First view: where most of the parties are. Fitting every pin let a few outliers (Ocean Beach, the far end of
  // Oakland) zoom a phone out to Richmond. Dropping the outer 2% on each side keeps downtown SF and Oakland in view.
  // Picking a city fits that city the same way.
  function fitCore(city) {
    const pts = events.filter((e) => e.venue.lat != null && (!city || city === "all" || e.venue.city === city));
    if (!pts.length) return;
    const q = (arr, p) => arr[Math.min(arr.length - 1, Math.max(0, Math.round(p * (arr.length - 1))))];
    const lats = pts.map((e) => e.venue.lat).sort((a, b) => a - b), lngs = pts.map((e) => e.venue.lng).sort((a, b) => a - b);
    const lo = pts.length > 40 ? 0.02 : 0, hi = 1 - lo;
    map.fitBounds([[q(lats, lo), q(lngs, lo)], [q(lats, hi), q(lngs, hi)]],
      { padding: phone.matches ? [16, 16] : [40, 40], paddingBottomRight: phone.matches ? [16, 70] : [40, 40], maxZoom: 14 });
  }

  // ---- Filters / list ----
  function matches(e) {
    if (state.city !== "all" && e.venue.city !== state.city) return false;
    if (state.price !== "all" && tier(e) !== state.price) return false;
    if (state.types.size && !state.types.has(e.venue.type || "other")) return false;
    if (state.genres.size && ![...state.genres].some((g) => e._g.has(g))) return false;
    if (state.hideSold && isSold(e)) return false;
    if (state.q) {
      const hay = [e.title, e.title_original, e.venue.name, e.venue.address, (e.genres || []).join(" "), e.venue.city].join(" ").toLowerCase();
      if (!state.q.split(/\s+/).every((w) => hay.includes(w))) return false;
    }
    return true;
  }
  function sorted(list) {
    const pmin = (e) => (e.price.min == null ? Infinity : e.price.min);
    const by = {
      // Shuffled once per page load, so no venue is always first and filtering doesn't reshuffle.
      random: (a, b) => a._r - b._r,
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
      `${vis.length}/${events.length}${sold ? ` · ${sold} sold out` : ""}${door ? ` · ${door} door tickets` : ""}`;
    const on = (state.city !== "all") + (state.price !== "all") + state.types.size + state.genres.size + state.hideSold;
    document.getElementById("filterToggle").textContent =
      `[${document.getElementById("filters").classList.contains("open") ? "-" : "+"}] filters${on ? ` · ${on} on` : ""}`;
    const ol = document.getElementById("list");
    ol.innerHTML = vis.map((e) => {
      // "on sale" is the default, so only the other states get a tag.
      const tag = e.status === "available" ? "" : statusLabel(e);
      const unpinned = e.venue.lat == null;
      return `<li class="card g-${group(e)} ${e.id === activeId ? "active" : ""}" data-id="${esc(e.id)}" tabindex="0">
        <h3>${esc(e.venue.name)}</h3>
        ${subtitle(e) ? `<div class="ttl">${esc(subtitle(e))}</div>` : ""}
        <div class="meta">${e.venue.city === "San Francisco" ? "sf" : "oak"} · ${esc(timeRange(e))}${unpinned ? " · no pin" : ""}</div>
        <div class="right"><span class="price">${esc(e.price.display || "tba")}</span>
        ${tag ? `<span class="badge">${esc(tag)}</span>` : ""}</div>
        ${unpinned && e.id === openId ? `<div class="detail">${popupHtml(e)}</div>` : ""}</li>`;
    }).join("") || `<li class="empty">no matches · <button type="button" class="lnk" id="clear">[ clear filters ]</button></li>`;
  }

  function clearFilters() {
    Object.assign(state, { city: "all", price: "all", hideSold: false, q: "" });
    state.types.clear();
    state.genres.clear();
    document.getElementById("q").value = "";
    document.getElementById("hideSold").checked = false;
    document.querySelectorAll("[data-city], [data-price]").forEach((x) => x.classList.toggle("on", (x.dataset.city || x.dataset.price) === "all"));
    document.querySelectorAll("[data-type], [data-genre]").forEach((x) => x.classList.remove("on"));
    render();
  }

  // The address bar always points at the open listing, so it can be copied or shared as is.
  function setHash(id) {
    const want = id ? "#e=" + encodeURIComponent(id) : "";
    if (location.hash !== want) history.replaceState(history.state, "", want || location.pathname + location.search);
  }
  function openFromHash() {
    const m = /^#e=(.+)$/.exec(location.hash);
    const e = m && findEvent(decodeURIComponent(m[1]));
    if (e) focusEvent(e.id);
  }

  // On a phone the list is a sheet over the map. Opening it adds a history entry, so the back button closes it.
  let afterClose = null;
  function setPanel(open) {
    document.body.classList.toggle("panel-open", open);
    const fab = document.getElementById("openPanel");
    fab.textContent = open ? "[ map ]" : "[ list ]";
    fab.setAttribute("aria-expanded", String(open));
  }
  function openPanel() {
    if (document.body.classList.contains("panel-open")) return;
    setPanel(true);
    if (phone.matches) history.pushState({ panel: true }, "", location.href);
  }
  function closePanel(then) {
    if (history.state && history.state.panel) { afterClose = then || null; history.back(); return; }
    setPanel(false);
    if (then) then();
  }
  if (history.state && history.state.panel) history.replaceState(null, "", location.href); // reloaded with the list open
  window.addEventListener("popstate", () => {
    setPanel(!!(history.state && history.state.panel));
    const f = afterClose; afterClose = null;
    if (f) f();
  });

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
    if (!m) {
      // No pin (location not announced): open the details inside the list instead.
      openId = openId === id ? null : id;
      if (openId && !events.filter(matches).some((e) => e.id === id)) clearFilters();
      map.closePopup();
      openPanel();
      render();
      highlight(id, true);
      setHash(openId);
      return;
    }
    openId = null;
    if (!cluster.hasLayer(m)) clearFilters(); // a shared link must open even if a filter is hiding the listing
    // Wait for the back navigation to land, so the popup's address replaces the map entry, not the list one.
    closePanel(() => cluster.zoomToShowLayer(m, () => { m.openPopup(); highlight(id, false); }));
  }

  function wire() {
    document.querySelectorAll("[data-city]").forEach((b) => b.addEventListener("click", () => {
      state.city = b.dataset.city;
      document.querySelectorAll("[data-city]").forEach((x) => x.classList.toggle("on", x === b));
      render();
      map.closePopup();
      fitCore(state.city);
    }));
    document.querySelectorAll("[data-price]").forEach((b) => b.addEventListener("click", () => {
      state.price = b.dataset.price;
      document.querySelectorAll("[data-price]").forEach((x) => x.classList.toggle("on", x === b));
      render();
    }));
    const ft = document.getElementById("filterToggle");
    ft.addEventListener("click", () => {
      ft.setAttribute("aria-expanded", String(document.getElementById("filters").classList.toggle("open")));
      render();
    });
    document.getElementById("hideSold").addEventListener("change", (ev) => { state.hideSold = ev.target.checked; render(); });
    document.getElementById("sort").addEventListener("change", (ev) => { state.sort = ev.target.value; render(); });
    let t;
    document.getElementById("q").addEventListener("input", (ev) => {
      clearTimeout(t);
      t = setTimeout(() => { state.q = ev.target.value.trim().toLowerCase(); render(); }, 120);
    });
    const list = document.getElementById("list");
    list.addEventListener("click", (ev) => {
      if (ev.target.closest("#clear")) return clearFilters();
      if (ev.target.closest(".detail")) return; // links and buttons inside open details
      const c = ev.target.closest(".card");
      if (c) focusEvent(c.dataset.id);
    });
    list.addEventListener("keydown", (ev) => {
      const c = ev.target.closest(".card");
      if (c && ev.key === "Enter" && ev.target === c) focusEvent(c.dataset.id);
    });
    document.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-copy]");
      if (!b) return;
      const e = findEvent(b.dataset.copy);
      const label = b.textContent;
      const done = (ok) => { b.textContent = ok ? "[ copied ]" : "[ copy failed ]"; setTimeout(() => { b.textContent = label; }, 1600); };
      if (!e) return done(false);
      // Phones get the system share sheet; cancelling it is not a failure.
      if (navigator.share) {
        navigator.share({ title: e.title, text: `${e.title} @ ${e.venue.name} · NYE`, url: shareUrl(e) })
          .catch((err) => { if (err && err.name !== "AbortError") done(false); });
        return;
      }
      // In-app browsers often refuse the clipboard API, so fall back to copying from a hidden field.
      const viaField = () => {
        const t = document.createElement("textarea");
        t.value = shareUrl(e); t.setAttribute("readonly", ""); t.style.cssText = "position:fixed;left:-9999px;top:0";
        document.body.appendChild(t); t.select();
        let ok = false;
        try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
        t.remove();
        done(ok);
      };
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(shareUrl(e)).then(() => done(true), viaField);
      else viaField();
    });
    // A popup image that fails to load is dropped. Error events don't bubble, so catch them on the way down.
    document.addEventListener("error", (ev) => {
      if (ev.target.tagName === "IMG" && ev.target.closest(".pop")) ev.target.remove();
    }, true);
    window.addEventListener("hashchange", openFromHash);
    document.getElementById("openPanel").addEventListener("click", () =>
      (document.body.classList.contains("panel-open") ? closePanel() : openPanel()));
    document.getElementById("closePanel").addEventListener("click", () => closePanel());
  }

  function typeChips() {
    const counts = {};
    events.forEach((e) => { const k = e.venue.type || "other"; counts[k] = (counts[k] || 0) + 1; });
    const wrap = document.getElementById("typeChips");
    wrap.innerHTML = Object.keys(TYPE_LABELS).filter((k) => counts[k])
      .map((k) => `<button class="chip" data-type="${k}">${TYPE_LABELS[k]} <span class="n">${counts[k]}</span></button>`).join("");
    wrap.querySelectorAll("[data-type]").forEach((b) => b.addEventListener("click", () => {
      const k = b.dataset.type;
      state.types.has(k) ? state.types.delete(k) : state.types.add(k);
      b.classList.toggle("on", state.types.has(k));
      render();
    }));
    const gc = {};
    events.forEach((e) => e._g.forEach((g) => { gc[g] = (gc[g] || 0) + 1; }));
    const gw = document.getElementById("genreChips");
    gw.innerHTML = GENRES.filter(([k]) => gc[k])
      .map(([k]) => `<button class="chip" data-genre="${esc(k)}">${esc(k)} <span class="n">${gc[k]}</span></button>`).join("");
    gw.querySelectorAll("[data-genre]").forEach((b) => b.addEventListener("click", () => {
      const k = b.dataset.genre;
      state.genres.has(k) ? state.genres.delete(k) : state.genres.add(k);
      b.classList.toggle("on", state.genres.has(k));
      render();
    }));
  }

  fetch("data/events.json", { cache: "no-cache" }).then((r) => r.json()).then((data) => {
    events = data.events.filter((e) => e.venue);
    events.forEach((e) => {
      e._r = Math.random();
      const tags = (e.genres || []).map((g) => String(g).toLowerCase());
      e._g = new Set(GENRES.filter(([, re]) => tags.some((t) => re.test(t))).map(([k]) => k));
    });
    const m = data.meta || {};
    const sf = events.filter((e) => e.venue.city === "San Francisco").length;
    document.getElementById("summary").innerHTML =
      `<b>${events.length}</b> events` + (m.last_updated ? ` · upd ${ago(m.last_updated)}` : "");
    document.getElementById("nSf").textContent = sf;
    document.getElementById("nOak").textContent = events.length - sf;
    if (m.last_updated) document.getElementById("updated").textContent = new Date(m.last_updated).toLocaleString().toLowerCase();
    buildMarkers();
    typeChips();
    wire();
    render();
    fitCore();
    openFromHash();
  }).catch((err) => {
    document.getElementById("summary").textContent = "couldn't load events: " + err;
  });
})();
