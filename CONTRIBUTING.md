# Katkı rehberi

1. Temiz bir dalda tek bir sorunu ele alın. Değişikliği ve kullanıcıya etkisini Türkçe açıklayın.
2. `python -m pytest -q` ve `python -m jarvis --verify-offline` çalıştırın. Testlerde geçici profil, sahte saat, yerel örnek yanıt ve sahte alıcı kullanın.
3. Yeni uç noktaya yetki testi, durum değişikliğine eşzamanlılık testi yazın. Harici bir kaynak eklerken sağlayıcının kullanım şartlarını, hata durumunu ve izin listesini belgeleyin.
4. Sadece bilinçli seçtiğiniz dosyaları ekleyin. Gizli anahtar, gerçek cihaz adı, imza, konum, profil, özel yapılandırma, veritabanı, derleme çıktısı ve günlük göndermeyin. `git diff --cached` ile kontrol edin.
5. Kendi yazdığınız veya kullanma hakkınız olan katkıları MIT altında gönderin. Bağımlılıkların lisans ve dağıtım yükümlülüklerini ayrıca belirtin.
