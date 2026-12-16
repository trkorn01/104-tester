# Sürüm notları

## v0.3.0

İlk herkese açık sürüm.

**Kurulum:** `104Tester-Setup-0.3.0.exe` dosyasını indirip çalıştırın. Yönetici yetkisi gerekmez. Masaüstü kısayolu oluşturulur ve uygulama sistem tepsisinde (saatin yanında) simge olarak çalışır. Kurulum istemeyenler için `portable.zip` de var.

- Master ve Slave: IEC 60870-5-104, 42 ASDU tipi, SBO komutlar, genel ve sayaç sorgusu, saat senkronizasyonu (GMT ofsetli)
- Sayfalar: Ayarlar, Çerçeve kaydı, Statik, Komut gönder, Dashboard, Slave, 104 Bilgi
- IOA'yı düz sayı ya da 3 bayt x.y.z (ör. 10.1.1) olarak gösterme ve gruplama
- Serbest tasarımlı, çok sayfalı Dashboard: lamba, değer, gösterge, süreli kayıtlı grafik, komut butonu
- Haberleşme sağlığı: otomatik yeniden bağlanma, periyodik GI/CI/saat/TESTFR, yanıt süresi, eski veri uyarısı
- Görsel 104 rehberi: diyagramlar, bayt şemaları, CP56 hesaplayıcı, canlı çerçeve çözücü
- Açık ve koyu tema

**Bilinen durumlar**
- Kurulum dosyası dijital imzalı olmadığı için Windows SmartScreen "tanınmayan uygulama" uyarısı verebilir: "Ek bilgi → Yine de çalıştır".
- Slave varsayılan olarak tüm ağ arayüzlerinde (0.0.0.0) dinler; ilk başlatmada Windows Güvenlik Duvarı izin sorabilir.
