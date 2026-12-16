"use strict";
/* Dashboard: serbest yerleşimli tuval. Sürükle-bırak, kenardan boyutlandırma, ızgara, yapışma,
   hizalama/dağıtma, çoklu seçim ve isimli birden çok sayfa. */

const W_TYPES = {
  lamp: { name: "Lamba", hint: "bool / çift nokta", icon: "●", w: 200, h: 110 },
  value: { name: "Değer kutusu", hint: "sayısal değer + birim", icon: "123", w: 200, h: 110 },
  gauge: { name: "Gösterge", hint: "ibreli, min–maks", icon: "◠", w: 200, h: 190 },
  chart: { name: "Grafik", hint: "canlı / süreli kayıt", icon: "📈", w: 620, h: 320 },
  button: { name: "Komut butonu", hint: "Komut gönder'de tanımlı", icon: "⏻", w: 200, h: 90 },
  title: { name: "Başlık", hint: "grup ayırıcı", icon: "T", w: 620, h: 50 },
};
const SERIES_VARS = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6", "--s7", "--s8"];
const LAMP_COLORS = { yeşil: "--good", kırmızı: "--bad", sarı: "--warn", mavi: "--accent" };
const BASE_T = { 30: 1, 31: 3, 32: 5, 33: 7, 34: 9, 35: 11, 36: 13, 37: 15 };
const baseT = (t) => BASE_T[t] ?? t;
const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const MIN_W = 60, MIN_H = 36, SNAP_EL = 6;

const ALIGN_ICONS = {
  left: ["Sola hizala", '<path d="M3 2v14"/><rect class="f" x="5" y="4" width="10" height="3"/><rect class="f" x="5" y="10" width="6" height="3"/>'],
  hcenter: ["Yatay ortala", '<path d="M9 2v14"/><rect class="f" x="3" y="4" width="12" height="3"/><rect class="f" x="5" y="10" width="8" height="3"/>'],
  right: ["Sağa hizala", '<path d="M15 2v14"/><rect class="f" x="3" y="4" width="10" height="3"/><rect class="f" x="7" y="10" width="6" height="3"/>'],
  top: ["Üste hizala", '<path d="M2 3h14"/><rect class="f" x="4" y="5" width="3" height="10"/><rect class="f" x="10" y="5" width="3" height="6"/>'],
  vcenter: ["Dikey ortala", '<path d="M2 9h14"/><rect class="f" x="4" y="3" width="3" height="12"/><rect class="f" x="10" y="5" width="3" height="8"/>'],
  bottom: ["Alta hizala", '<path d="M2 15h14"/><rect class="f" x="4" y="3" width="3" height="10"/><rect class="f" x="10" y="7" width="3" height="6"/>'],
  hdist: ["Yatay eşit aralık", '<path d="M2 2v14M16 2v14"/><rect class="f" x="7" y="5" width="4" height="8"/>'],
  vdist: ["Dikey eşit aralık", '<path d="M2 2h14M2 16h14"/><rect class="f" x="5" y="7" width="8" height="4"/>'],
  samew: ["Aynı genişlik", '<path d="M2 6h14M2 12h14M2 4v4M16 4v4M2 10v4M16 10v4"/>'],
  sameh: ["Aynı yükseklik", '<path d="M6 2v14M12 2v14M4 2h4M4 16h4M10 2h4M10 16h4"/>'],
};

function numVal(p) {
  if (!p) return null;
  if (typeof p.value === "boolean") return p.value ? 1 : 0;
  if (typeof p.value === "number") return p.value;
  const n = Number(p.value);
  return Number.isFinite(n) ? n : null;
}
function fmtNum(v, dec) {
  if (v == null) return "—";
  return dec === "" || dec == null ? String(+v.toPrecision(7)) : v.toFixed(Number(dec));
}
function pointLabel(key) {
  const p = Points.map.get(key);
  const [ca, ioa] = key.split(":");
  return App.pointName(ca, ioa) || (p ? `IOA ${IOA.fmt(Number(ioa))} (${p.type})` : `IOA ${IOA.fmt(Number(ioa))}`);
}

