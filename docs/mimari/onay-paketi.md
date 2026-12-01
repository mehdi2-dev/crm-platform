# Mimari Tasarım Onay Paketi

> Gereksinim belgesi bölüm 8: *"Geliştirmeye başlamadan önce mimari tasarım onaya sunulmalıdır."* Bu sayfa onaylayıcının ilk okuyacağı özettir; ayrıntılar bağlantılı dokümanlardadır. **İstenen:** aşağıdaki kararların, varsayımların ve §6'da varsayılan cevaplarıyla kararlaştırılan maddelerin onayı. Olası sorular ve kısa cevaplar: [§7](#7-olası-sorular-ve-kısa-cevaplar).

> **Durum: Onaylandı (2026-12-01).** Onaylayıcı, geliştirmenin modül modül ilerlemesini istedi (önce mimari, sonra giriş/kimlik). Üç uç durum notu işlendi ve [ADR-0022](../adr/0022-gorev-kurallari.md), [ADR-0027](../adr/0027-teklif-karar-eventi.md), [ADR-0028](../adr/0028-taslak-ve-resmi-teklif-pdf.md) olarak kayda geçti (bkz. [§9](#9-onay-sonrası-değişiklikler)).

## 1. Kapsam

**Kapsamda:** belgedeki tüm fonksiyonel gereksinimler (34 madde), iş kuralları (20), event'ler (7), teknik gereksinimler (35) ve kabul kriterleri (9). Her biri ID'lendirilmiş ve tasarım öğesine bağlanmıştır → [gereksinimler.md](../analiz/gereksinimler.md).

**Belgeye ek** (gerekçeli, 18 madde → [gereksinimler §6](../analiz/gereksinimler.md#6-belgeye-ek-öğeler)): başlıcaları `SaleCancelled`, `ReportCompleted`/`ReportFailed` event'leri, nginx gateway, refresh token, stok hareket tablosu, ürün türü (fiziksel/hizmet), teklif PDF önizleme, sistem durumu ekranı, `QuoteDecided` event'i, taslak/resmi teklif PDF'i.

**Kapsam dışı:** çoklu para birimi, kısmi satış iadesi, resmi tatil takvimi, özel (yeni) rol tanımlama, SSO/2FA, mobil uygulama, çoklu dil, metrik/trace altyapısı (OpenTelemetry), yüksek erişilebilirlikli prod kurulumu, S3 depolama.

## 2. Mimari bir bakışta

### Sade model: satış süreci

```mermaid
flowchart TD
    L["Lead<br/><small>Temsilciye atanır</small>"] --> M["Müşteri<br/><small>Bireysel veya kurumsal</small>"]
    L -.-> G["Arama görevi<br/><small>Otomatik oluşur</small>"]
    M --> T["Teklif<br/><small>Çok kalemli, versiyonlu</small>"]
    T -- "İndirim %15 ve altı" --> OT["Onaylı teklif<br/><small>Satışa hazır</small>"]
    T -- "İndirim %15 üstü" --> YO["Yönetici onayı"]
    YO -- "Onay" --> OT
    OT --> S["Satış<br/><small>Stok düşer</small>"]
    S -.-> I["İptal<br/><small>30 gün, stok iadesi</small>"]
```

Lead atanınca temsilciye otomatik arama görevi açılır. İndirim eşiği aşılırsa teklif yönetici onayına gider. Onaylı teklif değiştirilemez, yalnızca revize edilir. Satışta stok düşer, iptalde iade edilir.

### Sade model: sistem

```mermaid
flowchart TD
    K["Kullanıcı"] --> C["Ana CRM<br/><small>Lead, müşteri, teklif, satış, görev</small>"]
    C --> DB[("Veritabanı<br/><small>PostgreSQL</small>")]
    C --> Q["Mesaj kuyruğu<br/><small>RabbitMQ</small>"]
    Q --> N["Bildirim servisi<br/><small>E-posta, anlık</small>"]
    Q --> P["PDF servisi<br/><small>Teklif belgeleri</small>"]
    Q --> R["Rapor servisi<br/><small>Excel raporları</small>"]
```

Ana iş kuralları tek uygulamada (Ana CRM) çalışır; satış ve stok tek işlemde güncellenir. Bildirim, PDF ve rapor işleri kuyruk üzerinden ayrı servislerde arka planda yapılır; bu servisler kapalıyken de satış devam eder. Tek senkron istisna teklif PDF önizlemesidir.

**Roller:** satış temsilcisi kendi kayıtlarını, yönetici ekibinin kayıtlarını görür ve indirim onayı verir, admin her şeyi görür ve sistemi yönetir.

### Teknik özet

- **Ana CRM:** modüler monolith (9 modül), her modül hexagonal; sınırlar import-linter ile CI'da zorlanır. Aynı kod dört process: API, outbox relay, scheduler, consumer.
- **Yardımcı servisler:** Notification, PDF, Reporting; ayrı uygulama, **ayrı veritabanı ve DB kullanıcısı** (CRM veritabanına bağlanma yetkileri yok), CRM ile varsayılan olarak **RabbitMQ event'leri** üzerinden konuşur ve CRM'i senkron çağırmaz; ihtiyaç duydukları veri event'teki snapshot'tadır.
- **Senkron/asenkron:** varsayılan asenkron event. Servisler arası senkron yalnızca iki okuma çağrısı: teklif PDF önizleme (RabbitMQ RPC, 5 sn, servis kapalıysa 503) ve admin sistem durumu (REST sağlık sorgusu, 2 sn); ikisi de dört koşulu sağlar ve hiçbir yazma transaction'ının içinde değildir. Rapor Asynchronous Request-Reply (202 + `Location` + `Retry-After`). Kütüphaneler senkron (pika): async I/O uygulama detayı, async protokol mimari karardır.
- **Mikroservis yaklaşımı:** kritik iş (satış/stok) monolith'te tek transaction'da ACID kalır; yalnızca arka plan işleri (bildirim, PDF, rapor) ayrı servistir. Database per service, outbox, koreografili saga, idempotent consumer, retry/DLQ, timeout + circuit breaker uygulanır; distributed monolith riskine karşı sözleşmeler geriye uyumlu ve CI'da test edilir.
- **Güvenilir mesajlaşma:** Transactional Outbox → relay (publisher confirms) → `crm.events` topic exchange → servis başına quorum kuyruk → idempotent consumer → 3 deneme (10 sn arayla) → DLQ.
- **Tutarlılık:** satış tek transaction'da teklif ve ürün satırı kilitleriyle; `sales.quote_id UNIQUE` ve `CHECK (stock >= 0)` son savunma.
- **Yetki:** JWT RS256 (yalnızca CRM imzalar), roller admin/manager/sales_rep, merkezi `AccessScope` filtresi, kapsam dışına 404.
- **Giriş:** tek origin nginx gateway; WebSocket ve dosya indirme ilgili servislerde.

Diyagramlar: [C4 container](mimari.md#2-c4-container-diyagramı) · [Akışlar](mimari.md#9-kritik-akışlar) · [PDF önizleme RPC](mimari.md#9e-teklif-pdf-önizleme-rabbitmq-rpc-senkron) · [ER](er.md) · Analiz: [Senkron/asenkron üç eksen](mimari.md#15-senkron-ve-asenkron-üç-eksen) · [Mikroservis yaklaşımı](mimari.md#16-mikroservis-yaklaşımı)

## 3. Temel kararlar

| # | Karar | ADR |
|---|---|---|
| 1 | Ana CRM modüler monolith + hexagonal; modüller yalnızca facade/port üzerinden konuşur | [0001](../adr/0001-moduler-monolith-ve-hexagonal-mimari.md) |
| 2 | Python 3.12 / FastAPI / SQLAlchemy 2.1 **senkron** / pika 1.5 (`pika.Connection`, Gün 2 spike); referans projeyle tutarlı, async getirisi bu ölçekte yok | [0002](../adr/0002-teknoloji-yigini-ve-senkron-model.md) |
| 3 | Tek PostgreSQL instance, servis başına veritabanı + kullanıcı; "CRM tablolarına yazmama" DB yetkisiyle garanti | [0003](../adr/0003-veri-sahipligi-ve-veritabani-ayrimi.md) |
| 4 | JWT RS256, access 15 dk, rotasyonlu refresh 7 gün (httpOnly cookie) | [0004](../adr/0004-jwt-rs256-kimlik-dogrulama.md) |
| 5 | Sabit roller + düzenlenebilir izinler; `Actor` + zorunlu `AccessScope`; kapsam dışı 404, izin yok 403 | [0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md) |
| 6 | Lead: new → contacted → qualified → converted, gerekçeli unqualified; e-posta/vergi no eşleşmesi engel, telefon uyarı | [0006](../adr/0006-lead-durum-makinesi-ve-mukerrer-kontrol.md) |
| 7 | Teklif değişmez versiyonlardan oluşur; kalemler fiyat/KDV snapshot'ı saklar | [0007](../adr/0007-teklif-versiyonlama-ve-snapshot.md) |
| 8 | Efektif indirim yüzdesine tek eşik (%15, ayarlanabilir); onay ekip yöneticisi/admin | [0008](../adr/0008-indirim-esigi-ve-onay.md) |
| 9 | Satışta `FOR UPDATE` (teklif + ürünler id sırasıyla) + UNIQUE + CHECK; Redis lock yalnızca fail-open ön filtre | [0009](../adr/0009-es-zamanli-satis-ve-stok.md) |
| 10 | Yalnızca tam iptal; temsilci 30 gün, sonrası yönetici/admin; stok iadesi + `SaleCancelled` | [0010](../adr/0010-satis-iptali.md) |
| 11 | Transactional Outbox + `SKIP LOCKED` relay, at-least-once | [0011](../adr/0011-transactional-outbox.md) |
| 12 | Topic exchange, (servis, event) başına quorum kuyruk, TTL'li retry, 3 deneme, DLQ + CLI; RPC için `pdf.rpc` direct exchange, kalıcı olmayan auto-delete kuyruk, retry/DLQ yok | [0012](../adr/0012-rabbitmq-topolojisi-retry-dlq.md) |
| 13 | `processed_messages` + doğal unique anahtarlarla idempotent consumer | [0013](../adr/0013-idempotent-consumer.md) |
| 14 | Rapor talebi ve kapsam CRM'de, üretim Reporting'in kendi projeksiyonlarından; durum event'lerle döner; Asynchronous Request-Reply (202 + `Location` + `Retry-After`, isteğe bağlı `Idempotency-Key`), koreografili saga | [0014](../adr/0014-raporlama-mimarisi.md) |
| 15 | nginx gateway; PDF/rapor indirmeyi ilgili servis JWT + snapshot yetkisiyle sunar; istisna: önizleme baytları CRM'den (≤5 MB, saklanmaz) | [0015](../adr/0015-dosya-indirme-ve-gateway.md) |
| 16 | WebSocket Notification'da; token ilk mesajda, 5 sn kuralı, Origin kontrolü, Redis pub/sub | [0016](../adr/0016-websocket-bildirimleri.md) |
| 17 | APScheduler ayrı container, job başına advisory lock, idempotent job'lar | [0017](../adr/0017-scheduler.md) |
| 18 | Soft delete + aynı transaction'da audit; silme/değiştirme DB yetkisiyle de engelli | [0018](../adr/0018-soft-delete-ve-audit-log.md) |
| 19 | stdout JSON log → GELF → Graylog (ayrı profil); uçtan uca correlation ID (`headers.x-correlation-id`; AMQP `correlation_id` RPC'ye ayrılmış) | [0019](../adr/0019-gozlemlenebilirlik.md) |
| 20 | Domain unit (DB'siz), integration gerçek PostgreSQL/RabbitMQ, kesinti ve IDOR testleri, api-test-platform koleksiyonları | [0020](../adr/0020-test-stratejisi.md) |
| 21 | UTC saklama, Europe/Istanbul iş takvimi; TRY, `NUMERIC(14,2)`, `Decimal` | [0021](../adr/0021-zaman-ve-para.md) |
| 22 | `LeadAssigned` → CRM consumer'ı ilk arama görevi; devir aynı transaction'da (gecikme işareti sıfırlanır, ilk arama son tarihi yeniden hesaplanır); gecikme bildirimi görev başına bir kez | [0022](../adr/0022-gorev-kurallari.md) |
| 23 | Redis: katalog/izin cache (commit sonrası invalidation), satış ön kilidi, giriş limiti, pub/sub; hepsi fail-open | [0023](../adr/0023-redis-kullanimi.md) |
| 24 | Sektörden bağımsız model; ürün türü fiziksel/hizmet; demo: endüstriyel mutfak ekipmanları | [0024](../adr/0024-demo-sektoru-ve-urun-modeli.md) |
| 25 | Varsayılan asenkron event; servisler arası senkron yalnızca dört koşulla (kullanıcı bekliyor, yanıt gerekli, yan etkisiz, kritik akış dışı), timeout/fallback zorunlu, zincir yasak; sistem durumu REST ucu | [0025](../adr/0025-servisler-arasi-iletisim-stili.md) |
| 26 | Teklif PDF önizleme RabbitMQ RPC: direct reply-to, `mandatory` + auto-delete kuyrukla anında 503, 5 sn timeout, circuit breaker, outbox/DLQ yok | [0026](../adr/0026-teklif-pdf-onizleme-rpc.md) |
| 27 | `QuoteDecided` (onay/ret/otomatik onay) → teklif sahibine bildirim + e-posta, onaylıysa resmi PDF | [0027](../adr/0027-teklif-karar-eventi.md) |
| 28 | `QuoteCreated`/`QuoteRevised` → "TASLAK – ONAYLANMAMIŞTIR" filigranlı PDF; filigransız resmi PDF yalnızca onaylı versiyona | [0028](../adr/0028-taslak-ve-resmi-teklif-pdf.md) |

## 4. Kabul kriterleri nasıl karşılanıyor

| AC | Karşılayan | Kanıt |
|---|---|---|
| AC-01 Uçtan uca | Tüm modüller + event zinciri | Compose üzerinde API koleksiyonu |
| AC-02 Yetkisiz erişim yok | `AccessScope`, 404 politikası, servislerde snapshot yetkisi | Route listesinden üretilen IDOR testi |
| AC-03 Eş zamanlı tek satış | Satır kilitleri + `sales.quote_id UNIQUE` | İki paralel bağlantı testi |
| AC-04 Broker kesintisi | Outbox + relay | RabbitMQ durdur/başlat testi |
| AC-05 Tekrar mesaj | `processed_messages` + doğal anahtarlar | Çift yayın testi |
| AC-06 Servis kapalı | Önceden declare edilen kalıcı kuyruklar, kritik akışta senkron bağımlılık yok; önizleme hızlı 503 | Servis durdur/başlat testi; PDF kapalıyken önizleme 503, teklif 201 |
| AC-07 DLQ | Retry kuyruğu + `x-death` + DLQ + CLI | Hep hata veren handler testi |
| AC-08 Rapor | Kapsamlı talep, projeksiyon, durum event'leri | Seed ile Excel içerik testi |
| AC-09 Unit/integration | Hexagonal katmanlar, gerçek altyapıyla integration | CI job'ları |

Tam tablo: [gereksinimler §9](../analiz/gereksinimler.md#9-kabul-kriterleri-izlenebilirlik-tablosu).

## 5. Varsayımlar

1. Her temsilci tek ekipte, her ekibin tek yöneticisi var; admin ekipsizdir.
2. Tek para birimi TRY; KDV oranı ürün bazında; miktarlar tam sayı.
3. Ölçek: onlarca eşzamanlı kullanıcı, yüz binler mertebesinde satır; tek sunucuda Docker Compose yeterli.
4. Arayüz ve hata mesajları Türkçe; saat dilimi Europe/Istanbul.
5. Lead dönüştürülünce müşterinin sahibi lead'in sahibidir; teklifin sahibi oluşturulduğu andaki müşteri sahibidir; satışın sahibi teklifin sahibidir.
6. Teklifler ve satışlar silinmez; iptal edilen satışın teklifi tekrar satılamaz (yeni teklif açılır).
7. Geliştirmede e-posta Mailpit'e gider; gerçek SMTP bilgisi dağıtım aşamasında verilir.
8. Yardımcı servislerdeki yetki snapshot'ı event anındadır; sonraki sahiplik değişiklikleri eski belgelere yansımaz (sahip erişimi korunur).

## 6. Varsayılan cevaplarla kararlaştırılan sorular

Aşağıdaki sorular önerilen varsayılan cevaplarıyla karara bağlanmış ve dokümanlara bu şekilde işlenmiştir. Onaylayıcı farklı bir tercih belirtirse ilgili ADR güncellenir.

| # | Soru | Karar |
|---|---|---|
| 1 | İndirim eşiği tek ve global mi kalsın, yoksa rol/ekip/kategori bazlı farklı eşikler gerekiyor mu? | Tek global %15 |
| 2 | Yöneticinin kendi teklifi eşik aşarsa onayı admin mi vermeli? | Evet, kimse kendi teklifini onaylayamaz |
| 3 | Müşteri yeniden atandığında açık teklifler (draft/pending/approved) de yeni temsilciye geçsin mi? | Hayır, yalnızca açık görevler geçer |
| 4 | Satış iptali: 30 gün sınırı ve yalnızca tam iptal uygun mu? | Evet |
| 5 | İlk arama görevinin "1 iş günü" hesabında resmi tatiller dikkate alınsın mı? | Hayır (yalnızca hafta sonu) |
| 6 | Telefon eşleşmesinde temsilci hiç devam edemesin, yöneticiye mi başvursun? | Evet, yönetici/admin gerekçeyle açar |
| 7 | Ürün/kategori yönetimi yalnızca admin, stok düzeltme admin + yönetici olsun mu? | Evet (izin matrisi düzenlenebilir) |
| 8 | Gateway'de `/api/v1/notifications` yolunun Notification Service'e yönlendirilmesi uygun mu? | Evet |
| 9 | Üretilen rapor dosyaları ne kadar saklansın? | 30 gün, sonra worker temizler |
| 10 | Dosya depolama Docker volume yeterli mi, MinIO/S3 isteniyor mu? | Volume (port arkasında, sonradan değiştirilebilir) |
| 11 | api-test-platform'u CI'da koşturmak için o projeye küçük bir CLI runner eklenmesi kabul mü? | Evet, alternatifi platform API'sini çağıran script |
| 12 | Dağıtım hedefi yalnızca demo ortamı (tek sunucu, compose) mı? | Evet |
| 13 | "Sync" derken servisler arası istek/yanıt mı, kuyruk istemcisinin sync/async yazılması mı kastediliyor? | Tasarım ikisini de kapsıyor ([mimari §15](mimari.md#15-senkron-ve-asenkron-üç-eksen)) |

## 7. Olası sorular ve kısa cevaplar

**Neden çoğunlukla asenkron?** Event, üreticiyi tüketicinin ayakta olmasından bağımsız kılar: PDF veya bildirim servisi kapalıyken satış yapılır, iş kuyrukta bekler (AC-06). Outbox sayesinde broker kesintisinde event kaybolmaz (AC-04); bir tüketicinin hatası yalnızca kendi kuyruğunu etkiler (retry/DLQ).

**Senkron iletişimi nerede, neden kullandınız?** İstemci→servis HTTP dışında yalnızca iki yerde: PDF önizleme (RabbitMQ RPC) ve admin sistem durumu (REST sağlık sorgusu). İkisinde de kullanıcı sonucu bekliyor, yanıt gerekli, durum değişmiyor ve çağrı kritik akışın dışında; bunlar ADR-0025'in dört koşuludur.

**PDF servisi kapalıyken ne olur?** Teklif ve satış normal oluşur (201); PDF event'leri kalıcı kuyrukta bekler ve servis açılınca işlenir. Önizleme kuyruğu auto-delete olduğundan servis kapalıyken yoktur; `mandatory` ile mesaj anında döner ve kullanıcı 503 `pdf_preview_unavailable` alır. Sistem durumu ekranı servisi `down` gösterir.

**RPC'de yanıt kaybolur veya gelmezse?** CRM 5 sn bekler, sonra 503 döner; otomatik retry yoktur, kullanıcı tekrar deneyebilir (işlem yan etkisiz ve idempotent). Süresi geçen istek `expiration` ile broker tarafından atılır, geç gelen yanıt tanınmayan `correlation_id` olarak atılır; art arda 3 hata circuit breaker'ı 30 sn açar.

**FastAPI async iken neden senkron pika?** crm-api endpoint'leri `def` olduğu için FastAPI onları thread pool'da çalıştırır; senkron pika event loop'u bloklamaz. Relay, consumer ve worker zaten ayrı ve doğası gereği senkron process'lerdir; iki kütüphane iki topoloji/test seti demektir. Mesajlaşmanın asenkronluğu kütüphaneden değil protokolden (event) gelir.

**Distributed monolith riskiniz var mı?** Çalışma zamanında yok: senkron zincir yok, her servisin kendi veritabanı var, servis kapalıyken CRM çalışır. Tasarım zamanında ortak paketler (`crm_contracts`, `crm_messaging`) ve tek `uv.lock` lockstep deploy'a itebilir; geriye uyumlu sözleşme, kırıcı değişiklikte yeni `event_version` ve CI sözleşme testiyle önlenir.

**Dağıtık transaction nasıl çözülüyor?** Kritik iş (satış + stok + teklif) tek veritabanında tek transaction'dır; servisler arasında 2PC yoktur. Transactional outbox iş verisi ile event'i atomik yazar, idempotent consumer at-least-once teslimi güvenli kılar. Servisler arası çok adımlı akış (rapor) event koreografisiyle basit bir sagadır; başarısızlık `ReportFailed` ile bildirilir.

**Neden her şey mikroservis değil?** Belge CRM'i modüler monolith istiyor ve bu ölçekte mikroservis maliyeti (ağ hataları, nihai tutarlılık, operasyon) karşılığını vermez (Fowler, *Microservice Premium*). Satış/stok bölünürse saga ve dağıtık kilit gerekir. Modül sınırları import-linter ile korunduğundan gerekirse bir modül ileride ayrıştırılabilir.

## 8. Dokümanlar

| Doküman | İçerik |
|---|---|
| [analiz/gereksinimler.md](../analiz/gereksinimler.md) | ID'li gereksinim kataloğu, belgeye ekler, aktörler, 20 kullanım senaryosu, AC izlenebilirlik tablosu |
| [analiz/is-kurallari.md](../analiz/is-kurallari.md) | Lead/teklif durum makineleri, mükerrer kuralı, tutar/indirim/onay, satış/iptal, görev kuralları, izin matrisi, görünürlük |
| [mimari/mimari.md](mimari.md) | C4 container, modüller, servisler, klasör yapısı + import-linter, sınıflar ve portlar, gateway, compose, 5 sequence diyagramı, test ve CI, senkron/asenkron üç eksen, mikroservis yaklaşımı |
| [mimari/er.md](er.md) | ER diyagramları, tüm tablolar (kolon, tip, FK, index, constraint), yardımcı servis veritabanları, DB yetkileri |
| [api/rest.md](../api/rest.md) | Ortak REST kuralları, hata kodları, modül bazında endpoint tabloları, PDF önizleme ve sistem durumu uçları |
| [api/events.md](../api/events.md) | Mesaj zarfı, 10 event şeması ve örnekleri, topoloji/kuyruk tablosu, hata davranışları, idempotency, PDF önizleme RPC sözleşmesi |
| [adr/](../adr/) | 26 mimari karar kaydı |

**Onay sonrası:** geri bildirimler ilgili ADR'lere işlenir, ADR durumları "Kabul edildi" yapılır ve Faz 2 (ana CRM) başlar.

## 9. Onay sonrası değişiklikler

Onaylayıcının uç durum notları (2026-12-01):

| Not | Sorun | Çözüm |
|---|---|---|
| Taslak teklifin PDF'i onaydan önce indirilebiliyor | `QuoteCreated` ile üretilen kalıcı PDF'te filigran yoktu; onay bekleyen %25 indirim müşteriye resmi belge gibi gönderilebiliyordu | Taslak PDF her sayfada "TASLAK – ONAYLANMAMIŞTIR" filigranı taşır; filigransız resmi PDF yalnızca onaylı versiyon için üretilir ([ADR-0028](../adr/0028-taslak-ve-resmi-teklif-pdf.md)) |
| Onay/ret sonucu temsilciye bildirilmiyor | Sonuç için event yoktu | `QuoteDecided` event'i; teklif sahibine bildirim + e-posta, retle birlikte gerekçe ([ADR-0027](../adr/0027-teklif-karar-eventi.md)) |
| Devredilen "İlk arama" görevi gecikmiş ve bildirimsiz gelebiliyor | Devirde `due_at` ve `overdue_notified_at` eski değerleriyle kalıyordu | Devirde `overdue_notified_at` sıfırlanır; ilk arama görevinin son tarihi yeni atanma anına göre yeniden hesaplanır ([ADR-0022](../adr/0022-gorev-kurallari.md)) |
