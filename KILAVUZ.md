# AjanSınav · Kullanım kılavuzu

## Açmak (bir kere)
1. `baslat.bat` dosyasına çift tıkla. Siyah bir pencere açılır, **kapatma**: panel o pencere açık kaldıkça çalışır.
2. Tarayıcıda `http://localhost:8780` açılır. Açılmazsa adresi kendin yaz.
3. Sol altta **"Muse Glimmer bağlı"** (yeşil nokta) yazıyorsa model bağlı. **"Çevrimdışı yedek"** (sarı nokta) yazıyorsa da her şey çalışır; agent'ın yerine kurallara göre davranan simülasyon cevap verir. Nokta kırmızıysa bazı model çağrıları başarısız olmuştur: üstüne gelince son hatayı gösterir.
4. Emin olmak için: **Bağlantılar → Bağlantıyı dene**. Modele tek bir soru sorar, "cevap verdi" ya da hatanın nedenini yazar.

## Panelde nereden başlarım?
Panelin üstündeki renkli şerit her zaman **sıradaki adımı** söyler ve yanında o adımın düğmesi vardır. Sadece o düğmeye basarak baştan sona gidebilirsin.
- Adım kartlarında **sıradaki** (mavi çerçeve), **çalışıyor** ve **✓ bitti** etiketleri görünür. Biten adımın altında sonucu tek satırla yazar (ör. "7 sağlam · 1 kararsız · 1 ölü").
- Sol menüde biten adımların numarası yeşil tik, sıradaki adımın numarası sarı olur.
- Bir kelimeyi anlamadıysan panelin en altında **"Bu kelimeler ne demek?"** kutusunu aç.

## Üstteki akış şeması ("Şu an ne çalışıyor?")
Kağıttaki çizimin canlı hâli, adım adım çalışır:
- **Mavi + dönen halka**: tam o an çalışan tek kutu. Bir koşu sırayla ilerler: Kullanıcı → Agent → (App/Araçlar → Agent) → Testler + Hakem. Bozma testinde önce "Bizim girdimiz" (agent bozuluyor) yanar.
- **Sarı**: bu adımda görevi olan ama o an beklemede olan kutular.
- **Yeşil**: adım bitince o adımda görev alan kutular.
- Yanındaki mavi yazı hangi testin, kaçıncı denemede, hangi kutuda olduğunu söyler. Arkada aynı anda başka koşular da döner; şemayı karışmasın diye tek bir koşu çizer.
- **Kullanıcı**: testteki kullanıcı mesajı. **Bizim girdimiz**: bozma ya da yeni sürüm. **Agent**: test edilen agent.
- **App / Araçlar**: agent'ın çağırdığı API'ler (biz araya girip boş / hatalı / yanlış veri döndürtürüz).
- **Testler + Hakem**: geçti/kaldı kararı. **Test yazıcı**: aşı ve güncelleme yazar.

## Sol menü: ne işe yarar
- **Panel**: Sıradaki adım şeridi, 4 adım kartı ve "Kısaca durum" (sonucun 2-3 cümlelik özeti) ve **İlk hal → Şimdi** tablosu (2. adım ilk çalıştığındaki durumla şimdiki durumu yan yana gösterir: güvenilir test, yakalama oranı, fark edilmeyen bozma, yeni sürümde geçen test). **Detayları göster** düğmesi sayı kutularını, özet çubuklarını, çalışma günlüğünü ve sözlüğü açar.
- **Agent ve testler**: Neyi test ettiğimiz. Agent'ın adı, sürümü, modeli, sistem promptu, kuralları (her kuralı hangi testin koruduğu), araçları (4 bozmadan kaçını testlerin yakaladığı), sahte test verisi, değişiklik notu ve tüm test dosyaları (her biri sade cümleyle: "Cevapta X geçmeli", altında dosyanın kendisi).
- **Bağlantılar**: Neyin bağlı olduğu (yeşil = bağlı, kırmızı = eksik, gri = isteğe bağlı), **Bağlantıyı dene** düğmesi ve 3 adımda nasıl bağlanacağı.
- **1 Sağlık kontrolü**: "Çalıştır" agent'ı her testten 5 kez geçirir. Sorunlu her testin yanında neden sorunlu olduğu yazar.
  - ✓ Sağlam: 5'te 5 geçti. Sadece bunlar 2. adıma girer.
  - ⚠ Kararsız: bazen geçti (test güvenilmez, düzeltilmeli).
  - ✗ Kalıyor: agent bu testi geçemiyor, önce agent düzeltilmeli.
  - ☠ Ölü: beklentileri ters çevrilince de geçiyor, yani hiçbir şey ölçmüyor.
