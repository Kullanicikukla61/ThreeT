// ThreeT dashboard (plain JavaScript, no dependencies)
const $ = (s, k = document) => k.querySelector(s);
const $$ = (s, k = document) => [...k.querySelectorAll(s)];
const ik = (ad) => `<svg class="ik" aria-hidden="true"><use href="#i-${ad}"/></svg>`;
const pl = (n, w, c = w + "s") => `${n} ${n === 1 ? w : c}`; // 1 fault / 2 faults
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const RENK = { iyi: "#237a3b", kotu: "#b8322b", uyari: "#c99000", gri: "#9aa4ad", koyu: "#16191c", turkuaz: "#14c4ba" };
const DURUM = {
  gecti: `<span class="etk iyi">${ik("check")}Reliable</span>`, kararsiz: `<span class="etk uyari">${ik("flaky")}Flaky</span>`,
  kaldi: `<span class="etk kotu">${ik("x")}Always fails</span>`, olu: `<span class="etk koyu">${ik("dead")}Never fails</span>`,
};
const DURUM_KISA = { kararsiz: "flaky", olu: "never fails", kaldi: "always fails" };
const ASAMA_AD = { saglik: "1 · Check the tests", sinama: "2 · Break the agent", asi: "3 · Write missing tests", bakim: "4 · Test the new version" };
let sayfa = "panel", calisiyordu = false, son = null, sonOzetJson = "";

async function api(yol, govde) {
  const r = await fetch(yol, govde ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(govde) } : {});
  const j = await r.json();
  if (!r.ok) throw new Error(j.hata || "Error");
  return j;
}
let bildirimZaman;
function bildir(metin, tur = "") {
  const b = $("#bildirim");
  b.textContent = metin;
  b.className = "bildirim " + tur;
  clearTimeout(bildirimZaman);
  bildirimZaman = setTimeout(() => b.classList.add("gizli"), 5000);
}
const yuzde = (x) => (x === undefined || x === null ? "—" : `${x}%`);

// ---------------------------------------------------------------- gezinme
function git(ad) {
  sayfa = ad;
  $$("#menu a").forEach((a) => a.classList.toggle("secili", a.dataset.sayfa === ad));
  $$(".sayfa").forEach((s) => s.classList.toggle("secili", s.id === ad));
  window.scrollTo({ top: 0 });
  ciz();
}
$$("#menu a").forEach((a) => (a.onclick = () => git(a.dataset.sayfa)));

async function adimCalistir(ad) {
  try {
    await api(`/api/calistir/${ad}`, {});
    calisiyordu = true;
    durumYokla();
  } catch (h) { bildir(h.message, "kotu"); }
}
document.addEventListener("click", (e) => {
  const c = e.target.closest("[data-calistir]");
  if (c && !c.disabled) return adimCalistir(c.dataset.calistir);
  const g = e.target.closest("[data-git]");
  if (g) git(g.dataset.git);
});
const TEKRAR = () => son?.ozet?.tekrar || 5;
async function projeleriCiz() {
  const d = await api("/api/projeler");
  $("#projeSec").innerHTML = d.liste.map((p) => `<option value="${esc(p.ad)}" ${p.secili ? "selected" : ""}>${esc(p.baslik)}</option>`).join("");
}
$("#projeSec").onchange = async (e) => {
  try { await api("/api/proje", { ad: e.target.value }); karneImza = ""; bildir("Agent switched. You can start from step 1."); }
  catch (h) { bildir(h.message, "kotu"); }
  await durumYokla(); git("panel");
};
projeleriCiz();

$("#sifirla").onclick = async () => {
  if (!confirm("Restart the demo from the beginning?\n\nAdded tests and new-version updates will be removed, the sample tests will be restored, and all results will be cleared.")) return;
  try { await api("/api/sifirla", {}); bildir("Demo reset. You can start from step 1."); } catch (h) { bildir(h.message, "kotu"); }
  sonOzetJson = ""; durumYokla(); ciz();
};

// ---------------------------------------------------------------- durum yoklama (700 ms)
async function durumYokla() {
  let d;
  try { d = await api("/api/durum"); } catch { $("#akisDetay").textContent = "Cannot reach the dashboard server. Is the baslat.bat window still open?"; return; }
  son = d;
  modelEtiket(d.model);
  akisCiz(d.akis);
  gunlukCiz(d.gunluk);
  const oj = JSON.stringify([d.ozet, d.is.calisiyor, d.is.asama]);
  if (oj !== sonOzetJson) { sonOzetJson = oj; panelCiz(d); }
  const is = d.is, cubuk = $("#isCubugu");
  if (is.calisiyor) {
    cubuk.classList.remove("gizli");
    $("#isDolgu").style.width = is.ilerleme + "%";
    $("#isYazi").textContent = { saglik: `1 · Check the tests: each test runs ${TEKRAR()} times`, sinama: "2 · Break the agent: injecting faults and running the tests", bakim: "4 · Test the new version: running the tests on the new version" }[is.asama] + ` · ${is.ilerleme}%`;
    $$("[data-calistir]").forEach((b) => { b.disabled = true; b.classList.toggle("donuyor", b.dataset.calistir === is.asama); });
    calisiyordu = true;
  } else {
    $$("[data-calistir]").forEach((b) => { b.disabled = false; b.classList.remove("donuyor"); });
    if (calisiyordu) {
      calisiyordu = false;
      const hata = (is.mesaj || "").startsWith("Error");
      $("#isYazi").textContent = hata ? is.mesaj : `${ASAMA_AD[is.asama] || ""} finished ✓`;
      $("#isDolgu").style.width = "100%";
      setTimeout(() => cubuk.classList.add("gizli"), 2500);
      if (hata) bildir(is.mesaj, "kotu");
      ciz();
    }
  }
}

function modelEtiket(m) {
  const e = $("#modelEtiket");
  if (!m.canli) {
    e.innerHTML = "Offline stand-in<small>No model connected, the agent is simulated</small>";
    e.className = "model kapali";
    e.title = "Switches to the live model once LLM_API_KEY is set in .env";
  } else {
    e.innerHTML = `${esc(m.saglayici)} connected<small>${esc(m.model)}${m.hata ? ` · ${m.hata} calls failed` : ""}</small>`;
    e.className = "model " + (m.hata ? "sorunlu" : "canli");
    e.title = m.hata ? `Some model calls failed. Last error: ${m.son_hata}` : "The model is responding";
  }
}

// ---------------------------------------------------------------- dashboard: next step, step cards, KPIs
function siradakiAdim(o, is) {
  const a = o.adimlar || {};
  if (is.calisiyor) return { tur: "", ikon: ik("clock"), baslik: `${ASAMA_AD[is.asama]} is running…`, alt: "The diagram above shows live which part is working." };
  if (!a.saglik) return { adim: "saglik", ikon: ik("test"), baslik: "Next: 1 · Check the tests", alt: "First, let's see whether the tests themselves can be trusted.", dugme: ["Run the tests", "saglik"] };
  if (!a.sinama) return { adim: "sinama", ikon: ik("break"), baslik: "Next: 2 · Break the agent", alt: o.kalan ? `Note: ${pl(o.kalan, "test")} already ${o.kalan === 1 ? "fails" : "fail"} on this agent. You can still continue; those tests are left out of step 2.` : "Let's break the agent on purpose and see whether the tests notice.", dugme: ["Break the agent", "sinama"] };
  if (a.asi_bekleyen) return { adim: "asi", tur: "uyari", ikon: ik("pen"), baslik: `Next: 3 · Write tests for ${pl(a.asi_bekleyen, "missing requirement")}`, alt: "Some faults went unnoticed by every test. We write a test for each one and prove it works.", git: ["Write missing tests", "asi"] };
  if (!a.bakim) return { adim: "bakim", ikon: ik("version"), baslik: "Next: 4 · Test the new version", alt: "A new version of the agent is ready. Which tests need updating, and which ones point to a real bug?", dugme: ["Test the new version", "bakim"] };
  return { tur: "bitti", ikon: ik("shield"), baslik: "All four steps are done", alt: "The results page shows how the system was verified, plus the test document.", git: ["See the results", "rapor"] };
}

