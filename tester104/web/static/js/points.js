"use strict";
/* Statik sayfası: Master'a gelen noktalar, canlı güncellenir; IOA x.y.z gösterimi ve gruplama. */

const Points = {
  map: new Map(),
  sort: { key: "ioa", asc: true },
  total: 0,
  closed: new Set(), // kapalı gruplar

  groupLevel() { return Number(App.settings?.ioa_group || 0); },
  groupKey(p) { return `${p.ca}|${IOA.group(p.ioa, this.groupLevel())}`; },

  rowHtml(p) {
    const name = App.pointName(p.ca, p.ioa);
    return `<td class="num">${p.ca}</td><td class="num ioa" title="${IOA.alt(p.ioa)}">${IOA.fmt(p.ioa)}</td>` +
      `<td><input data-name value="${esc(name)}" placeholder="ad ver…"></td>` +
      `<td class="mono" title="Tip ${p.type_id}">${esc(p.type)}</td><td>${esc(p.desc)}</td>` +
      `<td class="val">${esc(p.text)}</td><td class="qflag">${esc(p.quality_text)}</td><td>${esc(p.cot)}</td>` +
      `<td class="mono">${esc(p.time)}</td><td class="num">${p.count}</td>` +
      `<td class="mono">${fmtTime(p.first)}</td><td class="mono">${fmtTime(p.updated)}</td>` +
      `<td class="num">${p.interval == null ? "—" : fmtDur(p.interval)}</td>` +
      `<td><button type="button" class="small" data-dash title="Dashboard'a ekle">＋ Dash</button></td>`;
  },

  filtered() {
    const q = $("#pt-search").value.trim().toLowerCase();
    const cat = $("#pt-cat").value;
    const k = this.sort.key, dir = this.sort.asc ? 1 : -1;
    return [...this.map.values()]
      .filter((p) => !cat || String(p.type_id) === cat)
      .filter((p) => !q || `${p.ca} ${p.ioa} ${IOA.dotted(p.ioa)} ${App.pointName(p.ca, p.ioa)} ${p.type} ${p.desc} ${p.text} ${p.cot} ${p.quality_text}`.toLowerCase().includes(q))
      .sort((a, b) => {
        const va = k === "name" ? App.pointName(a.ca, a.ioa) : a[k], vb = k === "name" ? App.pointName(b.ca, b.ioa) : b[k];
        if (va === vb) return (a.ca - b.ca || a.ioa - b.ioa) * dir;
        if (va == null) return 1;
        if (vb == null) return -1;
        return (typeof va === "number" ? va - vb : String(va).localeCompare(String(vb), "tr")) * dir;
      });
  },

  render() {
    const rows = this.filtered();
    const lvl = this.groupLevel();
    let html;
    if (!lvl) {
      html = rows.map((p) => `<tr data-key="${p.key}">${this.rowHtml(p)}</tr>`).join("");
    } else {
      const groups = new Map();
      for (const p of rows) {
        const g = this.groupKey(p);
        if (!groups.has(g)) groups.set(g, []);
        groups.get(g).push(p);
      }
      const keys = [...groups.keys()].sort((a, b) => {
        const [ca1, g1] = a.split("|"), [ca2, g2] = b.split("|");
        const n = (g) => g.split(".").reduce((s, x) => s * 256 + Number(x), 0);
        return ca1 - ca2 || n(g1) - n(g2);
      });
      const what = lvl === 1 ? "İstasyon / grup" : "Cihaz";
      html = keys.map((g) => {
        const items = groups.get(g);
        const [ca, gname] = g.split("|");
        const closed = this.closed.has(g);
        const last = Math.max(...items.map((p) => p.updated));
        const bad = items.filter((p) => p.quality & 0xC0).length;
        const head = `<tr class="grp${closed ? " closed" : ""}" data-grp="${g}"><td colspan="14"><span class="car">▾</span> ${what} <span class="mono">${gname}.${lvl === 1 ? "x.x" : "x"}</span>` +
          `<span class="muted">CA ${ca} · ${items.length} nokta · son veri ${fmtTime(last)}${bad ? ` · <span class="qflag">${bad} geçersiz/güncel değil</span>` : ""}</span></td></tr>`;
        return head + (closed ? "" : items.map((p) => `<tr data-key="${p.key}">${this.rowHtml(p)}</tr>`).join(""));
      }).join("");
    }
    $("#pt-table tbody").innerHTML = html;
    $("#pt-count").textContent = this.map.size;
    $("#pt-total").textContent = this.total;
    $("#pt-empty").classList.toggle("hidden", this.map.size > 0);
    $$("#pt-table th[data-sort]").forEach((th) => {
      th.classList.toggle("sorted", th.dataset.sort === this.sort.key);
      th.classList.toggle("asc", th.dataset.sort === this.sort.key && this.sort.asc);
    });
    $$("#pt-fmt button").forEach((b) => b.classList.toggle("on", b.dataset.fmt === (App.settings.ioa_format || "plain")));
    $("#pt-group").value = String(lvl);
    const types = [...new Set([...this.map.values()].map((p) => p.type_id))].sort((a, b) => a - b);
    const sel = $("#pt-cat"), cur = sel.value;
    sel.innerHTML = `<option value="">Tüm tipler</option>` + types.map((t) => `<option value="${t}">${App.typeName(t)}</option>`).join("");
    sel.value = cur;
  },

  update(points) {
    let full = false;
    for (const p of points) {
      if (!this.map.has(p.key)) full = true;
      this.map.set(p.key, p);
      this.total++;
    }
    App.emit("points", points);
    if (App.current !== "statik") { this.dirty = true; return; }
    if (full || (this.sort.key !== "ioa" && this.sort.key !== "ca")) { this.render(); return; }
    $("#pt-total").textContent = this.total;
    for (const p of points) {
      const tr = $(`#pt-table tr[data-key="${p.key}"]`);
      if (!tr) continue;
      if (document.activeElement?.closest("tr") === tr) continue;
      tr.innerHTML = this.rowHtml(p);
      tr.classList.remove("flash"); void tr.offsetWidth; tr.classList.add("flash");
    }
  },

  async setView(patch) {
    Object.assign(App.settings, patch);
    try { await Settings.persist(true); } catch { /* sessiz */ }
    if ("ioa_format" in patch) App.emit("ioa_format");
    this.render();
  },
};

