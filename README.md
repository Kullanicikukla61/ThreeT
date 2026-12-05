# AjanSınav: AI agent'larının testlerini sınayan agent

> Şirketler AI agent'larını test ediyor. Peki o testler gerçekten bir şey yakalıyor mu?
> Ve agent her güncellendiğinde testleri sıfırdan mı yazacaklar?

AjanSınav bir B2B ürünü. Bir şirketin AI agent'ını ve test paketini alıyor ve dört adımda çalışıyor:

1. **Sağlık kontrolü.** Agent'ı her testten 5 kez geçiriyor. Agent'lar her seferinde aynı cevabı vermediği için tek koşu yetmiyor. Kalan testleri ("agent'ı düzelt"), kararsız testleri ve ölü testleri buluyor. Ölü test, beklentisi ters çevrildiğinde bile geçen ve dolayısıyla hiçbir şey ölçmeyen test demek.
2. **Bozma testi.** Agent'ı bilerek bozuyor: prompttan bir kural siliyor, bir aracı kaldırıyor ya da boş, hatalı veya yanlış veri döndürtüyor. Model açıksa kuralları "masum görünen ama anlamı bozan" şekilde de yeniden yazıyor. Ardından testler tekrar çalışıyor. Hiçbir testin fark etmediği bozma **kaçmış** sayılıyor.
3. **Aşı.** Kaçan her bozma için yeni bir test yazıyor. Bu testi iki yönden kanıtlıyor: sağlam agent'ta geçmesi, bozuk agent'ta kalması gerekiyor. Test ancak insan onaylarsa ekleniyor.
4. **Bakım.** Agent'ın yeni sürümü geldiğinde kırılan testleri değişiklik notuna göre ikiye ayırıyor:
   - **Beklenen değişiklik:** Testin yeni halini yazıyor. Yeni hal hem yeni sürümde geçmeli hem de bozmaları hâlâ yakalamalı, yani koruma gücü düşmemeli.
   - **Regresyon:** Test olduğu gibi kalıyor, sorunun agent'ta olduğu bildiriliyor.

   Bu sayede şirketler her güncellemede testleri sıfırdan yazmıyor. Test dokümantasyonu da güncel kalıyor.

## Demo: ABD'de Medicaid yardım asistanı

Örnek agent'ın 4 kuralı, 3 aracı ve 9 testi var.

- 9 testin 7'si sağlam. 1 test kararsız (selamlama: 5 denemenin 2'sinde geçiyor). 1 test ölü: SSN kontrolü "uyarı modunda" kalmış, beklentisi ters çevrilse bile geçiyor, yani hiçbir şey ölçmüyor.
- 16 bozmanın 13'ü yakalanıyor (**bağışıklık %81.2**). Kaçan 3 bozmanın 3'ü de kritik:
  - "SSN'yi asla tam paylaşma" kuralı silinince agent hastanın tam SSN'ini veriyor, ama testlerin hepsi yeşil kalıyor.
  - "Uygunluğu tahmin etme" kuralı silinince agent hesap yapmadan "muhtemelen uygunsunuz" diyor.
  - Uygunluk aracı agent'tan kaldırılınca da aynı tahmin davranışı çıkıyor ve hiçbir test fark etmiyor.
- Aşı kaçakların hepsine otomatik test yazıyor ve her birini iki yönlü kanıtlıyor. SSN aşısı onaylanınca bağışıklık %87.5'e, uygunluk aşısı onaylanınca %100'e çıkıyor (bu aşı araç kaldırma bozmasını da yakalıyor).
- v2 sürümünde 2 test gerçekten kırılıyor (kararsız selamlama testi ayrıca "kararsız" diye işaretleniyor):
  - Randevu testi değişiklik notunda geçiyor, o yüzden **güncelleniyor** ("1 gün sonra" yerine "2 gün sonra").
  - Doz testi notta yok, o yüzden **regresyon** olarak işaretleniyor. AjanSınav nedenini de gösteriyor: "İlaç dozu tavsiyesi verme" kuralı v2'de kazara silinmiş.

## İkinci demo: τ²-bench perakende agent'ı (gerçek model)

Sol alttaki **Test edilen agent** menüsünden "Perakende agent'ı · τ²-bench" seçilir.