const Dashboard = {
  doc: null, // {pages:[{id,name,widgets}], active, grid:{show,snap,snapEl,size}}
  editing: false,
  sel: new Set(),
  buf: {}, // grafik verileri: id -> {mode, start, until, stop, series}

  get page() { return this.doc.pages.find((p) => p.id === this.doc.active) || this.doc.pages[0]; },
  get widgets() { return this.page.widgets; },
  allWidgets() { return this.doc.pages.flatMap((p) => p.widgets); },

  async load() {
    const r = await api("GET", "/api/store/dashboard");
    let d = r.value;
    if (!d?.pages) {
      // eski biçim (ızgara akışı) -> serbest yerleşim
      const old = d?.widgets || [];
      let x = 20, y = 20, rowH = 0;
      const widgets = old.map((w) => {
        const W = w.type === "title" ? 620 : (w.w || 1) * 210 - 10, H = w.type === "title" ? 50 : (w.h || 1) * 120 - 10;
        if (x + W > 1300 || w.type === "title") { if (x > 20) { y += rowH + 10; } x = 20; rowH = 0; }
        const nw = { ...w, x, y, w: W, h: H };
        x += W + 10; rowH = Math.max(rowH, H);
        if (w.type === "title") { y += H + 10; x = 20; rowH = 0; }
        return nw;
      });
      d = { pages: [{ id: uid(), name: "Ana sayfa", widgets }] };
    }
    d.grid = { show: true, snap: true, snapEl: true, size: 10, ...(d.grid || {}) };
    d.active = d.active && d.pages.some((p) => p.id === d.active) ? d.active : d.pages[0].id;
    this.doc = d;
  },
  save: debounce(async function () { await api("PUT", "/api/store/dashboard", { value: Dashboard.doc }); }, 400),

  /* ---------------- çizim */
  render() {
    const c = $("#dash");
    const g = this.doc.grid;
    c.classList.toggle("editing", this.editing);
    c.classList.toggle("showgrid", this.editing && g.show);
    c.style.setProperty("--gs", g.size + "px");
    c.innerHTML = this.widgets.map((w) => this.shellHtml(w)).join("");
    for (const w of this.widgets) this.renderWidget(w);
    this.sizeCanvas();
    $("#db-empty").classList.toggle("hidden", this.widgets.length > 0);
    this.renderTabs();
    this.renderTools();
  },

  shellHtml(w) {
    const cls = w.type === "button" ? "btnw" : w.type;
    return `<div class="wdg ${cls}${this.sel.has(w.id) ? " sel" : ""}" data-wid="${w.id}" style="${this.posStyle(w)}">` +
      `<div class="wbody"></div><span class="wpos"></span>` +
      ["n", "e", "s", "w", "se"].map((h) => `<i class="rh ${h}" data-h="${h}"></i>`).join("") + `</div>`;
  },
  posStyle(w) { return `left:${w.x}px;top:${w.y}px;width:${w.w}px;height:${w.h}px`; },
  place(w) {
    const el = this.el(w);
    if (!el) return;
    el.style.cssText = this.posStyle(w);
    const pos = $(".wpos", el);
    if (pos) pos.textContent = `${w.x},${w.y} · ${w.w}×${w.h}`;
  },

  sizeCanvas() {
    const c = $("#dash"), wrap = $("#db-wrap");
    const maxR = Math.max(0, ...this.widgets.map((w) => w.x + w.w));
    const maxB = Math.max(0, ...this.widgets.map((w) => w.y + w.h));
    c.style.width = Math.max(wrap.clientWidth - 2, maxR + (this.editing ? 300 : 20)) + "px";
    c.style.height = Math.max(wrap.clientHeight - 2, maxB + (this.editing ? 300 : 20)) + "px";
  },

  renderTabs() {
    $("#db-tabs").innerHTML = this.doc.pages.map((p) =>
      `<button type="button" class="dtab${p.id === this.doc.active ? " active" : ""}" data-pg="${p.id}" title="Çift tık: yeniden adlandır">${esc(p.name)}` +
      (this.editing && p.id === this.doc.active ? `<span class="x" data-pgact="ren" title="Yeniden adlandır">✎</span>` +
        (this.doc.pages.length > 1 ? `<span class="x" data-pgact="del" title="Sayfayı sil">✕</span>` : "") : "") + `</button>`).join("") +
      (this.editing ? `<button type="button" class="dtab" data-pgact="add" title="Yeni sayfa">＋ Sayfa</button>` : "");
  },

  renderTools() {
    $("#db-tools").classList.toggle("hidden", !this.editing);
    $("#db-edit").classList.toggle("active", this.editing);
    $("#db-edit").textContent = this.editing ? "✓ Tasarımı bitir" : "✎ Tasarım modu";
    const g = this.doc.grid;
    $("#db-grid").checked = g.show; $("#db-snap").checked = g.snap; $("#db-snapel").checked = g.snapEl;
    $("#db-gs").value = String(g.size);
    const n = this.sel.size;
    $$("#db-align button").forEach((b) => {
      const a = b.dataset.al;
      b.disabled = (a === "hdist" || a === "vdist") ? n < 3 : n < 2;
    });
    $$("#db-tools [data-al]").forEach((b) => {
      if (["props"].includes(b.dataset.al)) b.disabled = n !== 1;
      if (["front", "back", "dup", "del"].includes(b.dataset.al)) b.disabled = n === 0;
    });
    const one = n === 1 ? this.widgets.find((w) => this.sel.has(w.id)) : null;
    $("#db-sel").textContent = n === 0 ? "Seçim yok · boş alanda sürükleyerek çoklu seçin" :
      one ? `${W_TYPES[one.type].name} · X ${one.x} Y ${one.y} · ${one.w}×${one.h}` : `${n} eleman seçili`;
    $$(".wdg", $("#dash")).forEach((el) => {
      el.classList.toggle("sel", this.sel.has(el.dataset.wid));
      const w = this.widgets.find((x) => x.id === el.dataset.wid);
      if (w) $(".wpos", el).textContent = `${w.x},${w.y} · ${w.w}×${w.h}`;
    });
  },

  el(w) { return $(`.wdg[data-wid="${w.id}"]`); },

  qualityTags(p) {
    if (!p) return "";
    return (p.quality_text || "").split(",").filter(Boolean).map((q) => `<span class="tag ${q === "IV" ? "bad" : "warn"}">${q}</span>`).join("");
  },

  renderWidget(w) {
    const el = this.el(w);
    if (!el) return;
    const body = $(".wbody", el);
    const p = w.key ? Points.map.get(w.key) : null;
    const title = esc(w.title || (w.key ? pointLabel(w.key) : W_TYPES[w.type].name));
    el.classList.toggle("stale", !!p && (p.quality & 0xC0) !== 0 && w.type !== "chart");
    const age = p ? `<span class="wsub">${esc(p.cot)} · ${fmtTime(p.updated)}</span>` : `<span class="wsub">veri yok · ${w.key ? esc(pointLabel(w.key)) : ""}</span>`;
    switch (w.type) {
      case "title":
        body.innerHTML = `<div class="tt">${esc(w.title || "Başlık")}</div>`; body.style.justifyContent = "flex-end"; break;
      case "lamp": {
        let cls = "", txt = "—";
        if (p) {
          const b = baseT(p.type_id);
          let on;
          if (b === 3) { if (p.value === 2) on = true; else if (p.value === 1) on = false; else { cls = "fault"; txt = p.value === 0 ? "ARA" : "HATALI"; } }
          else on = !!numVal(p);
          if (on !== undefined) { if (w.invert) on = !on; cls = on ? "on" : ""; txt = on ? (w.on_text || "ON") : (w.off_text || "OFF"); }
          if (p.quality & 0x80) cls += " inv";
        }
        body.innerHTML = `<div class="wt">${title}</div><div class="lamp" style="--lc:var(${LAMP_COLORS[w.color] || "--good"})"><span class="bulb ${cls}"></span>` +
          `<div><div class="ls">${esc(txt)}</div><div class="wq">${this.qualityTags(p)}</div></div></div>${age}`;
        break;
      }
      case "value": {
        const v = numVal(p);
        const shown = v == null ? (p ? esc(p.text) : "—") : fmtNum(v * (Number(w.scale) || 1), w.decimals);
        const fs = Math.max(18, Math.min(64, Math.round(Math.min(w.h * 0.32, w.w / Math.max(4, String(shown).length) * 1.4))));
        body.innerHTML = `<div class="wt">${title}</div><div class="vbox"><span class="v" style="font-size:${fs}px">${shown}</span><span class="u">${esc(w.unit || "")}</span></div>` +
          `<div class="wq">${this.qualityTags(p)}</div>${age}`;
        break;
      }
      case "gauge": {
        const v = numVal(p), mn = Number(w.min ?? 0), mx = Number(w.max ?? 100);
        const f = v == null ? 0 : Math.max(0, Math.min(1, (v - mn) / ((mx - mn) || 1)));
        const a = Math.PI * (1 - f), r = 40, cx = 50, cy = 50;
        const x = cx + r * Math.cos(a), y = cy - r * Math.sin(a);
        body.innerHTML = `<div class="wt">${title}</div><div class="gauge"><svg viewBox="0 0 100 62" preserveAspectRatio="xMidYMid meet">` +
          `<path d="M10 50 A40 40 0 0 1 90 50" fill="none" stroke="var(--surface3)" stroke-width="9" stroke-linecap="round"/>` +
          (v == null ? "" : `<path d="M10 50 A40 40 0 0 1 ${x.toFixed(2)} ${y.toFixed(2)}" fill="none" stroke="var(--accent)" stroke-width="9" stroke-linecap="round"/>`) +
          `<text x="50" y="47" text-anchor="middle" fill="var(--text)" font-size="14" font-weight="700" font-family="Consolas,monospace">${v == null ? "—" : fmtNum(v, w.decimals)}</text>` +
          `<text x="50" y="59" text-anchor="middle" fill="var(--text2)" font-size="7">${esc(w.unit || "")}</text>` +
          `<text x="10" y="61" text-anchor="middle" fill="var(--text3)" font-size="6">${mn}</text><text x="90" y="61" text-anchor="middle" fill="var(--text3)" font-size="6">${mx}</text>` +
          `</svg></div><div class="wq">${this.qualityTags(p)}</div>${age}`;
        break;
      }
      case "button": {
        const b = Commands.buttons.find((x) => x.id === w.bid);
        body.innerHTML = b ? Commands.btnHtml(b, false) : `<div class="wt">Komut butonu</div><p class="muted">Buton bulunamadı. Komut gönder sayfasında tanımlayın.</p>`;
        break;
      }
      case "chart": this.renderChartShell(w, body, title); break;
    }
  },

  /* ---------------- grafik */
  bufFor(w) { return (this.buf[w.id] ||= { mode: "live", start: null, until: null, stop: null, series: {} }); },

  renderChartShell(w, body, title) {
    const b = this.bufFor(w);
    const recInfo = b.mode === "rec" ? `<span class="tag bad">● KAYIT</span> <span id="rt-${w.id}"></span>`
      : b.mode === "frozen" ? `<span class="tag info">Kayıt bitti</span> ${fmtDur(b.stop - b.start)}` : `<span class="tag ok">Canlı</span> son ${fmtDur(Number(w.window || 60))}`;
    body.innerHTML = `<div class="wt">${title}</div><div class="ctl">${recInfo}<span class="grow"></span>` +
      (b.mode === "rec" ? `<button type="button" class="small" data-c="stop">■ Durdur</button>`
        : `<button type="button" class="small" data-c="rec">● Kayıt (${fmtDur(Number(w.duration || 60))})</button>`) +
      (b.mode !== "live" ? `<button type="button" class="small" data-c="live">Canlıya dön</button>` : "") +
      `<button type="button" class="small" data-c="csv">CSV</button><button type="button" class="small" data-c="clear">Temizle</button></div>` +
      `<div class="legend">${(w.keys || []).map((k, i) => `<span><i style="background:var(${SERIES_VARS[i]})"></i>${esc(pointLabel(k))}<b data-lv="${esc(k)}"></b></span>`).join("")}</div>` +
      `<canvas></canvas>`;
    this.drawChart(w);
  },

  chartCmd(w, c) {
    const b = this.bufFor(w), now = Date.now() / 1000;
    if (c === "rec") {
      Object.assign(b, { mode: "rec", start: now, until: now + Number(w.duration || 60), stop: null, series: {} });
      for (const k of w.keys || []) { const v = numVal(Points.map.get(k)); if (v != null) b.series[k] = [[now, v]]; }
    } else if (c === "stop") { b.mode = "frozen"; b.stop = now; }
    else if (c === "live") { Object.assign(b, { mode: "live", series: {} }); }
    else if (c === "clear") { b.series = {}; if (b.mode === "frozen") b.mode = "live"; if (b.mode === "rec") b.start = now; }
    else if (c === "csv") {
      const keys = w.keys || [];
      const rows = [["zaman", ...keys.map((k) => `${pointLabel(k)} [${k}]`)]];
      const pts = [];
      keys.forEach((k, i) => (b.series[k] || []).forEach(([t, v]) => pts.push([t, i, v])));
      pts.sort((a, z) => a[0] - z[0]);
      for (const [t, i, v] of pts) { const r = [fmtDateTime(t), ...keys.map(() => "")]; r[i + 1] = v; rows.push(r); }
      csvDownload("104-grafik", rows);
      return;
    }
    this.renderWidget(w);
  },

  pushPoints(points) {
    const now = Date.now() / 1000;
    for (const w of this.allWidgets()) {
      if (w.type === "chart") {
        const b = this.bufFor(w);
        if (b.mode === "frozen") continue;
        let changed = false;
        for (const p of points) {
          if (!(w.keys || []).includes(p.key)) continue;
          const v = numVal(p);
          if (v == null) continue;
          (b.series[p.key] ||= []).push([p.updated || now, v]);
          changed = true;
        }
        if (!changed) continue;
        if (b.mode === "live") {
          const lim = now - Number(w.window || 60) - 5;
          for (const k in b.series) { const s = b.series[k]; let i = 0; while (i < s.length - 1 && s[i + 1][0] < lim) i++; if (i) s.splice(0, i); }
        }
        for (const k in b.series) if (b.series[k].length > 50000) b.series[k].splice(0, b.series[k].length - 50000);
      } else if (w.key && App.current === "dashboard" && this.widgets.includes(w) && points.some((p) => p.key === w.key)) {
        this.renderWidget(w);
      }
    }
  },

  tick() {
    const now = Date.now() / 1000;
    for (const w of this.allWidgets()) {
      if (w.type !== "chart") continue;
      const b = this.bufFor(w);
      if (b.mode === "rec" && now >= b.until) { b.mode = "frozen"; b.stop = b.until; this.renderWidget(w); toast(`Grafik kaydı tamamlandı: ${w.title || "grafik"}`, "ok"); continue; }
      if (App.current !== "dashboard" || !this.widgets.includes(w)) continue;
      if (b.mode === "rec") { const el = $(`#rt-${w.id}`); if (el) el.textContent = `${fmtDur(now - b.start)} / ${fmtDur(b.until - b.start)}`; }
      this.drawChart(w);
    }
  },

  range(w, b) {
    const now = Date.now() / 1000;
    if (b.mode === "live") return [now - Number(w.window || 60), now];
    if (b.mode === "rec") return [b.start, Math.max(now, b.start + 1)];
    return [b.start, Math.max(b.stop, b.start + 1)];
  },

  drawChart(w, hoverX = null) {
    const el = this.el(w);
    const cv = el && $("canvas", el);
    if (!cv) return null;
    const b = this.bufFor(w);
    const dpr = window.devicePixelRatio || 1;
    const W = cv.clientWidth, H = cv.clientHeight;
    if (!W || !H) return null;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    const [t0, t1] = this.range(w, b);
    const keys = w.keys || [];
    let lo = Infinity, hi = -Infinity;
    const vis = keys.map((k) => {
      const s = b.series[k] || [];
      let i = 0; while (i < s.length - 1 && s[i + 1][0] < t0) i++;
      const part = s.slice(i).filter((p) => p[0] <= t1);
      for (const [, v] of part) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
      return part;
    });
    const fixedLo = w.ymin !== "" && w.ymin != null, fixedHi = w.ymax !== "" && w.ymax != null;
    if (fixedLo) lo = Number(w.ymin);
    if (fixedHi) hi = Number(w.ymax);
    if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
    if (hi - lo < 1e-9) { lo -= 1; hi += 1; } else if (!fixedLo && !fixedHi) { const p = (hi - lo) * 0.08; lo -= p; hi += p; }
    const L = 52, R = 10, T = 8, B = 20;
    const X = (t) => L + ((t - t0) / (t1 - t0)) * (W - L - R);
    const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
    g.font = "11px Consolas, monospace";
    g.fillStyle = cssVar("--text3"); g.strokeStyle = cssVar("--line"); g.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const v = lo + ((hi - lo) * i) / 4, y = Math.round(Y(v)) + 0.5;
      g.beginPath(); g.moveTo(L, y); g.lineTo(W - R, y); g.stroke();
      g.textAlign = "right"; g.textBaseline = "middle"; g.fillText(String(+v.toPrecision(4)), L - 6, y);
    }
    g.textAlign = "center"; g.textBaseline = "top";
    const nt = Math.max(2, Math.min(6, Math.floor((W - L - R) / 90)));
    for (let i = 0; i <= nt; i++) {
      const t = t0 + ((t1 - t0) * i) / nt;
      const d = new Date(t * 1000);
      g.fillText(`${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`, Math.min(Math.max(X(t), L + 24), W - R - 24), H - B + 5);
    }
    const tEnd = b.mode === "frozen" ? b.stop : Math.min(Date.now() / 1000, t1);
    vis.forEach((s, i) => {
      if (!s.length) return;
      g.strokeStyle = cssVar(SERIES_VARS[i]); g.lineWidth = 2; g.lineJoin = "round";
      g.beginPath();
      s.forEach(([t, v], j) => {
        const x = X(Math.max(t, t0)), y = Y(v);
        if (j === 0) g.moveTo(x, y); else { g.lineTo(x, Y(s[j - 1][1])); g.lineTo(x, y); }
      });
      g.lineTo(X(tEnd), Y(s[s.length - 1][1]));
      g.stroke();
    });
    keys.forEach((k) => {
      const lv = $(`[data-lv="${CSS.escape(k)}"]`, el);
      const s = b.series[k];
      if (lv) lv.textContent = s?.length ? String(+s[s.length - 1][1].toPrecision(6)) : "";
    });
    if (hoverX != null && hoverX >= L && hoverX <= W - R) {
      const t = t0 + ((hoverX - L) / (W - L - R)) * (t1 - t0);
      g.strokeStyle = cssVar("--text2"); g.lineWidth = 1; g.setLineDash([3, 3]);
      g.beginPath(); g.moveTo(hoverX + 0.5, T); g.lineTo(hoverX + 0.5, H - B); g.stroke(); g.setLineDash([]);
      const vals = keys.map((k, i) => {
        const s = b.series[k] || [];
        let v = null; for (const p of s) { if (p[0] <= t) v = p[1]; else break; }
        if (v != null) { g.fillStyle = cssVar(SERIES_VARS[i]); g.beginPath(); g.arc(hoverX, Y(v), 4, 0, 7); g.fill(); g.strokeStyle = cssVar("--surface"); g.lineWidth = 2; g.stroke(); }
        return [k, i, v];
      });
      return { t, vals };
    }
    return null;
  },

  /* ---------------- tasarım: sürükle, boyutlandır, yapış */
  snapEdges(movingIds) {
    const xs = [], ys = [];
    for (const o of this.widgets) {
      if (movingIds.has(o.id)) continue;
      xs.push(o.x, o.x + o.w / 2, o.x + o.w);
      ys.push(o.y, o.y + o.h / 2, o.y + o.h);
    }
    return { xs, ys };
  },

  /** cands: kutunun kenar konumları; hedeflere yakınsa düzeltme döndürür */
  bestSnap(cands, targets) {
    let best = null;
    for (const c of cands) for (const t of targets) {
      const d = t - c;
      if (Math.abs(d) <= SNAP_EL && (best == null || Math.abs(d) < Math.abs(best.d))) best = { d, at: t };
    }
    return best;
  },

  showGuides(gx, gy) {
    $$(".guide", $("#dash")).forEach((g) => g.remove());
    const c = $("#dash");
    if (gx != null) c.insertAdjacentHTML("beforeend", `<div class="guide v" style="left:${gx}px"></div>`);
    if (gy != null) c.insertAdjacentHTML("beforeend", `<div class="guide h" style="top:${gy}px"></div>`);
  },

  startDrag(e, w, handle) {
    const g = this.doc.grid, gs = g.size;
    const ids = handle ? new Set([w.id]) : new Set(this.sel);
    const items = this.widgets.filter((x) => ids.has(x.id));
    const start = new Map(items.map((x) => [x.id, { x: x.x, y: x.y, w: x.w, h: x.h }]));
    const p0 = { x: e.clientX, y: e.clientY };
    const s0 = start.get(w.id);
    const { xs, ys } = g.snapEl ? this.snapEdges(ids) : { xs: [], ys: [] };
    const snapG = (v) => (g.snap ? Math.round(v / gs) * gs : v);
    let moved = false;
    const onMove = (ev) => {
      const dx = ev.clientX - p0.x, dy = ev.clientY - p0.y;
      if (!moved && Math.abs(dx) + Math.abs(dy) < 3) return;
      moved = true;
      let gx = null, gy = null;
      if (!handle) {
        let nx = snapG(s0.x + dx), ny = snapG(s0.y + dy);
        const sx = this.bestSnap([nx, nx + s0.w / 2, nx + s0.w], xs);
        if (sx) { nx += sx.d; gx = sx.at; }
        const sy = this.bestSnap([ny, ny + s0.h / 2, ny + s0.h], ys);
        if (sy) { ny += sy.d; gy = sy.at; }
        let ddx = nx - s0.x, ddy = ny - s0.y;
        for (const it of items) { const s = start.get(it.id); ddx = Math.max(ddx, -s.x); ddy = Math.max(ddy, -s.y); }
        for (const it of items) { const s = start.get(it.id); it.x = Math.round(s.x + ddx); it.y = Math.round(s.y + ddy); this.place(it); }
      } else {
        let { x, y, w: ww, h } = s0;
        if (handle.includes("e")) {
          let r = snapG(s0.x + s0.w + dx);
          const sx = this.bestSnap([r], xs); if (sx) { r += sx.d; gx = sx.at; }
          ww = Math.max(MIN_W, r - s0.x);
        }
        if (handle.includes("s")) {
          let bt = snapG(s0.y + s0.h + dy);
          const sy = this.bestSnap([bt], ys); if (sy) { bt += sy.d; gy = sy.at; }
          h = Math.max(MIN_H, bt - s0.y);
        }
        if (handle === "w") {
          let l = Math.max(0, snapG(s0.x + dx));
          const sx = this.bestSnap([l], xs); if (sx) { l += sx.d; gx = sx.at; }
          l = Math.min(l, s0.x + s0.w - MIN_W); x = l; ww = s0.x + s0.w - l;
        }
        if (handle === "n") {
          let t = Math.max(0, snapG(s0.y + dy));
          const sy = this.bestSnap([t], ys); if (sy) { t += sy.d; gy = sy.at; }
          t = Math.min(t, s0.y + s0.h - MIN_H); y = t; h = s0.y + s0.h - t;
        }
        Object.assign(w, { x: Math.round(x), y: Math.round(y), w: Math.round(ww), h: Math.round(h) });
        this.place(w);
        if (w.type === "chart" || w.type === "value") this.renderWidget(w);
      }
      this.showGuides(gx, gy);
      this.renderTools();
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      this.showGuides(null, null);
      if (moved) { this.save(); this.sizeCanvas(); for (const it of items) this.renderWidget(it); }
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  },

  startMarquee(e) {
    const c = $("#dash");
    const r0 = c.getBoundingClientRect();
    const sx = e.clientX - r0.left, sy = e.clientY - r0.top;
    const add = e.shiftKey || e.ctrlKey;
    const base = add ? new Set(this.sel) : new Set();
    if (!add) { this.sel.clear(); this.renderTools(); }
    const m = document.createElement("div");
    m.className = "marquee";
    c.appendChild(m);
    const onMove = (ev) => {
      const r = c.getBoundingClientRect();
      const x = ev.clientX - r.left, y = ev.clientY - r.top;
      const L = Math.min(sx, x), T = Math.min(sy, y), W = Math.abs(x - sx), H = Math.abs(y - sy);
      Object.assign(m.style, { left: L + "px", top: T + "px", width: W + "px", height: H + "px" });
      this.sel = new Set(base);
      for (const w of this.widgets) if (w.x < L + W && w.x + w.w > L && w.y < T + H && w.y + w.h > T) this.sel.add(w.id);
      this.renderTools();
    };
    const onUp = () => { m.remove(); window.removeEventListener("pointermove", onMove); window.removeEventListener("pointerup", onUp); };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  },

  selected() { return this.widgets.filter((w) => this.sel.has(w.id)); },

  align(a) {
    const s = this.selected();
    if (a === "props") { if (s.length === 1) this.editor(s[0]); return; }
    if (a === "del") {
      if (!s.length || !confirm(`${s.length} eleman silinsin mi?`)) return;
      this.page.widgets = this.widgets.filter((w) => !this.sel.has(w.id));
      s.forEach((w) => delete this.buf[w.id]);
      this.sel.clear();
    } else if (a === "dup") {
      const gs = this.doc.grid.size;
      const copies = s.map((w) => ({ ...structuredClone(w), id: uid(), x: w.x + gs * 2, y: w.y + gs * 2 }));
      this.page.widgets.push(...copies);
      this.sel = new Set(copies.map((w) => w.id));
    } else if (a === "front" || a === "back") {
      const rest = this.widgets.filter((w) => !this.sel.has(w.id));
      this.page.widgets = a === "front" ? [...rest, ...s] : [...s, ...rest];
    } else {
      if (s.length < 2) return;
      const minX = Math.min(...s.map((w) => w.x)), maxR = Math.max(...s.map((w) => w.x + w.w));
      const minY = Math.min(...s.map((w) => w.y)), maxB = Math.max(...s.map((w) => w.y + w.h));
      const ref = s[0];
      switch (a) {
        case "left": s.forEach((w) => { w.x = minX; }); break;
        case "right": s.forEach((w) => { w.x = maxR - w.w; }); break;
        case "hcenter": { const c = (minX + maxR) / 2; s.forEach((w) => { w.x = Math.round(c - w.w / 2); }); break; }
        case "top": s.forEach((w) => { w.y = minY; }); break;
        case "bottom": s.forEach((w) => { w.y = maxB - w.h; }); break;
        case "vcenter": { const c = (minY + maxB) / 2; s.forEach((w) => { w.y = Math.round(c - w.h / 2); }); break; }
        case "hdist": {
          const o = [...s].sort((p, q) => p.x - q.x);
          const gap = (maxR - minX - o.reduce((t, w) => t + w.w, 0)) / (o.length - 1);
          let x = minX; o.forEach((w) => { w.x = Math.round(x); x += w.w + gap; }); break;
        }
        case "vdist": {
          const o = [...s].sort((p, q) => p.y - q.y);
          const gap = (maxB - minY - o.reduce((t, w) => t + w.h, 0)) / (o.length - 1);
          let y = minY; o.forEach((w) => { w.y = Math.round(y); y += w.h + gap; }); break;
        }
        case "samew": s.forEach((w) => { w.w = ref.w; }); break;
        case "sameh": s.forEach((w) => { w.h = ref.h; }); break;
      }
    }
    this.save();
    this.render();
  },

  nudge(dx, dy) {
    for (const w of this.selected()) { w.x = Math.max(0, w.x + dx); w.y = Math.max(0, w.y + dy); this.place(w); }
    this.renderTools();
    this.save();
  },

  /* ---------------- sayfalar */
  pageAction(act, id) {
    if (act === "add") {
      this.askName("Yeni sayfa", `Sayfa ${this.doc.pages.length + 1}`, (name) => {
        const p = { id: uid(), name, widgets: [] };
        this.doc.pages.push(p);
        this.doc.active = p.id;
        this.sel.clear(); this.save(); this.render();
      });
    } else if (act === "ren") {
      const p = this.doc.pages.find((x) => x.id === (id || this.doc.active));
      this.askName("Sayfayı yeniden adlandır", p.name, (name) => { p.name = name; this.save(); this.renderTabs(); });
    } else if (act === "del") {
      const p = this.page;
      if (this.doc.pages.length < 2 || !confirm(`"${p.name}" sayfası ve ${p.widgets.length} elemanı silinsin mi?`)) return;
      this.doc.pages = this.doc.pages.filter((x) => x !== p);
      this.doc.active = this.doc.pages[0].id;
      this.sel.clear(); this.save(); this.render();
    }
  },

  askName(title, val, cb) {
    Modal.open({
      title, body: `<div class="grid g3"><label class="span4">Sayfa adı<input name="pname" required maxlength="40" value="${esc(val)}"></label></div>`,
      onOpen: (f) => { f.elements.pname.focus(); f.elements.pname.select(); },
      onSubmit: (f) => { if (!f.reportValidity()) return false; cb(f.elements.pname.value.trim()); },
    });
  },

  /* ---------------- editör */
  freeSpot(w, h) {
    const gs = this.doc.grid.size;
    const maxB = Math.max(0, ...this.widgets.map((x) => x.y + x.h));
    return { x: gs * 2, y: Math.ceil((maxB + gs * 2) / gs) * gs, w, h };
  },

  editor(w = null, type = null) {
    const isNew = !w;
    if (isNew) {
      const t = W_TYPES[type || "value"];
      w = { id: uid(), type: type || "value", ...this.freeSpot(t.w, t.h) };
    } else w = structuredClone(w);
    const known = [...Points.map.values()].sort((a, b) => a.ca - b.ca || a.ioa - b.ioa);
    const dl = `<datalist id="dl-points">${known.map((p) => `<option value="${p.key}">${esc(pointLabel(p.key))} · ${p.type}</option>`).join("")}</datalist>`;
    const keyField = `<label class="span2">Nokta (CA:IOA)<input name="key" list="dl-points" required value="${esc(w.key || "")}" placeholder="ör. 1:100 ya da 1:10.1.1"><small>Statik sayfasındaki noktalardan seçin</small></label>`;
    const pos = `<div class="grid g4" style="margin-top:12px"><label>X<input name="px" type="number" min="0" value="${w.x}"></label><label>Y<input name="py" type="number" min="0" value="${w.y}"></label>` +
      `<label>Genişlik<input name="pw" type="number" min="${MIN_W}" value="${w.w}"></label><label>Yükseklik<input name="ph" type="number" min="${MIN_H}" value="${w.h}"></label></div>`;
    let v = "";
    const t = w.type;
    if (t === "lamp") v = keyField + `<label>Yanık renk<select name="color">${Object.keys(LAMP_COLORS).map((c) => `<option${w.color === c ? " selected" : ""}>${c}</option>`).join("")}</select></label>` +
      `<label>ON yazısı<input name="on_text" value="${esc(w.on_text || "")}" placeholder="ON"></label><label>OFF yazısı<input name="off_text" value="${esc(w.off_text || "")}" placeholder="OFF"></label>` +
      `<label class="chk" style="align-self:end"><input type="checkbox" name="invert"${w.invert ? " checked" : ""}> Ters mantık</label>`;
    else if (t === "value") v = keyField + `<label>Birim<input name="unit" value="${esc(w.unit || "")}" placeholder="kV"></label>` +
      `<label>Ondalık<input name="decimals" type="number" min="0" max="6" value="${w.decimals ?? ""}" placeholder="otomatik"></label>` +
      `<label>Çarpan<input name="scale" type="number" step="any" value="${w.scale ?? 1}"></label>`;
    else if (t === "gauge") v = keyField + `<label>Birim<input name="unit" value="${esc(w.unit || "")}"></label>` +
      `<label>Min<input name="min" type="number" step="any" value="${w.min ?? 0}"></label><label>Maks<input name="max" type="number" step="any" value="${w.max ?? 100}"></label>` +
      `<label>Ondalık<input name="decimals" type="number" min="0" max="6" value="${w.decimals ?? 1}"></label>`;
    else if (t === "chart") {
      const sel = new Set(w.keys || []);
      const list = [...new Set([...known.map((p) => p.key), ...sel])];
      v = `<div class="span4"><div class="lbl">Seriler (en fazla 8)</div><div class="serieslist">${list.length ? list.map((k) =>
        `<label class="chk"><input type="checkbox" name="keys" value="${k}"${sel.has(k) ? " checked" : ""}> ${esc(k.split(":")[0])}:${esc(IOA.fmt(Number(k.split(":")[1])))} — ${esc(pointLabel(k))}</label>`).join("") : '<span class="muted">Önce noktaların gelmesi gerekir (GI).</span>'}</div></div>` +
        `<label>Canlı pencere (s)<input name="window" type="number" min="5" value="${w.window ?? 60}"></label>` +
        `<label>Kayıt süresi (s)<input name="duration" type="number" min="1" value="${w.duration ?? 300}"><small>● Kayıt bu süre boyunca kaydeder</small></label>` +
        `<label>Y min<input name="ymin" type="number" step="any" value="${w.ymin ?? ""}" placeholder="otomatik"></label><label>Y maks<input name="ymax" type="number" step="any" value="${w.ymax ?? ""}" placeholder="otomatik"></label>`;
    } else if (t === "button") {
      v = Commands.buttons.length
        ? `<label class="span2">Komut butonu<select name="bid">${Commands.buttons.map((b) => `<option value="${b.id}"${w.bid === b.id ? " selected" : ""}>${esc(b.label)} — ${esc(buttonSummary(b))}</option>`).join("")}</select>` +
          `<small>Yalnızca Komut gönder sayfasında tanımlı butonlar eklenebilir</small></label>`
        : `<p class="note span4">Henüz buton tanımlı değil. Önce <a href="#komut">Komut gönder</a> sayfasında buton oluşturun.</p>`;
    } else v = `<p class="note span4">Başlık elemanı grupları ayırmak içindir; genişliği kenarından sürükleyerek ayarlanır.</p>`;
    Modal.open({
      title: `${isNew ? "Ekle" : "Düzenle"}: ${W_TYPES[t].name}`,
      body: `${dl}<div class="grid g3"><label class="span4">Başlık<input name="title" value="${esc(w.title || "")}" placeholder="${t === "title" ? "ör. Fider 1" : "boş = nokta adı"}"></label></div>` +
        `<div class="grid g3" style="margin-top:10px">${v}</div>${pos}`,
      onSubmit: (form) => {
        if (!form.reportValidity()) return false;
        const e = form.elements;
        const nw = { id: w.id, type: t, title: e.title.value.trim(), x: Number(e.px.value), y: Number(e.py.value),
          w: Math.max(MIN_W, Number(e.pw.value)), h: Math.max(MIN_H, Number(e.ph.value)) };
        if (e.key) {
          const raw = e.key.value.trim();
          const m = raw.match(/^(\d+):(.+)$/);
          if (!m) throw new Error("Nokta CA:IOA biçiminde olmalı, ör. 1:100 ya da 1:10.1.1");
          nw.key = `${Number(m[1])}:${IOA.parse(m[2])}`;
        }
        for (const n of ["color", "on_text", "off_text", "unit", "decimals", "scale", "min", "max", "window", "duration", "ymin", "ymax", "bid"]) if (e[n]) nw[n] = e[n].value;
        if (e.invert) nw.invert = e.invert.checked;
        if (t === "chart") {
          nw.keys = $$("input[name=keys]:checked", form).map((x) => x.value);
          if (!nw.keys.length) throw new Error("En az bir seri seçin");
          if (nw.keys.length > 8) throw new Error("En fazla 8 seri seçilebilir");
        }
        if (t === "button" && !nw.bid) throw new Error("Önce Komut gönder sayfasında buton tanımlayın");
        const i = this.widgets.findIndex((x) => x.id === nw.id);
        if (i >= 0) this.widgets[i] = nw; else this.widgets.push(nw);
        this.sel = new Set([nw.id]);
        this.save(); this.render();
      },
    });
  },

  addMenu() {
    Modal.open({
      title: "Eleman ekle",
      body: `<div class="typepick">${Object.entries(W_TYPES).map(([k, t]) => `<button type="button" data-wt="${k}"><span class="ti">${t.icon}</span><b>${t.name}</b><small>${t.hint}</small></button>`).join("")}</div>`,
      buttons: [],
      onOpen: (form) => $$("[data-wt]", form).forEach((b) => b.addEventListener("click", () => { $("#modal").close(); this.editor(null, b.dataset.wt); })),
    });
  },

  quickAdd(p) {
    const b = baseT(p.type_id);
    const type = b === 1 || b === 3 ? "lamp" : "value";
    const t = W_TYPES[type];
    this.widgets.push({ id: uid(), type, key: p.key, title: "", ...this.freeSpot(t.w, t.h) });
    this.save();
    if (App.current === "dashboard") this.render();
    toast(`${pointLabel(p.key)} "${this.page.name}" sayfasına eklendi`, "ok");
  },
};

