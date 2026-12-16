"use strict";
/* Ortak altyapı: yardımcılar, durum, sayfa yönlendirme, WebSocket, üst çubuk. */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = (n, w = 2) => String(n).padStart(w, "0");
function fmtTime(ts) {
  const d = new Date(ts * 1000);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`;
}
function fmtDateTime(ts) {
  const d = new Date(ts * 1000);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${fmtTime(ts)}`;
}
function fmtDur(s) {
  if (s == null) return "—";
  if (s < 1) return `${Math.round(s * 1000)} ms`;
  if (s < 60) return `${s.toFixed(1)} s`;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60);
  return h ? `${h} sa ${pad(m)} dk` : `${m} dk ${pad(sec)} s`;
}
const fmtMs = (v) => (v == null ? "—" : `${v < 10 ? v.toFixed(1) : Math.round(v)} ms`);
const uid = () => Math.random().toString(36).slice(2, 10);
/* IOA: 3 baytlık adres. Düz (ör. 655617) ya da 255 tabanlı x.y.z (ör. 10.1.1 = 10·65536 + 1·256 + 1). */
const IOA = {
  struct: () => App.settings?.ioa_format === "struct",
  parts: (ioa) => [(ioa >> 16) & 255, (ioa >> 8) & 255, ioa & 255],
  dotted(ioa) { return this.parts(ioa).join("."); },
  fmt(ioa) {
    if (ioa == null || ioa === "") return "";
    return this.struct() ? this.dotted(ioa) : String(ioa);
  },
  /** Başlık/ipucu: diğer gösterim */
  alt(ioa) { return ioa == null || ioa === "" ? "" : this.struct() ? `IOA ${ioa}` : `x.y.z: ${this.dotted(ioa)}`; },
  /** "10.1.1" ya da "655617" kabul eder */
  parse(s) {
    const t = String(s ?? "").trim();
    let m;
    if ((m = t.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/))) {
      const p = m.slice(1).map(Number);
      if (p.some((x) => x > 255)) throw new Error(`IOA ${t}: her bayt 0..255 olmalı`);
      return p[0] * 65536 + p[1] * 256 + p[2];
    }
    if (/^\d+$/.test(t)) {
      const n = Number(t);
      if (n > 0xFFFFFF) throw new Error(`IOA ${t}: en fazla 16777215 (255.255.255)`);
      return n;
    }
    throw new Error(`Geçersiz IOA: "${t}" (ör. 1001 ya da 10.1.1)`);
  },
  group(ioa, level) {
    const p = this.parts(ioa);
    return level === 1 ? `${p[0]}` : `${p[0]}.${p[1]}`;
  },
};
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.textContent = msg;
  $("#toast").appendChild(el);
  setTimeout(() => el.remove(), kind === "err" ? 6500 : 3500);
}

async function api(method, path, body, { quiet = false } = {}) {
  const opt = { method, headers: {} };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  let r;
  try { r = await fetch(path, opt); } catch (e) { if (!quiet) toast("Sunucuya ulaşılamadı", "err"); throw e; }
  let data = null;
  try { data = await r.json(); } catch { /* boş yanıt */ }
  if (!r.ok) {
    let msg = data?.detail ?? r.statusText;
    if (Array.isArray(msg)) msg = msg.map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join("; ");
    if (!quiet) toast(msg, "err");
    throw new Error(msg);
  }
  return data;
}

