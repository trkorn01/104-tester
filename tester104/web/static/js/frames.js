"use strict";
/* Çerçeve kaydı: her bilgi nesnesi bir satır, sütunlu tablo. */

const Frames = {
  all: [],
  MAX: 20000,
  DOM_MAX: 3000,
  paused: false,
  seq: 0,
  byId: new Map(),

  matches(ev) {
    const src = $("#fr-source").value, dir = $("#fr-dir").value;
    if (src && !ev.source.startsWith(src)) return false;
    if (ev.kind === "log") {
      if (!$("#fr-log").checked || dir) return false;
    } else {
      if (dir && ev.dir !== dir) return false;
      if (ev.frame === "I" && !$("#fr-i").checked) return false;
      if (ev.frame === "S" && !$("#fr-s").checked) return false;
      if (ev.frame === "U" && !$("#fr-u").checked) return false;
    }
    const q = $("#fr-search").value.trim().toLowerCase();
    if (q) {
      const names = ev.kind === "frame" ? (ev.objs || []).map((o) => App.pointName(ev.ca, o.ioa)).join(" ") : "";
      const hay = ev.kind === "frame" ? `${ev.apci} ${ev.asdu} ${ev.type_desc} ${ev.hex} ${ev.error ?? ""} ${names}` : `${ev.source} ${ev.msg}`;
      if (!hay.toLowerCase().includes(q)) return false;
    }
    return true;
  },

  rowsHtml(ev) {
    const t = fmtTime(ev.ts);
    if (ev.kind === "log") {
      return `<tr class="log ${ev.level}" data-id="${ev.id}"><td class="num">${ev.n}</td><td class="mono">${t}</td><td>${esc(ev.source)}</td>` +
        `<td></td><td><span class="tag ${ev.level === "error" ? "bad" : ev.level === "warn" ? "warn" : "info"}">OLAY</span></td>` +
        `<td colspan="10" class="wrap">${esc(ev.msg)}</td><td class="hx"></td></tr>`;
    }
    const arrow = ev.dir === "tx" ? "→" : "←";
    const cls = `f${ev.frame}${ev.negative ? " neg" : ""}${ev.error ? " errrow" : ""}`;
    const head = (sub) =>
      `<td class="num fh">${sub ? "" : ev.n}</td><td class="mono fh">${sub ? "" : t}</td><td class="fh">${sub ? "" : esc(ev.source)}</td>` +
      `<td class="d ${ev.dir} fh">${sub ? "" : arrow}</td><td class="fh">${sub ? "" : ev.frame}</td><td class="mono ap fh">${sub ? "" : esc(ev.apci)}</td>`;
    const hx = `<td class="hx" title="${esc(ev.hex)}">${esc(ev.hex)}</td>`;
    if (!ev.type) {
      const err = ev.error ? `<span class="tag bad">⚠ ${esc(ev.error)}</span>` : "";
      return `<tr class="${cls} grpend" data-id="${ev.id}">${head(false)}<td colspan="9">${err}</td>${hx}</tr>`;
    }
    const objs = ev.objs?.length ? ev.objs : [null];
    const cot = `${esc(ev.cot)}${ev.cot_code != null ? ` <small>(${ev.cot_code})</small>` : ""}` +
      `${ev.negative ? ' <span class="tag bad">NEG</span>' : ""}${ev.test ? ' <span class="tag warn">TEST</span>' : ""}`;
    return objs.map((o, i) => {
      const last = i === objs.length - 1;
      const sub = i > 0;
      const err = !sub && ev.error ? ` <span class="tag bad" title="${esc(ev.error)}">⚠</span>` : "";
      return `<tr class="${cls}${sub ? " sub" : ""}${last ? " grpend" : ""}" data-id="${ev.id}">${head(sub)}` +
        `<td class="tp">${sub ? "" : esc(ev.type)}${err}</td><td>${sub ? "" : esc(ev.type_desc)}</td><td>${sub ? "" : cot}</td>` +
        `<td class="num">${sub ? "" : ev.ca}</td><td class="num" title="${o ? IOA.alt(o.ioa) : ""}">${o ? IOA.fmt(o.ioa) : ""}</td>` +
        `<td>${o ? esc(App.pointName(ev.ca, o.ioa)) : ""}</td><td class="val">${o ? esc(o.value) : ""}</td>` +
        `<td class="qflag">${o ? esc(o.q) : ""}</td><td class="mono">${o ? esc(o.time) : ""}</td>${sub ? '<td class="hx"></td>' : hx}</tr>`;
    }).join("");
  },

  add(events) {
    for (const ev of events) {
      ev.n = ++this.seq;
      this.all.push(ev);
      this.byId.set(ev.id, ev);
    }
    if (this.all.length > this.MAX) {
      for (const ev of this.all.splice(0, this.all.length - this.MAX)) this.byId.delete(ev.id);
    }
    $("#fr-count").textContent = this.all.length;
    if (!this.paused && App.current === "kayit") this.append(events);
    else this.dirty = true;
  },

  append(events) {
    const wrap = $("#fr-wrap"), tb = $("#fr-table tbody");
    const atBottom = wrap.scrollHeight - wrap.scrollTop - wrap.clientHeight < 60;
    const html = events.filter((e) => this.matches(e)).map((e) => this.rowsHtml(e)).join("");
    if (!html) return;
    tb.insertAdjacentHTML("beforeend", html);
    let extra = tb.rows.length - this.DOM_MAX;
    while (extra-- > 0) tb.deleteRow(0);
    if (atBottom) wrap.scrollTop = wrap.scrollHeight;
  },

  render() {
    this.dirty = false;
    const tb = $("#fr-table tbody");
    const out = [];
    let rows = 0;
    for (let i = this.all.length - 1; i >= 0 && rows < this.DOM_MAX; i--) {
      const ev = this.all[i];
      if (!this.matches(ev)) continue;
      out.push(ev);
      rows += ev.objs?.length || 1;
    }
    tb.innerHTML = out.reverse().map((e) => this.rowsHtml(e)).join("");
    const wrap = $("#fr-wrap");
    wrap.scrollTop = wrap.scrollHeight;
  },

  detail(id) {
    const ev = this.byId.get(id);
    const box = $("#fr-detail");
    $$("#fr-table tr.sel").forEach((r) => r.classList.remove("sel"));
    if (!ev) { box.classList.add("hidden"); return; }
    $$(`#fr-table tr[data-id="${id}"]`).forEach((r) => r.classList.add("sel"));
    const kv = (k, v) => (v === "" || v == null ? "" : `<span>${k}</span><div>${v}</div>`);
    if (ev.kind === "log") {
      box.innerHTML = `<button class="icon x" data-close>✕</button><h3>Olay #${ev.n}</h3><div class="kv">${kv("Zaman", fmtDateTime(ev.ts))}${kv("Kaynak", esc(ev.source))}${kv("Seviye", ev.level)}${kv("Mesaj", esc(ev.msg))}</div>`;
    } else {
      const bytes = ev.hex.split(" ");
      const lines = [];
      for (let i = 0; i < bytes.length; i += 16) lines.push(`${pad(i.toString(16).toUpperCase(), 4)}  ${bytes.slice(i, i + 16).join(" ")}`);
      box.innerHTML = `<button class="icon x" data-close>✕</button><h3>Çerçeve #${ev.n} — ${ev.dir === "tx" ? "giden" : "gelen"} ${ev.frame}</h3>` +
        `<div class="kv">${kv("Zaman", fmtDateTime(ev.ts))}${kv("Kaynak", esc(ev.source))}${kv("APCI", esc(ev.apci))}` +
        kv("Tip", ev.type ? `${esc(ev.type)} (${ev.type_id}) — ${esc(ev.type_desc)}` : "") +
        kv("COT", ev.type ? `${esc(ev.cot)} (${ev.cot_code})${ev.negative ? " · olumsuz (P/N=1)" : ""}${ev.test ? " · test (T=1)" : ""}` : "") +
        kv("CA / OA", ev.type ? `${ev.ca} / ${ev.oa}` : "") + kv("SQ", ev.type ? (ev.sq ? "1 (ardışık IOA)" : "0") : "") +
        kv("Nesne sayısı", ev.objs?.length || "") + kv("ASDU", esc(ev.asdu)) +
        kv("Hata", ev.error ? `<span class="tag bad">${esc(ev.error)}</span>` : "") +
        `<span>Uzunluk</span><div>${bytes.length} bayt</div></div><pre>${lines.join("\n")}</pre>`;
    }
    box.classList.remove("hidden");
  },

  exportCsv() {
    const rows = [["no", "zaman", "kaynak", "yon", "cerceve", "apci", "tip", "aciklama", "cot", "ca", "ioa", "ioa_xyz", "nokta_adi", "deger", "kalite", "zaman_etiketi", "hata", "hex"]];
    for (const ev of this.all.filter((e) => this.matches(e))) {
      const base = [ev.n, fmtDateTime(ev.ts), ev.source];
      if (ev.kind === "log") { rows.push([...base, "", "OLAY", ev.level, "", ev.msg]); continue; }
      const objs = ev.objs?.length ? ev.objs : [null];
      for (const o of objs) {
        rows.push([...base, ev.dir, ev.frame, ev.apci, ev.type, ev.type_desc, ev.cot, ev.ca ?? "", o?.ioa ?? "", o ? IOA.dotted(o.ioa) : "",
          o ? App.pointName(ev.ca, o.ioa) : "", o?.value ?? "", o?.q ?? "", o?.time ?? "", ev.error ?? "", ev.hex]);
      }
    }
    csvDownload("104-cerceveler", rows);
  },
};

