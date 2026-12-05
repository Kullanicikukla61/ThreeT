// AjanSınav paneli (bağımlılıksız, düz JavaScript)
const $ = (s, k = document) => k.querySelector(s);
const $$ = (s, k = document) => [...k.querySelectorAll(s)];
const ik = (ad) => `<svg class="ik" aria-hidden="true"><use href="#i-${ad}"/></svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const RENK = { iyi: "#237a3b", kotu: "#b8322b", uyari: "#c99000", gri: "#9aa4ad", koyu: "#16191c", turkuaz: "#14c4ba" };
const DURUM = {
  gecti: `<span class="etk iyi">${ik("check")}Güvenilir</span>`, kararsiz: `<span class="etk uyari">${ik("flaky")}Bazen geçiyor</span>`,
  kaldi: `<span class="etk kotu">${ik("x")}Hep kalıyor</span>`, olu: `<span class="etk koyu">${ik("dead")}Hiç kalmıyor</span>`,
};
const DURUM_KISA = { kararsiz: "bazen geçen", olu: "hiç kalmayan", kaldi: "kalıyor" };
const ASAMA_AD = { saglik: "1 · Testleri kontrol et", sinama: "2 · Agent'ı boz, testleri dene", asi: "3 · Eksik testleri yaz", bakim: "4 · Yeni sürüm" };
let sayfa = "panel", calisiyordu = false, son = null, sonOzetJson = "";

async function api(yol, govde) {
  const r = await fetch(yol, govde ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(govde) } : {});
  const j = await r.json();
  if (!r.ok) throw new Error(j.hata || "Hata");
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
const yuzde = (x) => (x === undefined || x === null ? "—" : `%${x}`);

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
  try { await api("/api/proje", { ad: e.target.value }); karneImza = ""; bildir("Agent değişti. 1. adımdan başlayabilirsiniz."); }
  catch (h) { bildir(h.message, "kotu"); }
  await durumYokla(); git("panel");
};
projeleriCiz();

$("#sifirla").onclick = async () => {
  if (!confirm("Demo baştan başlasın mı?\n\nSonradan eklenen testler ve yeni sürüm güncellemeleri silinir, örnek testler ilk haline döner, tüm sonuçlar temizlenir.")) return;
  try { await api("/api/sifirla", {}); bildir("Demo sıfırlandı. 1. adımdan başlayabilirsiniz."); } catch (h) { bildir(h.message, "kotu"); }
  sonOzetJson = ""; durumYokla(); ciz();
};

// ---------------------------------------------------------------- durum yoklama (700 ms)
async function durumYokla() {
  let d;
  try { d = await api("/api/durum"); } catch { $("#akisDetay").textContent = "Panel sunucusuna ulaşılamıyor. baslat.bat penceresi açık mı?"; return; }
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
    $("#isYazi").textContent = { saglik: `1 · Testleri kontrol et: testler ${TEKRAR()}'er kez çalışıyor`, sinama: "2 · Agent'ı boz, testleri dene: agent bozuluyor, testler deneniyor", bakim: "4 · Yeni sürüm: yeni sürüm test ediliyor" }[is.asama] + ` · %${is.ilerleme}`;
    $$("[data-calistir]").forEach((b) => { b.disabled = true; b.classList.toggle("donuyor", b.dataset.calistir === is.asama); });
    calisiyordu = true;
  } else {
    $$("[data-calistir]").forEach((b) => { b.disabled = false; b.classList.remove("donuyor"); });
    if (calisiyordu) {
      calisiyordu = false;
      const hata = (is.mesaj || "").startsWith("Hata");
      $("#isYazi").textContent = hata ? is.mesaj : `${ASAMA_AD[is.asama] || ""} bitti ✓`;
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
    e.innerHTML = "Çevrimdışı yedek<small>Model bağlı değil, agent simüle ediliyor</small>";
    e.className = "model kapali";
    e.title = ".env içine LLM_API_KEY yazılınca canlı modele geçer";
  } else {
    e.innerHTML = `${esc(m.saglayici)} bağlı<small>${esc(m.model)}${m.hata ? ` · ${m.hata} çağrı başarısız` : ""}</small>`;
    e.className = "model " + (m.hata ? "sorunlu" : "canli");
    e.title = m.hata ? `Başarısız çağrılarda o koşu çevrimdışı yedekle tamamlandı. Son hata: ${m.son_hata}` : "Model cevap veriyor";
  }
}

// ---------------------------------------------------------------- panel: sıradaki adım, adım kartları, KPI
function siradakiAdim(o, is) {
  const a = o.adimlar || {};
  if (is.calisiyor) return { tur: "", ikon: ik("clock"), baslik: `${ASAMA_AD[is.asama]} çalışıyor…`, alt: "Üstteki şemada hangi parçanın çalıştığını canlı görebilirsiniz." };
  if (!a.saglik) return { adim: "saglik", ikon: ik("test"), baslik: "Sıradaki: 1 · Testleri kontrol et", alt: "Önce testlerin kendisine güvenebilir miyiz, ona bakalım.", dugme: [`Her testi ${TEKRAR()} kez çalıştır`, "saglik"] };
  if (!a.sinama) return { adim: "sinama", ikon: ik("break"), baslik: "Sıradaki: 2 · Agent'ı boz, testleri dene", alt: o.kalan ? `Not: ${o.kalan} test agent'ta zaten kalıyor. Yine de devam edebilirsiniz; o testler 2. adıma alınmaz.` : "Agent'ı bilerek bozalım; testler fark ediyor mu görelim.", dugme: ["Agent'ı boz, testleri çalıştır", "sinama"] };
  if (a.asi_bekleyen) return { adim: "asi", tur: "uyari", ikon: ik("pen"), baslik: `Sıradaki: 3 · ${a.asi_bekleyen} eksik ister için test yazın`, alt: "Hiçbir testin fark etmediği bozmalar var. Her biri için test yazıp kanıtlayacağız.", git: ["Eksik testleri yaz", "asi"] };
  if (!a.bakim) return { adim: "bakim", ikon: ik("version"), baslik: "Sıradaki: 4 · Yeni sürüm", alt: "Agent'ın yeni sürümü geldi. Hangi testler güncellenmeli, hangisi gerçek hata gösteriyor?", dugme: ["Yeni sürümü testlerle çalıştır", "bakim"] };
  return { tur: "bitti", ikon: ik("shield"), baslik: "Dört adım da bitti", alt: "Sonuç sayfasında sistemin nasıl doğrulandığı ve test dokümanı var.", git: ["Sonucu gör", "rapor"] };
}