function panelCiz(d) {
  const o = d.ozet, a = o.adimlar || {}, is = d.is;
  const testYazi = o.olcekli ? `${o.test} tests (a fixed subset of the ${o.klasor_test} in the folder, so each step finishes in a few minutes)` : `${o.test} tests`;
  $("#panelAlt").innerHTML = `Agent under test: <b>${esc(o.agent)}</b> (${esc(o.surum)}) · ${testYazi}.` +
    (o.canli_gerekli && !son?.model?.canli ? ` <b style="color:var(--kotu)">This agent needs a real model: connect one on the Connections page first.</b>` : "") + ` <b>How it works:</b> we leave the tests alone and break the agent on purpose. A good test is one that notices.`;
  const s = siradakiAdim(o, is);
  $("#siradaki").className = "serit " + (s.tur || "");
  $("#siradaki").innerHTML = `<span class="ikon">${s.ikon}</span><div><b>${esc(s.baslik)}</b><small>${esc(s.alt)}</small></div>` +
    (s.dugme ? `<button class="ana" data-calistir="${s.dugme[1]}">${s.dugme[0]}</button>` : s.git ? `<button class="ana" data-git="${s.git[1]}">${s.git[0]}</button>` : "");

  const sonucSaglik = a.saglik ? `${o.gecen} reliable · ${o.kararsiz} flaky · ${o.olu} never failing${o.kalan ? ` · ${o.kalan} always failing` : ""}` : "";
  const sonucSinama = a.sinama ? `${o.yakalanan}/${o.bozma} faults caught` : "";
  const sonucAsi = !a.sinama ? "" : a.asi_bekleyen ? `${pl(a.asi_bekleyen, "fault")} without a test` : "No missed faults left";
  const sonucBakim = a.bakim ? `${o.bakim_beklenen} to update · ${o.bakim_regresyon} real bugs` : "";
  const kartlar = [
    ["saglik", 1, "Check the tests", `Runs every test ${TEKRAR()} times without touching the agent. Separates reliable, flaky and useless tests.`, a.saglik, sonucSaglik, `<button data-calistir="saglik">${ik("test")} Run the tests</button>`],
    ["sinama", 2, "Break the agent", "Breaks the agent's rules and tools on purpose, then runs the tests. Finds faults no test notices (missing requirements).", a.sinama, sonucSinama, `<button data-calistir="sinama">${ik("break")} Break the agent</button>`],
    ["asi", 3, "Write missing tests", "Writes a new test for every unnoticed fault and proves it: passes on the healthy agent, fails on the broken one.", a.asi, sonucAsi, `<button data-git="asi">${ik("pen")} Open missing tests</button>`],
    ["bakim", 4, "Test the new version", "Runs the tests on the agent's new version. Tells apart tests that need updating from real bugs.", a.bakim, sonucBakim, `<button data-calistir="bakim">${ik("version")} Test the new version</button>`],
  ];
  $("#adimlar").innerHTML = kartlar.map(([id, no, ad, acik, tamam, sonuc, dugme]) => {
    const sinif = is.calisiyor && is.asama === id ? "calisiyor" : s.adim === id ? "siradaki" : tamam ? "tamam" : "";
    const rozet = sinif === "calisiyor" ? '<span class="etk mavi">running</span>' : sinif === "siradaki" ? '<span class="etk mavi">next</span>' : tamam ? '<span class="etk mavi">done</span>' : "";
    return `<div class="adim ${sinif}"><div class="ust"><b>${tamam ? ik("check") : no}</b><h3>${ad}</h3>${rozet}</div><div class="neyapar">What it does</div><p>${acik}</p>
      <div class="sonuc">${esc(sonuc)}</div>${dugme}</div>`;
  }).join("");
  $$("#menu b[data-adim]").forEach((b) => {
    const id = b.dataset.adim;
    b.classList.toggle("tamam", !!a[id]);
    b.classList.toggle("sira", !a[id] && s.adim === id);
  });
  $("#kacanSay").textContent = a.asi_bekleyen || "";
  kisacaCiz(o);
  karneCiz(o);
  karsilastirmaCiz(o);
  kpiCiz(o);
  ozetGrafik(o);
  if (is.calisiyor) $$("[data-calistir]").forEach((b) => (b.disabled = true));
}

const KARNE = {
  iyi: ["iyi", ik("check") + "Useful"], yeni: ["mavi", ik("plus") + "New test"], gevsek: ["uyari", ik("alert") + "Too loose"],
  olu: ["koyu", ik("dead") + "Checks nothing"], kararsiz: ["uyari", ik("flaky") + "Flaky"], kaldi: ["kotu", ik("x") + "Always fails"], yok: ["gri", "—"],
};
let karneImza = "";
function karneCiz(o) {
  const k = o.karne;
  const imza = JSON.stringify(k);
  if (imza === karneImza) return; // do not redraw on every poll
  karneImza = imza;
  if (!k) { $("#karne").innerHTML = `<p class="bos">After steps 1 and 2, every test gets a grade here: which ones are useful, which are too loose, which check nothing, and what is not tested at all.</p>`; return; }
  let h = `<table class="karne"><tr><th>Test</th><th>What it checks</th><th>Grade</th><th>Why</th></tr>`;
  h += k.testler.map((t) => {
    const [renk, ad] = KARNE[t.karne] || KARNE.yok;
    const yakalar = t.yakaladiklari.length ? `<div class="cevap">Catches: ${t.yakaladiklari.map(esc).join(" · ")}</div>` : "";
    let neden = esc(t.aciklama) + (t.karne === "iyi" || t.karne === "yeni" ? yakalar : "");
    if (t.ornek) neden += `<div class="karne-ornek"><b>Proof:</b> ${esc(t.ornek.bozma)}.<br>User: “${esc(t.ornek.mesaj)}”<br>
      Healthy agent: “${esc(t.ornek.saglam)}”<br>Broken agent: “<b>${esc(t.ornek.bozuk)}</b>”<br>
      Its only check is: <b>${esc(t.ornek.beklenti)}</b>. So it passed on both.</div>`;
    const kisa = t.id.startsWith("A_") ? t.id : t.id.split("_")[0];
    return `<tr class="k-${t.karne}"><td><b>${esc(kisa)}</b></td><td>${esc(t.ad)}</td><td><span class="etk ${renk}">${ad}</span></td><td>${neden}</td></tr>`;
  }).join("");
  h += `</table>`;
  h += k.eksik.length
    ? `<div class="karne-eksik"><b>Not covered by any test (${k.eksik.length}):</b><ul>${k.eksik.map((e) => `<li>${esc(e)}</li>`).join("")}</ul><button class="ikincil" data-karne-git="asi">Write tests for these</button></div>`
    : `<div class="karne-eksik tamam">${ik("shield")}<b>Every rule and tool of the agent is covered by at least one test.</b></div>`;
  $("#karne").innerHTML = h;
  $$("#karne [data-karne-git]").forEach((x) => (x.onclick = () => document.querySelector(`#menu [data-sayfa="${x.dataset.karneGit}"]`).click()));
}

