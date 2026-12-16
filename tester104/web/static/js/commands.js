"use strict";
/* Komut gönder: kullanıcı tanımlı butonlar + komut kaydı. */

const SYS_TYPES = [100, 101, 102, 103, 107];
const BTN_COLORS = ["#338ced", "#0aac23", "#dc3c3d", "#f2a600", "#9887ef", "#00a888", "#e24d8b", "#8a96a3"];
const MODE_NAMES = { direct: "Doğrudan", sbo: "SBO (select→execute)", select: "Yalnız select", execute: "Yalnız execute", deactivate: "Deaktivasyon" };
const MODE_SHORT = { direct: "Doğrudan", sbo: "SBO", select: "Select", execute: "Execute", deactivate: "Deakt.", act: "act", req: "req", ham: "ham" };

function valueOptions(type) {
  const b = { 58: 45, 59: 46, 60: 47 }[type] ?? type;
  if (b === 45) return [["1", "ON (1)"], ["0", "OFF (0)"]];
  if (b === 46) return [["2", "ON / KAPAT (2)"], ["1", "OFF / AÇ (1)"]];
  if (b === 47) return [["2", "YUKARI (2)"], ["1", "AŞAĞI (1)"]];
  return null;
}
const VALUE_HINTS = {
  48: "Normalize: -1.0 ≤ x < 1.0", 61: "Normalize: -1.0 ≤ x < 1.0", 49: "Ölçekli: -32768..32767", 62: "Ölçekli: -32768..32767",
  50: "Kayan nokta, ör. 34.5", 63: "Kayan nokta, ör. 34.5", 51: "32 bit, ör. 0x0000FFFF", 64: "32 bit, ör. 0x0000FFFF",
};

function buttonSummary(b) {
  const t = App.typeName(b.type_id);
  const ca = b.ca != null && b.ca !== "" ? ` · CA ${b.ca}` : "";
  if (b.type_id === 100) return `${t} · QOI ${b.qoi ?? 20}${ca}`;
  if (b.type_id === 101) return `${t} · QCC ${b.qcc ?? 5}${ca}`;
  if (b.type_id === 102) return `${t} · IOA ${IOA.fmt(b.ioa)}${ca}`;
  if (b.type_id === 103) return `${t} · ${b.tz == null || b.tz === "" ? "ayardaki saat dilimi" : tzLabel(Number(b.tz))}${ca}`;
  if (b.type_id === 107) return `${t}${ca}`;
  const opt = valueOptions(b.type_id)?.find((o) => o[0] === String(b.value));
  return `${t} · IOA ${IOA.fmt(b.ioa)} · ${opt ? opt[1].split(" ")[0] : b.value} · ${MODE_SHORT[b.mode] || b.mode}${ca}`;
}

