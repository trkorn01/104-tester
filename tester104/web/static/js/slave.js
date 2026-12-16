"use strict";
/* Slave (RTU simülatörü) sayfası. */

const QFLAGS = {
  sp: [["IV", 0x80], ["NT", 0x40], ["SB", 0x20], ["BL", 0x10]],
  qds: [["IV", 0x80], ["NT", 0x40], ["SB", 0x20], ["BL", 0x10], ["OV", 0x01]],
  bcr: [["IV", 0x80], ["CA", 0x40], ["CY", 0x20]],
};
const SIM_NAMES = { none: "Yok", random: "Rastgele", ramp: "Rampa", toggle: "Aç/kapa" };
const TX_NAMES = { spontaneous: "Spontan", cyclic: "Döngüsel", background: "Arka plan", gi_only: "Sadece GI" };
const qflagsFor = (t) => {
  const b = baseT(t);
  if (b === 1 || b === 3) return QFLAGS.sp;
  if (b === 15) return QFLAGS.bcr;
  if (b === 21) return [];
  return QFLAGS.qds;
};

const Slave = {
  points: new Map(),

  valueEditor(p) {
    const b = baseT(p.type_id);
    if (b === 1) return `<select class="val" data-f="value"><option value="0"${!p.value ? " selected" : ""}>OFF</option><option value="1"${p.value ? " selected" : ""}>ON</option></select>`;
    if (b === 3) return `<select class="val" data-f="value">${["0 ARA", "1 OFF", "2 ON", "3 HATALI"].map((n, i) => `<option value="${i}"${p.value === i ? " selected" : ""}>${n}</option>`).join("")}</select>`;
    const v = typeof p.value === "number" && !Number.isInteger(p.value) ? +p.value.toPrecision(7) : p.value;
    return `<input class="val" data-f="value" value="${esc(v)}">`;
  },

  rowHtml(p) {
    const qs = qflagsFor(p.type_id).map(([n, bit]) => `<button type="button" data-bit="${bit}" class="${p.quality & bit ? "on" : ""}" title="${n} bitini değiştir">${n}</button>`).join("");
    const binary = [1, 3].includes(baseT(p.type_id));
    const sims = App.meta.sim_modes.map((m) => `<option value="${m}"${p.sim === m ? " selected" : ""}>${SIM_NAMES[m] || m}</option>`).join("");
    const txs = App.meta.tx_modes.map((m) => `<option value="${m}"${p.tx === m ? " selected" : ""}>${TX_NAMES[m] || m}</option>`).join("");
    const periodic = p.tx === "cyclic" || p.tx === "background";
    return `<td class="num" title="${IOA.alt(p.ioa)}">${IOA.fmt(p.ioa)}</td><td><input data-f="name" value="${esc(p.name)}"></td><td class="mono" title="${esc(App.typeDesc(p.type_id))}">${p.type}</td>` +
      `<td>${this.valueEditor(p)}</td><td><span class="q">${qs}</span></td>` +
      `<td><span class="sim"><select data-f="sim">${sims}</select>` +
      (p.sim !== "none" ? `<input data-f="sim_period" type="number" step="0.1" min="0.1" value="${p.sim_period}" title="Simülasyon periyodu (s)">` +
        (binary ? "" : `<input data-f="sim_min" type="number" step="any" value="${p.sim_min}" title="Min"><input data-f="sim_max" type="number" step="any" value="${p.sim_max}" title="Maks">`) : "") +
      `</span></td><td><span class="txc"><select data-f="tx">${txs}</select>` +
      (periodic ? `<input data-f="tx_period" type="number" step="0.5" min="0.5" value="${p.tx_period}" title="İletim periyodu (s)">` : "") +
      (p.tx === "spontaneous" && !binary ? `<input data-f="deadband" type="number" step="any" min="0" value="${p.deadband}" title="Ölü bant: son gönderilen değerden bu kadar değişmezse gönderilmez">` : "") +
      `</span></td><td><input type="checkbox" data-f="in_gi"${p.in_gi ? " checked" : ""} title="Genel sorguya dahil"></td>` +
      `<td class="num">${p.tx_count}</td>` +
      `<td><button type="button" class="small" data-send title="Şimdi spontan (COT 3) gönder">▶</button> <button type="button" class="small danger" data-del title="Sil">✕</button></td>`;
  },

  render() {
    const pts = [...this.points.values()].sort((a, b) => a.ioa - b.ioa);
    $("#s-points tbody").innerHTML = pts.map((p) => `<tr data-ioa="${p.ioa}">${this.rowHtml(p)}</tr>`).join("");
    $("#s-points-count").textContent = pts.length;
  },

  updatePoint(p) {
    const old = this.points.get(p.ioa);
    this.points.set(p.ioa, p);
    const tr = $(`#s-points tr[data-ioa="${p.ioa}"]`);
    if (!tr) return this.render();
    if (old && (old.tx !== p.tx || old.sim !== p.sim)) { tr.innerHTML = this.rowHtml(p); return; }
    const valEl = $("[data-f=value]", tr);
    if (document.activeElement !== valEl) valEl.outerHTML = this.valueEditor(p);
    $$(".q button", tr).forEach((b) => b.classList.toggle("on", !!(p.quality & Number(b.dataset.bit))));
    tr.cells[8].textContent = p.tx_count;
  },

  renderControls(controls) {
    $("#s-controls tbody").innerHTML = controls.map((c) =>
      `<tr data-ioa="${c.ioa}"><td class="num" title="${IOA.alt(c.ioa)}">${IOA.fmt(c.ioa)}</td><td>${esc(c.name)}</td><td class="mono">${c.type}</td>` +
      `<td class="num">${c.feedback_ioa == null ? "—" : IOA.fmt(c.feedback_ioa)}</td><td>${c.sbo_required ? "evet" : "hayır"}</td>` +
      `<td class="val">${esc(c.last_value ?? "—")}</td><td>${c.selected ? '<span class="tag warn">SEÇİLİ</span>' : ""}</td>` +
      `<td><button type="button" class="small danger" data-del title="Sil">✕</button></td></tr>`).join("");
    $("#s-controls-count").textContent = controls.length;
  },

  renderState(s, full = false) {
    $("#s-btn-start").disabled = s.state === "listening";
    $("#s-btn-stop").disabled = s.state !== "listening";
    $$("#s-start input").forEach((i) => { i.disabled = s.state === "listening"; });
    $("#s-connections").innerHTML = s.connections.length ? s.connections.map((c) =>
      `<div class="conn-row"><span class="peer">${c.peer}</span><span class="pill ${c.started ? "ok" : "warn"}">${c.started ? "STARTDT" : "STOPDT"}</span>` +
      `<span>V(S) <b>${c.vs}</b></span><span>V(R) <b>${c.vr}</b></span><span>Bekleyen <b>${c.outstanding}</b></span><span>Kuyruk <b>${c.queued}</b></span>` +
      `<span>TX I/S/U <b>${c.tx_i}/${c.tx_s}/${c.tx_u}</b></span><span>RX I/S/U <b>${c.rx_i}/${c.rx_s}/${c.rx_u}</b></span></div>`).join("")
      : `<p class="muted">${s.state === "listening" ? `:${s.config.port} dinleniyor, bağlantı bekleniyor.` : "Slave kapalı."}</p>`;
    if (full) {
      this.points = new Map(s.points.map((p) => [p.ioa, p]));
      this.render();
      this.renderControls(s.controls);
    }
  },
};