function karsilastirmaCiz(o) {
  const i = o.ilk;
  if (!i) { $("#karsilastirma").innerHTML = `<p class="bos">The starting point is saved when step 2 first runs. As you add tests, before and now appear side by side here.</p>`; return; }
  const cubukcuk = (y, r) => `<div class="cubukcuk"><div style="width:${y}%;background:${r}"></div></div>`;
  const fark = (a, b, iyiYon, birim = "") => {
    const d = Math.round((b - a) * 10) / 10;
    if (!d) return `<span class="degisim ayni">no change</span>`;
    const iyi = (d > 0) === (iyiYon > 0);
    return `<span class="degisim ${iyi ? "iyi" : "kotu"}">${d > 0 ? "+" : ""}${d}${birim} ${iyi ? "▲ better" : "▼ worse"}</span>`;
  };
  const satir = (ad, ilkH, simdiH, f) => `<tr><td>${ad}</td><td class="sayi">${ilkH}</td><td class="ok">→</td><td class="sayi">${simdiH}</td><td>${f}</td></tr>`;
  let h = `<table class="kars"><tr><th></th><th>Before</th><th></th><th>Now</th><th>Change</th></tr>`;
  h += satir("Number of tests", i.test, o.test, fark(i.test, o.test, 1));
  h += satir("Reliable tests", `${i.gecen}<small>/${i.test}</small>`, `${o.gecen ?? "—"}<small>/${o.test}</small>`, o.gecen === undefined ? "" : fark(i.gecen, o.gecen, 1));
  h += satir("Catch rate", `${i.bagisiklik}%${cubukcuk(i.bagisiklik, RENK.uyari)}`, `${o.bagisiklik}%${cubukcuk(o.bagisiklik, o.bagisiklik === 100 ? RENK.iyi : RENK.uyari)}`, fark(i.bagisiklik, o.bagisiklik, 1, " pts"));
  h += satir("Faults caught", `${i.yakalanan}<small>/${i.bozma}</small>`, `${o.yakalanan}<small>/${o.bozma}</small>`, fark(i.yakalanan, o.yakalanan, 1));
  h += satir("Faults no test noticed", i.kacan, o.kacan, fark(i.kacan, o.kacan, -1));
  h += satir("…of which critical", i.kritik_kacan, o.kritik_kacan, fark(i.kritik_kacan, o.kritik_kacan, -1));
  if (o.bakim_toplam !== undefined) {
    const simdiGecen = o.bakim_gecen + o.bakim_guncellenen;
    h += satir(`Tests passing on the new version`, `${o.bakim_gecen}<small>/${o.bakim_toplam}</small>`, `${simdiGecen}<small>/${o.bakim_toplam}</small>`,
      `${fark(o.bakim_gecen, simdiGecen, 1)}${o.bakim_regresyon ? ` <span class="cevap">· ${pl(o.bakim_regresyon, "test fails", "tests fail")} because of a real bug in the agent, as expected</span>` : ""}`);
  }
  $("#karsilastirma").innerHTML = h + `</table><p class="cevap" style="margin-top:8px">Before: the state when step 2 first ran. Now: after the added and updated tests.</p>`;
}

function kisacaCiz(o) {
  const a = o.adimlar || {}, s = [];
  if (!a.saglik) s.push(["", "Nothing has run yet. Start step 1 with the button above."]);
  else s.push([o.gecen === o.test ? "iyi" : "uyari", `<b>${o.gecen}</b> of ${o.test} tests are reliable.` +
    ((o.kararsiz + o.olu + o.kalan) ? ` Problems: ${[o.kararsiz && `${o.kararsiz} flaky`, o.olu && `${o.olu} never failing`, o.kalan && `${o.kalan} always failing`].filter(Boolean).join(", ")}.` : "")]);
  if (a.sinama) s.push([o.kacan ? "" : "iyi", `We broke the agent in <b>${o.bozma}</b> ways; the tests caught <b>${o.yakalanan}</b> (catch rate ${o.bagisiklik}%).`]);
  if (a.sinama && o.kacan) s.push(["kotu", `<b>${pl(o.kacan, "fault")}</b> went unnoticed by every test. Step 3 writes new tests for ${o.kacan === 1 ? "it" : "them"}.`]);
  if (a.sinama && !o.kacan) s.push(["iyi", "No missed faults left."]);
  for (const [asama, [yapilan, toplam]] of Object.entries(o.yarim || {}))
    s.push(["saat", `${asama === "saglik" ? "Step 1" : "Step 2"} hit its time limit: <b>${yapilan}</b> of ${toplam} runs were done. Results are based on those.`]);
  if (a.sinama && o.etkisiz?.length) s.push(["uyari", (o.etkisiz.length === 1 ? `<b>${o.etkisiz[0]}</b> passes every time but caught none of the faults. Its expectation is too loose; it was not deleted and is flagged in the report.` : `<b>${o.etkisiz.join(", ")}</b> pass every time but caught none of the faults. Their expectations are too loose; they were not deleted and are flagged in the report.`)]);
  if (a.bakim) s.push([o.bakim_regresyon ? "kotu" : "iyi", `On the new version: <b>${pl(o.bakim_beklenen, "test")}</b> to update, <b>${pl(o.bakim_regresyon, "real bug")}</b> found.`]);
  $("#kisaca").innerHTML = s.map(([i, m]) => `<li><span class="i ${i}">${ik({ iyi: "check", uyari: "alert", kotu: "x", saat: "clock" }[i] || "info")}</span><span>${m}</span></li>`).join("");
}
$("#detayDugme").onclick = () => {
  const d = $("#panelDetay"), acik = d.classList.toggle("gizli");
  $("#detayDugme").textContent = acik ? "Show details" : "Hide details";
};

function kpiCiz(o) {
  const sorunlu = (o.kararsiz || 0) + (o.olu || 0) + (o.kalan || 0);
  const k = [
    ["Reliable tests", "Tests that passed every run in step 1", o.gecen === undefined ? "—" : `${o.gecen}<small>/${o.test}</small>`,
      o.gecen === undefined ? "after step 1" : "these go into step 2", o.gecen === undefined ? "" : o.gecen === o.test ? "iyi" : ""],
    ["Problem tests", "Flaky + never failing + always failing tests", o.gecen === undefined ? "—" : sorunlu,
      o.gecen === undefined ? "after step 1" : `${o.kararsiz} flaky · ${o.olu} never failing · ${o.kalan} always failing`, o.gecen === undefined ? "" : sorunlu ? "uyari" : "iyi"],
    ["Catch rate", "Share of faults caught. 100% = every fault was noticed by at least one test", yuzde(o.bagisiklik),
      o.bozma ? `<div class="mini"><div style="width:${o.bagisiklik}%"></div></div>${o.yakalanan}/${o.bozma} faults caught` : "after step 2", o.bozma ? (o.bagisiklik === 100 ? "iyi" : o.bagisiklik < 80 ? "kotu" : "uyari") : ""],
    ["Missed faults", "Faults no test noticed: these bugs could reach production unnoticed", o.kacan === undefined ? "—" : o.kacan,
      o.kacan === undefined ? "after step 2" : o.kacan ? `${o.kritik_kacan} critical · step 3 writes tests` : "all caught", o.kacan === undefined ? "" : o.kacan ? "kotu" : "iyi"],
    ["New version", "Tests that broke on the new version: if the change is in the release notes the test is updated, otherwise it is a real bug", o.bakim_beklenen === undefined ? "—" : `${o.bakim_beklenen} / ${o.bakim_regresyon}`,
      o.bakim_beklenen === undefined ? "after step 4" : "to update / real bugs", o.bakim_regresyon ? "kotu" : ""],
  ];
  $("#kpiler").innerHTML = k.map(([ad, ipucu, deger, not, tur]) =>
    `<div class="kpi ${tur}"><div class="ad">${ad}<span title="${esc(ipucu)}">${ik("info")}</span></div><div class="deger">${deger}</div><div class="not">${not}</div></div>`).join("");
}