const Commands = {
  buttons: [],
  editing: false,
  log: new Map(),

  async load() {
    const r = await api("GET", "/api/store/buttons");
    this.buttons = r.value || [
      { id: uid(), label: "Kesici KAPAT", color: "#0aac23", type_id: 46, ioa: 1001, value: "2", mode: "sbo", qualifier: 0, confirm: true },
      { id: uid(), label: "Kesici AÇ", color: "#dc3c3d", type_id: 46, ioa: 1001, value: "1", mode: "sbo", qualifier: 0, confirm: true },
      { id: uid(), label: "Gerilim setpoint 34.5", color: "#338ced", type_id: 50, ioa: 1004, value: "34.5", mode: "direct", qualifier: 0 },
      { id: uid(), label: "Genel sorgu", color: "#8a96a3", type_id: 100, qoi: 20 },
    ];
  },
  async save() { await api("PUT", "/api/store/buttons", { value: this.buttons }); App.emit("buttons"); },

  btnHtml(b, tools = true) {
    return `<button type="button" class="cmdbtn" data-bid="${b.id}" style="--bc:${esc(b.color || BTN_COLORS[0])}" draggable="${this.editing && tools}">` +
      `<b>${esc(b.label)}</b><small>${esc(buttonSummary(b))}</small>` +
      (tools ? `<span class="tools"><span class="icon small" data-act="edit" title="Düzenle">✎</span><span class="icon small" data-act="copy" title="Kopyala">⧉</span><span class="icon small" data-act="del" title="Sil">✕</span></span>` : "") +
      `</button>`;
  },

  render() {
    const g = $("#cmd-grid");
    g.classList.toggle("editing", this.editing);
    g.innerHTML = this.buttons.map((b) => this.btnHtml(b)).join("") +
      `<button type="button" class="cmdbtn add" data-new>＋ Yeni buton</button>`;
    $("#btn-hint").textContent = this.editing ? "Düzenleme modu: sürükleyerek sıralayın, ✎ düzenle, ✕ sil" : "Tıklayınca komut gönderilir";
    $("#btn-editmode").classList.toggle("active", this.editing);
  },

  async send(b) {
    if (b.confirm && !confirm(`"${b.label}" gönderilsin mi?\n${buttonSummary(b)}`)) return;
    const ca = b.ca === "" || b.ca == null ? null : Number(b.ca);
    const label = b.label;
    try {
      switch (b.type_id) {
        case 100: await api("POST", "/api/master/gi", { ca, qualifier: Number(b.qoi ?? 20), label }); break;
        case 101: await api("POST", "/api/master/ci", { ca, qualifier: Number(b.qcc ?? 5), label }); break;
        case 102: await api("POST", "/api/master/read", { ioa: Number(b.ioa), ca, label }); break;
        case 103: await api("POST", "/api/master/clock", { ca, label, tz_offset: b.tz === "" || b.tz == null ? App.settings.tz_offset : Number(b.tz) }); break;
        case 107: await api("POST", "/api/master/test", { ca, label }); break;
        default: {
          const r = await api("POST", "/api/master/command", {
            type_id: b.type_id, ioa: Number(b.ioa), value: b.value, mode: b.mode || "direct",
            qualifier: Number(b.qualifier || 0), ca, label,
          });
          const bad = /reddedildi|aşımı/.test(r.result);
          toast(`${label}: ${r.result}`, bad ? "err" : "ok");
          return;
        }
      }
      toast(`${label}: gönderildi`, "ok");
    } catch { /* toast */ }
  },

  editor(b = null) {
    const isNew = !b;
    b = b ? structuredClone(b) : { id: uid(), label: "", color: BTN_COLORS[0], type_id: 46, ioa: "", value: "2", mode: "direct", qualifier: 0, confirm: false };
    const cmdTypes = App.meta.types.filter((t) => t.category === "command");
    const sysTypes = App.meta.types.filter((t) => SYS_TYPES.includes(t.id));
    const opt = (t) => `<option value="${t.id}"${t.id === b.type_id ? " selected" : ""}>${t.name} (${t.id}) — ${esc(t.desc)}</option>`;
    const body = `<div class="grid g3">
      <label class="span2">Buton adı<input name="label" required value="${esc(b.label)}" placeholder="ör. Kesici KAPAT"></label>
      <label>Ortak adres (CA)<input name="ca" type="number" min="0" max="65535" value="${b.ca ?? ""}" placeholder="ayardaki"></label>
      <label class="span4">Komut tipi<select name="type_id"><optgroup label="Süreç komutları">${cmdTypes.map(opt).join("")}</optgroup>
        <optgroup label="Sistem komutları">${sysTypes.map(opt).join("")}</optgroup></select></label>
      </div><div class="grid g3" id="ed-var" style="margin-top:10px"></div>
      <div class="grid g3" style="margin-top:10px"><label class="span4">Renk<div class="colorpick">${BTN_COLORS.map((c) =>
        `<label><input type="radio" name="color" value="${c}"${c === b.color ? " checked" : ""}><span style="background:${c}"></span></label>`).join("")}</div></label></div>
      <div class="checks"><label class="chk"><input type="checkbox" name="confirm"${b.confirm ? " checked" : ""}> Göndermeden önce onay sor</label></div>`;
    const renderVar = (form) => {
      const t = Number(form.elements.type_id.value);
      const v = $("#ed-var");
      if (t === 100) v.innerHTML = `<label>QOI<input name="qoi" type="number" min="20" max="36" value="${b.qoi ?? 20}"><small>20 = istasyon, 21..36 = grup 1..16</small></label>`;
      else if (t === 101) v.innerHTML = `<label>QCC<input name="qcc" type="number" min="0" max="255" value="${b.qcc ?? 5}"><small>5 = genel sayaç sorgusu</small></label>`;
      else if (t === 102) v.innerHTML = `<label>IOA<input name="ioa" required value="${IOA.fmt(b.ioa)}" placeholder="100 / 10.1.1"></label>`;
      else if (t === 103) v.innerHTML = `<label class="span2">Saat dilimi<select name="tz"><option value="">Ayarlardaki (${tzLabel(App.settings.tz_offset)})</option>${TZ_OFFSETS.map((o) =>
        `<option value="${o}"${String(b.tz) === String(o) ? " selected" : ""}>${tzLabel(o)}</option>`).join("")}</select></label>`;
      else if (t === 107) v.innerHTML = `<p class="note span4">Test komutu (C_TS_TA_1) TSC=0x55AA ve zaman etiketi ile gönderilir.</p>`;
      else {
        const vo = valueOptions(t);
        const valField = vo ? `<select name="value">${vo.map(([k, n]) => `<option value="${k}"${String(b.value) === k ? " selected" : ""}>${n}</option>`).join("")}</select>`
          : `<input name="value" required value="${esc(b.value ?? "")}" placeholder="${esc(VALUE_HINTS[t] || "")}">`;
        const base = { 58: 45, 59: 46, 60: 47, 61: 48, 62: 49, 63: 50 }[t] ?? t;
        const qual = [45, 46, 47].includes(base) ? `<label>QU (nitelik)<input name="qualifier" type="number" min="0" max="31" value="${b.qualifier || 0}"><small>0 = yok, 1 kısa, 2 uzun darbe, 3 sürekli</small></label>`
          : [48, 49, 50].includes(base) ? `<label>QL<input name="qualifier" type="number" min="0" max="127" value="${b.qualifier || 0}"></label>` : "";
        v.innerHTML = `<label>IOA<input name="ioa" required value="${IOA.fmt(b.ioa)}" placeholder="1001 / 10.1.1"><small>Düz ya da x.y.z</small></label>` +
          `<label>Değer${valField}<small>${esc(VALUE_HINTS[t] || "")}</small></label>` +
          `<label>Mod<select name="mode">${Object.entries(MODE_NAMES).map(([k, n]) => `<option value="${k}"${b.mode === k ? " selected" : ""}>${n}</option>`).join("")}</select></label>` + qual;
      }
    };
    Modal.open({
      title: isNew ? "Yeni komut butonu" : "Butonu düzenle",
      body,
      onOpen: (form) => { renderVar(form); form.elements.type_id.addEventListener("change", () => renderVar(form)); form.elements.label.focus(); },
      onSubmit: async (form) => {
        if (!form.reportValidity()) return false;
        const e = form.elements, t = Number(e.type_id.value);
        const nb = { id: b.id, label: e.label.value.trim(), color: e.color.value || BTN_COLORS[0], type_id: t,
          ca: e.ca.value === "" ? null : Number(e.ca.value), confirm: e.confirm.checked };
        if (t === 100) nb.qoi = Number(e.qoi.value);
        else if (t === 101) nb.qcc = Number(e.qcc.value);
        else if (t === 102) nb.ioa = IOA.parse(e.ioa.value);
        else if (t === 103) nb.tz = e.tz.value === "" ? null : Number(e.tz.value);
        else if (t !== 107) Object.assign(nb, { ioa: IOA.parse(e.ioa.value), value: e.value.value.trim(), mode: e.mode.value, qualifier: e.qualifier ? Number(e.qualifier.value) : 0 });
        const i = this.buttons.findIndex((x) => x.id === nb.id);
        if (i >= 0) this.buttons[i] = nb; else this.buttons.push(nb);
        await this.save();
        this.render();
      },
    });
  },

  /* ---- komut kaydı */
  logRow(r) {
    const st = `<span class="st-${r.status}">${esc(r.status_text)}</span>`;
    return `<td class="num">${r.id}</td><td class="mono">${fmtTime(r.ts)}</td><td>${esc(r.label || "—")}</td>` +
      `<td class="mono">${esc(r.type)}</td><td>${esc(r.desc)}</td><td class="num">${r.ca ?? ""}</td><td class="num" title="${r.ioa ? IOA.alt(r.ioa) : ""}">${r.ioa ? IOA.fmt(r.ioa) : (r.ioa ?? "")}</td>` +
      `<td class="val">${esc(r.value)}</td><td>${esc(MODE_SHORT[r.mode] || r.mode)}</td><td>${st}</td>` +
      `<td class="num">${r.rtt_ms ?? "—"}</td><td class="mono">${r.done_ts ? fmtTime(r.done_ts) : "—"}</td><td class="wrap">${esc(r.detail)}</td>`;
  },
  logMatch(r) {
    const q = $("#cl-search").value.trim().toLowerCase();
    return !q || `${r.label} ${r.type} ${r.desc} ${r.ioa} ${r.value} ${r.status_text} ${r.detail}`.toLowerCase().includes(q);
  },
  renderLog() {
    const rows = [...this.log.values()].sort((a, b) => b.id - a.id).filter((r) => this.logMatch(r)).slice(0, 1000);
    $("#cl-table tbody").innerHTML = rows.map((r) => `<tr data-cid="${r.id}">${this.logRow(r)}</tr>`).join("") ||
      `<tr><td colspan="13" class="muted" style="text-align:center;padding:16px">Henüz komut gönderilmedi.</td></tr>`;
  },
  upsert(r) {
    this.log.set(r.id, r);
    const tr = $(`#cl-table tr[data-cid="${r.id}"]`);
    if (tr) { tr.innerHTML = this.logRow(r); tr.classList.remove("flash"); void tr.offsetWidth; tr.classList.add("flash"); }
    else this.renderLog();
  },
};

