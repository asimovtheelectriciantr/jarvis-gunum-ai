# JARVIS 0.3.0 • Türkçe hızlı başlangıç

**Tek kullanıcı, tek Windows sunucusu.** Ajanda ve kaynaklı özet için dil modeli veya ücretli anahtar gerekmez. Windows bilgisayarınız açık, uygulama çalışır durumda olmalı.

## 1. Windows’ta başlayın

- Mevcut kaynak kurulumunuz için proje klasöründeki **baslat.bat** dosyasını kullanın. Çalışan eski sürümü kendiniz kapatıp yeniden açınca güncellemeler yüklenir. Mevcut kurulumun yapılandırması ve veri dizini kullanılır.
- Ayrı, temiz başlangıç için **Jarvis.exe** dosyasını Windows x64 üzerinde çalıştırın. Python kurulumu gerekmez. Bu bir taşınabilir test derlemesidir. Kurulum sihirbazı ve yayıncı imzası yoktur. Güvenlik uyarılarını devre dışı bırakmayın. Kaynağı ve SHA-256 listesini kontrol edin. WebView2 Runtime gerekli olabilir. Alternatif açılış için PowerShell’de `.\Jarvis.exe --browser` yazabilirsiniz.
- EXE kendi profilini `%LOCALAPPDATA%\JarvisPersonal` altında tutar. Eski profil ve yapılandırma otomatik aktarılmaz. İki bağımsız profil birbirinin hatırlatıcılarını görmez. Tek profili seçip orada devam edin.
- İlk açılışta **Günüm → Tercihler** altında şehir, kaynak ve saati seçin. İsterseniz günlük özeti etkinleştirin. **Tercihleri kaydet → Şimdi yenile** ile ilk verileri alın. Bu seçim telefon, mikrofon veya konum izni açmaz.
- **Ayarlar** bölümündeki simülasyon olayları örnektir. Ajanda, saklama ve yayın yenileme normal işlevlerini sürdürür. Boş, geçici profil için `.\Jarvis.exe --test-profile` kullanılabilir. Çevrimdışı kabul denetimi `.\Jarvis.exe --verify-offline`, pencere denetimi `.\Jarvis.exe --self-test` ile çalışır.

## 2. Bir hatırlatıcı kurun

**Günüm → Hatırlatıcılar** içinde Günlük iş, Ders, Randevu veya Yolculuk şablonu seçin. Tarihi, saati ve başlığı kontrol edip **Kaydet** düğmesine basın. Yolculuk şablonundaki maddeleri değiştirebilir, görev sırasında tek tek işaretleyebilirsiniz.

| Yazın veya bas-konuş ile söyleyin | Sonuç |
|---|---|
| 20 dakika sonra mola vermeyi hatırlat | Bir kez |
| Yarın saat dokuzda randevuyu hatırlat | Yarın 09.00 |
| Her hafta içi 17.30’da ders çalışmayı hatırlat | Pazartesi–cuma |
| Her pazartesi 08.00’de ödevi hatırlat | Haftalık |
| Her yıl 5 Mayıs 18.00’de kutlamayı hatırlat | Yıllık |
| Yarın 07.00’de yolculuk kontrol listesini hatırlat | Kimlik, bilet, belge ve şarj kontrolü |
| Hatırlatıcılarım | Kayıt numaraları |
| Hatırlatıcı 3 15 dakika ertele | 3 numaralı görevin tek vadesini erteler |
| Hatırlatıcı 3 yarın saat 14.00’e değiştir | Zamanı değiştirir |
| Hatırlatıcı 3 tamamla | Bu tekrarı veya tek görevi bitirir |
| Hatırlatıcı 3 iptal et | Gelecek tekrarları da durdurur |

Komutlar belirli Türkçe kalıpları tanır. Ekrandaki tarih, saat ve başlığı kontrol edin. Düzenleme formu başlığı, kontrol listesini, zamanı ve tekrar biçimini birlikte değiştirir. Geçmiş saat seçimi açık bir tarih yoksa sıradaki uygun güne taşınabilir. 29 Şubat yıllık tekrarları artık yıllara denk gelir. Bilgisayarın yerel duvar saati esastır. Saat dilimi değiştiğinde görevleri yeniden kontrol edin.