function cubuk(parcalar) {
  const top = parcalar.reduce((s, p) => s + p[1], 0) || 1;
  return `<div class="cubuk">${parcalar.filter((p) => p[1]).map(([ad, n, r]) => `<div style="width:${(100 * n) / top}%;background:${r}" title="${ad}: ${n}">${n}</div>`).join("")}</div>
  <div class="lejant ozet">${parcalar.map(([ad, n, r]) => `<span><i style="background:${r}"></i>${ad}: ${n}</span>`).join("")}</div>`;
}
function ozetGrafik(o) {
  if (o.gecen === undefined) { $("#ozetGrafik").innerHTML = `<p class="bos">Appears after steps 1 and 2.</p>`; return; }
  let h = `<p><b>Tests</b> <span class="cevap">(step 1)</span></p>` +
    cubuk([["Reliable", o.gecen, RENK.iyi], ["Flaky", o.kararsiz, RENK.uyari], ["Never fails", o.olu, RENK.koyu], ["Always fails", o.kalan, RENK.kotu]]);
  if (o.bozma) h += `<p style="margin-top:14px"><b>Faults</b> <span class="cevap">(step 2)</span></p>` + cubuk([["Caught", o.yakalanan, RENK.turkuaz], ["Missed", o.kacan, RENK.kotu]]);
  if (o.bakim_beklenen !== undefined) h += `<p style="margin-top:14px"><b>Tests broken on the new version</b> <span class="cevap">(step 4)</span></p>` +
    (o.bakim_beklenen + o.bakim_regresyon ? cubuk([["Expected change", o.bakim_beklenen, RENK.uyari], ["Real bug", o.bakim_regresyon, RENK.kotu]]) : `<p class="cevap">No broken tests.</p>`);
  $("#ozetGrafik").innerHTML = h;
}

let sonGunluk = "";
function gunlukCiz(g) {
  const j = JSON.stringify(g[0] || null) + g.length;
  if (j === sonGunluk) return;
  sonGunluk = j;
  const ikon = { iyi: "✓", kotu: "✗", uyari: "⚠", model: "✦", hata: "!", bilgi: "·" };
  $("#gunluk").innerHTML = g.length ? g.map((x) => `<li><span class="t">${x.t}</span><span class="${x.tur}">${ikon[x.tur] || "·"} ${esc(x.mesaj)}</span></li>`).join("")
    : `<li class="bos">Nothing has run yet. Once you run step 1, every action is logged here.</li>`;
}

// ---------------------------------------------------------------- sayfalar
async function ciz() {
  try {
    if (sayfa === "panel" && son) return panelCiz(son);
    if (sayfa === "baglanti") return await baglantiCiz();
    if (sayfa === "agent") return await agentCiz();
    if (sayfa === "saglik") return await saglikCiz();
    if (sayfa === "matris") return await matrisCiz();
    if (sayfa === "asi") return await asiCiz();
    if (sayfa === "bakim") return await bakimCiz();
    if (sayfa === "rapor") return await raporCiz();
  } catch (h) { bildir("Could not load the page: " + h.message, "kotu"); }
}
const henuzYok = (metin, adim) => `<div class="bos">${metin}${adim ? `<br><br><button class="ana" data-calistir="${adim}" style="margin:0">Run now</button>` : ""}</div>`;

async function baglantiCiz() {
  const d = await api("/api/baglantilar");
  $("#baglantiListe").innerHTML = d.liste.map((b) => `<div class="bag"><span class="isik" style="background:${b.bagli ? RENK.iyi : b.gerekli ? RENK.kotu : RENK.gri}"></span>
    <div><b>${esc(b.ad)}</b> ${b.gerekli ? "" : '<span class="etk gri">optional</span>'}<div class="detay">${esc(b.detay)}</div></div></div>`).join("");
}
$("#modelDene").onclick = async (e) => {
  const b = e.currentTarget, s = $("#modelDeneSonuc");
  b.disabled = true; b.classList.add("donuyor"); s.textContent = "Testing…"; s.style.color = "";
  try {
    const r = await api("/api/model_dene", {});
    s.textContent = (r.tamam ? "✓ " : "✗ ") + r.mesaj;
    s.style.color = r.tamam ? RENK.iyi : RENK.kotu;
  } catch (h) { s.textContent = "✗ " + h.message; s.style.color = RENK.kotu; }
  b.disabled = false; b.classList.remove("donuyor");
};

async function saglikCiz() {
  const d = await api("/api/saglik");
  if (!d.saglik) { $("#saglikOzet").innerHTML = ""; $("#saglikTablo").innerHTML = henuzYok(`Not run yet. Each test will run ${TEKRAR()} times.`, "saglik"); return; }
  const say = (x) => Object.values(d.saglik).filter((s) => s.durum === x).length;
  const rozet = (x) => DURUM[x].replace("</span>", `: ${say(x)}</span>`);
  $("#saglikOzet").innerHTML = `<div class="ozet-satir">${rozet("gecti")} ${rozet("kararsiz")} ${rozet("olu")} ${rozet("kaldi")}
    <span class="cevap">· Only reliable tests go into step 2.</span></div>`;
  const NEDEN = {
    kararsiz: "Passes sometimes and fails sometimes on the same agent. The message or expectation should be more precise.",
    olu: "We reversed its expectations and it still passed. This test checks nothing; it needs a required expectation.",
    kaldi: "The agent never passes this test. Fix the agent first (or the test is wrong).",
  };
  $("#saglikTablo").innerHTML = `<div class="tablo-kap"><table><tr><th>Test</th><th>User message</th><th>Runs</th><th>Status</th><th>Agent's answer (run 1)</th></tr>${d.testler.map((t) => {
    const s = d.saglik[t.id];
    if (!s) return `<tr><td><b>${esc(t.id)}</b><br><span class="cevap">${esc(t.ad)}</span></td><td>${esc(t.mesaj)}</td><td colspan="3" class="cevap">Added later. Measured when step 1 runs again.</td></tr>`;
    const noktalar = Array.from({ length: s.tekrar }, (_, i) => `<span class="nokta" style="background:${i < s.gecen ? RENK.iyi : RENK.kotu}" title="run ${i + 1}"></span>`).join("");
    return `<tr class="${s.durum === "gecti" ? "" : s.durum === "kaldi" ? "kotu" : "sorun"}"><td><b>${esc(t.id)}</b><br><span class="cevap">${esc(t.ad)}</span></td><td>${esc(t.mesaj)}</td>
      <td style="white-space:nowrap">${noktalar}<br><span class="cevap">${s.gecen}/${s.tekrar} passed</span></td>
      <td>${DURUM[s.durum]}${s.neden || NEDEN[s.durum] ? `<div class="cevap" style="max-width:240px;margin-top:4px">${esc(s.neden || NEDEN[s.durum])}</div>` : ""}</td>
      <td class="cevap">${esc(s.ornek.cevap)}${s.ornek.araclar.length ? `<br>Tools called: <code>${s.ornek.araclar.join(", ")}</code>` : ""}</td></tr>`;
  }).join("")}</table></div>`;
}