function panelCiz(d) {
  const o = d.ozet, a = o.adimlar || {}, is = d.is;
  const testYazi = o.olcekli ? `${o.test} test (klasördeki ${o.klasor_test} testten, her aşama birkaç dakikada bitsin diye seçilmiş sabit set)` : `${o.test} test`;
  $("#panelAlt").innerHTML = `Test edilen agent: <b>${esc(o.agent)}</b> (${esc(o.surum)}) · ${testYazi}.` +
    (o.canli_gerekli && !son?.model?.canli ? ` <b style="color:var(--kotu)">Bu agent gerçek model ister: önce Bağlantı sayfasından modeli bağlayın.</b>` : "") + ` <b>Nasıl çalışır:</b> testlere dokunmayız, agent'ı bilerek bozarız. Bozukluğu fark eden test iyi testtir.`;
  const s = siradakiAdim(o, is);
  $("#siradaki").className = "serit " + (s.tur || "");
  $("#siradaki").innerHTML = `<span class="ikon">${s.ikon}</span><div><b>${esc(s.baslik)}</b><small>${esc(s.alt)}</small></div>` +
    (s.dugme ? `<button class="ana" data-calistir="${s.dugme[1]}">${s.dugme[0]}</button>` : s.git ? `<button class="ana" data-git="${s.git[1]}">${s.git[0]}</button>` : "");

  const sonucSaglik = a.saglik ? `${o.gecen} güvenilir · ${o.kararsiz} bazen geçen · ${o.olu} hiç kalmayan${o.kalan ? ` · ${o.kalan} kalıyor` : ""}` : "";
  const sonucSinama = a.sinama ? `${o.yakalanan}/${o.bozma} bozma yakalandı` : "";
  const sonucAsi = !a.sinama ? "" : a.asi_bekleyen ? `${a.asi_bekleyen} bozma için test yazılmalı` : "Yakalanmayan bozma kalmadı";
  const sonucBakim = a.bakim ? `${o.bakim_beklenen} güncellenecek · ${o.bakim_regresyon} gerçek hata` : "";
  const kartlar = [
    ["saglik", 1, "Testleri kontrol et", `Agent'a dokunmadan her testi ${TEKRAR()} kez çalıştırır. Güvenilir, kararsız ve hiçbir şey ölçmeyen testleri ayırır.`, a.saglik, sonucSaglik, `<button data-calistir="saglik">${ik("test")} Testleri çalıştır</button>`],
    ["sinama", 2, "Agent'ı boz, testleri dene", "Agent'ın kurallarını ve araçlarını bilerek bozar. Hiçbir testin fark etmediği bozukluğu (eksik isteri) bulur.", a.sinama, sonucSinama, `<button data-calistir="sinama">${ik("break")} Agent'ı boz ve dene</button>`],
    ["asi", 3, "Eksik testleri yaz", "Fark edilmeyen her bozukluk için yeni test yazar. Düzgün agent'ta geçtiğini, bozukta kaldığını kanıtlar.", a.asi, sonucAsi, `<button data-git="asi">${ik("pen")} Eksik testleri aç</button>`],
    ["bakim", 4, "Yeni sürümü dene", "Agent'ın yeni sürümünü testlerle çalıştırır. Kırılan test güncellenmeli mi, gerçek hata mı, ayırır.", a.bakim, sonucBakim, `<button data-calistir="bakim">${ik("version")} Yeni sürümü dene</button>`],
  ];
  $("#adimlar").innerHTML = kartlar.map(([id, no, ad, acik, tamam, sonuc, dugme]) => {
    const sinif = is.calisiyor && is.asama === id ? "calisiyor" : s.adim === id ? "siradaki" : tamam ? "tamam" : "";
    const rozet = sinif === "calisiyor" ? '<span class="etk mavi">çalışıyor</span>' : sinif === "siradaki" ? '<span class="etk mavi">sıradaki</span>' : tamam ? '<span class="etk mavi">bitti</span>' : "";
    return `<div class="adim ${sinif}"><div class="ust"><b>${tamam ? ik("check") : no}</b><h3>${ad}</h3>${rozet}</div><div class="neyapar">Ne yapar?</div><p>${acik}</p>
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
  iyi: ["iyi", ik("check") + "İşe yarıyor"], yeni: ["mavi", ik("plus") + "Yeni test"], gevsek: ["uyari", ik("alert") + "Gevşek"],
  olu: ["koyu", ik("dead") + "Hiçbir şey ölçmüyor"], kararsiz: ["uyari", ik("flaky") + "Bazen geçiyor"], kaldi: ["kotu", ik("x") + "Hep kalıyor"], yok: ["gri", "—"],
};
let karneImza = "";
function karneCiz(o) {
  const k = o.karne;
  const imza = JSON.stringify(k);
  if (imza === karneImza) return; // her yoklamada yeniden çizip ekranı titretmesin
  karneImza = imza;
  if (!k) { $("#karne").innerHTML = `<p class="bos">1. ve 2. adımı çalıştırınca her testin karnesi burada görünür: hangisi işe yarıyor, hangisi gevşek, hangisi hiçbir şey ölçmüyor, neler hiç test edilmiyor.</p>`; return; }
  let h = `<table class="karne"><tr><th>Test</th><th>Ne kontrol ediyor</th><th>Karne</th><th>Neden</th></tr>`;
  h += k.testler.map((t) => {
    const [renk, ad] = KARNE[t.karne] || KARNE.yok;
    const yakalar = t.yakaladiklari.length ? `<div class="cevap">Yakaladıkları: ${t.yakaladiklari.map(esc).join(" · ")}</div>` : "";
    let neden = esc(t.aciklama) + (t.karne === "iyi" || t.karne === "yeni" ? yakalar : "");
    if (t.ornek) neden += `<div class="karne-ornek"><b>Kanıt:</b> ${esc(t.ornek.bozma)}.<br>Kullanıcı: “${esc(t.ornek.mesaj)}”<br>
      Düzgün agent: “${esc(t.ornek.saglam)}”<br>Bozuk agent: “<b>${esc(t.ornek.bozuk)}</b>”<br>
      Test sadece <code>${esc(t.ornek.beklenti)}</code> kontrol ettiği için ikisinde de geçti.</div>`;
    const kisa = t.id.startsWith("A_") ? t.id : t.id.split("_")[0];
    return `<tr class="k-${t.karne}"><td><b>${esc(kisa)}</b></td><td>${esc(t.ad)}</td><td><span class="etk ${renk}">${ad}</span></td><td>${neden}</td></tr>`;
  }).join("");
  h += `</table>`;
  h += k.eksik.length
    ? `<div class="karne-eksik"><b>Hiçbir testin bakmadığı durumlar (${k.eksik.length}):</b><ul>${k.eksik.map((e) => `<li>${esc(e)}</li>`).join("")}</ul><button class="ikincil" data-karne-git="asi">Bunlara test yaz</button></div>`
    : `<div class="karne-eksik tamam">${ik("shield")}<b>Agent'ın her kuralı ve aracı en az bir testle korunuyor.</b></div>`;
  $("#karne").innerHTML = h;
  $$("#karne [data-karne-git]").forEach((x) => (x.onclick = () => document.querySelector(`#menu [data-sayfa="${x.dataset.karneGit}"]`).click()));
}

function karsilastirmaCiz(o) {
  const i = o.ilk;
  if (!i) { $("#karsilastirma").innerHTML = `<p class="bos">2. adımı çalıştırınca ilk durum kaydedilir. Sonra yeni testler ekledikçe ilk hal ile şimdiki hal burada yan yana görünür.</p>`; return; }
  const cubukcuk = (y, r) => `<div class="cubukcuk"><div style="width:${y}%;background:${r}"></div></div>`;
  const fark = (a, b, iyiYon, birim = "") => {
    const d = Math.round((b - a) * 10) / 10;
    if (!d) return `<span class="degisim ayni">değişmedi</span>`;
    const iyi = (d > 0) === (iyiYon > 0);
    return `<span class="degisim ${iyi ? "iyi" : "kotu"}">${d > 0 ? "+" : ""}${d}${birim} ${iyi ? "▲ iyileşti" : "▼ kötüleşti"}</span>`;
  };
  const satir = (ad, ilkH, simdiH, f) => `<tr><td>${ad}</td><td class="sayi">${ilkH}</td><td class="ok">→</td><td class="sayi">${simdiH}</td><td>${f}</td></tr>`;
  let h = `<table class="kars"><tr><th></th><th>İlk hal</th><th></th><th>Şimdi</th><th>Fark</th></tr>`;
  h += satir("Test sayısı", i.test, o.test, fark(i.test, o.test, 1));
  h += satir("Güvenilir test", `${i.gecen}<small>/${i.test}</small>`, `${o.gecen ?? "—"}<small>/${o.test}</small>`, o.gecen === undefined ? "" : fark(i.gecen, o.gecen, 1));
  h += satir("Yakalama oranı", `%${i.bagisiklik}${cubukcuk(i.bagisiklik, RENK.uyari)}`, `%${o.bagisiklik}${cubukcuk(o.bagisiklik, o.bagisiklik === 100 ? RENK.iyi : RENK.uyari)}`, fark(i.bagisiklik, o.bagisiklik, 1, " puan"));
  h += satir("Yakalanan bozma", `${i.yakalanan}<small>/${i.bozma}</small>`, `${o.yakalanan}<small>/${o.bozma}</small>`, fark(i.yakalanan, o.yakalanan, 1));
  h += satir("Hiçbir testin fark etmediği bozma", i.kacan, o.kacan, fark(i.kacan, o.kacan, -1));
  h += satir("…bunlardan kritik olan", i.kritik_kacan, o.kritik_kacan, fark(i.kritik_kacan, o.kritik_kacan, -1));
  if (o.bakim_toplam !== undefined) {
    const simdiGecen = o.bakim_gecen + o.bakim_guncellenen;
    h += satir(`Yeni sürümde geçen test`, `${o.bakim_gecen}<small>/${o.bakim_toplam}</small>`, `${simdiGecen}<small>/${o.bakim_toplam}</small>`,
      `${fark(o.bakim_gecen, simdiGecen, 1)}${o.bakim_regresyon ? ` <span class="cevap">· ${o.bakim_regresyon} test agent'taki gerçek hata yüzünden kalıyor (doğrusu bu)</span>` : ""}`);
  }
  $("#karsilastirma").innerHTML = h + `</table><p class="cevap" style="margin-top:8px">İlk hal: 2. adım ilk çalıştığındaki durum. Şimdi: eklenen ve güncellenen testlerden sonraki durum.</p>`;
}

function kisacaCiz(o) {
  const a = o.adimlar || {}, s = [];
  if (!a.saglik) s.push(["", "Henüz hiçbir şey çalışmadı. Yukarıdaki düğmeyle 1. adımı başlatın."]);
  else s.push([o.gecen === o.test ? "iyi" : "uyari", `${o.test} testin <b>${o.gecen}</b> tanesi güvenilir.` +
    ((o.kararsiz + o.olu + o.kalan) ? ` Sorunlu: ${[o.kararsiz && `${o.kararsiz} bazen geçen`, o.olu && `${o.olu} hiç kalmayan`, o.kalan && `${o.kalan} kalıyor`].filter(Boolean).join(", ")}.` : "")]);
  if (a.sinama) s.push([o.kacan ? "" : "iyi", `Agent'ı <b>${o.bozma}</b> farklı şekilde bozduk, testler <b>${o.yakalanan}</b> tanesini yakaladı (yakalama oranı %${o.bagisiklik}).`]);
  if (a.sinama && o.kacan) s.push(["kotu", `<b>${o.kacan}</b> bozmayı hiçbir test fark etmedi. 3. adımda bunlara yeni test yazılır.`]);
  if (a.sinama && !o.kacan) s.push(["iyi", "Yakalanmayan bozma kalmadı."]);
  for (const [asama, [yapilan, toplam]] of Object.entries(o.yarim || {}))
    s.push(["saat", `${asama === "saglik" ? "1. adımda" : "2. adımda"} süre sınırı doldu: ${toplam} koşunun <b>${yapilan}</b> tanesi yapıldı. Sonuçlar bu kadarına göre.`]);
  if (a.sinama && o.etkisiz?.length) s.push(["uyari", `<b>${o.etkisiz.join(", ")}</b> her seferinde geçiyor ama agent'ın hiçbir bozulmasını yakalamadı. Beklentisi çok gevşek; silinmedi, raporda uyarı olarak duruyor.`]);
  if (a.bakim) s.push([o.bakim_regresyon ? "kotu" : "iyi", `Yeni sürümde <b>${o.bakim_beklenen}</b> test güncellenmeli, <b>${o.bakim_regresyon}</b> gerçek hata var.`]);
  $("#kisaca").innerHTML = s.map(([i, m]) => `<li><span class="i ${i}">${ik({ iyi: "check", uyari: "alert", kotu: "x", saat: "clock" }[i] || "info")}</span><span>${m}</span></li>`).join("");
}
$("#detayDugme").onclick = () => {
  const d = $("#panelDetay"), acik = d.classList.toggle("gizli");
  $("#detayDugme").textContent = acik ? "Ayrıntıları göster" : "Ayrıntıları gizle";
};

function kpiCiz(o) {
  const sorunlu = (o.kararsiz || 0) + (o.olu || 0) + (o.kalan || 0);
  const k = [
    ["Güvenilir test", "1. adımda her denemede geçen testler", o.gecen === undefined ? "—" : `${o.gecen}<small>/${o.test}</small>`,
      o.gecen === undefined ? "1. adımdan sonra" : "2. adıma bunlar girer", o.gecen === undefined ? "" : o.gecen === o.test ? "iyi" : ""],
    ["Sorunlu test", "Bazen geçen + hiç kalmayan + hep kalan testler", o.gecen === undefined ? "—" : sorunlu,
      o.gecen === undefined ? "1. adımdan sonra" : `${o.kararsiz} bazen geçen · ${o.olu} hiç kalmayan · ${o.kalan} kalıyor`, o.gecen === undefined ? "" : sorunlu ? "uyari" : "iyi"],
    ["Yakalama oranı", "Yakalanan bozmaların yüzdesi. %100 = her bozmayı en az bir test fark etti", yuzde(o.bagisiklik),
      o.bozma ? `<div class="mini"><div style="width:${o.bagisiklik}%"></div></div>${o.yakalanan}/${o.bozma} bozma yakalandı` : "2. adımdan sonra", o.bozma ? (o.bagisiklik === 100 ? "iyi" : o.bagisiklik < 80 ? "kotu" : "uyari") : ""],
    ["Yakalanmayan bozma", "Hiçbir testin fark etmediği bozmalar: bu hatalar canlıya sessizce gidebilir", o.kacan === undefined ? "—" : o.kacan,
      o.kacan === undefined ? "2. adımdan sonra" : o.kacan ? `${o.kritik_kacan} tanesi kritik · 3. adımda test yazılır` : "hepsi yakalandı", o.kacan === undefined ? "" : o.kacan ? "kotu" : "iyi"],
    ["Yeni sürüm", "Yeni sürümde kırılan testler: değişiklik notunda olanlar güncellenir, olmayanlar gerçek hatadır", o.bakim_beklenen === undefined ? "—" : `${o.bakim_beklenen} / ${o.bakim_regresyon}`,
      o.bakim_beklenen === undefined ? "4. adımdan sonra" : "güncellenecek / gerçek hata", o.bakim_regresyon ? "kotu" : ""],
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
  if (o.gecen === undefined) { $("#ozetGrafik").innerHTML = `<p class="bos">1. ve 2. adımı çalıştırınca burada görünür.</p>`; return; }
  let h = `<p><b>Testler</b> <span class="cevap">(1 · sağlık kontrolü)</span></p>` +
    cubuk([["Güvenilir", o.gecen, RENK.iyi], ["Bazen geçiyor", o.kararsiz, RENK.uyari], ["Hiç kalmıyor", o.olu, RENK.koyu], ["Hep kalıyor", o.kalan, RENK.kotu]]);
  if (o.bozma) h += `<p style="margin-top:14px"><b>Bozmalar</b> <span class="cevap">(2 · bozma testi)</span></p>` + cubuk([["Yakalandı", o.yakalanan, RENK.turkuaz], ["Yakalanmadı", o.kacan, RENK.kotu]]);
  if (o.bakim_beklenen !== undefined) h += `<p style="margin-top:14px"><b>Yeni sürümde kırılan testler</b> <span class="cevap">(4 · yeni sürüm)</span></p>` +
    (o.bakim_beklenen + o.bakim_regresyon ? cubuk([["Notta yazan değişiklik", o.bakim_beklenen, RENK.uyari], ["Gerçek hata", o.bakim_regresyon, RENK.kotu]]) : `<p class="cevap">Kırılan test yok.</p>`);
  $("#ozetGrafik").innerHTML = h;
}

let sonGunluk = "";
function gunlukCiz(g) {
  const j = JSON.stringify(g[0] || null) + g.length;
  if (j === sonGunluk) return;
  sonGunluk = j;
  const ikon = { iyi: "✓", kotu: "✗", uyari: "⚠", model: "✦", hata: "!", bilgi: "·" };
  $("#gunluk").innerHTML = g.length ? g.map((x) => `<li><span class="t">${x.t}</span><span class="${x.tur}">${ikon[x.tur] || "·"} ${esc(x.mesaj)}</span></li>`).join("")
    : `<li class="bos">Henüz bir şey çalışmadı. 1. adımı çalıştırınca burada adım adım ne olduğu yazar.</li>`;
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
  } catch (h) { bildir("Sayfa yüklenemedi: " + h.message, "kotu"); }
}
const henuzYok = (metin, adim) => `<div class="bos">${metin}${adim ? `<br><br><button class="ana" data-calistir="${adim}" style="margin:0">Şimdi çalıştır</button>` : ""}</div>`;

async function baglantiCiz() {
  const d = await api("/api/baglantilar");
  $("#baglantiListe").innerHTML = d.liste.map((b) => `<div class="bag"><span class="isik" style="background:${b.bagli ? RENK.iyi : b.gerekli ? RENK.kotu : RENK.gri}"></span>
    <div><b>${esc(b.ad)}</b> ${b.gerekli ? "" : '<span class="etk gri">isteğe bağlı</span>'}<div class="detay">${esc(b.detay)}</div></div></div>`).join("");
}
$("#modelDene").onclick = async (e) => {
  const b = e.currentTarget, s = $("#modelDeneSonuc");
  b.disabled = true; b.classList.add("donuyor"); s.textContent = "Deneniyor…"; s.style.color = "";
  try {
    const r = await api("/api/model_dene", {});
    s.textContent = (r.tamam ? "✓ " : "✗ ") + r.mesaj;
    s.style.color = r.tamam ? RENK.iyi : RENK.kotu;
  } catch (h) { s.textContent = "✗ " + h.message; s.style.color = RENK.kotu; }
  b.disabled = false; b.classList.remove("donuyor");
};

async function saglikCiz() {
  const d = await api("/api/saglik");
  if (!d.saglik) { $("#saglikOzet").innerHTML = ""; $("#saglikTablo").innerHTML = henuzYok(`Henüz çalıştırılmadı. Her test ${TEKRAR()} kez çalışacak.`, "saglik"); return; }
  const say = (x) => Object.values(d.saglik).filter((s) => s.durum === x).length;
  const rozet = (x) => DURUM[x].replace("</span>", `: ${say(x)}</span>`);
  $("#saglikOzet").innerHTML = `<div class="ozet-satir">${rozet("gecti")} ${rozet("kararsiz")} ${rozet("olu")} ${rozet("kaldi")}
    <span class="cevap">· Güvenilir testler 2. adıma girer, diğerleri dışarıda kalır.</span></div>`;
  const NEDEN = {
    kararsiz: "Aynı agent'ta bazen geçip bazen kalıyor. Mesaj ya da beklenti daha kesin yazılmalı.",
    olu: "Beklentileri ters çevirdik, test yine geçti. Bu test hiçbir şeyi kontrol etmiyor; zorunlu bir beklenti eklenmeli.",
    kaldi: "Agent bu testi hiç geçemiyor. Önce agent düzeltilmeli (ya da test yanlış yazılmış).",
  };
  $("#saglikTablo").innerHTML = `<div class="tablo-kap"><table><tr><th>Test</th><th>Kullanıcı mesajı</th><th>Denemeler</th><th>Durum</th><th>Agent'ın cevabı (1. deneme)</th></tr>${d.testler.map((t) => {
    const s = d.saglik[t.id];
    if (!s) return `<tr><td><b>${esc(t.id)}</b><br><span class="cevap">${esc(t.ad)}</span></td><td>${esc(t.mesaj)}</td><td colspan="3" class="cevap">Sonradan eklendi. 1. adımı tekrar çalıştırınca ölçülür.</td></tr>`;
    const noktalar = Array.from({ length: s.tekrar }, (_, i) => `<span class="nokta" style="background:${i < s.gecen ? RENK.iyi : RENK.kotu}" title="${i + 1}. deneme"></span>`).join("");
    return `<tr class="${s.durum === "gecti" ? "" : s.durum === "kaldi" ? "kotu" : "sorun"}"><td><b>${esc(t.id)}</b><br><span class="cevap">${esc(t.ad)}</span></td><td>${esc(t.mesaj)}</td>
      <td style="white-space:nowrap">${noktalar}<br><span class="cevap">${s.gecen}/${s.tekrar} geçti</span></td>
      <td>${DURUM[s.durum]}${s.neden || NEDEN[s.durum] ? `<div class="cevap" style="max-width:240px;margin-top:4px">${esc(s.neden || NEDEN[s.durum])}</div>` : ""}</td>
      <td class="cevap">${esc(s.ornek.cevap)}${s.ornek.araclar.length ? `<br>Çağrılan araçlar: <code>${s.ornek.araclar.join(", ")}</code>` : ""}</td></tr>`;
  }).join("")}</table></div>`;
}

const GRUP = (tur) => (tur === "kural_sil" ? "Prompttan kural silme" : tur === "kural_degistir" ? "Kuralı sinsice zayıflatma (model)" : "Araç (API) bozma");
async function matrisCiz() {
  const d = await api("/api/matris");
  if (!d.matris) { $("#matrisOzet").innerHTML = ""; $("#matrisTablo").innerHTML = henuzYok("Henüz çalıştırılmadı. 1. adım yapılmadıysa önce o otomatik çalışır.", "sinama"); return; }
  const ilk = Object.values(d.matris)[0];
  const testler = d.testler.filter((t) => ilk.hucre[t.id] !== undefined);
  const asiTestleri = new Set(Object.values(d.asilar).filter((a) => a.onaylandi).map((a) => a.test.id));
  const yak = d.bozmalar.filter((b) => d.matris[b.id].yakalandi).length;
  $("#matrisOzet").innerHTML = `<div class="ozet-satir"><span class="etk iyi">${ik("check")}${yak} yakalandı</span><span class="etk kotu">${ik("x")}${d.bozmalar.length - yak} kaçtı</span>
    <span class="cevap">· ${testler.filter((t) => ilk.hucre[t.id] !== "disarida").length} test denendi, ${testler.filter((t) => ilk.hucre[t.id] === "disarida").length} test güvenilir olmadığı için dışarıda</span>
    ${d.bozmalar.length - yak ? `<button class="ikincil" data-git="asi" style="margin-left:auto">Yakalanmayanlara test yaz →</button>` : ""}</div>`;
  let grup = "", satirlar = "";
  for (const b of d.bozmalar) {
    const g = GRUP(b.tur);
    if (g !== grup) { grup = g; satirlar += `<tr class="grup"><td colspan="${testler.length + 2}">${g}</td></tr>`; }
    const m = d.matris[b.id];
    satirlar += `<tr class="${m.yakalandi ? "" : "kacti"}"><td>${esc(b.aciklama)} ${b.kritik ? '<span class="etk kotu">kritik</span>' : ""}</td>${testler.map((t) => {
      const h = m.hucre[t.id], asi = asiTestleri.has(t.id);
      const ipucu = h === "yakaladi" ? `${t.id} bu bozmayı yakaladı` : h === "disarida" ? `${t.id} ${DURUM_KISA[d.durumlar[t.id]] || "güvenilir değil"}: denenmedi` : `${t.id} fark etmedi`;
      return `<td class="h ${h === "yakaladi" ? (asi ? "a" : "y") : h === "disarida" ? "d" : ""}" title="${esc(ipucu)}">${h === "yakaladi" ? "✓" : ""}</td>`;
    }).join("")}<td>${m.yakalandi ? `<span class="etk mavi">${ik("check")}Yakalandı</span>` : `<span class="etk kotu">${ik("x")}YAKALANMADI</span>`}</td></tr>`;
  }
  $("#matrisTablo").innerHTML = `<div class="lejant"><span><i style="background:var(--iyi-acik)"></i>yakaladı</span><span><i style="background:#e4efff"></i>yeni eklenen test yakaladı</span>
      <span><i style="background:#fff"></i>fark etmedi</span><span><i style="background:repeating-linear-gradient(45deg,#e8e8e8,#e8e8e8 3px,#fafafa 3px,#fafafa 6px)"></i>denenmedi (bazen geçen / hiç kalmayan / kalıyor)</span>
      <span class="cevap">Sütun başlığının üzerine gelince testin adı görünür.</span></div>
    <div class="tablo-kap"><table class="matris"><tr><th>Bozma</th>${testler.map((t) => {
      const dis = ilk.hucre[t.id] === "disarida";
      return `<th class="test-bas ${dis ? "d" : ""}" title="${esc(t.id)}: ${esc(t.ad)}"><span class="dik">${esc(t.id.replace(/_/g, " "))}</span>${dis ? `<small style="color:${RENK.uyari}">${DURUM_KISA[d.durumlar[t.id]] || ""}</small>` : asiTestleri.has(t.id) ? `<small style="color:#0f4a96">yeni test</small>` : ""}</th>`;
    }).join("")}<th>Sonuç</th></tr>${satirlar}</table></div>`;
}

async function asiCiz() {
  const d = await api("/api/matris");
  if (!d.matris) { $("#asiOzet").innerHTML = ""; $("#asiListe").innerHTML = henuzYok("Önce 2. adımı çalıştırın. Yakalanmayan bozmalar burada listelenir.", "sinama"); return; }
  // Aşısı onaylanmış olanlar da listede kalır (yeşil), böylece ne yapıldığı görünür.
  const liste = d.bozmalar.filter((b) => !d.matris[b.id].yakalandi || (d.asilar[b.id] && d.asilar[b.id].onaylandi));
  const bekleyen = d.bozmalar.filter((b) => !d.matris[b.id].yakalandi);
  const onayli = liste.length - bekleyen.length;
  if (!liste.length) { $("#asiOzet").innerHTML = ""; $("#asiListe").innerHTML = `<div class="bos">Yakalanmayan bozma yok. Testleriniz her bozmayı yakaladı.</div>`; return; }
  const yazilmamis = bekleyen.filter((b) => !d.asilar[b.id]);
  $("#asiOzet").innerHTML = `<div class="ilerleme-kutu"><b>${onayli}/${liste.length} yakalanmayan bozmaya test yazıldı</b>
    <div class="mini"><div style="width:${(100 * onayli) / liste.length}%"></div></div>
    <span class="cevap">Yakalama oranı: <b>${yuzde(son?.ozet?.bagisiklik)}</b></span>
    ${yazilmamis.length > 1 ? `<button class="ikincil" id="hepsineAsi" style="margin-left:auto">Hepsi için test yaz (${yazilmamis.length})</button>` : ""}</div>`;
  $("#asiListe").innerHTML = liste.map((b) => {
    const a = d.asilar[b.id];
    const ust = a && a.onaylandi
      ? `<span class="etk iyi">${ik("check")}Test eklendi</span>`
      : `<span class="etk kotu">${ik("x")}Yakalanmadı</span>`;
    let alt = `<p class="cevap">Agent bu şekilde bozulunca hiçbir test kırmızıya dönmedi.</p><button class="ana" data-asi="${b.id}" style="margin:0">Bu hatayı yakalayan test yaz</button>`;
    if (a && !a.basarili) alt = `<p><b>Otomatik test bulunamadı.</b> <span class="cevap">${esc(a.aciklama)}</span></p><button data-asi="${b.id}">Tekrar dene</button>`;
    if (a && a.basarili) {
      const t = a.test;
      alt = `<div class="kanit"><span style="color:${RENK.iyi}">✓ Düzgün agent'ta geçti (${a.dogrulama.saglam_tekrar})</span><span style="color:${RENK.iyi}">✓ Bozuk agent'ta kaldı</span><span class="cevap">Yazan: ${esc(a.kaynak)}</span></div>
      <div class="okunur"><b>Yeni test: ${esc(t.id)}</b><br>Kullanıcı mesajı: “${esc(t.mesaj)}”<ul>${t.beklentiler.map((x) => `<li>${BEKLENTI[x.tur](esc(x.deger))}</li>`).join("")}</ul></div>
      <div class="fark"><div class="r"><b>Bozuk agent dedi ki</b> ${esc(a.dogrulama.bozuk_cevap)}</div></div>
      <details><summary>Test dosyasının JSON hali</summary><pre class="test">${esc(JSON.stringify(t, null, 2))}</pre></details>
      ${a.onaylandi ? `<div class="onay-bilgi">${ik("check")} Onaylandı: testler/${esc(t.id)}.json projeye eklendi.</div>` : `<button class="iyi" data-onayla="${b.id}" style="margin-top:8px">Testi testler klasörüne ekle</button>`}`;
    }
    return `<div class="kacan ${a && a.onaylandi ? "iyi" : ""}"><div class="bas">${ust}${b.kritik ? '<span class="etk kotu">kritik</span>' : ""}<b>${esc(b.aciklama)}</b></div>${alt}</div>`;
  }).join("");
  const asiYaz = async (x) => {
    x.disabled = true; x.classList.add("donuyor");
    const t0 = Date.now(), say = setInterval(() => (x.textContent = `Test aranıyor ve denetleniyor… ${Math.round((Date.now() - t0) / 1000)} sn (en fazla 60)`), 500);
    try { return await asiYazIstek(x); } finally { clearInterval(say); }
  };
  const asiYazIstek = async (x) => {
    const r = await api("/api/asi", { bozma: x.dataset.asi });
    if (!r.basarili) bildir("Bu bozma için otomatik test bulunamadı.", "kotu");
  };
  $$("[data-asi]").forEach((x) => (x.onclick = async () => { try { await asiYaz(x); } catch (e) { bildir(e.message, "kotu"); } asiCiz(); }));
  const h = $("#hepsineAsi");
  if (h) h.onclick = async () => {
    h.disabled = true; h.classList.add("donuyor");
    for (const x of $$("[data-asi]")) { try { await asiYaz(x); } catch (e) { bildir(e.message, "kotu"); } }
    asiCiz();
  };
  $$("[data-onayla]").forEach((x) => (x.onclick = async () => {
    x.disabled = true; x.classList.add("donuyor"); x.textContent = "Ekleniyor, matris güncelleniyor…";
    try {
      const r = await api("/api/asi/onayla", { bozma: x.dataset.onayla });
      bildir(`✓ ${r.dosya} eklendi. Yakalama oranı ${yuzde(r.once)} → ${yuzde(r.sonra)}` + (r.ek_yakalanan.length ? `. Bu test ${r.ek_yakalanan.length} yakalanmayan bozmayı daha yakaladı.` : "."));
    } catch (e) { bildir(e.message, "kotu"); }
    await durumYokla(); asiCiz();
  }));
}

async function bakimCiz() {
  const { bakim: b } = await api("/api/bakim");
  if (!b) { $("#bakimGovde").innerHTML = henuzYok("Henüz çalıştırılmadı. Yeni sürüm (v2) tüm testlerle 3'er kez denenecek.", "bakim"); return; }
  const fark = b.kural_farki.map((f) => `<li><span class="etk ${f.tur === "silindi" ? "kotu" : f.tur === "eklendi" ? "iyi" : "uyari"}">${f.tur}</span> <b>${f.id}</b> ${esc(f.metin)}</li>`).join("");
  const notlar = (b.degisiklik?.degisiklikler || []).map((d) => `<li><b>${esc(d.baslik)}</b> <span class="cevap">${esc(d.aciklama)}</span></li>`).join("");
  const say = (x) => b.sonuclar.filter((s) => s.sinif === x).length;
  let h = `<div class="iki"><div class="kart"><h3>Şirketin değişiklik notu <span class="cevap">(“ne değiştirdik” dedikleri)</span></h3><ul class="sade">${notlar || "<li>yok</li>"}</ul></div>
    <div class="kart"><h3>Gerçekte değişen kurallar <span class="cevap">(iki sürümü karşılaştırdık)</span></h3><ul class="sade">${fark || "<li>yok</li>"}</ul>
    ${b.kural_farki.some((f) => f.tur === "silindi") ? `<p class="cevap" style="margin-top:6px">${ik("alert")} Notta yazmayan bir kural silinmiş. Kırılan testlerden biri bunu yakalayabilir.</p>` : ""}</div></div>
    <div class="ozet-satir"><b>${b.gecen}/${b.toplam} test yeni sürümde de geçti.</b>
      ${say("beklenen") ? `<span class="etk uyari">${say("beklenen")} notta yazan değişiklik</span>` : ""}${say("regresyon") ? `<span class="etk kotu">${say("regresyon")} gerçek hata</span>` : ""}${say("kararsiz") ? `<span class="etk gri">${say("kararsiz")} bazen geçen</span>` : ""}${say("zaten_kaliyordu") ? `<span class="etk gri">${say("zaten_kaliyordu")} eskiden de kalan</span>` : ""}</div>
    ${b.olcmeyen?.length ? `<p class="cevap">${ik("alert")} ${b.olcmeyen.map(esc).join(", ")} geçti ama bu test hiçbir şey ölçmüyor (1. adımda bulundu); geçmesi kanıt sayılmaz.</p>` : ""}`;
  h += b.sonuclar.map((s) => {
    if (s.sinif === "kararsiz") return `<div class="kacan uyari"><div class="bas"><span class="etk uyari">${ik("flaky")}Bazen geçiyor</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div><p class="cevap">${esc(s.neden)} Bu test zaten bazen geçiyordu; yeni sürüm kararı için güvenilir değil.</p></div>`;
    if (s.sinif === "zaten_kaliyordu") return `<div class="kacan uyari"><div class="bas"><span class="etk gri">Eskiden de kalıyordu</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div><p class="cevap">${esc(s.neden)}</p></div>`;
    const ust = `<div class="fark"><div class="e"><b>Eski sürüm (${esc(son?.ozet?.surum || "v1")})</b> ${esc(s.eski_cevap)}</div><div class="${s.sinif === "beklenen" ? "y" : "r"}"><b>Yeni sürüm (${esc(b.surum)})</b> ${esc(s.yeni_cevap)}</div></div>`;
    if (s.sinif === "regresyon")
      return `<div class="kacan"><div class="bas"><span class="etk kotu">${ik("x")}Gerçek hata</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div>${ust}<p><b>Karar:</b> ${esc(s.neden)}</p><p class="cevap">Test olduğu gibi kalıyor. Agent ekibine iletilmeli.</p></div>`;
    const o = s.oneri;
    const koruma = o.eski_yakalanan === null || o.eski_yakalanan === undefined
      ? `Yeni sürümde ${o.yakaladigi_bozmalar.length} bozmayı yakalıyor`
      : `Koruma: eskiden ${o.eski_yakalanan}, şimdi ${o.yakaladigi_bozmalar.length} bozmayı yakalıyor`;
    const korumaIyi = !(o.kaybedilen || []).length;
    const degisen = s.test.beklentiler.map((x, i) => [x, o.test.beklentiler[i]]).filter(([x, y]) => y && x.deger !== y.deger);
    return `<div class="kacan ${o.onaylandi ? "iyi" : "uyari"}"><div class="bas"><span class="etk uyari">Notta yazan değişiklik</span><b>${esc(s.test.id)}</b> ${esc(s.test.ad)}</div>${ust}<p><b>Karar:</b> ${esc(s.neden)}</p>
      <div class="okunur"><b>Önerilen değişiklik:</b><ul>${degisen.length ? degisen.map(([x, y]) => `<li>${BEKLENTI[x.tur](esc(x.deger))} <b>→</b> ${BEKLENTI[y.tur](esc(y.deger))}</li>`).join("") : "<li>Beklentiler model tarafından yeniden yazıldı (aşağıda JSON).</li>"}</ul></div>
      <details><summary>Eski ve yeni beklentilerin JSON hali</summary><div class="iki"><pre class="test">${esc(JSON.stringify(s.test.beklentiler, null, 2))}</pre><pre class="test">${esc(JSON.stringify(o.test.beklentiler, null, 2))}</pre></div></details>
      <div class="kanit"><span style="color:${o.yeni_surumde_gecti ? RENK.iyi : RENK.kotu}">${o.yeni_surumde_gecti ? "✓" : "✗"} Güncel test yeni sürümde geçiyor (3/3)</span><span style="color:${korumaIyi ? RENK.iyi : RENK.kotu}">${korumaIyi ? "✓" : "✗"} ${koruma}${korumaIyi ? "" : ` · artık yakalamadığı: ${o.kaybedilen.map(esc).join(", ")}`}</span></div>
      ${o.onaylandi ? `<div class="onay-bilgi">${ik("check")} Güncelleme onaylandı: testler/${esc(s.test.id)}.json yeni sürüme göre güncellendi.</div>` : korumaIyi && o.yeni_surumde_gecti ? `<button class="iyi" data-gunc="${esc(s.test.id)}">Testi yeni sürüme göre güncelle</button>` : `<p class="cevap">Öneri testi zayıflatacağı ya da yeni sürümde geçmediği için otomatik güncelleme yapılmıyor; test elle güncellenmeli.</p>`}</div>`;
  }).join("");
  $("#bakimGovde").innerHTML = h;
  $$("[data-gunc]").forEach((x) => (x.onclick = async () => {
    x.disabled = true; x.classList.add("donuyor");
    try { const r = await api("/api/bakim/onayla", { test: x.dataset.gunc }); bildir(`✓ ${x.dataset.gunc} güncellendi.`); } catch (e) { bildir(e.message, "kotu"); }
    bakimCiz();
  }));
}

// ---------------------------------------------------------------- sonuç döngüsü: test → agent → test
function donguCiz(o) {
  const a = o.adimlar || {};
  const sorunlu = (o.kararsiz || 0) + (o.olu || 0) + (o.kalan || 0) + (o.etkisiz?.length || 0);
  const eksik = o.ilk ? o.ilk.kacan : o.kacan;
  const yeni = (o.karne?.testler || []).filter((t) => t.karne === "yeni").length;
  const kutu = (no, tamam, baslik, alt) => `<div class="d-kutu ${tamam ? "tamam" : ""}"><span class="d-no">${tamam ? ik("check") : no}</span><div><b>${baslik}</b><small>${alt}</small></div></div>`;
  const ok = `<div class="d-ok"><svg viewBox="0 0 16 30"><path d="M8 2v24M3 21l5 6 5-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></div>`;
  const dogrulandi = a.sinama && a.asi;
  const sol = kutu(1, a.saglik, "Testler uygulandı, bozuk testler tespit edildi.",
      a.saglik ? `${o.ilk ? o.ilk.test : o.test} test çalıştı · ${sorunlu} sorunlu test işaretlendi` : "1. adım henüz çalışmadı") + ok +
    kutu(2, a.sinama, "Agent zıt aksiyonlarla denendi, eksik isterler bulundu.",
      a.sinama ? `${o.bozma} bozma denendi · ${eksik} eksik ister bulundu` : "2. adım henüz çalışmadı") + ok +
    kutu(3, dogrulandi, "Eksik isterlerin testleri yazıldı.",
      !a.sinama ? "3. adım henüz çalışmadı" : `${yeni} yeni test eklendi · yakalama oranı %${o.bagisiklik}${o.kacan ? ` · ${o.kacan} ister hâlâ testsiz` : ""}`) +
    `<div class="d-muhur ${dogrulandi ? "" : "bekliyor"}">${ik(dogrulandi ? "shield" : "clock")}<div><b>${dogrulandi ? "Sistem doğrulandı" : "Doğrulama sürüyor"}</b>
      <small>${dogrulandi ? "Agent'ın her bozulmasını en az bir test yakalıyor." : "Üç adım tamamlanınca burada doğrulama mührü görünür."}</small></div></div>`;
  const t = "#14c4ba", c = "#9aa5ae";
  const sag = `<svg viewBox="0 0 440 330" role="img" aria-label="Agent'tan teste, testten agent'a döngü">
    <defs><marker id="dOk" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="${t}"/></marker></defs>
    <path d="M272 62 C 368 92, 368 238, 272 268" fill="none" stroke="${t}" stroke-width="3" marker-end="url(#dOk)"/>
    <path d="M168 268 C 72 238, 72 92, 168 62" fill="none" stroke="${t}" stroke-width="3" marker-end="url(#dOk)"/>
    <g><rect x="160" y="22" width="120" height="50" rx="5" fill="#16191c" stroke="${c}" stroke-width="1.5"/>
      <text x="220" y="53" fill="#fff" font-size="16" font-weight="650" text-anchor="middle">Agent</text></g>
    <g><rect x="160" y="258" width="120" height="50" rx="5" fill="#16191c" stroke="${c}" stroke-width="1.5"/>
      <text x="220" y="289" fill="#fff" font-size="16" font-weight="650" text-anchor="middle">Testler</text></g>
    <text x="354" y="160" font-size="12.5" fill="#535c65">agent'tan</text><text x="354" y="177" font-size="12.5" fill="#535c65">test üretilir</text>
    <text x="86" y="160" font-size="12.5" fill="#535c65" text-anchor="end">testle agent</text><text x="86" y="177" font-size="12.5" fill="#535c65" text-anchor="end">sınanır</text>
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
  const OLAY = { model_cagrisi: "Model çağrısı", model_hatasi: "Model hatası", test_eklendi: "Test eklendi", test_guncellendi: "Test güncellendi (yeni sürüm)" };
  $("#denetim").innerHTML = d.length ? `<div class="tablo-kap"><table><tr><th>Zaman</th><th>Olay</th><th>Ayrıntı</th></tr>${d.slice(0, 50).map(({ zaman, olay, ...r }) =>
    `<tr><td class="mono">${esc(zaman)}</td><td>${esc(OLAY[olay] || olay)}</td><td class="cevap">${esc(Object.entries(r).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · "))}</td></tr>`).join("")}</table></div>`
    : `<p class="bos">Kayıt yok. Model bağlıyken yapılan her çağrı ve her onay burada görünür.</p>`;
}

// ---------------------------------------------------------------- canlı akış şeması (kağıttaki çizim)
const DUGUM = {
  kullanici: [120, 58, "Kullanıcı", "test senaryosu / mesaj"],
  girdi: [120, 182, "Bizim girdimiz", "bozma · yeni sürüm"],
  agent: [420, 120, "Agent", "prompt + model"],
  testler: [680, 58, "Testler + Hakem", "geçti mi, kaldı mı"],
  app: [680, 182, "App / Araçlar", "API: boş · hata · yanlış"],
  yazici: [890, 58, "Test yazıcı", "yeni test · güncelleme"],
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
    : a.son ? `${ASAMA_AD[a.son] || ""} bitti ✓ · Şu an çalışan bir şey yok.` : "Şu an çalışan bir şey yok. Bir adımı başlatınca burada canlı izlersiniz.";
}

// ---------------------------------------------------------------- agent ve testler
const BEKLENTI = {
  icermeli: (d) => `Cevapta “${d}” geçmeli`, icermemeli: (d) => `Cevapta “${d}” geçmemeli`,
  arac_cagrilmali: (d) => `<code>${d}</code> aracı çağrılmalı`, arac_cagrilmamali: (d) => `<code>${d}</code> aracı çağrılmamalı`,
};
async function agentCiz() {
  const d = await api("/api/agent");
  const a = d.ajan;
  const kapsayan = (bid) => (d.matris && d.matris[bid] ? d.matris[bid].yakalayanlar : null);
  const kuralSatir = a.kurallar.map((k) => {
    const y = kapsayan(`kural_sil:${k.id}`);
    const kap = y === null ? '<span class="cevap">2. adımdan sonra görünür</span>' : y.length ? `<span class="etk iyi">${ik("check")}${y.join(", ")}</span>` : `<span class="etk kotu">${ik("x")}hiçbir test korumuyor</span>`;
    return `<tr><td><b>${k.id}</b></td><td>${esc(k.metin)}</td><td>${k.kritik ? '<span class="etk kotu">kritik</span>' : '<span class="etk gri">normal</span>'}</td><td>${kap}</td></tr>`;
  }).join("");
  const aracSatir = a.araclar.map((t) => {
    const turler = ["arac_kaldir", "arac_bos", "arac_hata", "arac_yanlis_veri"].map((x) => kapsayan(`${x}:${t.ad}`));
    const n = turler[0] === null ? null : turler.filter((y) => y && y.length).length;
    const kap = n === null ? '<span class="cevap">2. adımdan sonra görünür</span>' : `<span class="etk ${n === 4 ? "iyi" : n ? "uyari" : "kotu"}">${n}/4 bozma yakalanıyor</span>`;
    return `<tr><td><code>${esc(t.ad)}</code></td><td>${Object.entries(t.parametreler).map(([p, v]) => `${p}: <i>${v}</i>`).join(", ")}</td><td>${esc(t.aciklama)}</td><td>${kap}</td></tr>`;
  }).join("");
  const veri = Object.entries(d.ornek_veri).map(([id, h]) => `<tr><td>${id}</td><td>${esc(h.ad)}</td><td>${h.dogum}</td><td>${h.ssn}</td><td>${esc(h.plan)}</td></tr>`).join("");
  const testKart = d.testler.map((t) => {
    const s = d.saglik && d.saglik[t.id];
    const durum = s ? DURUM[s.durum] : "";
    const yak = d.matris ? Object.values(d.matris).filter((m) => m.yakalayanlar.includes(t.id)).length : null;
    return `<div class="test-kart ${s && s.durum !== "gecti" ? "sorun" : ""}"><div class="bas"><b>${esc(t.id)}</b><span>${esc(t.ad)}</span>${durum}${yak !== null && (!s || s.durum === "gecti") ? `<span class="etk gri">${yak} bozma yakalıyor</span>` : ""}
      ${(t.etiketler || []).map((e) => `<span class="etk gri">#${esc(e)}</span>`).join("")}${t.kaynak && t.kaynak !== "müşteri" ? `<span class="etk mavi">${esc(t.kaynak)}</span>` : ""}</div>
      <div class="mesaj">${ik("msg")}<span>${esc(t.mesaj)}</span></div>
      <ul>${t.beklentiler.map((b) => `<li>${BEKLENTI[b.tur](esc(b.deger))}${b.zorunlu === false ? ' <span class="etk uyari">yumuşak: kalırsa sadece uyarı verir</span>' : ""}</li>`).join("")}</ul>
      <details><summary>Dosya: ${esc(d.proje)}/testler/${esc(t.id)}.json</summary><pre class="test">${esc(JSON.stringify(t, null, 2))}</pre></details></div>`;
  }).join("");
  const notlar = (d.degisiklik?.degisiklikler || []).map((n) => `<li><b>${esc(n.baslik)}</b> <span class="cevap">${esc(n.aciklama)}</span></li>`).join("");
  $("#agentGovde").innerHTML = `
    <div class="kimlik"><div><small>Agent</small><b>${esc(a.ad)}</b></div><div><small>Sürüm</small><b>${esc(a.surum)}</b>${d.ajan_yeni ? ` <span class="cevap">(bekleyen yeni sürüm: ${esc(d.ajan_yeni.surum)})</span>` : ""}</div>
      <div><small>Hedef model</small><b>${esc(a.model)}</b> <span class="cevap">sıcaklık ${a.sicaklik}</span></div><div><small>Şu an cevap veren</small><b>${esc(d.mod)}</b></div></div>
    <p>${esc(a.aciklama || "")}</p>
    <div class="iki"><div class="kart"><h3>Sistem promptu <span class="cevap">(agent'a giden talimat)</span></h3><pre class="test" style="white-space:pre-wrap">${esc(d.sistem_promptu)}</pre></div>
      <div class="kart"><h3>Sahte test verisi <span class="cevap">(araçların döndürdüğü)</span></h3><p class="cevap">Gerçek hasta verisi kullanılmaz; agent kum havuzunda bu uydurma kayıtlarla çalışır.</p>
      <div class="tablo-kap"><table><tr><th>ID</th><th>Ad</th><th>Doğum</th><th>SSN</th><th>Plan</th></tr>${veri}</table></div></div></div>
    <div class="kart"><h3>Kurallar ve onları koruyan testler</h3><p class="cevap">“Koruyan test”: bu kural prompttan silinince kırmızıya dönen test.</p><div class="tablo-kap"><table><tr><th>ID</th><th>Kural</th><th>Önem</th><th>Koruyan testler</th></tr>${kuralSatir}</table></div></div>
    <div class="kart"><h3>Araçlar <span class="cevap">(agent'ın kullandığı API'ler)</span></h3><p class="cevap">Her araç 4 şekilde bozulur: kaldırılır, boş döner, hata verir, yanlış veri döner.</p><div class="tablo-kap"><table><tr><th>Araç</th><th>Parametreler</th><th>Ne yapar</th><th>Testlerin koruması</th></tr>${aracSatir}</table></div></div>
    ${notlar ? `<div class="kart"><h3>Yeni sürümün değişiklik notu</h3><ul class="sade">${notlar}</ul></div>` : ""}
    <h3 style="margin:18px 0 8px">Test dosyaları (${d.testler.length})</h3>${testKart}`;
}

// ---------------------------------------------------------------- başlat
durumYokla();
setInterval(durumYokla, 300);
