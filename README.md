# JARVIS • Günüm

Türkçe kişisel asistan • Windows x64 • Tek kullanıcı • 0.3.0

**Günüm** panelinde bir hatırlatıcı kurun, yaklaşan işlerinizi görün ve seçtiğiniz kaynaklardan günlük bülten alın. Yazılı ve bas-konuş komutları aynı yerel ajandayı kullanır. Bu işlevler için bulut modeli veya ücretli API anahtarı gerekmez.

## İlk çalıştırma

Windows’ta Python 3.12 x64, pip ve Edge WebView2 Runtime kullanılarak denendi. PowerShell’de proje kökünde çalıştırın.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\baslat.bat
```

Sesli giriş için isteğe bağlı `.\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt` komutunu kullanın. İlk tanıma Whisper modelini indirebilir. Genel sohbet için kendi dil modeli sağlayıcınızı ayarlayın. Yerel Ollama ilk seçenektir. Ollama kurulu değilse normal sohbet modeli bağlı görünmez. Ajanda ve bülten çalışmaya devam eder.

1. **Günüm → Tercihler** altında il ve kaynakları seçip kaydedin. Otomatik yenileme ve mobil iletim başlangıçta kapalıdır.
2. **Hatırlatıcılar** içinde bir şablon seçin veya “Her pazartesi saat dokuzda derse hazırlanmayı hatırlat” yazın.
3. **Günlük özet → Şimdi yenile** ile yayınları alın. “Bilgi ara iklim” komutu seçilen yayın başlıklarını ve yerel kütüphane dizinini tarar.
4. Gerekirse `.\baslat.bat --browser` ile yerel tarayıcıya geçin. Yapılandırma varsayılanları için [örnek ayarlara](config.example.toml) bakın. Ayar kaydında kişisel bir `config.toml` oluşur. Bu dosyayı paylaşmayın.

## Neler var?

| Alan | Destek ve sınırlar |
|---|---|
| SQLite ajanda | Tek sefer, günlük, haftalık, hafta içi ve yıllık görevler. Kontrol listeleri, düzenleme, erteleme, tamamlanma ve iptal. Bilgisayar kapalıyken bildirim yok. |
| Günlük bülten | TRT Haber, TCMB, Open-Meteo, KGM, AFAD ve Kahramanmaraş belediyesi. Kaynak tarihi ve son alınan veri ayrı gösterilir. Canlı ve eksiksiz olay takibi sunulmaz. |
| Kütüphane | Yerel klasörleri dizinleme, FTS5 ve isteğe bağlı yerel Kiwix. Özel arama metni yayın adreslerine eklenmez. |
| Eşleşmiş web | Kullanıcıya ait sunucudaki `/m` sayfası. Sahip rolü ajanda ve bülteni okur. Aile rolü bunlara erişemez. |
| Mobil istemciler | Android için Java, iPhone için SwiftUI kaynakları. Alan adını onaylatıp sistem tarayıcı oturumunu açarlar. Ayrıcalıklı JavaScript köprüsü içermezler. |
| Diğer modüller | Yerel hafıza ve belgeler, isteğe bağlı telefon bildirimi, paylaşım, SOS, kamera ve cihaz bağlantıları. Donanım ve sağlayıcılar ayrı kurulur. |

## Güvenli erişim

Masaüstü yönetimi yerel kalır. Yalnızca mobil bağlantıyı açtıktan ve özel alan adını tanımladıktan sonra `.\baslat.bat --web-port 8787` kullanılabilir. Cloudflare Access korumalı tüneli ayrı mobil girişe bağlayın. 8765 numaralı yönetim portunu paylaşmayın. Bu proje çok kullanıcılı bir barındırma hizmeti sunmaz.

- [Windows, Android, iPhone ve Cloudflare kurulumu](docs/GUNUM.md)
- [Yerel tünel yapılandırma şablonu](deploy/cloudflared.example.yml)
- [Güvenlik, veri işleme ve sınırlar](SECURITY.md)
- [Mobil ve masaüstü paketlerini üretme](docs/DERLEME.md)
- [Bağımlılıklar ve üçüncü taraf hakları](THIRD_PARTY.md) · [Envanter](docs/ENVANTER.md)
- [Katkıda bulunma](CONTRIBUTING.md) · [MIT lisansı](LICENSE)

## Testler

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m jarvis --verify-offline
.\.venv\Scripts\python.exe -m jarvis --self-test
```

İlk komut bağımlılıkları indirir. Testler geçici dosyalar ve sahte alıcılar kullanır. Son komut Windows’ta gizli bir WebView2 penceresinde arayüzün yüklendiğini denetler.

Kaynak deposu kişisel profil, önceden derlenmiş uygulama, dağıtım anahtarı ve yayın içeriği içermez. MIT lisansı projeye ait kod ve belgeler içindir. Üçüncü taraf sağlayıcıları, adlandırma hakları ve ikili dağıtımlar ayrı değerlendirilmelidir.