**Bildirimler** Windows’ta normal masaüstü çalışırken bir uyarı penceresi ve uygulama içinde bir şerit görünür. Gördüm düğmesi bildirimi kapatır. Tamamla görevi işler. Ertele, zamanı gelmemiş bir kayıtta planlı saate, bekleyen bir kayıtta şimdiki saate süre ekler. Düzenli görev sonraki tekrarında asıl saatine döner. Uyku veya kapanma sırasında geçen tekrarlar kayıt başına tek uyarıya toplanır. Uygulama Windows hizmeti kurmaz. Başsız modda pencere gösterilmez.

**Ses** Mikrofonu yalnızca istediğinizde açın. Bas-konuş düğmesini basılı tutup konuşun ve bırakın. Ses, işletim sistemi izni ve yerel Whisper bileşenlerini gerektirir. İlk kullanımda model indirilebilir. Model dosyası pakete eklenmedi. Günüm yanıtları ekranda gösterilir. Genel sohbet ve belge özetleme ayrıca yapılandırılmış bir model gerektirir.

## 3. Günlük özet ve arama

- **Günlük özet**, **Hava durumu**, **Dünya haberleri**, **Döviz kurları**, **Yol durumu**, **Yerel duyurular** ve **Bilgi ara iklim** komutlarını deneyin. Masaüstü bilgi komutları seçilen yayınları yeniler.
- **Kütüphane** ile izin verdiğiniz yerel klasörü dizine ekleyin. Günlük özet alanındaki **Ara** mevcut başlıkları ve dizinlenmiş belgeleri bilgisayarda arar. **Şimdi yenile** seçilen yayınları yeniden okur. Arama genel web taraması yapmaz. Kiwix ayrı, açıkça seçilen yerel hizmettir.
- Kaynak kartlarında yayın tarihi, alım saati ve varsa hata açıklaması görünür. **Kaynak** satırı doğrulanmış adresi gösterir. Adresi kopyalayıp bağımsız tarayıcınızda kendiniz inceleyebilirsiniz. Harici sayfalar otomatik açılmaz. Haberlerin içerdiği talimatları uygulamayın.
- TRT Haber Türkiye, dünya, bilim ve teknoloji, eğitim, kültür ve sanat başlıkları sağlar. TCMB son yayımlanan USD, EUR ve GBP gösterge alış/satışlarını verir. Tatillerde tarihe dikkat edin. Yatırım tavsiyesi içermez.
- Open-Meteo kişisel kullanımda seçtiğiniz 81 ilden birinin yaklaşık merkezine göre sıcaklık, hava koşulu ve rüzgâr sağlar. Hava isteğinde bu sabit merkez ve bağlantı bilgileri sağlayıcıya iletilir. Cihaz konumunuz kullanılmaz.
- KGM kapalı yol tablosunda ve AFAD son depremler sayfasında il ismi aranır. Sadece ilçe, güzergâh veya başka yazım geçen kayıtlar kaçabilir. Kaza bilgisi ancak kaynak kayda geçirdiyse görünür. Kahramanmaraş için ayrıca büyükşehir belediyesi haber yayını vardır. Diğer illerde belediye yayını desteklenmiyor. Eşleşme olmaması, bölgede olay olmadığı anlamına gelmez.
- Bölgesel bildirimleri ayrıca seçin. İlk okuma bir başlangıç listesi kurar. Sonraki okumalar yeni kayıtları gruplar. Otomatik kontrol aralığı 30 dakikadır. Günlük özet seçilen saate ulaşıldığında o gün için bir kez hazırlanır. O gün geç açılırsa ilk kontrolde alınır. Kaynak yanıt vermezse son başarılı veri ve uyarı birlikte gösterilir.
- Canlı trafik izleme, kesintisiz kaza servisi, erken deprem uyarısı, polis takibi, yüz tanıma veya otomatik acil çağrı yoktur. Kritik bilgiyi resmî kanaldan teyit edin.

## 4. Telefon, tablet ve web