App.register("statik", {
  async init() {
    const pts = await api("GET", "/api/master/points");
    for (const p of pts) Points.map.set(p.key, p);
    $("#pt-search").addEventListener("input", debounce(() => Points.render(), 150));
    $("#pt-cat").addEventListener("change", () => Points.render());
    $("#pt-group").addEventListener("change", (e) => Points.setView({ ioa_group: Number(e.target.value) }));
    $$("#pt-fmt button").forEach((b) => b.addEventListener("click", () => Points.setView({ ioa_format: b.dataset.fmt })));
    $("#pt-clear").addEventListener("click", () => api("POST", "/api/master/clear_points"));
    $$("#pt-table th[data-sort]").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.sort;
      Points.sort = { key: k, asc: Points.sort.key === k ? !Points.sort.asc : true };
      Points.render();
    }));
    const tb = $("#pt-table tbody");
    tb.addEventListener("change", async (e) => {
      if (!e.target.hasAttribute("data-name")) return;
      const key = e.target.closest("tr").dataset.key;
      const v = e.target.value.trim();
      if (v) App.pointNames[key] = v; else delete App.pointNames[key];
      try { await App.savePointNames(); App.emit("names"); } catch { /* toast */ }
    });
    tb.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.hasAttribute("data-name")) e.target.blur(); });
    tb.addEventListener("click", (e) => {
      const grp = e.target.closest("tr.grp");
      if (grp) {
        const g = grp.dataset.grp;
        if (Points.closed.has(g)) Points.closed.delete(g); else Points.closed.add(g);
        Points.render();
        return;
      }
      if (!e.target.hasAttribute("data-dash")) return;
      Dashboard.quickAdd(Points.map.get(e.target.closest("tr").dataset.key));
    });
    App.on("master_points", (ev) => Points.update(ev.points));
    App.on("master_points_cleared", () => { Points.map.clear(); Points.total = 0; Points.render(); App.emit("points_cleared"); });
    App.on("ioa_format", () => { if (App.current === "statik") Points.render(); });
  },
  show() { Points.dirty = false; Points.render(); },
});
