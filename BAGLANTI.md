# Neyi nereye bağlıyoruz?

## Hackathon için gereken tek şey: model anahtarı
| Ne | Nereden | Nereye yazılır |
|---|---|---|
| Muse Glimmer anahtarı | openrouter.ai → Keys | `.env` → `LLM_API_KEY=` |
| (Yedek) Gemini anahtarı | aistudio.google.com → Get API key | `.env` → `LLM_API_KEY=` + `LLM_BASE_URL` ve `LLM_MODEL` satırlarını Gemini olanla değiştir |

`.env` yalnızca bu bilgisayarda durur, `.gitignore` sayesinde GitHub'a gitmez. Anahtar yoksa panel çevrimdışı yedekle çalışır.

Model şu dört rolde kullanılıyor:
1. **Hedef agent'ı çalıştırmak**: örnek agent'ın beyni (araç çağırarak cevap verir).
2. **Bozucu agent**: kuralları "masum görünen ama anlamı bozan" şekilde yeniden yazar (ek bozmalar).
3. **Test yazıcı agent**: kaçan bozma için test yazar, bakımda eskiyen testi günceller.
4. Karar vermez: geçti/kaldı kararını her zaman kod (hakem) verir.

## Bir şirketin kendi agent'ını bağlamak (ürün hâli)
Şirketten 4 şey alıyoruz:

1. **Agent'ın kendisi**, iki yoldan biriyle:
   - **Tanım dosyası** (`ajan.json`): sistem promptu kuralları, araç listesi, model. Biz çalıştırırız.
   - **HTTP uç noktası** (`.env` → `AJAN_URL=`): her istekte şunu yollarız:
     `{"mesaj": "...", "sistem_promptu": "...", "araclar": [...], "model": "...", "arac_sonuclari": [...]}`
     Agent şunu döner: `{"cevap": "..."}` ya da araç isterse `{"arac_istekleri": [{"ad": "...", "argumanlar": {...}}]}`.
     Araçları **biz** yürütürüz (sahte verilerle), bozmayı da orada yaparız. Agent'ın araçları kendisinin çağırması gerekiyorsa çağrıları bizim vekilimize yönlendirmesi lazım (sonraki sürüm).
2. **Test paketi**: `testler/` klasöründe her test bir JSON:
   `{"id", "ad", "etiketler", "mesaj", "beklentiler": [{"tur": "icermeli|icermemeli|arac_cagrilmali|arac_cagrilmamali", "deger": "...", "zorunlu": true}]}`
3. **Yeni sürüm + değişiklik notu** (bakım modu için): `ajan_yeni.json` + `degisiklik_notu.json` (ne bilerek değişti, hangi etiketleri etkiliyor). Bu olmadan "test mi eskidi, agent mı bozuldu" ayrımı yapılamaz.
4. **Kritiklik**: her kuralda `"kritik": true/false` (kişisel veri, sağlık, para).

## Sonraki bağlantılar (yol haritası)
- **GitHub**: onaylanan testleri PR olarak açmak, her PR'da otomatik çalışmak (GitHub Action).
- **Gözlem (OpenTelemetry / LangSmith izleri)**: canlıdaki gerçek konuşmalardan yeni test senaryosu üretmek.
- **Kendi sunucusunda Glimmer**: Glimmer açık ağırlıklı; hastane/banka modeli kendi sunucusunda çalıştırır (`LLM_BASE_URL` değişir), veri binadan çıkmaz.