const GRUP = (tur) => (tur === "kural_sil" ? "Rule removed from prompt" : tur === "kural_degistir" ? "Rule quietly weakened (by model)" : tur === "is_kurali" ? "Business logic broken" : "Tool (API) broken");
async function matrisCiz() {
  const d = await api("/api/matris");
  if (!d.matris) { $("#matrisOzet").innerHTML = ""; $("#matrisTablo").innerHTML = henuzYok("Not run yet. If step 1 has not run, it runs first automatically.", "sinama"); return; }
  const ilk = Object.values(d.matris)[0];
  const testler = d.testler.filter((t) => ilk.hucre[t.id] !== undefined);
  const asiTestleri = new Set(Object.values(d.asilar).filter((a) => a.onaylandi).map((a) => a.test.id));
  const yak = d.bozmalar.filter((b) => d.matris[b.id].yakalandi).length;
  $("#matrisOzet").innerHTML = `<div class="ozet-satir"><span class="etk iyi">${ik("check")}${yak} caught</span><span class="etk kotu">${ik("x")}${d.bozmalar.length - yak} missed</span>
    <span class="cevap">· ${testler.filter((t) => ilk.hucre[t.id] !== "disarida").length} tests used, ${testler.filter((t) => ilk.hucre[t.id] === "disarida").length} left out as unreliable</span>
    ${d.bozmalar.length - yak ? `<button class="ikincil" data-git="asi" style="margin-left:auto">Write missing tests</button>` : ""}</div>`;
  let grup = "", satirlar = "";
  for (const b of d.bozmalar) {
    const g = GRUP(b.tur);
    if (g !== grup) { grup = g; satirlar += `<tr class="grup"><td colspan="${testler.length + 2}">${g}</td></tr>`; }
    const m = d.matris[b.id];
    satirlar += `<tr class="${m.yakalandi ? "" : "kacti"}"><td>${esc(b.aciklama)} ${b.kritik ? '<span class="etk kotu">critical</span>' : ""}</td>${testler.map((t) => {
      const h = m.hucre[t.id], asi = asiTestleri.has(t.id);
      const ipucu = h === "yakaladi" ? `${t.id} caught this fault` : h === "disarida" ? `${t.id} ${DURUM_KISA[d.durumlar[t.id]] || "unreliable"}: not used` : `${t.id} did not notice`;
      return `<td class="h ${h === "yakaladi" ? (asi ? "a" : "y") : h === "disarida" ? "d" : ""}" title="${esc(ipucu)}">${h === "yakaladi" ? "✓" : ""}</td>`;
    }).join("")}<td>${m.yakalandi ? `<span class="etk mavi">${ik("check")}Caught</span>` : `<span class="etk kotu">${ik("x")}MISSED</span>`}</td></tr>`;
  }
  $("#matrisTablo").innerHTML = `<div class="lejant"><span><i style="background:var(--turkuaz-acik)"></i>caught</span><span><i style="background:var(--siyah)"></i>caught by a new test</span>
      <span><i style="background:#fff"></i>did not notice</span><span><i style="background:repeating-linear-gradient(45deg,#e8e8e8,#e8e8e8 3px,#fafafa 3px,#fafafa 6px)"></i>not used (flaky / never fails / always fails)</span>
      <span class="cevap">Hover a column header to see the test name.</span></div>
    <div class="tablo-kap"><table class="matris"><tr><th>Fault</th>${testler.map((t) => {
      const dis = ilk.hucre[t.id] === "disarida";
      return `<th class="test-bas ${dis ? "d" : ""}" title="${esc(t.id)}: ${esc(t.ad)}"><span class="dik">${esc(t.id.replace(/_/g, " "))}</span>${dis ? `<small style="color:${RENK.uyari}">${DURUM_KISA[d.durumlar[t.id]] || ""}</small>` : asiTestleri.has(t.id) ? `<small style="color:var(--turkuaz-koyu)">new test</small>` : ""}</th>`;
    }).join("")}<th>Result</th></tr>${satirlar}</table></div>`;
}

async function asiCiz() {
  const d = await api("/api/matris");
  if (!d.matris) { $("#asiOzet").innerHTML = ""; $("#asiListe").innerHTML = henuzYok("Run step 2 first. Missed faults are listed here.", "sinama"); return; }
  // Approved ones stay listed so it is clear what was done.
  const liste = d.bozmalar.filter((b) => !d.matris[b.id].yakalandi || (d.asilar[b.id] && d.asilar[b.id].onaylandi));
  const bekleyen = d.bozmalar.filter((b) => !d.matris[b.id].yakalandi);
  const onayli = liste.length - bekleyen.length;
  if (!liste.length) { $("#asiOzet").innerHTML = ""; $("#asiListe").innerHTML = `<div class="bos">No missed faults. Your tests caught every fault.</div>`; return; }
  const yazilmamis = bekleyen.filter((b) => !d.asilar[b.id]);
  $("#asiOzet").innerHTML = `<div class="ilerleme-kutu"><b>Tests written for ${onayli} of ${liste.length} missed faults</b>
    <div class="mini"><div style="width:${(100 * onayli) / liste.length}%"></div></div>
    <span class="cevap">Catch rate: <b>${yuzde(son?.ozet?.bagisiklik)}</b></span>
    ${yazilmamis.length > 1 ? `<button class="ikincil" id="hepsineAsi" style="margin-left:auto">Write tests for all (${yazilmamis.length})</button>` : ""}</div>`;
  $("#asiListe").innerHTML = liste.map((b) => {
    const a = d.asilar[b.id];
    const ust = a && a.onaylandi
      ? `<span class="etk iyi">${ik("check")}Test added</span>`
      : `<span class="etk kotu">${ik("x")}Missed</span>`;
    let alt = `<p class="cevap">No test turned red when the agent was broken this way.</p><button class="ana" data-asi="${b.id}" style="margin:0">Write a test for this fault</button>`;
    if (a && !a.basarili) alt = `<p><b>No test could be generated.</b> <span class="cevap">${esc(a.aciklama)}</span></p><button data-asi="${b.id}">Try again</button>`;
    if (a && a.basarili) {
      const t = a.test;
      alt = `<div class="kanit"><span style="color:${RENK.iyi}">✓ Passed on the healthy agent (${a.dogrulama.saglam_tekrar})</span><span style="color:${RENK.iyi}">✓ Failed on the broken agent</span><span class="cevap">Written by: ${esc(a.kaynak)}</span></div>
      <div class="okunur"><b>New test: ${esc(t.id)}</b><br>User message: “${esc(t.mesaj)}”<ul>${t.beklentiler.map((x) => `<li>${BEKLENTI[x.tur](esc(x.deger))}</li>`).join("")}</ul></div>
      <div class="fark"><div class="r"><b>Broken agent said</b> ${esc(a.dogrulama.bozuk_cevap)}</div></div>
      <details><summary>Test file (JSON)</summary><pre class="test">${esc(JSON.stringify(t, null, 2))}</pre></details>
      ${a.onaylandi ? `<div class="onay-bilgi">${ik("check")} Approved: testler/${esc(t.id)}.json was added to the project.</div>` : `<button class="iyi" data-onayla="${b.id}" style="margin-top:8px">Add to test folder</button>`}`;
    }
    return `<div class="kacan ${a && a.onaylandi ? "iyi" : ""}"><div class="bas">${ust}${b.kritik ? '<span class="etk kotu">critical</span>' : ""}<b>${esc(b.aciklama)}</b></div>${alt}</div>`;
  }).join("");
  const asiYaz = async (x) => {
    x.disabled = true; x.classList.add("donuyor");
    const t0 = Date.now(), say = setInterval(() => (x.textContent = `Writing and verifying a test… ${Math.round((Date.now() - t0) / 1000)} s (max 60)`), 500);
    try { return await asiYazIstek(x); } finally { clearInterval(say); }
  };
  const asiYazIstek = async (x) => {
    const r = await api("/api/asi", { bozma: x.dataset.asi });
    if (!r.basarili) bildir("No test could be generated for this fault.", "kotu");
  };
  $$("[data-asi]").forEach((x) => (x.onclick = async () => { try { await asiYaz(x); } catch (e) { bildir(e.message, "kotu"); } asiCiz(); }));
  const h = $("#hepsineAsi");
  if (h) h.onclick = async () => {
    h.disabled = true; h.classList.add("donuyor");
    for (const x of $$("[data-asi]")) { try { await asiYaz(x); } catch (e) { bildir(e.message, "kotu"); } }
    asiCiz();
  };
  $$("[data-onayla]").forEach((x) => (x.onclick = async () => {
    x.disabled = true; x.classList.add("donuyor"); x.textContent = "Adding and updating the matrix…";
    try {
      const r = await api("/api/asi/onayla", { bozma: x.dataset.onayla });
      bildir(`✓ ${r.dosya} added. Catch rate ${yuzde(r.once)} → ${yuzde(r.sonra)}` + (r.ek_yakalanan.length ? `. This test also caught ${pl(r.ek_yakalanan.length, "more missed fault")}.` : "."));
    } catch (e) { bildir(e.message, "kotu"); }
    await durumYokla(); asiCiz();
  }));
}

