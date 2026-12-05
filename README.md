# CRM ve Satış Yönetim Platformu

Potansiyel müşteriden satışa kadar tüm süreci yöneten web tabanlı CRM uygulaması. Ana uygulama **modüler monolith + hexagonal mimari** ile, yardımcı işler (bildirim, PDF, raporlama) **RabbitMQ** üzerinden haberleşen bağımsız servislerle geliştirilir.

> Durum: Mimari tasarım 1 Aralık 2026'da onaylandı. Geliştirme modül modül ilerliyor: önce mimari iskelet ve altyapı, sonra kimlik/giriş, ardından iş modülleri.

## Modüller

| Bileşen | Sorumluluk |
|---|---|
| **Ana CRM** (`backend/`) | Kullanıcı, ekip, rol/izin, lead, müşteri, ürün, teklif, satış, görev, denetim kayıtları |
| **Notification Service** | E-posta ve sistem içi (WebSocket) bildirimler |
| **PDF Service** | Teklif ve satış belgelerinin arka planda üretilmesi |
| **Reporting Service** | Büyük raporlar ve filtreli Excel çıktıları |

## Planlanan teknoloji yığını

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.1 (senkron, psycopg3), Alembic, Pydantic 2, OpenAPI/Swagger
- **Veritabanı:** PostgreSQL 16 (servis başına ayrı veritabanı ve kullanıcı)
- **Mesajlaşma:** RabbitMQ 4.4 + pika 1.5 (asenkron event'ler: publisher confirms, quorum kuyruk, TTL'li retry, DLQ, Transactional Outbox, idempotent consumer; senkron RPC: teklif PDF önizleme)
- **Cache ve kilit:** Redis 8
- **Zamanlanmış işler:** APScheduler 3.11 + PostgreSQL advisory lock
- **Belgeler:** WeasyPrint (PDF), openpyxl (Excel)
- **Frontend:** Vue 3 + Vite 8 (Node 24)
- **Kimlik:** JWT RS256, rol bazlı erişim kontrolü, kayıt seviyesinde yetki
- **Gözlemlenebilirlik:** JSON log, Graylog 7 (ayrı compose profili), servisler arası correlation ID
- **Altyapı:** nginx gateway, Docker Compose, uv workspace, GitHub Actions (test + build)

Kararların gerekçeleri için: [docs/mimari/onay-paketi.md](docs/mimari/onay-paketi.md)

## Klasör yapısı

```
backend/                     Ana CRM (hexagonal: domain / application / adapters)
libs/
  crm_common/                Ayarlar, JSON log, correlation ID, problem+json, health
  crm_messaging/             Zarf, topoloji, onaylı yayıncı, outbox relay, consumer çatısı, DLQ CLI
services/
  notification-service/      Bildirim servisi
  pdf-service/               PDF servisi
  reporting-service/         Rapor servisi
frontend/                    Vue arayüzü
deploy/                      PostgreSQL init (servis başına veritabanı ve kullanıcı)
docs/
  analiz/                    Gereksinimler, kullanım senaryoları, iş kuralları
  mimari/                    Mimari ve ER diyagramları
  adr/                       Mimari karar kayıtları
  api/                       API ve event (mesaj sözleşmesi) dokümantasyonu
```

## Event'ler

| Event | Tetiklediği iş |
|---|---|
| `LeadAssigned` | Arama görevi ve bildirim |
| `QuoteCreated` / `QuoteRevised` | Taslak (filigranlı) PDF üretimi |
| `QuoteApprovalRequested` | Yöneticiye bildirim |
| `QuoteDecided` | Temsilciye onay/ret bildirimi, onaylıysa resmi PDF |
| `SaleCompleted` | Bildirim ve raporlama |
| `ReportRequested` | Arka planda Excel raporu |
| `TaskOverdue` | Gecikme bildirimi |

## Geliştirme aşamaları

1. **Analiz:** gereksinimler, kullanım senaryoları, ER diyagramı, mimari tasarım
2. **Ana CRM:** kimlik, yetki, müşteri, lead, ürün, teklif, satış, görev modülleri
3. **Entegrasyon:** RabbitMQ, yardımcı servisler, Redis, bildirimler
4. **Tamamlama:** frontend, raporlar, hata senaryoları, testler, deployment

## Geliştirme

