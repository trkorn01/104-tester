"use strict";
/* Ayarlar sayfası + sağlık paneli + ağ testi. */

const SETTINGS_DEFAULTS = {
  host: "127.0.0.1", port: 2404, ca: 1, auto_startdt: true, auto_gi: false,
  params: { k: 12, w: 8, t0: 30, t1: 15, t2: 10, t3: 20 },
  tz_offset: 3,
  health: {
    auto_reconnect: true, reconnect_interval: 5, reconnect_max: 0, gi_interval: 0, ci_interval: 0,
    clock_interval: 0, testfr_interval: 0, stale_timeout: 60, rtt_warn_ms: 500, cmd_timeout: 10,
  },
  theme: "dark",
  ioa_format: "plain", // plain | struct (x.y.z)
  ioa_group: 0, // Statik gruplama: 0 yok, 1 = 1. bayt, 2 = ilk iki bayt
};
const TZ_OFFSETS = [-12, -11, -10, -9.5, -9, -8, -7, -6, -5, -4, -3.5, -3, -2, -1, 0, 1, 2, 3, 3.5, 4, 4.5, 5, 5.5, 5.75,
  6, 6.5, 7, 8, 8.75, 9, 9.5, 10, 10.5, 11, 12, 12.75, 13, 14];
const TZ_NOTES = { 0: "UTC", 1: "Orta Avrupa", 2: "Doğu Avrupa", 3: "Türkiye", 4: "Körfez", 5.5: "Hindistan", 8: "Çin", 9: "Japonya", "-5": "ABD Doğu" };

function tzLabel(off) {
  const sign = off >= 0 ? "+" : "-";
  const h = Math.floor(Math.abs(off)), m = Math.round((Math.abs(off) - h) * 60);
  return `GMT${sign}${h}${m ? ":" + pad(m) : ""}`;
}

const HEALTH_KEYS = Object.keys(SETTINGS_DEFAULTS.health);
const PARAM_KEYS = Object.keys(SETTINGS_DEFAULTS.params);