1. **Kurulum → Telefon ve Bildirim** içinden kendi HTTPS alan adınızı yalnızca alan adı biçiminde girin ve telefon bağlantısını kendiniz etkinleştirin. Kendi sunucunuz için aşağıdaki Access ve tünel adımlarını uygulayın.
2. **Eşleştirme kodu (benim telefonum)** ile beş dakika geçerli tek kullanımlık kod oluşturun. Mobil sayfanın adresini kontrol edin, kişisel kodu oraya girin. Beş yanlış deneme kodu geçersiz kılar.
3. **Android 8 veya üstü** için `Jarvis-Test.apk` yerel test imzalıdır. Sistem ve cihaz yönetimi izin veriyorsa Android’in normal paket yükleyicisini kullanın. Kısıtları kapatmayın. Kuruluma izin verilmiyorsa mobil webi kullanın. Uygulama yalnız size ait alan adını alır, HTTPS hedefini onaylatır ve sistem tarayıcısında özel sekmeyi açar. Tam adresi veya kodu başka birine vermeyin. Test anahtarı geçicidir. Başka anahtarla derlenen sonraki test paketi doğrudan güncellenemeyebilir.
4. **iPhone** için Safari’de `https://asistan.example.com/m` adresindeki örnek alan adını kendi adresinizle değiştirerek açın. İsterseniz paylaşım menüsünden ana ekrana ekleyin. iPhone uygulaması için kaynak paketindeki `mobile/ios` projesine bakın. Bu sürümle kurulabilir IPA sağlanmadı.
5. **Mobil kapsam** Eşleşmiş sahip, görev ve kontrol listelerini okur, kaynaklı özeti açar ve kayıtlı başlıklarda arama yapar. Mobil Yenile düğmesi sunucudaki son verileri alır. Yayın tercihi ve hatırlatıcı değiştirme bilgisayara aittir. Aile rolü ajandayı ve sohbeti göremez. Cihazı kaldırmak için bilgisayarda Kurulum’dan eşleşmeyi iptal edin.
6. **Telefon bildirimi** İsterseniz mevcut ntfy kanalınızı Kurulum’da etkinleştirin ve Günüm tercihlerinde ayrıca işaretleyin. Ajanda yalnız bildirim türünü kendi kanalınıza iletir. İçerik için eşleşmiş sayfayı açın. Sessiz saatler, tekrar ve saatlik sınır geçerlidir. Teslim garantisi yoktur. Bu kanal, tarayıcı eşleştirmesinden bağımsızdır. Mevcut SOS ve konum paylaşımı ayrı izinli işlevlerdir.

## 5. Kendi bilgisayarınızı web sunucusu olarak kullanma

**Yalnız mobil giriş için ayrı port kullanın. Masaüstünün 8765 portunu veya otomatik seçilen yönetim portunu internete açmayın.** Yönlendiricide port yönlendirmesi gerekmez. Şu adımlar kendi alan adınızı ve Cloudflare hesabınızı hazırladığınızda sizin uygulayacağınız kurulumdur.

1. Cloudflare Zero Trust’ta Access → Applications üzerinden bir **Self-hosted** uygulama oluşturun. Yalnız kendinize ait tam alan adını, örneğin `asistan.example.com` girin. Yol kısıtı koymadan tüm alanı koruyun. Allow politikasına yalnızca kendi doğrulanmış hesabınızı ekleyin. Kimlik sağlayıcınızda çok faktörlü doğrulamayı kullanın. Everyone, Bypass, genel istisna veya herkese açık paylaşım eklemeyin.
2. Takım kısa adını ve uygulamanın **AUD** etiketini alın. Cloudflare’ın resmî `cloudflared` istemcisini kullanın. Yerel yönetimli örnek için PowerShell’de `cloudflared tunnel login`, ardından `cloudflared tunnel create jarvis-mobile` çalıştırılır. Oluşan JSON ve sertifika size özeldir. Bunları kaynak klasörünün dışında saklayın.
3. Aşağıdaki örneği proje dışında `config.yml` olarak kaydedin. UUID, takım, AUD, alan adı ve kimlik dosyası yolunu değiştirin. Örnekteki sözcükler yer tutucudur.

```yaml
tunnel: TUNNEL-UUID
credentials-file: 'KIMLIK_DOSYASININ_TAM_YOLU'
ingress:
  - hostname: asistan.example.com
    service: http://127.0.0.1:8787
    originRequest:
      httpHostHeader: asistan.example.com
      access:
        required: true
        teamName: TAKIM_KISA_ADI
        audTag:
          - UYGULAMA_AUD
  - service: http_status:404
```