function csvDownload(name, rows) {
  const csv = "﻿" + rows.map((r) => r.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(";")).join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  a.download = `${name}-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/* ----------------------------------------------------------------- modal */
const Modal = {
  /** fields: HTML; buttons: [{label, value, cls}] ; onSubmit(formEl, value) -> false = açık kalsın */
  open({ title, body, buttons = [{ label: "Kaydet", value: "ok", cls: "primary" }], onOpen, onSubmit }) {
    const dlg = $("#modal");
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = body;
    $("#modal-foot").innerHTML = `<button type="button" data-cancel>Vazgeç</button>` +
      buttons.map((b) => `<button value="${b.value}" class="${b.cls || ""}">${esc(b.label)}</button>`).join("");
    const form = $("#modal-form");
    $("[data-cancel]", dlg).onclick = () => dlg.close();
    form.onsubmit = async (e) => {
      const v = e.submitter?.value;
      if (v === "cancel" || !v) return;
      e.preventDefault();
      try {
        if ((await onSubmit?.(form, v)) === false) return;
      } catch (err) { if (err?.message) toast(err.message, "err"); return; }
      dlg.close();
    };
    dlg.showModal();
    onOpen?.(form);
  },
};

/* ----------------------------------------------------------------- uygulama */
const App = {
  meta: null,
  state: null,
  settings: null,
  pointNames: {},
  pages: {},
  current: null,
  listeners: {},

  on(kind, fn) { (this.listeners[kind] ||= []).push(fn); },
  emit(kind, data) { (this.listeners[kind] || []).forEach((fn) => { try { fn(data); } catch (e) { console.error(e); } }); },
  register(name, page) { this.pages[name] = page; },

  typeName(id) { return this.meta?.types.find((t) => t.id === id)?.name ?? `TYPE${id}`; },
  typeDesc(id) { return this.meta?.types.find((t) => t.id === id)?.desc ?? ""; },
  pointName(ca, ioa) { return this.pointNames[`${ca}:${ioa}`] || ""; },

  async savePointNames() {
    await api("PUT", "/api/store/point_names", { value: this.pointNames });
  },

  /* ---- yönlendirme */
  route() {
    const name = (location.hash || "#ayarlar").slice(1);
    const page = this.pages[name] ? name : "ayarlar";
    $$(".page").forEach((p) => p.classList.toggle("show", p.id === "page-" + page));
    $$(".sidenav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
    this.current = page;
    this.pages[page]?.show?.();
  },

  /* ---- sistem komutları (her sayfada data-sys) */
  async sys(action, extra = {}) {
    const urls = { startdt: "startdt", stopdt: "stopdt", testfr: "testfr", gi: "gi", ci: "ci", clock: "clock", test: "test" };
    if (action === "read") {
      let ioa;
      try { ioa = IOA.parse(extra.ioa ?? $("#sys-read-ioa").value); } catch (e) { toast(e.message, "err"); return; }
      return api("POST", "/api/master/read", { ioa, label: extra.label || "" });
    }
    await api("POST", "/api/master/" + urls[action], extra);
    if (["gi", "ci", "clock", "test"].includes(action)) toast(`${{ gi: "Genel sorgu", ci: "Sayaç sorgusu", clock: "Saat senkronizasyonu", test: "Test komutu" }[action]} gönderildi`);
  },

  /* ---- bağlantı */
  connectBody() {
    const s = this.settings;
    return {
      host: $("#top-host").value.trim(), port: Number($("#top-port").value), ca: s.ca,
      auto_startdt: s.auto_startdt, auto_gi: s.auto_gi, params: s.params, tz_offset: s.tz_offset, health: s.health,
    };
  },

  async toggleConnect() {
    const m = this.state?.master;
    const active = m && (m.state !== "disconnected" || m.health?.want);
    const btn = $("#btn-connect");
    btn.disabled = true;
    try {
      if (active) {
        await api("POST", "/api/master/disconnect");
      } else {
        await this.saveTarget();
        await api("POST", "/api/master/connect", this.connectBody());
        toast("Bağlandı", "ok");
      }
    } catch { /* toast gösterildi */ }
    btn.disabled = false;
    this.refresh();
  },

  async saveTarget() {
    const host = $("#top-host").value.trim(), port = Number($("#top-port").value);
    if (host !== this.settings.host || port !== this.settings.port) {
      this.settings.host = host; this.settings.port = port;
      await Settings.persist(true);
    }
  },

  async ping() {
    const host = $("#top-host").value.trim();
    const btn = $("#btn-ping");
    btn.disabled = true; btn.textContent = "Ping…";
    try {
      const r = await api("POST", "/api/net/ping", { host, count: 4 });
      toast(r.ok ? `Ping ${host}: ${r.received}/${r.sent} yanıt, ort. ${r.avg ?? "<1"} ms` : `Ping ${host}: yanıt yok (%${r.loss} kayıp)`, r.ok ? (r.loss ? "warn" : "ok") : "err");
      this.emit("net", { kind: "ping", r });
    } catch { /* toast */ }
    btn.disabled = false; btn.textContent = "Ping";
  },

  async portTest() {
    const host = $("#top-host").value.trim(), port = Number($("#top-port").value);
    const btn = $("#btn-port");
    btn.disabled = true; btn.textContent = "Deneniyor…";
    try {
      const r = await api("POST", "/api/net/port", { host, port, timeout: 3 });
      toast(r.open ? `${host}:${port} açık (${r.ms} ms)` : `${host}:${port} kapalı — ${r.error}`, r.open ? "ok" : "err");
      this.emit("net", { kind: "port", r });
    } catch { /* toast */ }
    btn.disabled = false; btn.textContent = "Port testi";
  },

  /* ---- durum */
  async refresh() {
    let st;
    try { st = await api("GET", "/api/state", undefined, { quiet: true }); } catch { return; }
    this.state = st;
    this.renderTop(st);
    this.emit("state", st);
  },

  renderTop(st) {
    const m = st.master, h = m.health;
    const lv = $("#linkviz");
    const reconnect = m.state === "disconnected" && h.want;
    lv.dataset.state = reconnect ? "reconnect" : m.state;
    const names = { disconnected: "Bağlı değil", connecting: "Bağlanıyor…", connected: "Bağlı · STOPDT", started: "Veri aktarımı" };
    $("#lv-state").textContent = reconnect ? "Bağlantı koptu" : names[m.state] || m.state;
    const connected = m.state === "connected" || m.state === "started";
    const ip = connected && m.link ? m.link.peer.replace(/:(\d+)$/, " : $1") : `${$("#top-host").value} : ${$("#top-port").value}`;
    $("#lv-ip").textContent = ip;
    $("#lv-ip").title = connected ? "Bağlı olunan adres" : "Son hedef adres";
    let sub = "";
    if (reconnect) sub = h.reconnect_in != null ? `Yeniden deneme ${Math.ceil(h.reconnect_in)} s (#${h.reconnect_attempt + 1})` : m.reason || "";
    else if (m.state === "started") sub = `CA ${m.config.ca} · ${fmtDur(h.started_for)}`;
    else if (m.state === "disconnected" && m.reason) sub = m.reason;
    $("#lv-sub").textContent = sub;
    lv.title = m.reason || "";

    const active = m.state !== "disconnected" || h.want;
    const btn = $("#btn-connect");
    btn.textContent = active ? (reconnect ? "Durdur" : "Bağlantıyı kes") : "Bağlan";
    btn.classList.toggle("stop", active);
    $("#top-host").disabled = $("#top-port").disabled = active;

    const ph = $("#pill-health");
    const lvl = { ok: ["İyi", "ok"], warn: ["Uyarı", "warn"], bad: ["Kötü", "bad"], off: ["—", ""] }[h.level] || ["?", ""];
    ph.textContent = `Sağlık: ${lvl[0]}`;
    ph.className = "pill " + lvl[1];
    ph.title = h.issues.join("\n") || "Sorun yok";

    const s = st.slave, n = s.connections.length;
    const ps = $("#pill-slave");
    ps.textContent = s.state === "listening" ? `Slave :${s.config.port} · ${n} bağlantı` : "Slave: kapalı";
    ps.className = "pill " + (s.state === "listening" ? (n ? "ok" : "warn") : "");
  },

  /* ---- paket animasyonu */
  _pkts: 0,
  packet(ev) {
    if (!ev.source.startsWith("master") || this._pkts > 6 || document.hidden) return;
    const w = $("#wire");
    const el = document.createElement("i");
    el.className = `pkt ${ev.dir}${ev.frame === "I" ? "" : " small"}`;
    this._pkts++;
    el.addEventListener("animationend", () => { el.remove(); this._pkts--; });
    w.appendChild(el);
  },

  /* ---- WebSocket */
  connectWs() {
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    ws.onopen = () => { $("#ws-dot").className = "dot ok"; $("#ws-dot").title = "Arayüz bağlantısı: bağlı"; };
    ws.onclose = () => { $("#ws-dot").className = "dot"; $("#ws-dot").title = "Arayüz bağlantısı koptu"; setTimeout(() => this.connectWs(), 1500); };
    ws.onmessage = (m) => {
      const msg = JSON.parse(m.data);
      if (msg.kind === "history") { this.emit("history", msg.events); return; }
      const frames = [];
      let stateChanged = false;
      for (const ev of msg.events) {
        if (ev.kind === "frame" || ev.kind === "log") { frames.push(ev); if (ev.kind === "frame") this.packet(ev); }
        else if (ev.kind === "state") stateChanged = true;
        else this.emit(ev.kind, ev);
      }
      if (frames.length) this.emit("frames", frames);
      if (stateChanged) this.refresh();
    };
  },

  setTheme(t) {
    document.documentElement.dataset.theme = t;
    localStorage.setItem("theme", t);
    this.emit("theme", t);
  },

  async start() {
    this.meta = await api("GET", "/api/meta");
    $("#ver").textContent = `v${this.meta.version}`;
    const names = await api("GET", "/api/store/point_names");
    this.pointNames = names.value || {};
    await Settings.load();
    $("#conn-form").addEventListener("submit", (e) => { e.preventDefault(); this.toggleConnect(); });
    $("#btn-ping").addEventListener("click", () => this.ping());
    $("#btn-port").addEventListener("click", () => this.portTest());
    $("#btn-theme").addEventListener("click", () => {
      const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      this.setTheme(t);
      if (this.settings) { this.settings.theme = t; Settings.persist(true); }
    });
    document.addEventListener("click", (e) => {
      const b = e.target.closest("[data-sys]");
      if (b) this.sys(b.dataset.sys, b.dataset.sys === "clock" ? { tz_offset: this.settings.tz_offset } : {}).catch(() => {});
    });
    for (const p of Object.values(this.pages)) await p.init?.();
    window.addEventListener("hashchange", () => this.route());
    this.route();
    await this.refresh();
    this.connectWs();
    setInterval(() => this.refresh(), 1000);
  },
};