App.register("kayit", {
  init() {
    ["#fr-source", "#fr-dir", "#fr-i", "#fr-s", "#fr-u", "#fr-log"].forEach((s) => $(s).addEventListener("change", () => Frames.render()));
    $("#fr-search").addEventListener("input", debounce(() => Frames.render(), 200));
    $("#fr-hex").addEventListener("change", (e) => $("#fr-table").classList.toggle("showhex", e.target.checked));
    $("#fr-pause").addEventListener("click", (e) => {
      Frames.paused = !Frames.paused;
      e.target.classList.toggle("active", Frames.paused);
      e.target.textContent = Frames.paused ? "Devam et" : "Duraklat";
      if (!Frames.paused) Frames.render();
    });
    $("#fr-clear").addEventListener("click", () => api("POST", "/api/log/clear"));
    $("#fr-export").addEventListener("click", () => Frames.exportCsv());
    $("#fr-table tbody").addEventListener("click", (e) => {
      const tr = e.target.closest("tr[data-id]");
      if (tr) Frames.detail(Number(tr.dataset.id));
    });
    $("#fr-detail").addEventListener("click", (e) => { if (e.target.hasAttribute("data-close")) Frames.detail(-1); });
    App.on("history", (evs) => { Frames.all = []; Frames.byId.clear(); Frames.seq = 0; Frames.add(evs); Frames.render(); });
    App.on("frames", (evs) => Frames.add(evs));
    App.on("log_cleared", () => { Frames.all = []; Frames.byId.clear(); Frames.seq = 0; $("#fr-count").textContent = 0; Frames.render(); $("#fr-detail").classList.add("hidden"); });
    App.on("ioa_format", () => { if (App.current === "kayit") Frames.render(); else Frames.dirty = true; });
    App.on("names", () => { if (App.current === "kayit") Frames.render(); else Frames.dirty = true; });
  },
  show() { if (Frames.dirty || !$("#fr-table tbody").rows.length) Frames.render(); },
});
