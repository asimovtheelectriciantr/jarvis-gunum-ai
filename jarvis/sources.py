"""Salt okunur sabit yayınlar. Arama sözcükleri hiçbir zaman URL'ye girmez."""
import http.client
import ipaddress
import json
import math
import re
import socket
import ssl
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from lxml import etree, html


def fold(s):
    return s.lower().replace("\u0307", "").translate(str.maketrans("ıüöçşğâ", "iuocsga"))


# Yaklaşık il merkezleri, cihaz veya kullanıcı koordinatı alınmaz.
CENTERS = {row.split()[0]: row.split()[1:] for row in """Adana 37.00 35.32
Adıyaman 37.76 38.28
Afyonkarahisar 38.76 30.54
Ağrı 39.72 43.05
Aksaray 38.37 34.03
Amasya 40.65 35.83
Ankara 39.93 32.86
Antalya 36.89 30.71
Ardahan 41.11 42.70
Artvin 41.18 41.82
Aydın 37.85 27.84
Balıkesir 39.65 27.88
Bartın 41.63 32.34
Batman 37.88 41.13
Bayburt 40.26 40.23
Bilecik 40.14 29.98
Bingöl 38.89 40.50
Bitlis 38.40 42.11
Bolu 40.73 31.61
Burdur 37.72 30.29
Bursa 40.19 29.06
Çanakkale 40.15 26.41
Çankırı 40.60 33.62
Çorum 40.55 34.95
Denizli 37.78 29.09
Diyarbakır 37.91 40.23
Düzce 40.84 31.16
Edirne 41.68 26.56
Elazığ 38.68 39.22
Erzincan 39.75 39.49
Erzurum 39.90 41.27
Eskişehir 39.77 30.52
Gaziantep 37.07 37.38
Giresun 40.92 38.39
Gümüşhane 40.46 39.48
Hakkari 37.57 43.74
Hatay 36.20 36.16
Iğdır 39.92 44.04
Isparta 37.76 30.55
İstanbul 41.01 28.98
İzmir 38.42 27.14
Kahramanmaraş 37.58 36.93
Karabük 41.20 32.62
Karaman 37.18 33.22
Kars 40.60 43.10
Kastamonu 41.39 33.78
Kayseri 38.72 35.49
Kırıkkale 39.85 33.51
Kırklareli 41.74 27.23
Kırşehir 39.15 34.16
Kilis 36.72 37.12
Kocaeli 40.77 29.94
Konya 37.87 32.49
Kütahya 39.42 29.99
Malatya 38.35 38.31
Manisa 38.62 27.43
Mardin 37.31 40.74
Mersin 36.80 34.63
Muğla 37.22 28.36
Muş 38.73 41.49
Nevşehir 38.62 34.71
Niğde 37.97 34.68
Ordu 40.98 37.88
Osmaniye 37.07 36.25
Rize 41.02 40.52
Sakarya 40.78 30.40
Samsun 41.29 36.33
Siirt 37.93 41.94
Sinop 42.03 35.15
Sivas 39.75 37.02
Şanlıurfa 37.16 38.79
Şırnak 37.52 42.46
Tekirdağ 40.98 27.51
Tokat 40.32 36.55
Trabzon 41.00 39.72
Tunceli 39.11 39.55
Uşak 38.68 29.40
Van 38.50 43.38
Yalova 40.65 29.27
Yozgat 39.82 34.81
Zonguldak 41.46 31.79""".splitlines()}

SOURCES = {
    "tr": ("Türkiye · TRT Haber", "https://www.trthaber.com/turkiye_articles.rss"),
    "world": ("Dünya · TRT Haber", "https://www.trthaber.com/dunya_articles.rss"),
    "tech": ("Bilim ve teknoloji · TRT Haber", "https://www.trthaber.com/bilim_teknoloji_articles.rss"),
    "fx": ("Döviz · TCMB", "https://www.tcmb.gov.tr/kurlar/today.xml"),
    "weather": ("Hava · Open-Meteo", "https://api.open-meteo.com/v1/forecast"),
    "roads": ("Kapalı yollar · KGM", "https://www.kgm.gov.tr/sayfalar/kgm/sitetr/yoldanisma/trafigekapaliyollar.aspx"),
    "local": ("Son depremler · AFAD", "https://deprem.afad.gov.tr/last-earthquakes.html"),
    "town": ("Belediye · Kahramanmaraş", "https://kahramanmaras.bel.tr/rss.xml"),
    "edu": ("Eğitim · TRT Haber", "https://www.trthaber.com/egitim_articles.rss"),
    "arts": ("Kültür ve sanat · TRT Haber", "https://www.trthaber.com/kultur_sanat_articles.rss"),
}
REGIONAL = {"weather", "roads", "local", "town"}
LIMIT = 1_500_000


def source_url(key, city=""):
    url = SOURCES[key][1]
    if key == "weather":
        lat, lon = CENTERS[city]
        url += (f"?latitude={lat}&longitude={lon}&current=temperature_2m,weather_code,"
                "wind_speed_10m&timezone=auto")
    return url


ALLOWED = frozenset([source_url(k) for k in SOURCES if k != "weather"] +
                    [source_url("weather", city) for city in CENTERS])


def addresses(host):
    # Karışık yanıtları da reddet. Bağlantıda bir daha DNS çözme.
    ips = {r[4][0] for r in socket.getaddrinfo(host + ".", 443, socket.AF_INET, socket.SOCK_STREAM)}
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast
                      for ip in ips):
        raise ValueError("Genel ağ adresi gerekli.")
    return sorted(ips)