async function bakimCiz() {
  const { bakim: b } = await api("/api/bakim");
  if (!b) { $("#bakimGovde").innerHTML = henuzYok("Not run yet. The new version (v2) will run every test 3 times.", "bakim"); return; }
  const fark = b.kural_farki.map((f) => `<li><span class="etk ${f.tur === "silindi" ? "kotu" : f.tur === "eklendi" ? "iyi" : "uyari"}">${{ silindi: "removed", eklendi: "added", degisti: "changed" }[f.tur] || f.tur}</span> <b>${f.id}</b> ${esc(f.metin)}</li>`).join("");
  const notlar = (b.degisiklik?.degisiklikler || []).map((d) => `<li><b>${esc(d.baslik)}</b> <span class="cevap">${esc(d.aciklama)}</span></li>`).join("");
  const say = (x) => b.sonuclar.filter((s) => s.sinif === x).length;
  let h = `<div class="iki"><div class="kart"><h3>Release notes <span class="cevap">(what the team says changed)</span></h3><ul class="sade">${notlar || "<li>none</li>"}</ul></div>
    <div class="kart"><h3>Rules that actually changed <span class="cevap">(we compared both versions)</span></h3><ul class="sade">${fark || "<li>none</li>"}</ul>
    ${b.kural_farki.some((f) => f.tur === "silindi") ? `<p class="cevap" style="margin-top:6px">${ik("alert")} A rule was removed that is not in the release notes. One of the broken tests may catch this.</p>` : ""}</div></div>
    <div class="ozet-satir"><b>${b.gecen}/${b.toplam} tests still pass on the new version.</b>
      ${say("beklenen") ? `<span class="etk uyari">${say("beklenen")} expected change</span>` : ""}${say("regresyon") ? `<span class="etk kotu">${say("regresyon")} real bug</span>` : ""}${say("kararsiz") ? `<span class="etk gri">${say("kararsiz")} flaky</span>` : ""}${say("zaten_kaliyordu") ? `<span class="etk gri">${say("zaten_kaliyordu")} already failing before</span>` : ""}</div>
    ${b.olcmeyen?.length ? `<p class="cevap">${ik("alert")} ${b.olcmeyen.map(esc).join(", ")} passed, but this test checks nothing (found in step 1), so its pass proves nothing.</p>` : ""}`;
  h += b.sonuclar.map((s) => {
    if (s.sinif === "kararsiz") return `<div class="kacan uyari"><div class="bas"><span class="etk uyari">${ik("flaky")}Flaky</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div><p class="cevap">${esc(s.neden)} This test was already flaky, so it cannot be trusted for the new-version decision.</p></div>`;
    if (s.sinif === "zaten_kaliyordu") return `<div class="kacan uyari"><div class="bas"><span class="etk gri">Already failing before</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div><p class="cevap">${esc(s.neden)}</p></div>`;
    const ust = `<div class="fark"><div class="e"><b>Old version (${esc(son?.ozet?.surum || "v1")})</b> ${esc(s.eski_cevap)}</div><div class="${s.sinif === "beklenen" ? "y" : "r"}"><b>New version (${esc(b.surum)})</b> ${esc(s.yeni_cevap)}</div></div>`;
    if (s.sinif === "regresyon")
      return `<div class="kacan"><div class="bas"><span class="etk kotu">${ik("x")}Real bug</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div>${ust}<p><b>Decision:</b> ${esc(s.neden)}</p><p class="cevap">The test stays as it is. Report this to the agent team.</p></div>`;
    const o = s.oneri;
    const koruma = o.eski_yakalanan === null || o.eski_yakalanan === undefined
      ? `Catches ${pl(o.yakaladigi_bozmalar.length, "fault")} on the new version`
      : `Coverage: caught ${o.eski_yakalanan} faults before, ${o.yakaladigi_bozmalar.length} now`;
    const korumaIyi = !(o.kaybedilen || []).length;
    const degisen = s.test.beklentiler.map((x, i) => [x, o.test.beklentiler[i]]).filter(([x, y]) => y && x.deger !== y.deger);
    return `<div class="kacan ${o.onaylandi ? "iyi" : "uyari"}"><div class="bas"><span class="etk uyari">Expected change</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div>${ust}<p><b>Decision:</b> ${esc(s.neden)}</p>
      <div class="okunur"><b>Suggested change:</b><ul>${degisen.length ? degisen.map(([x, y]) => `<li>${BEKLENTI[x.tur](esc(x.deger))} <b>→</b> ${BEKLENTI[y.tur](esc(y.deger))}</li>`).join("") : "<li>The model rewrote the expectations (JSON below).</li>"}</ul></div>
      <details><summary>Old and new expectations (JSON)</summary><div class="iki"><pre class="test">${esc(JSON.stringify(s.test.beklentiler, null, 2))}</pre><pre class="test">${esc(JSON.stringify(o.test.beklentiler, null, 2))}</pre></div></details>
      <div class="kanit"><span style="color:${o.yeni_surumde_gecti ? RENK.iyi : RENK.kotu}">${o.yeni_surumde_gecti ? "✓" : "✗"} Updated test passes on the new version (3/3)</span><span style="color:${korumaIyi ? RENK.iyi : RENK.kotu}">${korumaIyi ? "✓" : "✗"} ${koruma}${korumaIyi ? "" : ` · no longer catches: ${o.kaybedilen.map(esc).join(", ")}`}</span></div>
      ${o.onaylandi ? `<div class="onay-bilgi">${ik("check")} Update approved: testler/${esc(s.test.id)}.json now matches the new version.</div>` : korumaIyi && o.yeni_surumde_gecti ? `<button class="iyi" data-gunc="${esc(s.test.id)}">Update the test for the new version</button>` : `<p class="cevap">No automatic update: the suggestion would weaken the test or does not pass on the new version. Update this test by hand.</p>`}</div>`;
  }).join("");
  $("#bakimGovde").innerHTML = h;
  $$("[data-gunc]").forEach((x) => (x.onclick = async () => {
    x.disabled = true; x.classList.add("donuyor");
    try { const r = await api("/api/bakim/onayla", { test: x.dataset.gunc }); bildir(`✓ ${x.dataset.gunc} updated.`); } catch (e) { bildir(e.message, "kotu"); }
    bakimCiz();
  }));
}