function formValues(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") out[el.name] = el.checked;
    else if (el.type === "number") out[el.name] = el.value === "" ? null : Number(el.value);
    else out[el.name] = el.value;
  }
  return out;
}

App.register("slave", {
  init() {
    const opts = (cat, f = () => true) => App.meta.types.filter((t) => t.category === cat && f(t))
      .map((t) => `<option value="${t.id}">${t.name} (${t.id}) — ${esc(t.desc)}</option>`).join("");
    $("#s-point-type").innerHTML = opts("monitor");
    $("#s-point-type").value = "13";
    $("#s-control-type").innerHTML = opts("command", (t) => !t.time);
    $("#s-sim-sel").innerHTML = App.meta.sim_modes.map((m) => `<option value="${m}">Sim: ${SIM_NAMES[m]}</option>`).join("");
    $("#s-tx-sel").innerHTML = App.meta.tx_modes.map((m) => `<option value="${m}">İletim: ${TX_NAMES[m]}</option>`).join("");
    const saved = JSON.parse(localStorage.getItem("s-start") || "null");
    if (saved) for (const el of $("#s-start").elements) if (el.name && el.name in saved) { if (el.type === "checkbox") el.checked = saved[el.name]; else el.value = saved[el.name]; }

    $("#s-start").addEventListener("submit", async (e) => {
      e.preventDefault();
      const d = formValues(e.target);
      localStorage.setItem("s-start", JSON.stringify(d));
      const params = {};
      for (const k of ["k", "w", "t0", "t1", "t2", "t3"]) { params[k] = d[k]; delete d[k]; }
      d.params = params;
      try { await api("POST", "/api/slave/start", d); toast("Slave başladı", "ok"); } catch { /* toast */ }
      App.refresh();
    });
    $("#s-btn-stop").addEventListener("click", async () => { await api("POST", "/api/slave/stop"); App.refresh(); });
    $("#s-btn-demo").addEventListener("click", async () => {
      if (!confirm("Tüm slave noktaları silinip demo noktaları yüklensin mi?")) return;
      const s = await api("POST", "/api/slave/demo");
      Slave.renderState(s, true);
    });
    $("#s-btn-save").addEventListener("click", async () => { await api("POST", "/api/slave/save"); toast("Slave nokta listesi kaydedildi; uygulama açılışında yüklenir", "ok"); });
    $("#s-add-point").addEventListener("submit", async (e) => {
      e.preventDefault();
      const d = formValues(e.target);
      d.type_id = Number(d.type_id);
      try { d.ioa = IOA.parse(d.ioa); } catch (err) { toast(err.message, "err"); return; }
      try { Slave.renderState(await api("POST", "/api/slave/points", d), true); e.target.ioa.value = ""; } catch { /* toast */ }
    });
    $("#s-add-control").addEventListener("submit", async (e) => {
      e.preventDefault();
      const d = formValues(e.target);
      d.type_id = Number(d.type_id);
      try {
        d.ioa = IOA.parse(d.ioa);
        d.feedback_ioa = d.feedback_ioa === "" ? null : IOA.parse(d.feedback_ioa);
      } catch (err) { toast(err.message, "err"); return; }
      try { Slave.renderState(await api("POST", "/api/slave/controls", d), true); e.target.ioa.value = ""; } catch { /* toast */ }
    });
    const tb = $("#s-points");
    tb.addEventListener("change", async (e) => {
      const tr = e.target.closest("tr[data-ioa]"), f = e.target.dataset.f;
      if (!tr || !f) return;
      let v = e.target.type === "checkbox" ? e.target.checked : e.target.value;
      if (["sim_period", "sim_min", "sim_max", "tx_period", "deadband"].includes(f)) v = Number(v);
      try { await api("PATCH", `/api/slave/points/${tr.dataset.ioa}`, { [f]: v }); } catch { /* toast */ }
    });
    tb.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches("input[data-f]")) e.target.blur(); });
    tb.addEventListener("click", async (e) => {
      const tr = e.target.closest("tr[data-ioa]");
      if (!tr) return;
      const ioa = Number(tr.dataset.ioa);
      try {
        if (e.target.dataset.bit) await api("PATCH", `/api/slave/points/${ioa}`, { quality: Slave.points.get(ioa).quality ^ Number(e.target.dataset.bit) });
        else if (e.target.hasAttribute("data-send")) await api("POST", `/api/slave/points/${ioa}/send`, { cot: 3 });
        else if (e.target.hasAttribute("data-del")) Slave.renderState(await api("DELETE", `/api/slave/points/${ioa}`), true);
      } catch { /* toast */ }
    });
    $("#s-controls").addEventListener("click", async (e) => {
      const tr = e.target.closest("tr[data-ioa]");
      if (tr && e.target.hasAttribute("data-del")) Slave.renderState(await api("DELETE", `/api/slave/controls/${tr.dataset.ioa}`), true);
    });
    App.on("state", (st) => Slave.renderState(st.slave, Slave.points.size === 0));
    App.on("slave_points", (ev) => ev.points.forEach((p) => Slave.updatePoint(p)));
    App.on("slave_points_reset", async () => Slave.renderState((await api("GET", "/api/state")).slave, true));
    App.on("slave_controls", (ev) => Slave.renderControls(ev.controls));
    App.on("ioa_format", () => { if (App.state) Slave.renderState(App.state.slave, true); });
  },
  show() { if (App.state) Slave.renderState(App.state.slave, true); },
});
