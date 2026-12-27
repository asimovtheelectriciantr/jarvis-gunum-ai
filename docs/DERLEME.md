# Yerel derleme

## Windows

Temiz kaynak klasöründe, Windows x64 ve Python 3.12 ile PowerShell komutlarını çalıştırın. Kişisel yapılandırmayı veya veritabanını kaynak ağacına koymayın. Sürümleri sınırlandıran dosya denenen ortamın kaydıdır. Yayın öncesinde bağımlılıkların güncel destek ve güvenlik durumunu ayrı değerlendirin.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints-windows.txt -r requirements.txt -r requirements-voice.txt -r requirements-dev.txt pyinstaller==6.22.3
.\.venv\Scripts\python.exe -m pytest -q
.\scripts\build-windows.ps1
.\dist\Jarvis.exe --self-test
```

Çıktı `dist/Jarvis.exe` dosyasıdır. Kaynak uygulama kodu, Windows Python çalışma zamanı, bağımlılıklar ve web dosyaları birleştirilir. Model ağırlıkları, yapılandırma, veritabanı ve imzalama sertifikası eklenmez. Authenticode imzası ayrıca gerekir. Paket oluştururken kişisel ortam değişkenlerinin programa gömülmediğini ve dosya listesini kontrol edin.

## Android

JDK 17, Android SDK Platform 35 ve Build Tools 35.0.0 ile yerel betiği kullanın. Android Studio SDK Manager üzerinden resmî bileşenleri kurabilirsiniz.

```powershell
.\mobile\android\build.ps1 -Tools "$env:ANDROID_HOME\build-tools\35.0.0" -Platform "$env:ANDROID_HOME\platforms\android-35"
```

Betiğin sonunda üretilen APK yolu yazılır. `zipalign` ve `apksigner verify` uygulanır. APK Android 8+ hedefler. Test anahtarı her derlemede yenidir ve betik sonunda silinir. Üretim paketinde kendi imzalama sürecinizi kullanın. Keystore veya parolayı depoya koymayın. Basit alan adı sınaması için `javac -encoding UTF-8 -d build/address mobile/android/Address.java mobile/android/AddressTest.java` ve `java -cp build/address org.jarvis.personal.AddressTest` çalıştırılabilir.

## iPhone ve mobil web

`mobile/ios/JarvisMobile.xcodeproj` için [iPhone adımlarını](GUNUM.md) izleyin. Xcode projesi SwiftUI ve SafariServices kullanır. Android sistem tarayıcısı özel sekmesini destekliyorsa bu sekmeyi açar. İki istemci de kullanıcıdan yalnızca kendi sunucusunun alan adını alır. Kullanıcı hedefi onaylayınca sabit HTTPS `/m` yolu açılır. İstemcide anahtar, sunucu parolası veya hesap bulunmaz. Beklenmeyen bir tarayıcı hedefinde kod girmeyin. Oturum sürekliliği ve tarayıcı çerezleri cihaz sürümüne bağlıdır.

Bu istemciler bilgisayardaki sunucunun açık olmasını gerektirir. Bağımsız telefon zamanlayıcısı ya da yerel arka plan bildirim hizmeti sağlamaz. Tarayıcı tabanlı istemcilerin mağaza kabulü garanti edilmez.