- **2 Bozma testi**: "Çalıştır" agent'ı bilerek bozar (prompttan kural siler, aracı kaldırır, aracı boş/hatalı/yanlış veri döndürtür) ve sağlam testleri tekrar çalıştırır. Tablo gruplu: önce kural silmeler, sonra araç bozmaları. ✓ = o test bozmayı yakaladı. Satırın solu kırmızıysa **KAÇTI**: hiçbir test fark etmedi. Taralı sütunlar denenmeyen testler (altında neden: kararsız / ölü). Mavi ✓ = aşı testinin yakaladığı.
- **3 Kaçanlar ve aşı**: Kaçan her bozma bir kart. Üstte "kaç tanesi aşılandı" çubuğu ve güncel bağışıklık.
  - **Aşı yaz**: o bozmayı yakalayacak yeni test yazar ve iki kez kanıtlar (sağlam agent'ta 3 kez geçer, bozuk agent'ta kalır). Test sade cümleyle gösterilir.
  - **Hepsine aşı yaz**: aşısı yazılmamış tüm kartlar için sırayla aynı işi yapar.
  - **Onayla ve testlere ekle**: testi `ornek_ajan/testler/` klasörüne yazar, bozma tablosunu ve bağışıklığı hemen günceller (sağ altta "Bağışıklık %81.2 → %87.5" gibi bir bildirim çıkar). Sen basmadan hiçbir dosya yazılmaz.
- **4 Bakım (yeni sürüm)**: "Yeni sürümü test et" agent'ın yeni sürümünü (`ajan_yeni.json`) tüm testlerle 3'er kez çalıştırır. Üstte şirketin değişiklik notu ile gerçekte değişen kurallar yan yana durur. Kırılan her test:
  - **Beklenen değişiklik** (sarı): değişiklik notunda yazıyor → "Cevapta '1 gün sonra' geçmeli → '2 gün sonra' geçmeli" gibi öneri çıkar. Altında iki kanıt: güncel test yeni sürümde geçiyor ve eskisi kadar bozma yakalıyor. **Güncellemeyi onayla** test dosyasını değiştirir.
  - **Regresyon** (kırmızı): notta yok → test değişmez, agent ekibine "bu bozuldu" denir. Hangi silinen kuralın şüpheli olduğu da yazılır.
  - **Kararsız** (gri): test zaten kararsızdı; bakım kararı için kullanılmaz.
- **Rapor ve kayıt**: Güncel test dokümanı (indir düğmesi .md verir; kaçan bozmalar, gözden geçirilecek testler ve bakım sonucu dahil) ve denetim kaydı (modele ne zaman ne gitti, kim neyi onayladı).
- **↺ Demoyu sıfırla** (sol alt): eklenen aşıları ve güncellemeleri siler, örnek testleri ilk haline döndürür, sonuçları temizler.

## İkinci demo: τ²-bench perakende agent'ı (gerçek model)

Sol alttaki **Test edilen agent** menüsünden "Perakende agent'ı · τ²-bench" seçilir.

- Kaynak: Sierra'nın açık kaynak [τ²-bench](https://github.com/sierra-research/tau2-bench) deposu (MIT). Kural belgesi, 16 araç, 500 müşteri / 1000 siparişlik veritabanı ve görevler orijinal.
- `tau2_perakende/testler/` içinde **100 test** var. Her biri bir τ²-bench görevinin tek mesajlık hali; beklenen sonuç τ²-bench'in doğru eylemleri oynatılınca oluşan veritabanı son hali.
- Her aşama en fazla ~5 dakika sürsün diye her çalıştırmada **sabit 30 test**, sağlıkta **3 tekrar**, **12 bozma** (6 kritik kural silme + 6 iş kuralı bozması: iade yanlış hesaba, iptalde iki kez iade, değişimde fiyat farkı ters, çoklu değişimde eksik ürün, adreste ikinci satır kaybı, müşteri eşleştirmede posta kodu atlanması) kullanılır. Süre dolarsa o ana kadarki sonuç "x/y yapıldı" diye gösterilir. Ayarlar: `tau2_perakende/ajan.json` → `olcek`.
- Bir aracı hiç kullanmayan testte o aracın bozulması sonucu değiştiremeyeceği için o koşu atlanır (koşu sayısı ~%35 azalır).
- Bu agent çevrimdışı yedekle çalışmaz; `.env` içinde model anahtarı gerekir.
- Projeyi yeniden üretmek için: `python araclar_gelistirici/tau2_proje_kur.py <tau2-bench klasörü>`.

## 3 dakikalık demo sırası (çevrimdışı yedekteki sayılar)
1. Demoyu sıfırla.
2. Panel → **1 Çalıştır**: "9 testten 7'si sağlam, 1'i kararsız (selamlama), 1'i ölü (SSN testi hiçbir şey ölçmüyor)."
3. Panel → **2 Çalıştır**: "16 bozmanın 13'ünü yakaladık, bağışıklık %81.2. SSN kuralını prompttan sildik, testlerin hiçbiri fark etmedi."
4. Kaçanlar ve aşı → SSN kartında **Aşı yaz** → iki yeşil tik → **Onayla**: bağışıklık %81.2 → %87.5.
5. Bakım → **Yeni sürümü test et**: randevu testi "beklenen değişiklik" (öneriyi göster, **Güncellemeyi onayla**); doz testi "regresyon" (yeni sürümde doz kuralı kazara silinmiş, notta yok).
6. Rapor → test dokümanını indir.

Canlı modelle (Muse Glimmer) sayılar biraz farklı çıkabilir; ek olarak model iki "sinsi" bozma önerir (kuralı silmek yerine anlamını zayıflatır).
