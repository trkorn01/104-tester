# 104 Tester

IEC 60870-5-104 için Master (istemci) ve Slave (RTU simülatörü) test aracı. Protokol yığını sıfırdan Python ile yazılmıştır, böylece hata enjeksiyonu için her bayt kontrol edilebilir.

![lisans](https://img.shields.io/badge/lisans-MIT-blue) ![platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0b4aa8)

## Kurulum (Windows)

1. [Releases](../../releases/latest) sayfasından `104Tester-Setup-<sürüm>.exe` dosyasını indirin.
2. Çalıştırın. Yönetici yetkisi gerekmez; kurulum masaüstüne kısayol koyar, isterseniz Windows açılışında başlatır.
3. Uygulama açılınca tarayıcıda arayüz açılır ve saatin yanındaki **sistem tepsisinde** 104 simgesi belirir. Simgeye çift tıklamak arayüzü yeniden açar; sağ tık menüsünde adres, ayar klasörü ve **Çıkış** vardır.

Kurulu sürüm ayarlarını `%APPDATA%\104 Tester\data` içinde saklar; kaldırınca bu klasör silinmez. Kurulum istemeyenler `104Tester-<sürüm>-portable.zip` içindeki `104Tester.exe`'yi doğrudan çalıştırabilir.

> İmzasız bir uygulama olduğu için Windows SmartScreen uyarı verebilir: **Ek bilgi → Yine de çalıştır**.

## Kaynak koddan çalıştırma

`baslat.bat` dosyasına çift tıklayın. İlk seferde sanal ortamı kurar, sonra tarayıcıda `http://127.0.0.1:8104/` adresini açar.

Elle çalıştırmak için:

```powershell
.venv\Scripts\python.exe -m tester104
```

Seçenekler: `--port 8104`, `--host 127.0.0.1`, `--no-browser`, `--tray` (sistem tepsisi simgesiyle, kurulu sürüm gibi).

**Hızlı deneme:** Slave sayfasında **Başlat** düğmesine basın (port 2404, demo noktaları yüklü gelir). Ardından üst çubukta **Bağlan**, Statik sayfasında **Genel sorgu** düğmelerine basın. Araç kendi kendine bağlanır.

Ayarlar, komut butonları, dashboard, nokta adları ve kaydedilen slave listesi `data/` klasöründe JSON olarak saklanır.

## Sayfalar (v0.3)

| Sayfa | İçerik |
|---|---|
| Üst çubuk | Hedef IP/port, Bağlan, Ping, Port testi; bağlantı animasyonu (gelen/giden her çerçeve bir paket olarak akar); sağlık, slave ve tema |
| Ayarlar | CA, APCI (k, w, t0–t3), haberleşme sağlığı parametreleri, saat dilimi (GMT ofseti), tema; canlı sağlık paneli ve ağ testi çıktısı |
| Çerçeve kaydı | Tam ekran tablo: her bilgi nesnesi bir satır (tip, açıklama, COT, CA, IOA, nokta adı, değer, kalite, zaman etiketi, hex); satıra tıklayınca ayrıntı ve hex dökümü; filtre, arama, CSV |
| Statik | Gelen noktalar: değer, kalite, COT, adet, ilk/son geliş, son aralık; noktalara ad verilebilir; IOA düz ya da 3 bayt x.y.z (ör. 10.1.1) gösterim, istasyon/cihaza göre gruplama; sabit başlıklar; sıralama, filtre, tek tıkla Dashboard'a ekleme |
| Komut gönder | Sistem komutları; kullanıcı tanımlı komut butonları (tip, IOA, değer, mod, QU/QL, renk, onay sorusu); her komutun gönderim/onay/bitiş kaydı ve yanıt süresi |
| Dashboard | Lamba, değer kutusu, gösterge, grafik (canlı pencere ya da belirli süre kayıt + CSV), komut butonu (yalnız Komut gönder'de tanımlı olanlar), başlık. Tasarım modunda serbest yerleşim: sürükle-bırak, kenardan boyutlandırma, ızgara aç/kapa, ızgaraya ve elemanlara yapışma, hizalama/eşit dağıtma/aynı boyut, çoklu seçim, klavye ile kaydırma; birden çok isimli sayfa |
| Slave | RTU simülatörü; nokta başına iletim modu: spontan (ölü bant), döngüsel (COT 1), arka plan (COT 2), sadece GI; GI'ye dahil seçeneği, elle gönderim; listeyi kaydetme |
| 104 Bilgi | 20 bölümlük görsel rehber: benzetmeler, sıra diyagramları, bayt/bit şemaları, IOA planlaması, veri tipleri, kalite, COT, GI, SBO, CP56Time2a, saat senkronizasyonu, sorun giderme, sözlük. Etkileşimli araçlar: IOA dönüştürücü, ölçüm kodlayıcı, kalite biti oyuncağı, CP56 hesaplayıcı, canlı çerçeve çözücü (`POST /api/decode`) |

**Haberleşme sağlığı:** otomatik yeniden bağlanma (aralık, deneme sayısı), periyodik GI / sayaç sorgusu / saat senkronizasyonu / TESTFR, veri bayatlama uyarısı, TESTFR gidiş-dönüş eşiği, komut onay zaman aşımı. Panelde bağlantı süresi, son veri, TESTFR son/ort/maks, kopma, t1 aşımı, sıra hatası, olumsuz onay ve komut zaman aşımı sayaçları görünür.

## Protokol özellikleri

**Protokol çekirdeği** (`tester104/protocol`)
- APCI: I/S/U çerçeveleri, 15 bitlik sıra numaraları, parçalı TCP akışından çerçeve ayıklama
- ASDU: 42 tip
  - İzleme: M_SP/DP/ST/BO/ME_NA/NB/NC/ND/IT ve zaman etiketli TB varyantları
  - Komut: C_SC/DC/RC/SE_NA/NB/NC/BO ve zaman etiketli TA varyantları
  - Sistem: M_EI, C_IC, C_CI, C_RD, C_CS, C_RP, C_TS_TA
  - Parametre: P_ME_NA/NB/NC, P_AC
- SQ=1 (ardışık IOA) desteği, COT P/N ve T bitleri, OA, CP56Time2a
- Bilinmeyen tipler ham olarak korunur

**Bağlantı katmanı** (`link.py`, Master ve Slave ortak)
- k/w akış kontrolü, t0–t3 zamanlayıcıları, STARTDT/STOPDT/TESTFR
- Sıra hatası, geçersiz N(R), t1 aşımı ve bozuk çerçevede bağlantıyı kapatır; sebebi kayda yazar

**Master**
- Bağlan/kes, otomatik STARTDT, istenirse otomatik GI, otomatik yeniden bağlanma
- GI (QOI), sayaç sorgusu (QCC), okuma, saat senkronizasyonu (UTC + GMT ofseti), test komutu
- Komutlar: doğrudan, select, execute, otomatik SBO (select onayını bekler) ve deaktivasyon; QU/QL
- Ham hex çerçeve gönderme. Sıra sayaçlarına dokunmadığı için hata enjeksiyonunda kullanılabilir.
- Gelen nokta tablosu: değer, kalite, COT, zaman etiketi, adet

**Slave**
- Birden çok eşzamanlı bağlantı; STARTDT sonrası M_EI_NA_1 gönderimi
- GI ve CI yanıtları (249 bayt sınırına göre bölünür, GI'de zaman etiketli tipler zamansız gönderilir)
- C_RD, C_CS, C_TS, C_RP, P_* için onay
- Hata yanıtları:
  - Bilinmeyen tip → COT 44
  - Hatalı COT → COT 45
  - Bilinmeyen CA → COT 46
  - Bilinmeyen IOA → COT 47
- Komut noktaları: SBO zorunluluğu, select zaman aşımı, geri bildirim noktasına COT 11 (retrem) ile yansıtma
- Nokta düzenleme: değer, kalite bitleri (IV/NT/SB/BL/OV, sayaçta IV/CA/CY)
- İletim modları: spontan (ölü bant), döngüsel COT 1, arka plan COT 2, sadece GI
- Simülasyon modları: random, ramp, toggle (her biri periyot ve min/max ayarlı)

## Testler

```powershell
.venv\Scripts\python.exe -m pytest -q
```

71 test: kodlayıcılar (bilinen bayt dizileriyle), Master↔Slave uçtan uca akışları (GI, CI, SBO, olumsuz onaylar, k penceresi, t1/t2/t3, sıra hatası, STOPDT), iletim modları, komut kaydı, GMT ofsetli saat senkronizasyonu, TESTFR süresi, otomatik yeniden bağlanma çerçeve çözücü ve web rotaları (depolama, ağ testi).

## Yayın derlemesi

Gerekenler: Python 3.11+ ve [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`).

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Betik sırayla testleri çalıştırır, simgeyi üretir, PyInstaller ile `dist\104Tester\104Tester.exe`'yi derler, Inno Setup ile `dist\104Tester-Setup-<sürüm>.exe` kurulumunu ve taşınabilir zip'i hazırlar.

**Yeni sürüm yayınlamak:** `tester104/__init__.py` ve `pyproject.toml` içindeki sürümü artırın, `CHANGELOG.md`'yi güncelleyin, ardından etiket gönderin. GitHub Actions kurulumu derleyip Releases sayfasına ekler.

```powershell
git tag v0.3.0
git push origin v0.3.0
```

## Lisans

[MIT](LICENSE)

## Klasör yapısı

```
tester104/
  protocol/   apci.py, asdu.py, cp56time.py, values.py
  link.py     bağlantı katmanı (k/w, zamanlayıcılar)
  master.py   Master rolü, komut kaydı, haberleşme sağlığı
  slave.py    Slave rolü, simülasyon, iletim modları
  net.py      ping ve port testi
  store.py    data/ altında JSON kayıt
  events.py   olay yolu (arayüze canlı akış)
  web/        FastAPI + statik arayüz (static/js/*.js sayfa başına, build gerektirmez)
  tray.py     masaüstü sürümü: sistem tepsisi simgesi, tek kopya
packaging/    PyInstaller tanımı, Inno Setup betiği, simge üretici, build.ps1
.github/      testler ve sürüm etiketiyle otomatik kurulum derlemesi
tests/
docs/         tasarım kararları ve özellik geçmişi
```