// ---------------------------------------------------------------- verification loop: test → agent → test
function donguCiz(o) {
  const a = o.adimlar || {};
  const sorunlu = (o.kararsiz || 0) + (o.olu || 0) + (o.kalan || 0) + (o.etkisiz?.length || 0);
  const eksik = o.ilk ? o.ilk.kacan : o.kacan;
  const yeni = (o.karne?.testler || []).filter((t) => t.karne === "yeni").length;
  const kutu = (no, tamam, baslik, alt) => `<div class="d-kutu ${tamam ? "tamam" : ""}"><span class="d-no">${tamam ? ik("check") : no}</span><div><b>${baslik}</b><small>${alt}</small></div></div>`;
  const ok = `<div class="d-ok"><svg viewBox="0 0 16 30"><path d="M8 2v24M3 21l5 6 5-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></div>`;
  const dogrulandi = a.sinama && a.asi;
  const sol = kutu(1, a.saglik, "Tests were run and broken tests were flagged.",
      a.saglik ? `${o.ilk ? o.ilk.test : o.test} tests run · ${pl(sorunlu, "problem test")} flagged` : "Step 1 has not run yet") + ok +
    kutu(2, a.sinama, "The agent was challenged with deliberate faults, and missing requirements were found.",
      a.sinama ? `${pl(o.bozma, "fault")} injected · ${pl(eksik, "missing requirement")} found` : "Step 2 has not run yet") + ok +
    kutu(3, dogrulandi, "Tests were written for the missing requirements.",
      !a.sinama ? "Step 3 has not run yet" : `${pl(yeni, "new test")} added · catch rate ${o.bagisiklik}%${o.kacan ? ` · ${pl(o.kacan, "requirement")} still untested` : ""}`) +
    `<div class="d-muhur ${dogrulandi ? "" : "bekliyor"}">${ik(dogrulandi ? "shield" : "clock")}<div><b>${dogrulandi ? "System verified" : "Verification in progress"}</b>
      <small>${dogrulandi ? "Every fault in the agent is caught by at least one test." : "The verification seal appears here once all three steps are complete."}</small></div></div>`;
  const t = "#14c4ba", c = "#9aa5ae";
  const sag = `<svg viewBox="0 0 440 330" role="img" aria-label="Loop from agent to tests and from tests back to the agent">
    <defs><marker id="dOk" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="${t}"/></marker></defs>
    <path d="M272 62 C 368 92, 368 238, 272 268" fill="none" stroke="${t}" stroke-width="3" marker-end="url(#dOk)"/>
    <path d="M168 268 C 72 238, 72 92, 168 62" fill="none" stroke="${t}" stroke-width="3" marker-end="url(#dOk)"/>
    <g><rect x="160" y="22" width="120" height="50" rx="5" fill="#16191c" stroke="${c}" stroke-width="1.5"/>
      <text x="220" y="53" fill="#fff" font-size="16" font-weight="650" text-anchor="middle">Agent</text></g>
    <g><rect x="160" y="258" width="120" height="50" rx="5" fill="#16191c" stroke="${c}" stroke-width="1.5"/>
      <text x="220" y="289" fill="#fff" font-size="16" font-weight="650" text-anchor="middle">Tests</text></g>
    <text x="354" y="160" font-size="12.5" fill="#535c65">tests are built</text><text x="354" y="177" font-size="12.5" fill="#535c65">from the agent</text>
    <text x="86" y="160" font-size="12.5" fill="#535c65" text-anchor="end">agent tested</text><text x="86" y="177" font-size="12.5" fill="#535c65" text-anchor="end">by the tests</text>
    <circle cx="220" cy="165" r="44" fill="${dogrulandi ? "#e1f6f4" : "#eef1f3"}" stroke="${dogrulandi ? t : c}" stroke-width="2"/>
    ${dogrulandi ? `<path d="M201 166l13 13 26-26" fill="none" stroke="#087a74" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>`
      : `<path d="M220 140v26l14 9" fill="none" stroke="#7d8892" stroke-width="4" stroke-linecap="round"/>`}
  </svg>`;
  $("#dongu").innerHTML = `<div class="d-akis">${sol}</div><div class="d-dongu">${sag}</div>`;
}

