# 104 Tester — Alınan Kararlar

| Tarih | Konu | Karar |
|---|---|---|
| 2026-12-15 | Rol | Master + Slave, aynı uygulamada |
| 2026-12-15 | Teknoloji | Python; protokol sıfırdan yazılır (hata enjeksiyonuna izin verecek şekilde) + web arayüzü |
| 2026-12-16 | Kapsam yöntemi | v0.1 temel özelliklerle başlar. Kullanıcı yeni özellikleri proje sürerken iletir, birlikte eklenir. |
| 2026-12-16 | Arayüz | FastAPI + WebSocket; arayüz build gerektirmeyen düz HTML/CSS/JS |
| 2026-12-16 | Bağımlılıklar | Yalnızca fastapi + uvicorn; 104 kütüphanesi (lib60870/c104) kullanılmıyor |

## Özellik istekleri

### Revizyon 1 (2026-12-16)

| # | İstek | Uygulama | Durum |
|---|---|---|---|
| 1 | IP, port ve Bağlan üst çubukta; bağlantı animasyonu; ping ve port testi butonları | Üst çubukta Master⇄RTU animasyonu (durum renkleri + her çerçevede paket), `/api/net/ping` ve `/api/net/port` | v0.2 |
| 2 | Master/Slave sekmeleri yerine ayrı sayfalar | Sol menü + adres çubuğu (#) ile sayfa geçişi | v0.2 |
| 3 | Ayarlar sayfası | Bağlantı, APCI, sağlık, zaman, görünüm; sunucuda `data/settings.json` | v0.2 |
| 4 | Çerçeve kaydı sayfası: tam ekran tablo, sütun başlıkları | Her bilgi nesnesi bir satır; tip adı/açıklaması, COT, IOA, nokta adı, değer, kalite sütunları | v0.2 |
| 5 | Statik sayfa: gelen noktalar, adet ve diğer özellikler | Adet, ilk/son geliş, son aralık, COT, kalite, zaman etiketi; nokta adı verilebilir | v0.2 |
| 6 | Komut gönder: tanımlanabilir butonlar + komut kaydı | Buton editörü (`data/buttons.json`), her komutun gönderim/onay/bitiş kaydı | v0.2 |
| 7 | Dashboard: lamba, değer kutusu, süreli kayıt grafiği | Lamba, değer, gösterge, grafik (süreli kayıt + CSV), komut butonu; `data/dashboard.json` | v0.2 |
| 8 | Slave ayrı sayfa | Slave sayfası | v0.2 |
| 9 | Bilgilendirme sayfası (104 nedir, tipler, zaman senk.) | `static/info.html` | v0.2 |
| 10 | Haberleşme sağlığı parametreleri | Otomatik yeniden bağlanma, periyodik GI/CI/saat/TESTFR, veri bayatlama, RTT eşiği, komut zaman aşımı; canlı sağlık paneli | v0.2 |
| 11 | Logo (mavi, telekontrol/enerji/104) | `static/logo.svg` (direk + sinyal dalgaları) | v0.2 |
| 12 | Açık/koyu tema | `data-theme` + CSS değişkenleri | v0.2 |
| 13 | Saat senk. GMT+ ofsetli | Ayarlarda GMT ofseti; C_CS_NA_1 = UTC + ofset | v0.2 |
| 14 | Slave verileri hep spontan geliyor, iletim kararı bizde olmalı | Nokta başına iletim modu: spontan (+ölü bant) / döngüsel (COT 1) / arka plan (COT 2) / sadece GI; GI'ye dahil seçeneği; elle gönder | v0.2 |


### Revizyon 2 (2026-12-16)

| # | İstek | Uygulama | Durum |
|---|---|---|---|
| 15 | IOA'yı 3 bayt x.y.z (255 tabanlı) gösterme ve gruplama (ör. 10.1.1 = istasyon 10, cihaz 1, veri 1) | Ayarlarda ve Statik'te IOA gösterimi (düz / x.y.z), 1. bayta ya da ilk iki bayta göre gruplama; IOA alanları `10.1.1` yazımını kabul eder | v0.3 ✓ |
| 16 | Dashboard serbest tasarım: sürükle-bırak, kenarından büyütme, ızgara aç/kapa, ızgaraya ve elemanlara yapışma, hizalama, birden çok isimli sayfa; butonlar yalnız Komut gönder'den | Mutlak konumlu tuval, çoklu seçim, hizalama/dağıtma/aynı boyut araçları, sayfa sekmeleri | v0.3 ✓ |
| 17 | Statik'te aşağı kayınca başlıklar kayboluyor | Sayfa başlığı ve tablo başlıkları sabit; tablo kendi içinde kayar | v0.3 ✓ |
| 18 | Bilgi sayfası zengin, görsel, örnekli, yeni başlayan için anlaşılır | Benzetmeler, diyagramlar, bayt/bit şemaları, CP56 hesaplayıcı, IOA dönüştürücü, canlı çerçeve çözücü, sözlük | v0.3 ✓ |
| 19 | Hedef IP/port daha büyük, bağlı IP net görünsün | Büyük yazı tipi, bağlı adres animasyonun yanında belirgin | v0.3 ✓ |
