# Kaynak

Bu proje Sierra'nın açık kaynak **τ²-bench** deposundaki perakende (retail) alanından üretildi (https://github.com/sierra-research/tau2-bench, MIT lisansı): kural belgesi (`policy_orijinal.md`), araçlar, veritabanı (`db.json`) ve görevler.

- 114 görevden konuşma boyunca davranış değiştirenler çıkarıldı, ilk 100 tanesi alındı.
- Her görev tek mesajlık teste çevrildi; beklenen sonuç, τ²-bench'in doğru eylemleri oynatılınca oluşan veritabanı son hali.
- τ²-bench'in metin kontrolleri (nl_assertions) kullanılmadı; sadece veritabanı sonucu kontrol ediliyor.
- Her çalıştırmada süre için sabit 30 test kullanılır (`ajan.json` → `olcek.calisma_seti`).
- `ajan_yeni.json` (v2) ve `degisiklik_notu.json` AjanSınav demosu için yazıldı, τ²-bench'te yoktur.