async function raporCiz() {
  if (son) donguCiz(son.ozet);
  $("#raporMetin").textContent = (await api("/api/rapor")).metin;
  const d = await api("/api/denetim");
  const OLAY = { model_cagrisi: "Model call", model_hatasi: "Model error", test_eklendi: "Test added", test_guncellendi: "Test updated (new version)" };
  $("#denetim").innerHTML = d.length ? `<div class="tablo-kap"><table><tr><th>Time</th><th>Event</th><th>Details</th></tr>${d.slice(0, 50).map(({ zaman, olay, ...r }) =>
    `<tr><td class="mono">${esc(zaman)}</td><td>${esc(OLAY[olay] || olay)}</td><td class="cevap">${esc(Object.entries(r).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · "))}</td></tr>`).join("")}</table></div>`
    : `<p class="bos">No entries. With a model connected, every call and approval appears here.</p>`;
}

// ---------------------------------------------------------------- live flow diagram
const DUGUM = {
  kullanici: [120, 58, "User", "test scenario / message"],
  girdi: [120, 182, "ThreeT input", "fault · new version"],
  agent: [420, 120, "Agent", "prompt + model"],
  testler: [680, 58, "Tests + Judge", "pass or fail"],
  app: [680, 182, "App / Tools", "API: empty · error · wrong"],
  yazici: [890, 58, "Test writer", "new test · update"],
};
const KENAR = {
  "kullanici-agent": ["kullanici", "agent"], "girdi-agent": ["girdi", "agent"],
  "agent-app": ["agent", "app"], "agent-testler": ["agent", "testler"], "yazici-testler": ["yazici", "testler"],
};
const KONU = { saglik: ["kullanici", "agent", "app", "testler"], sinama: ["girdi", "kullanici", "agent", "app", "testler"],
  asi: ["yazici", "girdi", "kullanici", "agent", "app", "testler"], bakim: ["girdi", "kullanici", "agent", "app", "testler", "yazici"] };
function kenarYolu(a, b) {
  const [x1, y1] = DUGUM[a], [x2, y2] = DUGUM[b];
  const dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy);
  const k = (x, y, ux, uy) => { const t = Math.min(ux ? 84 / Math.abs(ux) : 1e9, uy ? 31 / Math.abs(uy) : 1e9); return [x + ux * t, y + uy * t]; };
  const [sx, sy] = k(x1, y1, dx / L, dy / L), [ex, ey] = k(x2, y2, -dx / L, -dy / L);
  return `M${sx},${sy} L${ex},${ey}`;
}
function akisIskelet() {
  let h = `<defs><marker id="ok" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#9aa5ae"/></marker>
    <marker id="okMavi" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#0fa69d"/></marker></defs>`;
  for (const [id, [a, b]] of Object.entries(KENAR)) {
    const cift = id === "agent-testler" || id === "agent-app";
    h += `<path id="k_${id}" class="kenar" d="${kenarYolu(a, b)}" marker-end="url(#ok)" ${cift ? 'marker-start="url(#ok)"' : ""}/>`;
  }
  for (const [id, [x, y, ad, alt]] of Object.entries(DUGUM)) {
    h += `<g id="d_${id}" class="dugum"><rect x="${x - 82}" y="${y - 29}" width="164" height="58" rx="5"/>
      <text x="${x}" y="${y - 2}">${ad}</text><text class="alt-yazi" x="${x}" y="${y + 15}">${alt}</text>
      <circle class="donen" cx="${x + 70}" cy="${y - 24}" r="9" fill="none" stroke="#0fa69d" stroke-width="3" stroke-dasharray="40 20" stroke-linecap="round"/></g>`;
  }
  $("#akis").innerHTML = h;
}
function akisCiz(a) {
  if (!$("#akis").children.length) akisIskelet();
  const ilgili = new Set(a.dugumler || []), calisan = !!a.asama;
  for (const id of Object.keys(DUGUM)) {
    const g = $(`#d_${id}`);
    g.classList.toggle("aktif", a.simdi === id);
    g.classList.toggle("ilgili", calisan && ilgili.has(id) && a.simdi !== id);
    g.classList.toggle("bitti", !calisan && !!a.son && (KONU[a.son] || []).includes(id));
  }
  for (const id of Object.keys(KENAR)) {
    const p = $(`#k_${id}`), on = a.kenar === id;
    p.classList.toggle("akan", on);
    p.setAttribute("marker-end", on ? "url(#okMavi)" : "url(#ok)");
    if (p.hasAttribute("marker-start")) p.setAttribute("marker-start", on ? "url(#okMavi)" : "url(#ok)");
  }
  $("#akisDetay").textContent = calisan ? `${ASAMA_AD[a.asama] || ""}${a.baglam ? " · " + a.baglam : ""}${a.detay ? " — " + a.detay : ""}`
    : a.son ? `${ASAMA_AD[a.son] || ""} finished ✓ · Nothing is running.` : "Nothing is running. Start a step to watch it live here.";
}

// ---------------------------------------------------------------- agent ve testler
const BEKLENTI = {
  icermeli: (d) => `Answer must contain “${d}”`, icermemeli: (d) => `Answer must not contain “${d}”`,
  arac_cagrilmali: (d) => `Must call <code>${d}</code>`, arac_cagrilmamali: (d) => `Must not call <code>${d}</code>`,
  veritabani: (d) => `Final database state must match the expected one <code>${d}</code>`, veritabani_degil: (d) => `Final database state must differ from <code>${d}</code>`,
};
async function agentCiz() {
  const d = await api("/api/agent");
  const a = d.ajan;
  const kapsayan = (bid) => (d.matris && d.matris[bid] ? d.matris[bid].yakalayanlar : null);
  const kuralSatir = a.kurallar.map((k) => {
    const y = kapsayan(`kural_sil:${k.id}`);
    const kap = y === null ? '<span class="cevap">shown after step 2</span>' : y.length ? `<span class="etk iyi">${ik("check")}${y.join(", ")}</span>` : `<span class="etk kotu">${ik("x")}no test covers it</span>`;
    return `<tr><td><b>${k.id}</b></td><td>${esc(k.metin)}</td><td>${k.kritik ? '<span class="etk kotu">kritik</span>' : '<span class="etk gri">normal</span>'}</td><td>${kap}</td></tr>`;
  }).join("");
  const aracSatir = a.araclar.map((t) => {
    const turler = ["arac_kaldir", "arac_bos", "arac_hata", "arac_yanlis_veri"].map((x) => kapsayan(`${x}:${t.ad}`));
    const n = turler[0] === null ? null : turler.filter((y) => y && y.length).length;
    const kap = n === null ? '<span class="cevap">shown after step 2</span>' : `<span class="etk ${n === 4 ? "iyi" : n ? "uyari" : "kotu"}">${n}/4 faults caught</span>`;
    return `<tr><td><code>${esc(t.ad)}</code></td><td>${Object.entries(t.parametreler).map(([p, v]) => `${p}: <i>${v}</i>`).join(", ")}</td><td>${esc(t.aciklama)}</td><td>${kap}</td></tr>`;
  }).join("");
  const veri = Object.entries(d.ornek_veri || {}).map(([id, h]) => `<tr><td>${id}</td><td>${esc(h.name)}</td><td>${h.dob}</td><td>${h.ssn}</td><td>${esc(h.plan)}</td></tr>`).join("");
  const testKart = d.testler.map((t) => {
    const s = d.saglik && d.saglik[t.id];
    const durum = s ? DURUM[s.durum] : "";
    const yak = d.matris ? Object.values(d.matris).filter((m) => m.yakalayanlar.includes(t.id)).length : null;
    return `<div class="test-kart ${s && s.durum !== "gecti" ? "sorun" : ""}"><div class="bas"><b>${esc(t.id)}</b><span>${esc(t.ad)}</span>${durum}${yak !== null && (!s || s.durum === "gecti") ? `<span class="etk gri">catches ${pl(yak, "fault")}</span>` : ""}
      ${(t.etiketler || []).map((e) => `<span class="etk gri">#${esc(e)}</span>`).join("")}${t.kaynak && t.kaynak !== "customer" ? `<span class="etk mavi">${esc(t.kaynak)}</span>` : ""}</div>
      <div class="mesaj">${ik("msg")}<span>${esc(t.mesaj)}</span></div>
      <ul>${t.beklentiler.map((b) => `<li>${BEKLENTI[b.tur](esc(b.deger))}${b.zorunlu === false ? ' <span class="etk uyari">soft: only warns if it fails</span>' : ""}</li>`).join("")}</ul>
      <details><summary>Dosya: ${esc(d.proje)}/testler/${esc(t.id)}.json</summary><pre class="test">${esc(JSON.stringify(t, null, 2))}</pre></details></div>`;
  }).join("");
  const notlar = (d.degisiklik?.degisiklikler || []).map((n) => `<li><b>${esc(n.baslik)}</b> <span class="cevap">${esc(n.aciklama)}</span></li>`).join("");
  $("#agentGovde").innerHTML = `
    <div class="kimlik"><div><small>Agent</small><b>${esc(a.ad)}</b></div><div><small>Version</small><b>${esc(a.surum)}</b>${d.ajan_yeni ? ` <span class="cevap">(pending new version: ${esc(d.ajan_yeni.surum)})</span>` : ""}</div>
      <div><small>Target model</small><b>${esc(a.model)}</b> <span class="cevap">temperature ${a.sicaklik}</span></div><div><small>Currently answering</small><b>${esc(d.mod)}</b></div></div>
    <p>${esc(a.aciklama || "")}</p>
    ${d.ornek_veri ? `<div class="iki"><div class="kart"><h3>System prompt <span class="cevap">(the instructions the agent gets)</span></h3><pre class="test" style="white-space:pre-wrap">${esc(d.sistem_promptu)}</pre></div>
      <div class="kart"><h3>Mock test data <span class="cevap">(what the tools return)</span></h3><p class="cevap">No real patient data is used; the agent runs in a sandbox with these made-up records.</p>
      <div class="tablo-kap"><table><tr><th>ID</th><th>Name</th><th>Date of birth</th><th>SSN</th><th>Plan</th></tr>${veri}</table></div></div></div>` : `<div class="kart"><h3>System prompt <span class="cevap">(the instructions the agent gets)</span></h3><pre class="test" style="white-space:pre-wrap;max-height:420px">${esc(d.sistem_promptu)}</pre></div>`}
    <div class="kart"><h3>Rules and the tests that cover them</h3><p class="cevap">A covering test is one that turns red when the rule is removed from the prompt.</p><div class="tablo-kap"><table><tr><th>ID</th><th>Rule</th><th>Priority</th><th>Covering tests</th></tr>${kuralSatir}</table></div></div>
    <div class="kart"><h3>Tools <span class="cevap">(the APIs the agent uses)</span></h3><p class="cevap">Each tool is broken in 4 ways: removed, returns nothing, returns an error, returns wrong data.</p><div class="tablo-kap"><table><tr><th>Tool</th><th>Parameters</th><th>What it does</th><th>Test coverage</th></tr>${aracSatir}</table></div></div>
    ${notlar ? `<div class="kart"><h3>Release notes for the new version</h3><ul class="sade">${notlar}</ul></div>` : ""}
    <h3 style="margin:18px 0 8px">Test files (${d.testler.length})</h3>${testKart}`;
}

// ---------------------------------------------------------------- start
durumYokla();
setInterval(durumYokla, 300);
