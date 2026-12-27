"""Yalnızca doğrudan kullanıcı metninden çalışan Türkçe komutlar."""
import re
from datetime import datetime, timedelta

from .agenda import TRAVEL, parse_time, stamp
from .permissions import Risk
from .sources import fold

DAYS = "pazartesi sali carsamba persembe cuma cumartesi pazar".split()
MONTHS = "ocak subat mart nisan mayis haziran temmuz agustos eylul ekim kasim aralik".split()
NUM = dict(zip("sifir bir iki uc dort bes alti yedi sekiz dokuz on yirmi otuz kirk elli".split(),
               [*range(11), 20, 30, 40, 50]))
NUMBER = r"(?:\d{1,4}|(?:(?:on|yirmi|otuz|kirk|elli) )?(?:" + "|".join(NUM) + "))"
HELP = "Örneğin “Yarın saat 09.30’da randevumu hatırlat” veya “20 dakika sonra su içmeyi hatırlat” yazın."
CATEGORIES = {
    "hava": ["weather"], "hava durumu": ["weather"], "hava nasil": ["weather"],
    "doviz": ["fx"], "doviz kurlari": ["fx"], "kurlar": ["fx"], "dolar kac tl": ["fx"],
    "son haberler": ["tr", "world"], "guncel haberler": ["tr", "world"], "son dakika": ["tr", "world"],
    "haberler": ["tr", "world", "tech"], "turkiye haberleri": ["tr"], "dunya haberleri": ["world"],
    "bilim haberleri": ["tech"], "teknoloji haberleri": ["tech"], "yol durumu": ["roads"],
    "trafik": ["roads"], "trafik durumu": ["roads"], "yol kapanmalari": ["roads"], "kapali yollar": ["roads"], "yerel duyurular": ["local", "town"],
}


def number(s):
    return int(s) if s.isdigit() else sum(NUM[t] for t in s.split())


