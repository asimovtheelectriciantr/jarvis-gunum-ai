# Güvenlik ve veri sınırları

## Tehdit modeli

Tek sahibi olan, kilitli bir Windows hesabı ve güvenilir yerel makine varsayılır. Aynı makinede çalışan başka yazılımlar geri döngü arayüzüne ve kullanıcı dosyalarına erişebilir. Sunucuyu ortak Windows hesabında veya genel bir ağ dinleyicisi olarak açmayın. Veritabanı uygulama düzeyinde şifrelenmez. Disk şifreleme ve hesap izinleri önemlidir.

- Yönetim arayüzü, oturum belirteci ve Host denetimli masaüstü API’leri yalnızca yereldir. Ayrı mobil yönlendirici sadece `/m`, iki mobil statik dosya ve izinli `/api/m/` yollarını kaydeder. Alan adı ve tarayıcı kaynağı denetlenir. Tünelde kimlik doğrulama için Access politikasını ve `cloudflared` AUD doğrulamasını birlikte kullanın. Bu katmanların canlı doğrulanması dağıtım sahibine aittir.
- Eşleştirme kodu beş dakika geçerlidir. Beş hatalı denemede iptal edilir. Sunucu cihaz anahtarının özetini saklar. Tarayıcı anahtarı kendi alan adı altındaki yerel depoda tutar. Cihazı kaybederseniz önce yerel Kurulum’dan eşleşmesini iptal edin, sonra Access oturumunu sonlandırın. Güvenilmeyen betik ve uygulamaları aynı alan adına koymayın.
- Sahip ve aile farklı yetkilere sahiptir. Mobil ajanda salt okunurdur. Uzak sohbet araçları okuma riskiyle sınırlıdır. SOS ve paylaşım düğmeleri bağımsız, açık kullanıcı işlemleridir. Canlı bir sistemde SOS testi yapmayın. Etkinleştirilmiş bildirim veya modem gerçek kişilere ulaşabilir.
- Görev, arama ve kütüphane SQL değerleri bağlanmış parametrelerdir. FTS sorguları kelimelere ayrılır. Ajanda değişikliği SQLite yazma işlemi içinde sürüm kontrolüyle yapılır. Eski sürüm reddedilir. Vade ilerletme ve uyarı kaydı aynı işlemdedir. Kodlar ve onaylar kilit altında tek kullanımlıdır.
- Yeni yayın bağlantıları önceden belirlenmiş HTTPS adresleriyle sınırlıdır. DNS için herkese açık IPv4 yanıtı şarttır. Denetlenen IP'ye bağlanılır, TLS sertifikası kaynak adına göre kontrol edilir. Yönlendirmeler, sıkıştırılmış/büyük yanıtlar ve XML varlık tanımları reddedilir. Başlıklar veri olarak işlenir. Adresler metin olarak sunulur. Yayın içeriği komut, model istemi veya çalıştırılabilir HTML olarak aktarılmaz. Yeni bir kaynak eklerken adres, tarih ve veri biçimini doğrulayan test ekleyin.
- Sıradan model sohbeti, belge özetleme ve diğer kurulu hizmetler kendi veri yollarını kullanır. Özellikle bulut modelini yalnızca veri paylaşımını anladığınızda seçin. Harita kareleri, dış sunucu, ses modeli indirme ve ntfy kullanımında ilgili sağlayıcı ağ bilgisi alabilir. Gizli bilgi ve erişim anahtarlarını TOML’a, URL’ye veya depoya koymayın.

## Sınırlar ve bildirim

Yerel testler bağımsız bir güvenlik denetiminin yerini tutmaz. Çoklu sunucu, fiziksel cihazlar, ağ sağlayıcısı ihlali, kötü niyetli yerel kullanıcı, sistem anahtar kasası ve bağımlılık tedarik zinciri için ek inceleme gerekir. Eşleştirme cihazından sonra gelen her isteğin iptal durumunu kontrol eder. Başlamış bir dış işlem geri alınamayabilir.

Bir sorun bulursanız varsa GitHub’ın özel güvenlik bildirim kanalını kullanın. Bu kanal yoksa bakımcıdan özel bildirim yolu isteyin. Herkese açık kayda kişisel belge, cihaz kodu, hassas günlük veya ayrıntılı kötüye kullanım örneği koymayın.