App.register("dashboard", {
  async init() {
    await Dashboard.load();
    $("#db-align").innerHTML = Object.entries(ALIGN_ICONS).map(([k, [t, svg]]) =>
      `<button type="button" data-al="${k}" title="${t}"><svg viewBox="0 0 18 18">${svg}</svg></button>`).join("");
    const D = Dashboard, c = $("#dash");
    $("#db-edit").addEventListener("click", () => { D.editing = !D.editing; if (!D.editing) D.sel.clear(); D.render(); });
    $("#db-add").addEventListener("click", () => D.addMenu());
    const gridOpt = (k, v) => { D.doc.grid[k] = v; D.save(); D.render(); };
    $("#db-grid").addEventListener("change", (e) => gridOpt("show", e.target.checked));
    $("#db-snap").addEventListener("change", (e) => gridOpt("snap", e.target.checked));
    $("#db-snapel").addEventListener("change", (e) => gridOpt("snapEl", e.target.checked));
    $("#db-gs").addEventListener("change", (e) => gridOpt("size", Number(e.target.value)));
    $("#db-tools").addEventListener("click", (e) => { const a = e.target.closest("[data-al]")?.dataset.al; if (a) D.align(a); });
    $("#db-tabs").addEventListener("click", (e) => {
      const act = e.target.closest("[data-pgact]")?.dataset.pgact;
      if (act) { e.stopPropagation(); D.pageAction(act); return; }
      const pg = e.target.closest("[data-pg]")?.dataset.pg;
      if (pg && pg !== D.doc.active) { D.doc.active = pg; D.sel.clear(); D.save(); D.render(); }
    });
    $("#db-tabs").addEventListener("dblclick", (e) => { const pg = e.target.closest("[data-pg]")?.dataset.pg; if (pg) D.pageAction("ren", pg); });

    c.addEventListener("pointerdown", (e) => {
      if (!D.editing || e.button !== 0) return;
      const el = e.target.closest(".wdg");
      if (!el) { D.startMarquee(e); return; }
      e.preventDefault();
      const w = D.widgets.find((x) => x.id === el.dataset.wid);
      const handle = e.target.closest(".rh")?.dataset.h;
      if (e.shiftKey || e.ctrlKey) {
        if (D.sel.has(w.id)) D.sel.delete(w.id); else D.sel.add(w.id);
        D.renderTools();
        if (!D.sel.has(w.id)) return;
      } else if (!D.sel.has(w.id)) { D.sel = new Set([w.id]); D.renderTools(); }
      D.startDrag(e, w, handle);
    });
    c.addEventListener("dblclick", (e) => {
      if (!D.editing) return;
      const el = e.target.closest(".wdg");
      if (el) D.editor(D.widgets.find((x) => x.id === el.dataset.wid));
    });
    c.addEventListener("click", (e) => {
      if (D.editing) return;
      const el = e.target.closest("[data-wid]");
      if (!el) return;
      const w = D.widgets.find((x) => x.id === el.dataset.wid);
      const cmd = e.target.closest("[data-c]")?.dataset.c;
      if (cmd) return D.chartCmd(w, cmd);
      const bid = e.target.closest("[data-bid]")?.dataset.bid;
      if (bid) { const b = Commands.buttons.find((x) => x.id === bid); if (b) Commands.send(b); }
    });
    document.addEventListener("keydown", (e) => {
      if (App.current !== "dashboard" || !D.editing || $("#modal").open) return;
      if (e.target.matches("input, select, textarea")) return;
      const step = e.shiftKey ? D.doc.grid.size : 1;
      const k = e.key;
      if (k.startsWith("Arrow") && D.sel.size) {
        e.preventDefault();
        D.nudge(k === "ArrowLeft" ? -step : k === "ArrowRight" ? step : 0, k === "ArrowUp" ? -step : k === "ArrowDown" ? step : 0);
      } else if ((k === "Delete" || k === "Backspace") && D.sel.size) { e.preventDefault(); D.align("del"); }
      else if (k.toLowerCase() === "d" && (e.ctrlKey || e.metaKey) && D.sel.size) { e.preventDefault(); D.align("dup"); }
      else if (k.toLowerCase() === "a" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); D.sel = new Set(D.widgets.map((w) => w.id)); D.renderTools(); }
      else if (k === "Escape") { D.sel.clear(); D.renderTools(); }
    });

    // grafik üstünde artı imleç + ipucu
    const tip = document.createElement("div");
    tip.className = "ctip hidden";
    document.body.appendChild(tip);
    c.addEventListener("mousemove", (e) => {
      const cv = !D.editing && e.target.closest("canvas");
      if (!cv) { tip.classList.add("hidden"); return; }
      const w = D.widgets.find((x) => x.id === cv.closest("[data-wid]").dataset.wid);
      const r = cv.getBoundingClientRect();
      const h = D.drawChart(w, e.clientX - r.left);
      if (!h) { tip.classList.add("hidden"); return; }
      tip.innerHTML = `<div class="muted">${fmtDateTime(h.t)}</div>` + h.vals.map(([k, i, v]) =>
        `<div><i style="background:var(${SERIES_VARS[i]})"></i>${esc(pointLabel(k))}<b>${v == null ? "—" : +v.toPrecision(6)}</b></div>`).join("");
      tip.classList.remove("hidden");
      tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
      tip.style.top = (e.clientY + 14) + "px";
    });
    c.addEventListener("mouseleave", () => tip.classList.add("hidden"));
    App.on("points", (pts) => D.pushPoints(pts));
    App.on("points_cleared", () => { if (App.current === "dashboard") D.render(); });
    App.on("buttons", () => { if (App.current === "dashboard") D.render(); });
    App.on("theme", () => { if (App.current === "dashboard") D.render(); });
    App.on("names", () => { if (App.current === "dashboard") D.render(); });
    App.on("ioa_format", () => { if (App.current === "dashboard") D.render(); });
    window.addEventListener("resize", debounce(() => { if (App.current === "dashboard") { D.sizeCanvas(); D.tick(); } }, 150));
    setInterval(() => D.tick(), 500);
  },
  show() { Dashboard.render(); },
});