def parse_reminder(original, now):
    text = fold(original)
    if len(text) > 650:
        raise ValueError("Komut çok uzun.")
    spans = []

    def take(pattern):
        match = re.search(pattern, text)
        if match:
            spans.append(match.span())
        return match

    take(r"\bhatirlat(?:ici(?:si)?(?: kur| ekle| olustur)?|ir misin|ir misiniz)?\b")
    take(r"\bbana\b")
    take(r"^jarvis\b")
    if not re.search(r"\bhatirlat(?:ici(?:si)?|ir)?\b", text):
        raise ValueError(HELP)
    rhythm = "once"
    relative = take(rf"\b({NUMBER}|yarim) (dakika|dk|saat|gun) sonra\b")
    if relative:
        n = 0.5 if relative[1] == "yarim" else number(relative[1])
        if not 0 < n <= 3650:
            raise ValueError("Süre geçersiz.")
        when = now + timedelta(minutes=n * {"gun": 1440, "saat": 60}.get(relative[2], 1))
    else:
        target = now.date()
        weekday = take(r"\b(her (?:hafta )?)?(" + "|".join(DAYS) + r")(?: gunu)?\b")
        calendar = take(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b")
        month = take(r"\b(\d{1,2}) (" + "|".join(MONTHS) + r")(?: (\d{4}))?\b")
        tomorrow = take(r"\b(yarin|bugun|obur gun)\b")
        if sum(bool(x) for x in (weekday, calendar, month, tomorrow)) > 1:
            raise ValueError("Tek bir tarih belirtin.")
        if take(r"\b(?:her )?hafta ici(?: her gun)?\b"):
            rhythm = "weekdays"
        elif weekday and weekday[1] or take(r"\bher hafta\b"):
            rhythm = "weekly"
        elif take(r"\b(?:her gun|gunluk|her sabah|her aksam)\b"):
            rhythm = "daily"
        elif take(r"\bher yil\b"):
            rhythm = "yearly"
        if weekday:
            target += timedelta(days=(DAYS.index(weekday[2])-now.weekday()) % 7)
        if tomorrow:
            target += timedelta(days={"yarin": 1, "bugun": 0, "obur gun": 2}[tomorrow[1]])
        if calendar or month:
            m = calendar or month
            target = datetime(int(m[3] or now.year), int(m[2]) if calendar else MONTHS.index(m[2])+1,
                              int(m[1])).date()
        evening = re.search(r"\b(aksam|ogleden sonra)\b", text)
        take(r"\b(sabah|aksam|ogleden sonra)\b")
        masked = list(text)
        for a, b in spans:
            masked[a:b] = " " * (b-a)
        clock = re.search(rf"\b(?:saat )?({NUMBER})(?:[:. ](\d{{2}})| (bucuk|ceyrek))?"
                          r"(?:['’]?(?:da|de|ta|te|ya|ye))?\b", "".join(masked))
        if not clock:
            raise ValueError(HELP)
        spans.append(clock.span())
        h = number(clock[1])
        minute = int(clock[2] or {"bucuk": 30, "ceyrek": 15}.get(clock[3], 0))
        if evening and h < 12:
            h += 12
        when = datetime.combine(target, datetime.min.time()).replace(hour=h, minute=minute)
        if when <= now and not (calendar or tomorrow or month and month[3]):
            if month:
                when = when.replace(year=when.year+1)
            else:
                when += timedelta(days=7 if weekday or rhythm == "weekly" else 1)
    chars = list(original)
    for a, b in spans:
        chars[a:b] = " " * (b-a)
    title = " ".join("".join(chars).strip(" ,.!?:-").split())
    if not title:
        raise ValueError("Neyi hatırlatayım? " + HELP)
    travel = "yolculuk" in fold(title) and ("liste" in fold(title) or "kontrol" in fold(title))
    return dict(action="add", title=title, when=stamp(when), rhythm=rhythm,
                checklist=TRAVEL if travel else [])


def intent(text):
    t = fold(text.strip(" !?.")).removeprefix("jarvis ").lstrip(" ,")
    if re.search(r"\bhatirlat", t) or re.fullmatch(r"(?:gorevlerim|ajandam|bugun ne var)", t):
        return "agenda", t
    t = t.removeprefix("bana ").removeprefix("bugun ")
    if re.fullmatch(r"(?:gunluk )?ozet(?:im|i|imi)?(?: ver| getir| yenile| goster| oku)?|gunumu ozetle|gundem", t):
        return "brief", ""
    t = re.sub(r" (?:goster|getir|oku)$", "", t) if t.split(" ")[0] not in ("ara", "bilgi") else t
    if t in CATEGORIES:
        return "category", t
    if re.match(r"^(?:bilgi ara|kaynaklarda ara|gundemde ara|arastir|ara)(?: |:)", t):
        return "query", text[re.search(r"\bara(?:stir)?[ :]+", fold(text)).end():].strip()
    if t.endswith(" hakkinda bilgi topla"):
        return "query", text[:fold(text).index(" hakkinda")].strip()
    return None


def describe(r):
    t = r["pending"] or r["due"]
    status = f"{parse_time(t):%d.%m.%Y %H:%M}" if t else "kapalı"
    return f"#{r['id']} · {r['title']} · {status} · {r['repeat']}"


def schedule(app, text, t, origin):
    if (re.fullmatch(r"hatirlatici(?:lar(?:im|imi|i)?)?(?: neler| listele| goster| nelerdir)?", t)
            or t in ("gorevlerim", "ajandam", "bugun ne var")):
        entries = app.agenda.entries()
        return "\n".join(map(describe, entries[:25])) or "Aktif hatırlatıcınız yok."
    if re.search(r"\bhatirlatma(?:yin|mani|m)?\b", t):
        return "Değişiklik yapmadım. İptal etmek için örneğin “Hatırlatıcı 3 iptal et” deyin."
    if origin != "user":
        return "Hatırlatıcılar yalnızca bilgisayardan değiştirilebilir."
    decision = app.policy.evaluate("ajanda", Risk.REVERSIBLE, None, origin)
    if not decision.allowed or decision.needs_confirmation:
        return "Bu ayarda değişikliği Günüm panelinden açıkça kaydedin."
    op = re.search(r"\b(ertele|tamamla|iptal et|duzenle|degistir|tasi)\b", t)
    if op and "hatirlatic" in t:
        n = re.search(r"(?:^|#|hatirlatici(?:yi)? )(\d{1,12})\b", t)
        row = next((r for r in app.agenda.entries() if n and r["id"] == int(n[1])), None)
        if not row:
            return "Numarayı kontrol edin. Örnek “Hatırlatıcı 3 iptal et”."
        args = dict(id=row["id"], revision=row["revision"])
        if op[1] == "ertele":
            m = re.search(r"(\d+) (dk|dakika|saat)", t)
            args.update(action="snooze", minutes=int(m[1]) * (60 if m[2] == "saat" else 1) if m else 10)
        elif op[1] in ("tamamla", "iptal et"):
            args.update(action="done" if op[1] == "tamamla" else "cancel")
        else:
            tail = t[n.end():].replace(op[1], "").strip()
            parsed = parse_reminder("hatırlat " + tail + " görev", app.agenda.now())
            args.update(action="edit", when=parsed["when"], title=row["title"],
                        rhythm=row["rhythm"], checklist=row["checklist"])
    else:
        args = parse_reminder(text, app.agenda.now())
    result = app.agenda.change(args)
    label = {"done": "Tamamlandı", "cancel": "İptal edildi", "snooze": "Ertelendi"}.get(
        args["action"], "Kaydedildi")
    return label + " · " + describe(result)


async def reply(app, text, request, origin):
    kind, arg = request
    if origin not in ("user", "remote"):
        return "Yalnızca doğrudan kullanıcı komutları kabul edilir."
    if kind == "agenda":
        return schedule(app, text, arg, origin)
    if kind == "query" and not 1 <= len(arg) <= 160:
        return "1–160 karakterlik bir konu girin."
    remote = origin == "remote"
    lines = ["Kayıtlı özet · bilgisayarda yenilenir."] if remote else []
    if not remote and app.bulletin.allowed("network"):
        await app.bulletin.refresh()
    elif not remote:
        lines.append("Ağ kapalı · yalnızca kayıtlı veriler.")
    view = app.bulletin.view(arg if kind == "query" else "", mobile=remote)
    if kind == "brief":
        lines += ["Yaklaşan hatırlatıcılar"] + ([describe(r) for r in view["entries"]
                                                 if r["state"] == "active"][:5] or ["Aktif görev yok."])
    for s in view["sections"]:
        if kind == "category" and s["key"] not in CATEGORIES[arg]:
            continue
        if kind == "query" and not s["items"] and s["note"] == "Eşleşme bulunamadı.":
            continue
        when = (s["at"] or "").replace("T", " ")[:16]
        lines.append(f"{s['name']} · {when} {s['note']}")
        for i in s["items"][:3 if kind != "brief" or s["key"] == "fx" else 1]:
            lines.append(f"{i['title']} ({i['date']})\n{i['url']}")
    for d in view["documents"]:
        lines.append(f"Kütüphane · {d['title']} · {d['snippet']}")
    if kind == "query" and not any(s["items"] for s in view["sections"]) and not view["documents"]:
        lines.append("Seçili yayınlarda ve erişilebilen yerel dizinde eşleşme yok.")
    if kind == "category" and not any(s["key"] in CATEGORIES[arg] for s in view["sections"]):
        lines.append("İlgili kaynak kapalı. Günüm → Tercihler bölümünü kontrol edin.")
    return "\n".join(lines)
