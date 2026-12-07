# Teslim paketi (7 Aralık 2026)

CRM ve Satış Yönetim Platformu'nun teslim belgesi: neyin nerede olduğu, sıfırdan kurulum, demo senaryosu, kabul kriterlerinin kanıtları ve bilinen kısıtlar.

## 1. Belgeler

| Konu | Belge |
|---|---|
| Gereksinimler, kullanım senaryoları, kabul kriterleri | [analiz/gereksinimler.md](../analiz/gereksinimler.md) |
| İş kuralları | [analiz/is-kurallari.md](../analiz/is-kurallari.md) |
| Mimari (C4, modüller, hexagonal katmanlar, akış diyagramları, test ve CI) | [mimari/mimari.md](../mimari/mimari.md) |
| Veri modeli (ER diyagramları) | [mimari/er.md](../mimari/er.md) |
| Mimari kararlar (28 ADR) | [adr/](../adr/) |
| REST API kuralları ve endpoint'ler | [api/rest.md](../api/rest.md) |
| OpenAPI şemaları (7 Aralık'ta canlı sistemden alındı; CRM 86, bildirim 6 işlem) | [openapi/crm.json](openapi/crm.json), [openapi/notification.json](openapi/notification.json) |
| Event sözleşmeleri, RabbitMQ topolojisi, retry/DLQ | [api/events.md](../api/events.md) |
| API koleksiyonları (api-test-platform) | [tests/api-collections/](../../tests/api-collections/README.md) |
| Jira planı | [analiz/jira-backlog-plani.md](../analiz/jira-backlog-plani.md) |

Canlı API belgeleri (Swagger): http://crm.localhost:8080/api/docs ve http://crm.localhost:8080/api/v1/notifications/docs

## 2. Sıfırdan kurulum

Gerekenler: Docker (Compose v2), [uv](https://docs.astral.sh/uv/) (testler için), Git. Graylog profili ~2 GB ek bellek ister.

```bash
git clone https://github.com/mehdi2-dev/crm-platform.git && cd crm-platform
cp .env.example .env                 # yerel parolalar; .env repoya girmez
./deploy/scripts/gen-jwt-keys.sh     # JWT RS256 anahtar çifti (secrets/, repoya girmez)
docker compose up -d --build --wait  # ilk kurulumda imajlar derlenir (önbellek boşsa birkaç dakika)
docker compose exec crm-api python -m crm.entrypoints.cli seed-demo   # demo kullanıcı, ekip, katalog, lead
```

İsteğe bağlı merkezi loglama (Graylog):

```bash
docker compose --profile observability -f compose.yml -f compose.observability.yml up -d
```

Kurulumu doğrulamak için (çalışan sisteme karşı):

```bash
uv sync --all-packages
E2E_BASE_URL=http://crm.localhost:8080 uv run --all-packages pytest tests/e2e              # gateway, yetki (IDOR), uçtan uca akış
E2E_OUTAGE=1 E2E_BASE_URL=http://crm.localhost:8080 uv run --all-packages pytest tests/e2e # + kesinti ve DLQ senaryoları (container durdurur)
```

Sistemi kapatmak: `docker compose down` (veriler kalır), `docker compose down -v` (veriler silinir).

## 3. Adresler ve demo kullanıcıları

| Adres | Ne |
|---|---|
| http://crm.localhost:8080 | CRM uygulaması |
| http://mail.localhost:8080 | Giden e-postalar (Mailpit) |
| http://rabbitmq.localhost:8080 | RabbitMQ yönetim arayüzü (kullanıcı ve parola `.env`) |
| http://logs.localhost:8080 | Graylog (observability profili açıkken; kullanıcı `admin`, parola `.env`'deki `GRAYLOG_ROOT_PASSWORD`) |

`*.localhost` adresleri macOS ve Linux'ta hosts dosyası gerekmeden bilgisayarın kendisine çözülür; `localhost:8080` de uygulamayı açar.

Demo kullanıcılarının parolası `.env`'deki `SEED_PASSWORD`; hepsi `@demo.crm.local`:

| Kullanıcı | Rol | Ekip |
|---|---|---|
| `admin` | Yönetici (admin) | — |
| `can.demir` | Satış yöneticisi | Kurumsal Projeler |
| `ayse.yilmaz`, `mert.kaya` | Satış temsilcisi | Kurumsal Projeler |
| `elif.sahin` | Satış yöneticisi | Bayi ve Perakende |
| `burak.ozturk`, `zeynep.arslan` | Satış temsilcisi | Bayi ve Perakende |

## 4. Demo senaryosu (~20 dakika)

İki tarayıcı penceresi kullanılır: biri temsilci **Ayşe**, diğeri yöneticisi **Can** (ikinci pencere gizli/özel pencere olmalı, oturum çerezi ayrı kalsın). Üçüncü sekmede Mailpit açık durur.

**1. Yetki ve görünürlük (AC-02)**
- Ayşe ile giriş: Lead listesinde yalnızca kendi kayıtları görünür.
- Can ile giriş: ekibinin (Ayşe, Mert) kayıtlarını görür, diğer ekibinkileri görmez.
- Ayşe'nin oturumunda başka ekipten bir kaydın adresi elle açılırsa "bulunamadı" döner (kayıt varlığı bile sızmaz).

**2. Lead'den müşteriye (UC-03…UC-06)**
- Ayşe: **Yeni lead** → kaydet. Lead'e otomatik "ilk arama" görevi açılır (Görevler).
- Aynı vergi numarası veya e-postayla ikinci lead engellenir; yalnızca telefon benzerliğinde uyarı çıkar ve yönetici gerekçe yazarak kaydedebilir.
- Lead: **İletişime geçildi** → **Nitelikli** → **Müşteriye dönüştür**.

**3. Teklif ve onay (AC-01, indirim eşiği)**
- Ayşe: Teklifler → yeni teklif, müşteriyi ve ürünleri seç, **%25 indirim** gir (eşik %15). **Önizleme** ile taslak PDF anında görünür (RPC).
- **Onaya gönder**: teklif "onay bekliyor" olur.
- Can: bildirim zilinde onay talebi anında (WebSocket) belirir; Mailpit'te e-postası görünür.
- Can: teklif → **Onayla**. Ayşe'ye karar bildirimi gelir; teklifin nihai (filigransız) PDF'i **PDF indir** ile açılır.

**4. Satış ve stok (AC-03)**
- Ayşe: teklif → **Satışa dönüştür** → **Satışı oluştur**. Ürün stoğu düşer, satış PDF'i oluşur, Can'a satış bildirimi gider.
- Aynı teklif ikinci kez satışa çevrilemez (eş zamanlı denemede bile tek satış: integration testi).

**5. Rapor (AC-08)**
- Ayşe: Raporlar → **Yeni rapor** → satış raporu, bugünün tarihi → **Raporu iste**. Durum "kuyrukta → hazırlanıyor → tamamlandı" ilerler; **Excel indir** ile dosya iner, bildirim gelir.

**6. Dayanıklılık (AC-04, AC-06, AC-07), terminalden**
```bash
docker compose stop pdf-worker pdf-rpc       # PDF servisi kapalı
```
- Ayşe yeni teklif oluşturur: teklif kaydedilir; **Önizleme** "PDF servisi şu an yanıt veremiyor" der; satış yine yapılır.
- RabbitMQ arayüzünde `pdf.*` kuyruğunda bekleyen mesaj görünür.
```bash
docker compose start pdf-worker pdf-rpc      # bekleyen PDF'ler üretilir
```
- Admin: Yönetim → **Sistem durumu**: servislerin ayakta olup olmadığı, kuyruk ve DLQ sayıları.
- DLQ incelemesi: `docker compose exec crm-consumer crm-dlq list <kuyruk>`.

**7. İz sürme (Graylog, isteğe bağlı)**
- Tarayıcı geliştirici araçlarında bir isteğin `X-Correlation-ID` yanıt başlığı kopyalanır; Graylog'da `correlation_id:"<id>"` araması isteğin CRM, outbox relay, RabbitMQ consumer ve yardımcı servislerdeki tüm loglarını getirir.

**8. Yönetim**
- Admin: Kullanıcılar ve ekipler, **Denetim kayıtları** (kim neyi ne zaman değiştirdi).

## 5. Kabul kriterleri kontrol listesi

Ayrıntılı izlenebilirlik: [gereksinimler.md §9](../analiz/gereksinimler.md#9-kabul-kriterleri-izlenebilirlik-tablosu). Tüm testler her PR'da GitHub Actions'ta koşar (`CI`: lint, unit, integration, frontend, build; `E2E`: compose üzerinde koleksiyonlar ve e2e).

| # | Kriter | Kanıt | Durum |
|---|---|---|---|
| AC-01 | Lead'den teklif ve satışa uçtan uca senaryo | `tests/e2e/test_demo_flow.py` (bildirim, PDF, Excel zinciri), koleksiyon `02-lead-teklif-satis` | ✅ |
| AC-02 | Yetkisiz kullanıcı başka temsilcinin kayıtlarına API'den de erişemez | `tests/e2e/test_idor.py`: OpenAPI'deki her route sınıflandırılır, yeni route sınıflandırılmazsa test kırılır | ✅ |
| AC-03 | Aynı teklif eş zamanlı iki kez satışa çevrilirse tek satış | Gerçek PostgreSQL'de iki paralel bağlantıyla integration testi | ✅ |
| AC-04 | RabbitMQ kapalıyken kaydedilen event sonra yayınlanır | `test_outage.py::test_rabbitmq_down_operations_wait_in_outbox` | ✅ |
| AC-05 | Tekrar işlenen mesaj mükerrer PDF/görev/bildirim üretmez | Consumer integration testleri + `test_outage.py::test_duplicate_message_is_processed_once` | ✅ |
| AC-06 | PDF/bildirim servisi kapalıyken CRM çalışır, açılınca işler işlenir | `test_outage.py` (bildirim ve PDF kesintisi, önizleme 503) | ✅ |
| AC-07 | Başarısız mesajlar deneme sınırından sonra DLQ'da incelenebilir | `test_outage.py` (3 deneme → `retries_exhausted`, bozuk zarf → `permanent`), DLQ CLI | ✅ |
| AC-08 | Raporlar filtrelere uygun veri üretir, iş durumu izlenebilir | Reporting integration testleri, AC-01 akışında Excel indirme | ✅ |
| AC-09 | Domain kuralları unit, entegrasyonlar integration testleriyle | CI `unit` ve `integration` job'ları (gerçek PostgreSQL, RabbitMQ, Redis) | ✅ |

Test katmanları (7 Aralık, `main` b49094f):

| Katman | Ne doğrular | Sayı | Sonuç |
|---|---|---|---|
| Unit | Domain kuralları, use case'ler, mesajlaşma kütüphanesi (DB'siz) | 144 | ✅ |
| Integration | Gerçek PostgreSQL, RabbitMQ, Redis ile API, repository, consumer | 91 | ✅ (CI) |
| Frontend | Oturum, yetkiye göre menü, fiyat hesabı, bildirim soketi (Vitest) | 19 | ✅ |
| API koleksiyonları | Giriş/oturum, lead→satış, negatif senaryolar (api-test-platform) | 34 adım | ✅ |
| E2E | Gateway, IDOR, uçtan uca akış, kesinti/DLQ (çalışan compose) | 213 | ✅ |

**Sıfırdan kurulum provası (7 Aralık).** Temiz klondan yukarıdaki adımlar izlendi: compose 60 sn'de (imaj önbelleği doluyken) ayağa kalktı, demo verisi 2 sn'de yüklendi; koleksiyonlar (34/34) ve kesinti senaryoları dahil tüm e2e testleri (213/213) bu kurulumda geçti.

## 6. Bilinen kısıtlar

- **Yerel/demo kurulumu.** Gateway yalnızca 127.0.0.1'e açılır ve HTTP'dir; gerçek ortamda önüne TLS sonlandıran bir proxy konup `.env`'de `COOKIE_SECURE=true` yapılmalıdır. `.env.example`'daki parolalar yalnızca yerel kullanım içindir.
- **E-posta.** Gerçek SMTP yerine Mailpit kullanılır (e-postalar dışarı çıkmaz ve bellekte tutulur, Mailpit yeniden başlarsa silinir). Gerçek sunucu için `compose.yml`'deki `NOTIFICATION_SMTP_HOST` / `NOTIFICATION_SMTP_PORT` değiştirilir.
- **Tek kopya altyapı.** PostgreSQL, RabbitMQ ve Redis tek node'dur; yedekleme, replikasyon ve yatay ölçekleme kapsam dışıdır.
- **Gözlemlenebilirlik.** Merkezi log ve correlation ID var; metrik/trace (OpenTelemetry, Prometheus) kapsam dışıdır ([ADR-0019](../adr/0019-gozlemlenebilirlik.md)).
- **Graylog isteğe bağlı.** ~2 GB ek bellek istediği için ayrı profildedir; kapalıyken loglar `docker compose logs` ile okunur.
- **Raporlama gecikmesi.** Raporlar event'lerden beslenen projeksiyonlardan üretilir; bir satış rapora birkaç saniye içinde yansır (eventual consistency, [ADR-0014](../adr/0014-raporlama-mimarisi.md)).
- **Saat dilimi.** Tarih filtreleri ve belgelerdeki tarihler İstanbul saatine göredir; veritabanında UTC tutulur ([ADR-0021](../adr/0021-zaman-ve-para.md)).