Gerekenler: Docker, [uv](https://docs.astral.sh/uv/) (Python 3.12'yi kendisi kurar).

```bash
cp .env.example .env
./deploy/scripts/gen-jwt-keys.sh    # JWT RS256 anahtar çifti (secrets/, repoya girmez)
docker compose up -d --build        # gateway, tüm servisler, PostgreSQL, RabbitMQ, Redis, Mailpit
docker compose exec crm-api python -m crm.entrypoints.cli seed-demo   # demo kullanıcı ve ekipler
open http://crm.localhost:8080      # arayüz; API belgeleri: http://crm.localhost:8080/api/docs
```

Demo kullanıcıları (parola `.env`'deki `SEED_PASSWORD`): `admin@demo.crm.local`; yöneticiler `can.demir@…`, `elif.sahin@…`; temsilciler `ayse.yilmaz@…`, `mert.kaya@…`, `burak.ozturk@…`, `zeynep.arslan@…` (hepsi `@demo.crm.local`). Gerçek ortamda demo yerine `python -m crm.entrypoints.cli create-admin --email … --name …` kullanılır.

Tüm istekler gateway'den geçer (http://crm.localhost:8080; `localhost:8080` de aynı yere gider): `/api/` CRM, `/api/v1/notifications` ve `/ws` bildirim, `/files/pdf/` PDF, `/files/reports/` raporlar. Servislerin kendi portları dışarı açık değildir.

Yerel arayüzler port yerine isimle açılır; `*.localhost` adresleri macOS ve Linux'ta hosts dosyası gerekmeden bilgisayarın kendisine çözülür. Gateway gelen adrese göre yönlendirir (`deploy/nginx/nginx.conf`):

| Adres | Arayüz |
|---|---|
| http://crm.localhost:8080 | CRM uygulaması; API belgeleri `/api/docs`, bildirim API belgeleri `/api/v1/notifications/docs` |
| http://mail.localhost:8080 | E-posta kutusu (Mailpit) |
| http://rabbitmq.localhost:8080 | RabbitMQ yönetim arayüzü |
| http://logs.localhost:8080 | Graylog (yalnızca observability profili açıkken; kapalıyken 503) |

Eski portlar (RabbitMQ 15672, Mailpit 8025, Graylog 9000) da açık kalır.

```bash
uv sync --all-packages                        # bağımlılıklar ve workspace paketleri (uv.lock)
uv run ruff check . && uv run ruff format --check .
(cd backend && uv run lint-imports)           # hexagonal katman kuralları (her servis kendi klasöründe)
uv run pytest libs backend/tests/unit services/*/tests/unit          # birim testler
uv run pytest backend/tests/integration services/*/tests/integration # gerçek PostgreSQL, RabbitMQ, Redis
E2E_BASE_URL=http://crm.localhost:8080 uv run --all-packages pytest tests/e2e   # gateway, IDOR, uçtan uca (çalışan compose)
E2E_OUTAGE=1 E2E_BASE_URL=http://crm.localhost:8080 uv run --all-packages pytest tests/e2e  # + kesinti/DLQ (container durdurur)
tests/api-collections/run.sh                  # api-test-platform koleksiyonları (tests/api-collections/README.md)
```

Frontend (Vue 3 + Vite, Node 24):

```bash
cd frontend && npm ci
npm run dev        # http://localhost:5173; API, dosya ve WebSocket istekleri compose'daki gateway'e gider
npm run lint && npm test && npm run build
```

Var olan bir veritabanına demo kataloğunu eklemek için: `docker compose exec crm-api python -m crm.entrypoints.cli seed-catalog` (tekrar çalıştırılabilir).

PDF testleri WeasyPrint için Pango ister. macOS'ta: `brew install pango` ve testleri `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run pytest …` ile çalıştırın; Linux/CI'da `libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core` paketleri yeterlidir.

### Merkezi loglama (Graylog, isteğe bağlı)

Graylog ayrı bir profilde çalışır (~2 GB ek bellek); kapalıyken loglar `docker compose logs` ile okunur.

```bash
docker compose --profile observability -f compose.yml -f compose.observability.yml up -d
```

Arayüz: http://logs.localhost:8080 (ya da http://localhost:9000; kullanıcı `admin`, parola `.env`'deki `GRAYLOG_ROOT_PASSWORD`). Tüm servisler tek satır JSON log yazar; Graylog bunları `service`, `level`, `correlation_id`, `event_type` gibi alanlara ayırır. Bir isteğin tüm servislerdeki izi, yanıt başlığındaki `X-Correlation-ID` ile aranır: `correlation_id:"<id>"`. Parola, token ve TC kimlik numarası gibi alanlar loglara maskelenerek yazılır.

DLQ inceleme: `docker compose exec crm-consumer crm-dlq list <kuyruk>` (ayrıntı: [events.md §5.3](docs/api/events.md#53-dlq-inceleme-ve-yeniden-işleme-ac-07)).
