"use strict";
/* 104 rehberi: static/info.html içeriğini yükler; tip tablosu, içindekiler ve etkileşimli araçlar. */

const GuideTools = {
  hex: (bytes) => bytes.map((b) => b.toString(16).toUpperCase().padStart(2, "0")).join(" "),

  ioa(root) {
    const n = $("#ti-n", root), s = $("#ti-s", root), out = $("#ti-out", root);
    const show = (v) => {
      const p = IOA.parts(v);
      out.innerHTML = `<span class="big">${v}</span> = ${p[0]}·65536 + ${p[1]}·256 + ${p[2]} &nbsp;→&nbsp; x.y.z <b>${p.join(".")}</b>` +
        ` &nbsp;·&nbsp; hatta (LE): <b>${this.hex([p[2], p[1], p[0]])}</b>`;
    };
    const fromN = () => { try { const v = IOA.parse(n.value); s.value = IOA.dotted(v); show(v); } catch (e) { out.textContent = e.message; } };
    const fromS = () => { try { const v = IOA.parse(s.value); n.value = v; show(v); } catch (e) { out.textContent = e.message; } };
    n.addEventListener("input", fromN); s.addEventListener("input", fromS);
    fromN();
  },

  num(root) {
    const v = $("#tn-v", root), d = $("#tn-div", root), fs = $("#tn-fs", root), out = $("#tn-out", root);
    const run = () => {
      const x = Number(String(v.value).replace(",", "."));
      if (!Number.isFinite(x)) { out.textContent = "Geçerli bir sayı girin"; return; }
      const f = new DataView(new ArrayBuffer(4));
      f.setFloat32(0, x, true);
      const fb = [0, 1, 2, 3].map((i) => f.getUint8(i));
      const back = f.getFloat32(0, true);
      const div = Number(d.value);
      const sc = Math.round(x * div);
      const scOk = sc >= -32768 && sc <= 32767;
      const sb = [sc & 255, (sc >> 8) & 255];
      const full = Number(fs.value) || 1;
      const nr = Math.round((x / full) * 32768);
      const nOk = nr >= -32768 && nr <= 32767;
      const nb = [nr & 255, (nr >> 8) & 255];
      out.innerHTML =
        `<div><span class="pill sys">Float (13/36)</span> <b>${this.hex(fb)}</b> → geri okunan ${+back.toPrecision(8)}${back !== x ? " <span class='muted'>(float yuvarlaması)</span>" : ""}</div>` +
        `<div style="margin-top:6px"><span class="pill cmd">Ölçekli (11/35)</span> ${scOk ? `${x} × ${div} = ${sc} → <b>${this.hex(sb)}</b>` : `<span style="color:var(--bad)">${sc} aralık dışında (−32768…32767): bölen küçültün</span>`}</div>` +
        `<div style="margin-top:6px"><span class="pill mon">Normalize (9/34)</span> ${nOk ? `${x} ÷ ${full} = ${(x / full).toFixed(5)} → ×32768 = ${nr} → <b>${this.hex(nb)}</b>` : `<span style="color:var(--bad)">−1…+1 dışında: tam ölçeği büyütün</span>`}</div>`;
    };
    [v, d, fs].forEach((e) => e.addEventListener("input", run));
    run();
  },

  quality(root) {
    let q = 0;
    const out = $("#q-out", root);
    const names = { 7: "IV", 6: "NT", 5: "SB", 4: "BL", 0: "OV" };
    const render = () => {
      $$("#qbits button", root).forEach((b) => b.classList.toggle("on", !!(q & (1 << b.dataset.bit))));
      const on = Object.keys(names).filter((b) => q & (1 << b)).map((b) => names[b]);
      const bin = q.toString(2).padStart(8, "0");
      out.innerHTML = `QDS = <span class="big">0x${q.toString(16).toUpperCase().padStart(2, "0")}</span> · ikili ${bin.slice(0, 4)} ${bin.slice(4)} → ` +
        (on.length ? `<b style="color:var(--bad)">${on.join(", ")}</b>: ${q & 0x80 ? "değer KULLANILAMAZ" : "değer şüpheli, dikkatle kullanın"}` : `<b style="color:var(--good)">kalite iyi</b>, değer güvenilir`);
    };
    $("#qbits", root).addEventListener("click", (e) => {
      const b = e.target.closest("button[data-bit]");
      if (b) { q ^= 1 << Number(b.dataset.bit); render(); }
    });
    render();
  },

  cp56(root) {
    const dt = $("#tc-dt", root), su = $("#tc-su", root), iv = $("#tc-iv", root), enc = $("#tc-enc", root);
    const days = ["", "Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"];
    const months = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
    const local = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`;
    const encode = () => {
      const m = dt.value.match(/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)(?::(\d\d)(?:\.(\d{1,3}))?)?$/);
      if (!m) { enc.textContent = "Tarih seçin"; return; }
      const [Y, Mo, D, h, mi] = m.slice(1, 6).map(Number);
      const s = Number(m[6] || 0), ms = Number((m[7] || "0").padEnd(3, "0"));
      const dow = ((new Date(Y, Mo - 1, D).getDay() + 6) % 7) + 1;
      const tms = s * 1000 + ms;
      const b = [tms & 255, tms >> 8, mi | (iv.checked ? 0x80 : 0), h | (su.checked ? 0x80 : 0), D | (dow << 5), Mo, Y % 100];
      const cls = ["ms", "ms", "dk", "sa", "gün", "ay", "yıl"];
      enc.innerHTML = `<div class="bytes" style="margin:0">${b.map((x, i) => `<span data-g="time">${this.hex([x])}<small>${cls[i]}</small></span>`).join("")}</div>` +
        `<div style="margin-top:6px">${D} ${months[Mo]} ${Y}, ${days[dow]}, ${pad(h)}:${pad(mi)}:${pad(s)}.${pad(ms, 3)} · ms alanı ${tms} = 0x${tms.toString(16).toUpperCase().padStart(4, "0")} (LE yazılır)</div>`;
    };
    const decode = () => {
      const out = $("#tc-out", root);
      const t = $("#tc-hex", root).value.replace(/0x|[\s,;:-]/gi, "");
      if (!/^[0-9a-f]{14}$/i.test(t)) { out.innerHTML = `<span style="color:var(--bad)">Tam 7 bayt (14 hex karakter) girin</span>`; return; }
      const b = t.match(/../g).map((x) => parseInt(x, 16));
      const ms = b[0] | (b[1] << 8), mi = b[2] & 0x3F, h = b[3] & 0x1F, D = b[4] & 0x1F, dow = b[4] >> 5, Mo = b[5] & 0x0F, Y = 2000 + (b[6] & 0x7F);
      const bad = mi > 59 || h > 23 || D < 1 || Mo < 1 || Mo > 12 || ms > 59999;
      out.innerHTML = `<span class="big">${Y}-${pad(Mo)}-${pad(D)} ${pad(h)}:${pad(mi)}:${pad(Math.floor(ms / 1000))}.${pad(ms % 1000, 3)}</span>` +
        ` · ${dow ? days[dow] : "hafta günü yok"}${b[2] & 0x80 ? ` · <b style="color:var(--bad)">IV: zaman geçersiz</b>` : ""}${b[3] & 0x80 ? " · SU: yaz saati" : ""}` +
        (bad ? ` · <b style="color:var(--bad)">alan değerleri aralık dışında</b>` : "");
    };
    $("#tc-now", root).addEventListener("click", () => { dt.value = local(new Date()); encode(); });
    [dt, su, iv].forEach((e) => e.addEventListener("input", encode));
    $("#tc-dec", root).addEventListener("click", decode);
    $("#tc-hex", root).addEventListener("keydown", (e) => { if (e.key === "Enter") decode(); });
    dt.value = "2026-12-16T14:35:27.123";
    encode(); decode();
  },

  decoder(root) {
    const inp = $("#td-hex", root), out = $("#td-out", root);
    const run = async () => {
      let r;
      try { r = await api("POST", "/api/decode", { hex: inp.value }, { quiet: true }); }
      catch (e) { out.innerHTML = `<div class="note bad" style="margin:0"><b>Çözülemedi</b>${esc(e.message)}</div>`; return; }
      out.innerHTML = `<div style="margin-bottom:8px"><b>${esc(r.summary)}</b> · ${r.len} bayt</div>` +
        (r.error ? `<div class="note bad" style="margin:6px 0"><b>Uyarı</b>${esc(r.error)}</div>` : "") +
        `<div class="bytes" style="margin:6px 0 10px">${r.fields.map((f) => `<span data-g="${f.group}" title="${esc(f.name)}">${f.hex}</span>`).join("")}</div>` +
        `<table class="t dec-table"><tr><th>Bayt</th><th>Alan</th><th>Anlamı</th></tr>` +
        r.fields.map((f) => `<tr><td><span class="hx" data-g="${f.group}">${f.hex}</span></td><td>${esc(f.name)}</td><td>${esc(f.value)}</td></tr>`).join("") + `</table>`;
    };
    $("#td-go", root).addEventListener("click", run);
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
    $$("[data-ex]", root).forEach((b) => b.addEventListener("click", () => { inp.value = b.dataset.ex; run(); }));
    run();
  },
};

App.register("bilgi", {
  loaded: false,
  async show() {
    if (this.loaded) return;
    const root = $("#info-root");
    const html = await (await fetch("/static/info.html")).text();
    root.innerHTML = `<nav class="toc" id="info-toc"></nav><article>${html}</article>`;
    const cats = { monitor: ["mon", "İzleme"], command: ["cmd", "Komut"], system: ["sys", "Sistem"], parameter: ["par", "Parametre"] };
    const tbl = $("#info-types", root);
    if (tbl) {
      tbl.innerHTML = `<table class="t"><tr><th>No</th><th>Ad</th><th>Açıklama</th><th>Grup</th><th>Zaman etiketi</th></tr>` +
        App.meta.types.map((t) => `<tr><td><b>${t.id}</b></td><td><code>${t.name}</code></td><td>${esc(t.desc)}</td>` +
          `<td><span class="pill ${cats[t.category][0]}">${cats[t.category][1]}</span></td><td>${t.time ? "CP56Time2a (7 bayt)" : "—"}</td></tr>`).join("") + `</table>`;
    }
    const secs = $$("article section.g", root);
    $("#info-toc").innerHTML = `<div class="tt">İçindekiler</div>` + secs.map((s) => {
      const h = $("h2", s);
      const n = $(".n", h)?.textContent || "";
      const t = h.textContent.replace(n, "").trim();
      return `<a href="#bilgi" data-to="${s.id}"><b>${n}</b>${esc(t)}</a>`;
    }).join("");
    root.addEventListener("click", (e) => {
      const to = e.target.closest("[data-to]")?.dataset.to;
      if (to) { e.preventDefault(); document.getElementById(to)?.scrollIntoView({ behavior: "smooth" }); }
    });
    // içindekilerde etkin bölüm
    const links = new Map($$("#info-toc a", root).map((a) => [a.dataset.to, a]));
    const io = new IntersectionObserver((ents) => {
      for (const en of ents) if (en.isIntersecting) {
        links.forEach((a) => a.classList.remove("on"));
        links.get(en.target.id)?.classList.add("on");
      }
    }, { rootMargin: "-10% 0px -80% 0px" });
    secs.forEach((s) => io.observe(s));
    for (const k of ["ioa", "num", "quality", "cp56", "decoder"]) {
      try { GuideTools[k](root); } catch (e) { console.error("rehber aracı", k, e); }
    }
    this.loaded = true;
  },
});