const Settings = {
  async load() {
    let saved = null;
    try { saved = (await api("GET", "/api/store/settings")).value; } catch { /* varsayılan */ }
    const s = structuredClone(SETTINGS_DEFAULTS);
    if (saved) {
      Object.assign(s, saved);
      s.params = { ...SETTINGS_DEFAULTS.params, ...(saved.params || {}) };
      s.health = { ...SETTINGS_DEFAULTS.health, ...(saved.health || {}) };
    }
    App.settings = s;
    $("#top-host").value = s.host;
    $("#top-port").value = s.port;
    if (saved?.theme) App.setTheme(saved.theme);
  },

  async persist(quiet = false) {
    await api("PUT", "/api/store/settings", { value: App.settings }, { quiet });
  },

  fill() {
    const s = App.settings, f = $("#settings");
    const flat = { ...s, ...s.params, ...s.health };
    for (const el of f.elements) {
      if (!el.name || !(el.name in flat)) continue;
      if (el.type === "checkbox") el.checked = !!flat[el.name];
      else el.value = flat[el.name];
    }
    $$("#theme-seg button").forEach((b) => b.classList.toggle("on", b.dataset.themeSet === document.documentElement.dataset.theme));
  },

  read() {
    const f = $("#settings"), s = structuredClone(App.settings);
    const num = (n) => { const v = f.elements[n].value; if (v === "") throw new Error(`${n} boş olamaz`); return Number(v); };
    s.host = f.elements.host.value.trim();
    s.port = num("port"); s.ca = num("ca");
    s.auto_startdt = f.elements.auto_startdt.checked;
    s.auto_gi = f.elements.auto_gi.checked;
    for (const k of PARAM_KEYS) s.params[k] = num(k);
    for (const k of HEALTH_KEYS) s.health[k] = f.elements[k].type === "checkbox" ? f.elements[k].checked : num(k);
    s.tz_offset = Number(f.elements.tz_offset.value);
    s.ioa_format = f.elements.ioa_format.value;
    if (s.params.t2 >= s.params.t1) throw new Error("t2, t1'den küçük olmalı");
    if (s.params.w > s.params.k) throw new Error("w, k'dan büyük olamaz");
    return s;
  },

  async save() {
    let s;
    try { s = this.read(); } catch (e) { toast(e.message, "err"); return; }
    if (!$("#settings").reportValidity()) return;
    App.settings = s;
    try {
      await this.persist();
      await api("POST", "/api/master/options", { health: s.health, tz_offset: s.tz_offset, auto_gi: s.auto_gi });
    } catch { return; }
    if (!$("#top-host").disabled) { $("#top-host").value = s.host; $("#top-port").value = s.port; }
    toast("Ayarlar kaydedildi ve uygulandı", "ok");
    App.emit("ioa_format");
    App.emit("settings", s);
  },

  renderHealth(st) {
    const m = st.master, h = m.health, l = m.link;
    const titles = { ok: "İyi", warn: "Uyarı", bad: "Kötü", off: "Bağlı değil" };
    const subs = { ok: "Haberleşme sağlıklı", off: "Bağlantı yok" };
    const cls = (cond, lvl = "warn") => (cond ? lvl : "");
    const hs = App.settings.health;
    const metric = (label, val, c = "") => `<div class="metric ${c}"><span>${label}</span><b>${val}</b></div>`;
    $("#health-box").innerHTML =
      `<div class="hbadge lvl-${h.level}"><span class="ring"></span><div><div class="big">${titles[h.level]}</div>` +
      `<div class="muted">${esc(h.issues[0] || subs[h.level] || "")}</div></div></div>` +
      (h.issues.length > 1 ? `<ul>${h.issues.slice(1).map((i) => `<li>${esc(i)}</li>`).join("")}</ul><br>` : "") +
      `<div class="metrics">` +
      metric("Bağlantı süresi", fmtDur(h.uptime)) +
      metric("Veri aktarımı", fmtDur(h.started_for)) +
      metric("Son çerçeve", h.last_rx_age == null ? "—" : fmtDur(h.last_rx_age) + " önce") +
      metric("Son veri (I)", h.last_data_age == null ? "—" : fmtDur(h.last_data_age) + " önce",
        cls(hs.stale_timeout && h.last_data_age > hs.stale_timeout)) +
      metric("TESTFR son", fmtMs(h.rtt_last), cls(hs.rtt_warn_ms && h.rtt_last > hs.rtt_warn_ms)) +
      metric("TESTFR ort / maks", `${fmtMs(h.rtt_avg)} / ${fmtMs(h.rtt_max)}`) +
      metric("Bağlantı / kopma", `${h.connects} / ${h.disconnects}`, cls(h.disconnects > 0)) +
      metric("Yeniden bağlanma", h.reconnect_in != null ? `${Math.ceil(h.reconnect_in)} s sonra` : String(h.reconnects)) +
      metric("t1 zaman aşımı", h.t1_timeouts, cls(h.t1_timeouts > 0, "bad")) +
      metric("Sıra hatası", h.seq_errors, cls(h.seq_errors > 0, "bad")) +
      metric("Olumsuz onay", h.negatives, cls(h.negatives > 0)) +
      metric("Komut zaman aşımı", h.cmd_timeouts, cls(h.cmd_timeouts > 0)) +
      (l ? metric("V(S) / V(R)", `${l.vs} / ${l.vr}`) + metric("Onay bekleyen / kuyruk", `${l.outstanding} / ${l.queued}`,
        cls(l.outstanding >= m.config.params.k)) +
        metric("TX I/S/U", `${l.tx_i}/${l.tx_s}/${l.tx_u}`) + metric("RX I/S/U", `${l.rx_i}/${l.rx_s}/${l.rx_u}`) : "") +
      `</div>`;
  },

  renderNet({ kind, r }) {
    const out = $("#net-out");
    if (kind === "ping") {
      out.textContent = `PING ${r.host}: ${r.received}/${r.sent} yanıt, %${r.loss} kayıp` +
        (r.avg != null ? `, min/ort/maks ${r.min}/${r.avg}/${r.max} ms` : "") + `\n\n${r.output}`;
    } else {
      out.textContent = r.open ? `PORT ${r.host}:${r.port} AÇIK — bağlantı ${r.ms} ms'de kuruldu ve hemen kapatıldı.`
        : `PORT ${r.host}:${r.port} KAPALI — ${r.error}`;
    }
  },
};

App.register("ayarlar", {
  init() {
    $("#tz-select").innerHTML = TZ_OFFSETS.map((o) =>
      `<option value="${o}">${tzLabel(o)}${TZ_NOTES[o] ? " · " + TZ_NOTES[o] : ""}</option>`).join("");
    Settings.fill();
    $("#set-save").addEventListener("click", () => Settings.save());
    $("#settings").addEventListener("submit", (e) => { e.preventDefault(); Settings.save(); });
    $$("#theme-seg button").forEach((b) => b.addEventListener("click", () => {
      App.setTheme(b.dataset.themeSet);
      App.settings.theme = b.dataset.themeSet;
      Settings.persist(true);
      Settings.fill();
    }));
    $("#net-ping").addEventListener("click", () => App.ping());
    $("#net-port").addEventListener("click", () => App.portTest());
    App.on("net", (d) => Settings.renderNet(d));
    App.on("state", (st) => { if (App.current === "ayarlar") Settings.renderHealth(st); });
    App.on("theme", () => $$("#theme-seg button").forEach((b) => b.classList.toggle("on", b.dataset.themeSet === document.documentElement.dataset.theme)));
    const tick = () => {
      const off = Number($("#tz-select").value);
      const d = new Date(Date.now() + off * 3600e3);
      $("#tz-preview").textContent = `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ` +
        `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}  (${tzLabel(off)})`;
      $("#sys-clock").textContent = `Saat senk. (${tzLabel(App.settings.tz_offset)})`;
    };
    tick();
    setInterval(tick, 1000);
  },
  show() {
    Settings.fill();
    $("#net-target").textContent = `${$("#top-host").value}:${$("#top-port").value}`;
    if (App.state) Settings.renderHealth(App.state);
  },
});