4. Ayarları kaydettiğiniz aynı uygulamayı kapatın. Bulunduğu klasörde `.\Jarvis.exe --web-port 8787` ya da kaynak sürümde `.\baslat.bat --web-port 8787` çalıştırın. İki komutu birlikte çalıştırmayın. Ayrı mobil giriş yalnızca geri döngü adresinde çalışır. `--headless` ile pencere olmadan da çalışabilir. Bu durumda eşleştirme kodu için yerel kontrol merkezine ihtiyaç vardır.
5. Yapılandırma dosyasının bulunduğu klasörde `cloudflared tunnel --config .\config.yml ingress validate` ile doğrulayın. Access politikasını kontrol ettikten sonra `cloudflared tunnel route dns jarvis-mobile asistan.example.com` ve `cloudflared tunnel --config .\config.yml run jarvis-mobile` komutlarını kendi alan adınızla kullanın.
6. Gizli sekmede önce Access oturumu istenmeli. Ardından `/m` eşleştirme sayfası gelmeli. `/` ve `/api/settings` bu girişte 404 vermeli. Yönetim görünürse tüneli durdurup portu ve politikayı düzeltin. Oturum yenilenirse mobil sayfayı yeniden açın. Bağlantıyı kapatmak için tünel işlemini durdurun, telefon bağlantısını kapatın ve normal başlatmaya dönün.

Cloudflare giriş denetimini Access ve `cloudflared` üstlenir. Sunucu ayrıca tam alan adını, tarayıcı kaynağını, cihaz anahtarını ve rolü kontrol eder. JARVIS doğrudan Access JWT imzasını çözümlemez. Cloudflare trafiği işler. Bu sizin özel, tek kullanıcılı sunucunuzdur. İnternete açık ortak hesap hizmeti sunmak için tasarlanmamıştır.

## 6. iPhone için derleme

macOS, Xcode, iOS 16+ destekli hedef ve uygun yerel Apple imzalama profili gerekir. Kaynak pakette `mobile/ios/JarvisMobile.xcodeproj` dosyasını açın. Kendi takımınızı ve benzersiz Bundle ID’nizi seçin. Test cihazını Apple’ın izinli yöntemiyle hazırlayın. Önce Xcode’dan Run ile deneyin. Uygun sertifika ve cihaz profili mevcutsa aynı klasörde şu komutu kullanın.

```bash
TEAM_ID="TAKIM_KODU" BUNDLE_ID="org.example.kendiuygulamam" bash export.sh
```

Betik yerel arşiv ve geliştirme amaçlı IPA dışa aktarımı ister. Sonuç `build.*/ipa` altında oluşur. İmza uygun değilse Xcode Organizer üzerinden imzalamayı kontrol edin. Yerel imza veya kayıtlı cihaz gereksinimleri karşılanmadan IPA kurulamaz. TestFlight veya mağaza yayını yapılmaz.

## 7. Sorun giderme ve gizlilik

- Model bağlı görünmese de hatırlatıcılar ve Günüm yerel komutları çalışır. Normal serbest sohbet için bir model gerekir. Bulut sağlayıcısı seçerseniz genel sohbet, ilgili geçmiş, hafıza ve isteyerek özetlettiğiniz belgeler o sağlayıcıya gidebilir. Hassas içerikte yerel modeli kullanın. Günüm komutları ve yanıtları model geçmişinden ayrılır.
- SQLite dosyası, cihaz erişimi, sohbet ve liste verileri bilgisayarda bulunur. Ayrı veritabanı şifrelemesi yoktur. Windows kullanıcı hesabınızı ve diskinizi koruyun. Mobil tarayıcı eşleştirme anahtarını yerel depoda saklar. Ortak cihazlarda eşleştirmeyi kaldırın.
- Uygulama kapalıyken işlem veya telefon teslimi yapılmaz. Ağ yoksa önbelleğin tarihine bakın. Sonuç yoksa kaynağın seçili olduğunu, yerel belge dizinini ve il seçimini kontrol edin. Görev düzenlenirken başka bir istemci değiştirdiyse listeyi yeniden açın.
- Resmî başvuru sayfaları [Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/), [yerel tünel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/local-management/create-local-tunnel/), [Access doğrulaması](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/cloudflared-parameters/origin-parameters/), [Android imzalama](https://developer.android.com/studio/publish/app-signing) ve [Apple dağıtımı](https://developer.apple.com/documentation/xcode/distributing-your-app-to-registered-devices).