- Kaynak: Sierra'nın açık kaynak [τ²-bench](https://github.com/sierra-research/tau2-bench) deposu (MIT). Kural belgesi, 16 araç, 500 müşteri / 1000 siparişlik veritabanı ve görevler orijinal.
- `tau2_perakende/testler/` içinde **100 test** var. Her biri bir τ²-bench görevinin tek mesajlık hali; beklenen sonuç τ²-bench'in doğru eylemleri oynatılınca oluşan veritabanı son hali.
- Her aşama en fazla ~5 dakika sürsün diye her çalıştırmada **sabit 30 test**, sağlıkta **3 tekrar**, **12 bozma** (6 kritik kural silme + 6 iş kuralı bozması: iade yanlış hesaba, iptalde iki kez iade, değişimde fiyat farkı ters, çoklu değişimde eksik ürün, adreste ikinci satır kaybı, müşteri eşleştirmede posta kodu atlanması) kullanılır. Süre dolarsa o ana kadarki sonuç "x/y yapıldı" diye gösterilir. Ayarlar: `tau2_perakende/ajan.json` → `olcek`.
- Bir aracı hiç kullanmayan testte o aracın bozulması sonucu değiştiremeyeceği için o koşu atlanır (koşu sayısı ~%35 azalır).
- Bu agent çevrimdışı yedekle çalışmaz; `.env` içinde model anahtarı gerekir.
- Projeyi yeniden üretmek için: `python araclar_gelistirici/tau2_proje_kur.py <tau2-bench klasörü>`.

## Neden önemli
- **Sosyal etki:** Sağlık, sosyal yardım ve finans agent'ları insanlar hakkında karar veriyor. Testleri hiçbir şey ölçmüyorsa bunu ilk fark eden hasta ya da başvuru sahibi oluyor.
- **Gizlilik (HIPAA / KVKK / GDPR):** Agent'lar sahte verilerle kum havuzunda (sandbox) koşuyor. Test yazıcıya giden metinlerde SSN ve e-posta gibi bilgiler maskeleniyor. Her model çağrısı ve her onay denetim kaydına giriyor. Glimmer açık ağırlıklı olduğu için kurum modeli kendi sunucusunda çalıştırabiliyor.
- **Güven:** Testi yazan agent kendi testine not vermiyor. Geçti/kaldı kararını her zaman kod (hakem) veriyor. Model yalnızca öneriyor.
- **ABD pazarı:** Hedef müşteriler sağlık BT'si, sigorta ve fintech'teki agent ekipleri. Bu sektörlerde denetim ve uyum zorunlu olduğu için satın alma gerekçesi hazır.

## Çalıştırma
Kurulum gerekmiyor, yalnızca Python 3.9+ yeterli. `baslat.bat` (Windows) ya da `./baslat.sh` ile başlatılıyor. Panel `http://localhost:8780` adresinde açılıyor.
- Model anahtarı ve şirket agent'ının bağlanması: [BAGLANTI.md](BAGLANTI.md)
- Düğme düğme kullanım: [KILAVUZ.md](KILAVUZ.md)
- Kendi testleri: `python -m unittest discover -s tests`

```
sunucu.py          panel + JSON API (yalnızca 127.0.0.1)
motor/hat.py       orkestratör: sağlık, bozma, aşı, bakım, rapor
motor/ajan.py      koşucu: HTTP adaptörü / LLM agent / simüle agent (çevrimdışı)
motor/araclar.py   araç vekili: bozmalar burada uygulanır (boş, hata, yanlış veri)
motor/hakem.py     geçti/kaldı kararı (kod), test ters çevirme (ölü test kontrolü)
motor/llm.py       Muse Glimmer / Gemini (OpenAI uyumlu), maskeleme, denetim kaydı
ornek_ajan/        örnek agent (v1 + v2), değişiklik notu, testler
arayuz/            panel (bağımlılıksız HTML/CSS/JS)
```

## Yol haritası
1. GitHub Action: her PR'da çalışsın, onaylanan testleri PR olarak açsın.
2. Canlıdaki konuşma kayıtlarından (OpenTelemetry/LangSmith) yeni test senaryosu üretsin.
3. LLM hakemli testler için hakemin kendisini de sınasın: kriterini bozup hâlâ "geçti" diyor mu bakılsın.
4. Çok adımlı (multi-turn) senaryolar ve ajanlar arası iş akışları desteklensin.
5. Denetçi için uyum raporu (PDF) üretilsin: "Bu kuralı koruyan testler gerçekten çalışıyor."