App.register("komut", {
  async init() {
    await Commands.load();
    Commands.render();
    for (const r of await api("GET", "/api/master/commands")) Commands.log.set(r.id, r);
    Commands.renderLog();
    $("#btn-new").addEventListener("click", () => Commands.editor());
    $("#btn-editmode").addEventListener("click", () => { Commands.editing = !Commands.editing; Commands.render(); });
    const g = $("#cmd-grid");
    g.addEventListener("click", async (e) => {
      if (e.target.closest("[data-new]")) return Commands.editor();
      const el = e.target.closest("[data-bid]");
      if (!el) return;
      const b = Commands.buttons.find((x) => x.id === el.dataset.bid);
      const act = e.target.closest("[data-act]")?.dataset.act;
      if (act === "edit") return Commands.editor(b);
      if (act === "copy") { Commands.buttons.splice(Commands.buttons.indexOf(b) + 1, 0, { ...structuredClone(b), id: uid(), label: b.label + " (kopya)" }); await Commands.save(); return Commands.render(); }
      if (act === "del") { if (confirm(`"${b.label}" silinsin mi?`)) { Commands.buttons = Commands.buttons.filter((x) => x !== b); await Commands.save(); Commands.render(); } return; }
      if (Commands.editing) return Commands.editor(b);
      Commands.send(b);
    });
    let dragId = null;
    g.addEventListener("dragstart", (e) => { dragId = e.target.closest("[data-bid]")?.dataset.bid; });
    g.addEventListener("dragover", (e) => { if (dragId) e.preventDefault(); });
    g.addEventListener("drop", async (e) => {
      const to = e.target.closest("[data-bid]")?.dataset.bid;
      if (!dragId || !to || to === dragId) return;
      e.preventDefault();
      const arr = Commands.buttons, from = arr.findIndex((x) => x.id === dragId);
      const [m] = arr.splice(from, 1);
      arr.splice(arr.findIndex((x) => x.id === to), 0, m);
      dragId = null;
      await Commands.save();
      Commands.render();
    });
    $("#cl-search").addEventListener("input", debounce(() => Commands.renderLog(), 150));
    $("#cl-clear").addEventListener("click", () => api("POST", "/api/master/clear_commands"));
    $("#cl-export").addEventListener("click", () => {
      const rows = [["no", "gonderim", "buton", "tip", "aciklama", "ca", "ioa", "deger", "mod", "durum", "yanit_ms", "bitis", "ayrinti"]];
      for (const r of [...Commands.log.values()].sort((a, b) => a.id - b.id)) {
        rows.push([r.id, fmtDateTime(r.ts), r.label, r.type, r.desc, r.ca, r.ioa, r.value, r.mode, r.status_text, r.rtt_ms, r.done_ts ? fmtDateTime(r.done_ts) : "", r.detail]);
      }
      csvDownload("104-komutlar", rows);
    });
    $("#raw-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try { const r = await api("POST", "/api/master/raw", { hex: e.target.hex.value }); toast(`${r.bytes} bayt gönderildi`); } catch { /* toast */ }
    });
    App.on("command", (ev) => Commands.upsert(ev.rec));
    App.on("ioa_format", () => { Commands.render(); Commands.renderLog(); });
    App.on("commands_cleared", () => { Commands.log.clear(); Commands.renderLog(); });
  },
  show() { Commands.render(); },
});