class DirectHTTPS(http.client.HTTPSConnection):
    def connect(self):
        ip = addresses(self.host)[0]
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            raw.settimeout(6)
            raw.connect((ip, 443))
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def download(url):
    if url not in ALLOWED:
        raise ValueError("Kaynak izin listesinde yok.")
    u = urlsplit(url)
    conn = DirectHTTPS(u.hostname, timeout=6, context=ssl.create_default_context())
    start = time.monotonic()
    try:
        conn.request("GET", u.path + ("?" + u.query if u.query else ""),
                     headers={"User-Agent": "JarvisReader/0.3", "Accept-Encoding": "identity",
                              "Connection": "close"})
        response = conn.getresponse()
        if response.status != 200 or response.getheader("Content-Encoding", "identity") != "identity":
            raise ValueError("Yanıt reddedildi.")
        data = bytearray()
        while len(data) <= LIMIT and time.monotonic() - start < 12:
            chunk = response.read1(32768)
            if not chunk:
                return bytes(data)
            data.extend(chunk)
        raise ValueError("Boyut veya süre sınırı.")
    finally:
        conn.close()


def clean(s, limit=260):
    return " ".join(re.sub(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", s).split())[:limit]


def item(title, url, date, **extra):
    return dict(title=clean(title), url=url, date=date, **extra)


def published(date):
    try:
        try:
            dt = datetime.fromisoformat(date.replace("Z", "+00:00"))
        except ValueError:
            dt = parsedate_to_datetime(date)
        return dt.astimezone().strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        return "Tarih belirtilmemiş"


def article(url, dest):
    # Keyfi bağlantıları ve yönlendirme parametrelerini hiç taşımıyoruz.
    if url in ALLOWED and urlsplit(url).hostname == "www.trthaber.com" and re.fullmatch(
            r"https://www\.trthaber\.com/haber/[a-z0-9_-]+/[a-z0-9_-]+-\d+\.html", dest):
        return dest
    if url == SOURCES["town"][1] and re.fullmatch(
            r"https://kahramanmaras\.bel\.tr/haber/\d{4}/\d{2}/\d{2}/[a-z0-9_-]+", dest):
        return dest
    return url


def feed(root, url):
    result = []
    for node in root.iter("{*}item", "{*}entry"):
        title = clean(node.findtext("{*}title", ""))
        if not title:
            continue
        link = node.find("{*}link")
        dest = (link.get("href") or link.text or "").strip() if link is not None else ""
        date = next((node.findtext("{*}" + k) for k in ("pubDate", "published", "updated", "date")
                     if node.findtext("{*}" + k)), "")
        result.append(item(title, article(url, dest), published(date)))
        if len(result) == 100:
            break
    if not result:
        raise ValueError("Okunabilir başlık bulunamadı.")
    return result


def regional(key, raw, url, city):
    tree = html.fromstring(raw, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    result, valid = [], 0
    for row in tree.xpath("//tr"):
        c = [clean(x.text_content(), 800) for x in row.xpath("./td")]
        if key == "roads" and len(c) >= 13 and re.fullmatch(r"\d+\.\d+\.\d{4}", c[9]):
            valid += 1
            if re.search(r"\b" + fold(city) + r"\b", fold(" ".join([c[2], c[5], c[12]]))):
                title = f"{c[3]} · {c[6]} · {c[5]} · {c[12]}"
                result.append(item(title, url, c[11] or c[9], identity="|".join(c[3:11])))
        elif key == "local" and len(c) >= 7 and re.match(r"\d{4}-\d\d-\d\d ", c[0]):
            valid += 1
            if re.search(r"\b" + fold(city) + r"\b", fold(c[6])):
                result.append(item(f"{c[6]} · {c[4]} {c[5]} · Derinlik {c[3]} km", url,
                                   datetime.fromisoformat(c[0]).strftime("%d.%m.%Y %H:%M:%S")))
    if not valid:
        raise ValueError("Tablo doğrulanamadı.")
    return result


def read_source(key, city, fetch=download):
    url = source_url(key, city)
    raw = fetch(url)
    if len(raw) > LIMIT:
        raise ValueError("Büyük yanıt.")
    if key in ("roads", "local"):
        return regional(key, raw, url, city)
    if key == "weather":
        data = json.loads(raw)["current"]
        temp, wind, code = float(data["temperature_2m"]), float(data["wind_speed_10m"]), int(data["weather_code"])
        if not all(map(math.isfinite, (temp, wind))):
            raise ValueError()
        sky = ("Açık" if code == 0 else "Bulutlu" if code <= 3 else "Sis" if code in (45, 48)
               else "Kar" if code in (71, 73, 75, 77, 85, 86) else "Gök gürültülü" if code >= 95
               else "Yağışlı")
        return [item(f"{city} · {temp:g} °C · {sky} · Rüzgâr {wind:g} km/sa", url,
                     datetime.fromisoformat(data["time"]).strftime("%d.%m.%Y %H:%M"))]
    if b"\0" in raw or re.search(br"<!DOCTYPE|<!ENTITY", raw, re.I):
        raise ValueError("XML bildirimi reddedildi.")
    root = etree.fromstring(raw, parser=etree.XMLParser(resolve_entities=False, load_dtd=False,
                                                       no_network=True, huge_tree=False))
    if key != "fx":
        return feed(root, url)
    date = datetime.strptime(root.attrib["Tarih"], "%d.%m.%Y").strftime("%d.%m.%Y")
    result = []
    for c in root.findall("Currency"):
        code = c.get("Kod")
        buy, sell = c.findtext("ForexBuying") or "", c.findtext("ForexSelling") or ""
        if code in ("USD", "EUR", "GBP") and all(re.fullmatch(r"\d+(\.\d+)?", v) for v in (buy, sell)):
            result.append(item(f"{code} · Alış {buy} TL · Satış {sell} TL", url, date))
    if not result:
        raise ValueError("Kur verisi yok.")
    return result
