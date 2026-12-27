# Üçüncü taraf hakları ve ticari dağıtım

Projenin kendi kaynak kodu ve belgeleri [MIT](LICENSE) kapsamındadır. JARVIS adı için marka araştırması yapılmadı. Bağımlılıklar, harita, ses modelleri, resmî sayfalar ve haber verileri kendi koşullarına tabidir. Depo haber içeriği, SDK, uygulama ikilisi, harici model veya başkasının dağıtım sertifikasını içermez.

## Yazılım

- [Sürüm ve lisans envanteri](docs/ENVANTER.md) test ortamındaki Python bileşenlerini gösterir. [Python](https://docs.python.org/3/license.html), Starlette, Uvicorn, lxml, NumPy, OpenCV, PyAV, pywebview, pythonnet, faster-whisper ve yardımcı bileşenlerin tam koşulları için ilgili sürümün lisans dosyalarını kontrol edin. Paket meta verileri alt kütüphanelerin tamamını açıklamayabilir.
- [PyInstaller](https://www.pyinstaller.org/en/stable/license.html) önyükleyici istisnası sağlar. Paketlenmiş bileşenlerin kendi şartları sürer. [FFmpeg](https://ffmpeg.org/legal.html) lisans koşulları etkinleştirilen kitaplıklara göre değişir. OpenCV ve PyAV dağıtımlarındaki medya bileşenleri için gerçek derleme bayrakları, LGPL/GPL kapsamı, bağlantı yöntemi, değiştirilebilirlik ve ilgili kaynak sağlama şartlarını satıştan önce değerlendirin.
- pyttsx3 meta verisinde MPL-2.0 bulunur. Windows WebView2 çalışma zamanı, SDK kitaplıkları, PortAudio, yerel kodek ve sürücüler için üretici koşullarını ayrıca kontrol edin. [WebView2 dağıtım rehberi](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution) ve [Android SDK koşulları](https://developer.android.com/studio/terms) geçerlidir.
- Whisper, Ollama ve Piper model dosyaları dahil değildir. Seçilen her model ve sesin yeniden dağıtım izni farklı olabilir. Piper ve harici model servisleri ayrı kurulur. Kullanıcının ilgili koşulları kabul etmesi gerekir.

## Veriler ve hizmetler

- [TRT Haber RSS](https://www.trthaber.com/sitene_ekle.html), [TCMB](https://www.tcmb.gov.tr/kurlar/today.xml), [KGM](https://www.kgm.gov.tr/sayfalar/kgm/sitetr/yoldanisma/trafigekapaliyollar.aspx), [AFAD](https://deprem.afad.gov.tr/last-earthquakes.html) ve [Kahramanmaraş Büyükşehir Belediyesi](https://kahramanmaras.bel.tr/rss.xml) adreslerinden kullanıcı seçimiyle veri okunur. Ticari yeniden yayın, API garantisi veya tüm içerik üzerinde serbest kullanım izni doğrulanmadı. Satıştan önce gerekli izinleri alın veya bu bileşenleri kapatın.
- Hava verisi [Open-Meteo](https://open-meteo.com/) kaynaklıdır. [Ücretsiz API şartları](https://open-meteo.com/en/terms) ticari olmayan kullanım içindir. Ticari üründe uygun sözleşme veya ayrı bir sağlayıcı gerekir. Kaynak atfını koruyun.
- Harita verisi © OpenStreetMap katkıcıları, [ODbL ve atıf koşulları](https://www.openstreetmap.org/copyright). [Karo kullanım politikası](https://operations.osmfoundation.org/policies/tiles/) ayrıca geçerlidir. Yüksek hacimli kullanım için izinli bir servis planlayın.
- ntfy, Cloudflare, harici dil modelleri ve erişim sağlayıcılarının gizlilik, saklama ve kullanım koşullarını kontrol edin. Kişisel verilerin işlenmesi, onay ve saklama süreleri için hedef ülkede bağımsız inceleme yaptırın.

Bu envanter bir uygunluk sertifikası değildir. Kişisel test sürümünü ticari dağıtıma dönüştürmeden önce ikili bağımlılıklar için hak incelemesi, tam yazılım malzeme listesi, imzalama ve güncelleme planı, fiziksel cihaz doğrulaması ve bağımsız güvenlik incelemesi gereklidir.
