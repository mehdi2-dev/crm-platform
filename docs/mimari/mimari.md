# Mimari Tasarım

> Onay için özet: [onay-paketi.md](onay-paketi.md). Kararların gerekçeleri: [ADR'ler](../adr/). Veri modeli: [er.md](er.md). Sözleşmeler: [rest.md](../api/rest.md), [events.md](../api/events.md).

## 1. Özet

- **Ana CRM** tek kod tabanlı **modüler monolith**; her modül **hexagonal** (domain → application → adapters). Aynı kod tabanından dört process çalışır: `crm-api`, `crm-outbox-relay`, `crm-scheduler`, `crm-consumer`.
- **Yardımcı servisler** (Notification, PDF, Reporting) ayrı uygulamalardır, aynı hexagonal kalıbı izler, **kendi veritabanlarına** yazar ve CRM ile varsayılan olarak **RabbitMQ event'leri** üzerinden haberleşir. İhtiyaç duydukları veri event payload'ındaki snapshot'tan gelir; yardımcı servisler CRM'i senkron çağırmaz. CRM'den servislere yalnızca iki okuma amaçlı senkron çağrı vardır: PDF önizleme RPC ve sağlık sorgusu ([ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md)).
- **Senkron/asenkron** üç eksende ayrı ayrı ele alınır (iletişim stili, işleme zamanı, istemci I/O modeli) → [§15](#15-senkron-ve-asenkron-üç-eksen). **Mikroservis yaklaşımı** (neden CRM monolith, neden 3 servis ayrı, distributed monolith riski) → [§16](#16-mikroservis-yaklaşımı).
- CRM'in ürettiği event'ler iş transaction'ında **outbox** tablosuna yazılır, ayrı relay ile RabbitMQ'ya yayınlanır (at-least-once). Tüketiciler **idempotent**tir; sınırlı retry sonrası **DLQ**.
- Tarayıcı tek origin'e (nginx **gateway**) konuşur: `/api/` CRM, `/ws` ve `/api/v1/notifications` Notification, `/files/pdf/` PDF, `/files/reports/` Reporting.
- Teknoloji: Python 3.12, FastAPI, SQLAlchemy 2.1 (senkron, psycopg3), Alembic, Pydantic 2, PostgreSQL 16, RabbitMQ 4.4 (pika 1.5, publisher confirms), httpx, Redis 8, APScheduler 3.11, WeasyPrint, openpyxl, Vue 3 + Vite 8, nginx, Docker Compose, GitHub Actions, uv workspace, Graylog 7 ([ADR-0002](../adr/0002-teknoloji-yigini-ve-senkron-model.md)).

## 2. C4 container diyagramı

```mermaid
flowchart LR
    user(["Kullanıcı<br/>admin / manager / sales_rep"])

    subgraph edge["Giriş"]
        gw["nginx gateway"]
        fe["Frontend<br/>Vue 3 SPA"]
    end

    subgraph crm["Ana CRM (modüler monolith)"]
        api["crm-api<br/>FastAPI REST"]
        relay["crm-outbox-relay"]
        sched["crm-scheduler<br/>APScheduler"]
        cons["crm-consumer"]
    end

    subgraph notif["Notification Service"]
        napi["notification-api<br/>REST + WebSocket"]
        nwork["notification-worker<br/>consumer + e-posta gönderici"]
    end

    subgraph pdf["PDF Service"]
        papi["pdf-api<br/>dosya indirme"]
        pwork["pdf-worker<br/>WeasyPrint"]
        prpc["pdf-rpc<br/>önizleme RPC sunucusu"]
    end

    subgraph rep["Reporting Service"]
        rapi["reporting-api<br/>dosya indirme"]
        rcons["reporting-consumer<br/>projeksiyon + iş kabulü"]
        rwork["reporting-worker<br/>Excel + outbox relay"]
    end

    pg[("PostgreSQL 16<br/>crm / notification / pdf / reporting")]
    mq[["RabbitMQ 4.4<br/>crm.events, pdf.rpc"]]
    redis[("Redis 8")]
    smtp["SMTP<br/>Mailpit (dev)"]
    vol[("Docker volume<br/>pdf_files / report_files")]
    gl["Graylog 7<br/>(observability profili)"]

    user -->|"HTTPS"| gw
    gw -->|"/"| fe
    gw -->|"/api/"| api
    gw -->|"/ws, /api/v1/notifications"| napi
    gw -->|"/files/pdf/"| papi
    gw -->|"/files/reports/"| rapi

    api -->|"SQL: iş verisi + outbox"| pg
    api -->|"cache, lock, limiter"| redis
    relay -->|"outbox okur"| pg
    relay -->|"publish + confirm"| mq
    sched -->|"süre dolumu, gecikme, temizlik"| pg
    mq -->|"lead.assigned, report.*"| cons
    cons --> pg

    mq --> nwork
    nwork --> pg
    nwork -->|"pub/sub"| redis
    redis -->|"pub/sub"| napi
    napi --> pg
    nwork -->|"e-posta"| smtp

    mq --> pwork
    pwork --> pg
    pwork --> vol
    papi --> vol
    papi --> pg

    mq --> rcons
    rcons --> pg
    rwork --> pg
    rwork --> vol
    rwork -->|"report.completed / failed"| mq
    rapi --> vol
    rapi --> pg

    crm -.->|"JSON log / GELF"| gl
    notif -.-> gl
    pdf -.-> gl
    rep -.-> gl

    %% Servisler arası senkron istek/yanıt (kalın ok)
    api ==>|"senkron RPC: önizleme, 5 sn"| mq
    mq ==>|"pdf.rpc.render-preview + direct reply-to"| prpc
    api ==>|"senkron HTTP: /health/ready, 2 sn"| napi
    api ==>|"senkron HTTP: /health/ready, 2 sn"| papi
    api ==>|"senkron HTTP: /health/ready, 2 sn"| rapi
    api ==>|"senkron HTTP: Management API, kuyruk sayıları"| mq
```

Ok stilleri: **kalın ok (`==>`)** servisler arası senkron istek/yanıttır (yalnızca CRM'den çıkar, okuma amaçlıdır; [ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md)); **düz ok** asenkron mesaj akışı, veri erişimi ve istemcinin gateway üzerinden HTTP istekleridir; **kesikli ok** log akışıdır. Tüm senkron/asenkron etkileşimlerin listesi: [§15.1](#151-iletişim-stili).

Not: Tüm servisler aynı PostgreSQL instance'ını kullanır ama **her biri yalnızca kendi veritabanına** bağlanabilir ([ADR-0003](../adr/0003-veri-sahipligi-ve-veritabani-ayrimi.md)).

## 3. Ana CRM modülleri

| Modül | Sorumluluk | Sahip olduğu tablolar | Ürettiği event'ler |
|---|---|---|---|
| `identity` | Giriş, token, kullanıcı, ekip, rol/izin, sistem ayarları | users, teams, roles, permissions, role_permissions, refresh_tokens, system_settings | – |
| `leads` | Lead yaşam döngüsü, mükerrer kontrol, atama, dönüştürme | leads, lead_status_history, lead_assignments | `LeadAssigned` |
| `customers` | Bireysel/kurumsal müşteri, iletişim kişileri, müşteri atama | customers, customer_contacts | – |
| `catalog` | Kategori, ürün, fiyat, aktiflik, stok ve stok hareketleri | product_categories, products, stock_movements | – |
| `quotes` | Teklif, versiyon, tutar hesabı, submit/onay/ret/revizyon, süre dolumu | quotes, quote_versions, quote_lines | `QuoteCreated`, `QuoteRevised`, `QuoteApprovalRequested`, `QuoteDecided` |
| `sales` | Tekliften satış, iptal | sales, sale_lines | `SaleCompleted`, `SaleCancelled` |
| `tasks` | Görev, görüşme (interaction), not, otomatik arama görevi, gecikme | tasks, interactions, notes | `TaskOverdue` |
| `audit` | Denetim kaydı yazma (port) ve listeleme | audit_logs | – |
| `reporting_requests` | Rapor talebi, kapsam enjeksiyonu, durum takibi | report_requests | `ReportRequested` |
| platform (modül değil) | Outbox, processed_messages, DB/UoW, Redis, JWT imzalama | outbox, processed_messages | – |

**Modüller arası iletişim kuralları**
1. Bir modül başka modülün tablosunu okumaz/yazmaz; yalnızca o modülün `facade` arayüzünü (uygulama servisi + DTO) çağırır.
2. Çağıran modül ihtiyacını kendi `application/ports.py`'sinde bir **port** olarak tanımlar (ör. quotes → `ProductSnapshotProvider`); port'un adaptörü çağıranın `adapters/outbound` katmanında hedef modülün facade'ını kullanır. Böylece application katmanları birbirini tanımaz.
3. Tek HTTP isteği = tek `UnitOfWork` = tek DB transaction. Facade çağrıları aynı UoW içinde çalışır; satış (quotes + catalog + sales) ve dönüştürme (leads + customers + tasks) atomiktir.
4. FK'lar tek veritabanında modüller arasında da tanımlıdır (veri bütünlüğü); bu, kod seviyesindeki erişim kuralını değiştirmez.
5. Modüller arası **asenkron** etki gerekiyorsa (ör. lead ataması → görev) event + `crm-consumer` kullanılır.

## 4. Servisler ve sorumluluklar

| Container | Kod tabanı | Sorumluluk | Tükettiği / ürettiği |
|---|---|---|---|
| `crm-api` | backend | REST API, OpenAPI (`/api/docs`), iş kuralları, outbox yazımı; PDF önizleme RPC istemcisi ve sistem durumu sorgusu (senkron, okuma) | Üretir: tüm CRM event'leri (outbox'a) |
| `crm-outbox-relay` | backend | Outbox'ı okuyup RabbitMQ'ya yayınlar; başlangıçta **tüm topolojiyi** declare eder | – |
| `crm-scheduler` | backend | Teklif süre dolumu, görev gecikmesi (`TaskOverdue`), outbox/processed_messages temizliği | Üretir: `TaskOverdue` |
| `crm-consumer` | backend | `LeadAssigned` → ilk arama görevi; `ReportCompleted`/`ReportFailed` → `report_requests` durumu | Tüketir: `lead.assigned`, `report.completed`, `report.failed` |
| `notification-api` | notification-service | Bildirim listesi/okundu REST, WebSocket (`/ws`), Redis pub/sub dinleyici | – |
| `notification-worker` | notification-service | Event → `notifications` + `email_deliveries`; e-posta gönderici thread'i (SMTP); commit sonrası Redis'e push | Tüketir: `lead.assigned`, `quote.approval_requested`, `sale.completed`, `sale.cancelled`, `report.completed`, `report.failed`, `task.overdue` |
| `pdf-api` | pdf-service | `/files/pdf/...` indirme, JWT + snapshot yetkisi | – |
| `pdf-worker` | pdf-service | Teklif ve satış PDF'i üretimi (WeasyPrint), volume'a yazma | Tüketir: `quote.created`, `quote.revised`, `sale.completed` |
| `pdf-rpc` | pdf-service (aynı imaj) | Teklif PDF önizleme RPC sunucusu: `pdf.rpc.render-preview` kuyruğunu declare eder (durable + auto-delete classic), PDF'i bellekte üretip direct reply-to ile döner; DB ve volume kullanmaz ([ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md)) | RPC: `pdf.rpc` (istek/yanıt) |
| `reporting-api` | reporting-service | `/files/reports/{request_id}` indirme | – |
| `reporting-consumer` | reporting-service | `sales_facts`, `sale_line_facts`, `quote_facts` projeksiyonları; `ReportRequested` → `report_jobs` (queued) | Tüketir: `quote.created`, `quote.revised`, `sale.completed`, `sale.cancelled`, `report.requested` |
| `reporting-worker` | reporting-service | `report_jobs`'u `SKIP LOCKED` ile alıp Excel üretir; kendi outbox'ından `ReportCompleted`/`ReportFailed` yayınlar | Üretir: `report.completed`, `report.failed` |
| `*-migrate` | her servis | Tek seferlik `alembic upgrade head` (migrator kullanıcısıyla) | – |
| `gateway` | deploy/nginx | Yönlendirme, güvenlik header'ları, correlation ID üretimi | – |
| `frontend` | frontend | Derlenmiş SPA (nginx static) | – |

Uzun işler consumer içinde yapılmaz: rapor üretimi consumer'da yalnızca iş kaydına dönüşür, `reporting-worker` tarafından işlenir (pika heartbeat'i ve `consumer_timeout` güvenliği).

## 5. Hexagonal katmanlar ve klasör yapısı

```text
crm-platform/
├─ pyproject.toml                 # uv workspace kökü (members: backend, services/*, libs/*)
├─ uv.lock
├─ libs/
│  ├─ crm_messaging/              # zarf, pika publisher (confirms), consumer çatısı (ack/retry/DLQ/idempotency),
│  │                              # outbox relay çekirdeği, topoloji tanımı, DLQ CLI, RPC istemci/sunucu çatısı
│  ├─ crm_contracts/              # event payload'ları (Pydantic) + üretilmiş JSON Schema
│  └─ crm_common/                 # JSON log, correlation ID, JWT doğrulama (public key), health router, settings
├─ backend/                       # Ana CRM, Python paketi: crm
│  ├─ src/crm/
│  │  ├─ shared/
│  │  │  ├─ domain/               # Actor, AccessScope, Money, Percentage, DomainEvent, DomainError, BusinessCalendar
│  │  │  └─ application/          # UnitOfWork, EventPublisher, AuditLogger, Clock, Cache, DistributedLock portları
│  │  ├─ modules/
│  │  │  ├─ leads/
│  │  │  │  ├─ domain/            # Lead, LeadStatus, ContactInfo, DuplicatePolicy, olaylar
│  │  │  │  ├─ application/       # use_cases/, ports.py, dto.py
│  │  │  │  ├─ adapters/
│  │  │  │  │  ├─ inbound/http/   # FastAPI router + Pydantic şemaları
│  │  │  │  │  └─ outbound/       # SQLAlchemy repository, ORM modelleri, facade adaptörleri
│  │  │  │  └─ facade.py          # diğer modüllere açılan tek giriş
│  │  │  └─ identity/ customers/ catalog/ quotes/ sales/ tasks/ audit/ reporting_requests/
│  │  ├─ platform/                # engine/session/UoW, outbox writer, Redis, JWT imzalama, middleware, hata eşleme
│  │  ├─ entrypoints/             # api.py, outbox_relay.py, scheduler.py, consumer.py, cli.py
│  │  ├─ composition.py           # bağımlılık bağlama
│  │  └─ config.py                # pydantic-settings
│  ├─ migrations/                 # Alembic
│  └─ tests/{unit,integration,contract}
├─ services/
│  ├─ notification-service/src/notification_service/{domain,application,adapters,entrypoints}
│  ├─ pdf-service/src/pdf_service/{...}
│  └─ reporting-service/src/reporting_service/{...}
├─ frontend/                      # Vue 3 + Vite
├─ deploy/                        # nginx/, postgres/init/ (DB ve kullanıcılar), graylog/
├─ compose.yml, compose.observability.yml
└─ .github/workflows/ci.yml
```

Paket adları workspace içinde benzersizdir (`crm`, `notification_service`, `pdf_service`, `reporting_service`, `crm_messaging`, `crm_contracts`, `crm_common`); referans projedeki `app` adı tek venv'de çakışacağı için kullanılmaz.

**Bağımlılık kuralları (import-linter, `backend/pyproject.toml`)** — referans projedeki (api-test-platform) kontratların modül bazlı genişletilmiş hali:

```toml
[tool.importlinter]
root_packages = ["crm"]
include_external_packages = true

[[tool.importlinter.contracts]]
name = "Modül içi katmanlar: adapters -> application -> domain"
type = "layers"
layers = ["adapters", "application", "domain"]
containers = [
  "crm.modules.identity", "crm.modules.leads", "crm.modules.customers",
  "crm.modules.catalog", "crm.modules.quotes", "crm.modules.sales",
  "crm.modules.tasks", "crm.modules.audit", "crm.modules.reporting_requests",
]

[[tool.importlinter.contracts]]
name = "Shared kernel: application -> domain"
type = "layers"
layers = ["application", "domain"]
containers = ["crm.shared"]

[[tool.importlinter.contracts]]
name = "Domain ve application framework/altyapı bilmez"
type = "forbidden"
source_modules = ["crm.shared", "crm.modules.*.domain", "crm.modules.*.application"]
forbidden_modules = [
  "fastapi", "starlette", "sqlalchemy", "psycopg", "pydantic", "pydantic_settings",
  "pika", "httpx", "redis", "jwt", "cryptography", "bcrypt", "apscheduler",
  "crm_messaging", "crm_contracts", "crm_common",
  "crm.platform", "crm.entrypoints", "crm.composition", "crm.config",
]

[[tool.importlinter.contracts]]
name = "Modüller bağımsız; yalnızca adaptörler başka modülün facade'ını kullanabilir"
type = "independence"
modules = [
  "crm.modules.identity", "crm.modules.leads", "crm.modules.customers",
  "crm.modules.catalog", "crm.modules.quotes", "crm.modules.sales",
  "crm.modules.tasks", "crm.modules.audit", "crm.modules.reporting_requests",
]
ignore_imports = ["crm.modules.*.adapters.** -> crm.modules.*.facade"]

[[tool.importlinter.contracts]]
name = "Çıkan adaptörler giren adaptörleri bilmez"
type = "forbidden"
source_modules = ["crm.modules.*.adapters.outbound"]
forbidden_modules = ["crm.modules.*.adapters.inbound"]
```

Yardımcı servisler aynı üç kontratı (layers, forbidden, outbound→inbound) kendi paketleri için uygular. Wildcard sözdizimi iskelet aşamasında import-linter 2.x ile CI'da doğrulanacaktır.

## 6. Temel sınıflar

### 6.1 Teklif ve satış domain modeli

```mermaid
classDiagram
    class Quote {
        +UUID id
        +str quote_number
        +UUID customer_id
        +UUID owner_id
        +UUID team_id
        +list~QuoteVersion~ versions
        +current() QuoteVersion
        +submit(actor, threshold, today) list~DomainEvent~
        +approve(actor, today)
        +reject(actor, reason)
        +revise(actor, lines, header_discount, valid_until) QuoteVersion
        +expire(today) bool
        +mark_converted()
    }
    class QuoteVersion {
        +int version_no
        +QuoteStatus status
        +date valid_until
        +Percentage header_discount_rate
        +QuoteTotals totals
        +list~QuoteLine~ lines
        +is_expired(today) bool
    }
    class QuoteLine {
        +int line_no
        +ProductSnapshot product
        +int quantity
        +Percentage discount_rate
        +LineAmounts amounts
    }
    class PricingCalculator {
        +calculate(lines, header_discount) QuoteTotals
    }
    class DiscountApprovalPolicy {
        +requires_approval(totals, threshold) bool
        +can_decide(actor, quote, owner_team_manager_id) bool
    }
    class Sale {
        +UUID id
        +UUID quote_id
        +SaleStatus status
        +list~SaleLine~ lines
        +from_quote_version(quote, version, now)$ Sale
        +cancel(actor, reason, now, policy) list~StockReturn~
        +stock_requirements() dict
    }
    class CancellationPolicy {
        +window_days = 30
        +ensure_can_cancel(actor, sale, now)
    }
    class Actor {
        +UUID user_id
        +Role role
        +UUID team_id
        +frozenset permissions
        +require(permission)
    }
    class AccessScope {
        +for_actor(actor)$ AccessScope
        +kind: all / team / owner
    }
    Quote "1" *-- "1..*" QuoteVersion
    QuoteVersion "1" *-- "1..*" QuoteLine
    Quote ..> PricingCalculator
    Quote ..> DiscountApprovalPolicy
    Sale ..> Quote : snapshot kopyalar
    Sale ..> CancellationPolicy
    AccessScope ..> Actor
```

### 6.2 Modül bazında use case'ler ve portlar

| Modül | Domain sınıfları | Use case'ler | Outbound portlar (adaptör) |
|---|---|---|---|
| shared | `Actor`, `AccessScope`, `Money`, `Percentage`, `DomainEvent`, `DomainError` (+ `NotFound`, `PermissionDenied`, `InvalidStateTransition`, `BusinessRuleViolation`, `Conflict`), `BusinessCalendar` | – | `UnitOfWork` (SQLAlchemy), `EventPublisher` (outbox writer), `AuditLogger` (audit facade), `Clock`, `Cache` (Redis, fail-open), `DistributedLock` (Redis, fail-open) |
| identity | `User`, `Team`, `Role`, `Permission`, `PasswordPolicy` | Login, RefreshSession, Logout, CreateUser, UpdateUser, DeactivateUser, ChangeUserTeam, CreateTeam, UpdateTeam, SetRolePermissions, UpdateSetting | `UserRepository`, `TeamRepository`, `RolePermissionRepository`, `PasswordHasher` (bcrypt), `TokenIssuer` (RS256), `RefreshTokenStore`, `LoginRateLimiter` (Redis), `OwnedRecordsTeamMover` (diğer modül facade'ları) |
| leads | `Lead`, `LeadStatus`, `LeadSource`, `ContactInfo`, `DuplicatePolicy`, `LeadAssigned` | CreateLead, UpdateLead, ChangeLeadStatus, AssignLead, ConvertLead, DeleteLead, CheckDuplicates | `LeadRepository`, `DuplicateLookup` (customers facade), `CustomerCreator` (customers facade), `OpenTaskTransfer` / `ActivityRelinker` (tasks facade), `UserDirectory` (identity facade) |
| customers | `Customer`, `CustomerType`, `Contact` | CreateCustomer, UpdateCustomer, AssignCustomer, DeleteCustomer, ManageContacts | `CustomerRepository`, `DuplicateLookup` (leads facade), `OpenTaskTransfer`, `UsageChecker` (quotes/sales facade) |
| catalog | `Category`, `Product`, `ProductType`, `StockMovement` | ManageCategory, CreateProduct, UpdateProduct, SetProductActive, AdjustStock; facade: `snapshots(ids)`, `allocate_stock(reqs)`, `return_stock(reqs)` | `ProductRepository` (`lock_many_ordered`), `CategoryRepository`, `StockMovementRepository`, `CatalogCache` |
| quotes | `Quote`, `QuoteVersion`, `QuoteLine`, `QuoteStatus`, `PricingCalculator`, `DiscountApprovalPolicy` | CreateQuote, ReviseQuote, SubmitQuote, ApproveQuote, RejectQuote, ExpireQuotes, PreviewQuotePdf; facade: `lock_for_sale`, `mark_converted` | `QuoteRepository` (`get_for_update`), `ProductSnapshotProvider`, `CustomerReader`, `SettingsReader`, `UserDirectory`, `QuoteNumberGenerator`, `QuotePreviewRenderer` (`RabbitRpcPreviewRenderer`, RabbitMQ RPC) |
| sales | `Sale`, `SaleLine`, `SaleStatus`, `CancellationPolicy` | CreateSaleFromQuote, CancelSale | `SaleRepository`, `QuoteForSale` (quotes facade), `StockService` (catalog facade), `SaleLock` (Redis), `SaleNumberGenerator`, `UserDirectory` |
| tasks | `Task`, `TaskStatus`, `TaskPriority`, `Interaction`, `Note`, `FirstCallTaskFactory` | CreateTask, UpdateTask, AssignTask, CompleteTask, CancelTask, AddInteraction, ManageNotes, CreateFirstCallTask (consumer), DetectOverdueTasks (scheduler); facade: `transfer_open_tasks`, `relink_to_customer` | `TaskRepository`, `InteractionRepository`, `NoteRepository`, `LeadOwnerReader` (leads facade), `UserDirectory` |
| audit | `AuditEntry` | ListAuditLogs; facade: `record(...)` | `AuditRepository` |
| reporting_requests | `ReportRequest`, `ReportType`, `ReportFilters`, `ReportScope` | RequestReport, ListReports, GetReport, MarkReportCompleted, MarkReportFailed (consumer) | `ReportRequestRepository`, `UserDirectory` |

Sistem durumu (`GET /api/v1/admin/system-status`) iş modülü değildir; `platform` katmanında `SystemStatusService` ve adaptörleri `HttpHealthProbe` (httpx) ile `RabbitManagementClient`'tan oluşur ([ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md)).

Hata eşleme: domain hataları `platform` katmanındaki tek bir exception handler ile problem+json'a çevrilir ([rest.md §1.5](../api/rest.md#15-hata-formatı-ve-hata-kodları)).

## 7. Gateway yönlendirmeleri

| Yol (location) | Hedef | Not |
|---|---|---|
| `/api/v1/notifications` | `notification-api:8000` | Daha spesifik prefix, `/api/`'den önce eşleşir (EK-04) |
| `/api/` | `crm-api:8000` | REST, `/api/docs` OpenAPI |
| `/ws` | `notification-api:8000` | `Upgrade`/`Connection` header'ları, `proxy_read_timeout 1h` |
| `/files/pdf/` | `pdf-api:8000` | Yalnızca GET |
| `/files/reports/` | `reporting-api:8000` | Yalnızca GET |
| `/` | `frontend:80` | SPA, `try_files ... /index.html` |

Gateway, gelen `X-Correlation-ID` yoksa `$request_id` ile üretir ve upstream'e iletir; güvenlik header'larını (CSP, `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`) ekler; `client_max_body_size 1m`. Servislerin health uçları gateway'den dışarı açılmaz. Dosya indirmede token URL'de taşınmaz; SPA `fetch` + `Authorization` header'ı ile blob indirir ([ADR-0015](../adr/0015-dosya-indirme-ve-gateway.md)).

Yerel ortamda gateway gelen adrese göre de yönlendirir: `crm.localhost` (ve `localhost`) uygulama, `mail.localhost` Mailpit, `rabbitmq.localhost` RabbitMQ yönetim arayüzü, `logs.localhost` Graylog. Bu yardımcı arayüzlere uygulamanın sıkı CSP'si uygulanmaz; gateway yalnızca 127.0.0.1'e açık olduğu için dışarıdan erişilemez (CRM-69).

## 8. Dağıtım (Docker Compose)

| Grup | Container'lar | Not |
|---|---|---|
| Altyapı | `postgres` (16), `rabbitmq` (4.4-management), `redis` (8), `mailpit` | Healthcheck'li; `postgres/init` 4 veritabanı ve 8 kullanıcıyı oluşturur |
| CRM | `crm-migrate`, `crm-api`, `crm-outbox-relay`, `crm-scheduler`, `crm-consumer` | Aynı image, farklı komut; migrate tamamlanınca diğerleri başlar |
| Notification | `notification-migrate`, `notification-api`, `notification-worker` | |
| PDF | `pdf-migrate`, `pdf-api`, `pdf-worker`, `pdf-rpc` | `pdf_files` volume'u (`pdf-rpc` kullanmaz); `pdf-rpc` aynı imaj, farklı komut |
| Reporting | `reporting-migrate`, `reporting-api`, `reporting-consumer`, `reporting-worker` | `report_files` volume'u |
| Giriş | `gateway`, `frontend` | Tek dış port (ör. 8080) |
| `observability` profili | `graylog` (7.2), `mongodb`, `opensearch` (2.19), `graylog-provision` | `docker compose --profile observability -f compose.yml -f compose.observability.yml up -d`; override dosyası servislerin log driver'ını GELF yapar, provision adımı GELF girişini ve JSON alan pipeline'ını kurar ([ADR-0019](../adr/0019-gozlemlenebilirlik.md)) |

- Secret'lar (`.env`, JWT anahtarları, RabbitMQ Management izleme kullanıcısı) repo dışında; `.env.example` eksiksiz. JWT private key yalnızca `crm-api` container'ına mount edilir; public key tüm API'lere.
- Her container `/health/live` (process ayakta) ve `/health/ready` (DB; consumer'larda ayrıca RabbitMQ bağlantısı) sunar; worker'lar için healthcheck komutu bir dosya/heartbeat kontrolüdür.
- Yatay ölçek: `crm-api`, consumer, worker'lar ve `pdf-rpc` çoğaltılabilir (idempotency + `SKIP LOCKED`; RPC kuyruğunda replikalar rakip tüketicidir); `crm-scheduler` çoğaltılsa da advisory lock ile tek çalışır.

## 9. Kritik akışlar

### 9.a Tekliften satış (kilitleme + outbox)

```mermaid
sequenceDiagram
    autonumber
    participant U as SPA
    participant API as crm-api
    participant R as Redis
    participant DB as PostgreSQL crm
    U->>API: POST /api/v1/sales quote_id, version_no
    API->>API: JWT doğrula, Actor oluştur, sales.create izni
    API->>DB: SELECT quotes WHERE id AND scope, kilitsiz
    alt kapsam dışı veya yok
        API-->>U: 404 resource_not_found
    end
    API->>R: SET lock:sale:quote:ID NX PX 10000
    alt kilit başka istekte
        R-->>API: alınamadı
        API-->>U: 409 sale_in_progress
    else Redis erişilemez
        R--xAPI: hata
        Note over API: fail-open, akış DB kilidiyle devam eder
    end
    API->>DB: BEGIN
    API->>DB: SELECT quotes WHERE id FOR UPDATE
    API->>API: durum kontrolü approved, süre, version_no
    alt valid_until geçmiş
        API->>DB: UPDATE versiyon expired, COMMIT
        API-->>U: 409 quote_expired
    end
    API->>DB: SELECT products WHERE id IN fiziksel ORDER BY id FOR UPDATE
    API->>API: stok yeterliliği kontrolü
    alt stok yetersiz
        API->>DB: ROLLBACK
        API-->>U: 409 insufficient_stock
    end
    API->>DB: UPDATE products stok düş + INSERT stock_movements
    API->>DB: INSERT sales, sale_lines (snapshot)
    API->>DB: UPDATE quote_versions ve quotes converted
    API->>DB: INSERT audit_logs
    API->>DB: INSERT outbox SaleCompleted
    API->>DB: COMMIT
    alt UNIQUE quote_id ihlali (yarış)
        DB-->>API: IntegrityError
        API-->>U: 409 quote_already_converted
    end
    API->>R: DEL lock (commit sonrası) + ürün cache invalidation
    API-->>U: 201 Sale
```

### 9.b Outbox → relay → RabbitMQ → consumer → retry/DLQ

```mermaid
sequenceDiagram
    autonumber
    participant DB as PostgreSQL crm
    participant RL as crm-outbox-relay
    participant EX as crm.events exchange
    participant Q as pdf.quote-created
    participant RQ as pdf.quote-created.retry
    participant DLQ as pdf.quote-created.dlq
    participant W as pdf-worker
    participant PDB as PostgreSQL pdf
    loop her 1 sn veya bildirimde
        RL->>DB: BEGIN, SELECT outbox WHERE published_at IS NULL AND next_attempt_at ≤ now ORDER BY created_at LIMIT 100 FOR UPDATE SKIP LOCKED
        RL->>EX: basic_publish persistent, mandatory, message_id, header x-correlation-id
        alt confirm ack
            EX-->>RL: ack
            RL->>DB: UPDATE published_at = now
        else nack, return veya bağlantı hatası
            RL->>DB: attempts+1, last_error, next_attempt_at backoff
        end
        RL->>DB: COMMIT
    end
    EX->>Q: routing key quote.created
    Q->>W: deliver, prefetch 1, manual ack
    W->>W: zarf ve payload doğrulama
    alt şema veya doğrulama hatası (kalıcı)
        W->>DLQ: publish + hata header'ları
        W->>Q: ack
    else işleme
        W->>PDB: BEGIN, INSERT processed_messages ON CONFLICT DO NOTHING
        alt zaten işlenmiş
            W->>PDB: ROLLBACK
            W->>Q: ack
        else yeni mesaj
            W->>W: PDF üret, volume'a atomik yaz
            W->>PDB: INSERT documents, COMMIT
            W->>Q: ack
        end
    end
    opt geçici hata (DB, dosya sistemi, beklenmeyen)
        alt toplam deneme 3'ten az
            W->>Q: reject requeue=false
            Q->>RQ: DLX crm.retry
            Note over RQ: TTL 10 sn
            RQ->>Q: DLX varsayılan exchange, routing key ana kuyruk
        else 3. deneme de başarısız
            W->>DLQ: publish + x-error, x-original-queue, x-attempts
            W->>Q: ack
        end
    end
```

### 9.c Rapor talebi ve durum takibi

Kalıp: Asynchronous Request-Reply (202 + `Location` + `Retry-After`) ve event koreografisiyle basit saga ([ADR-0014](../adr/0014-raporlama-mimarisi.md)).

```mermaid
sequenceDiagram
    autonumber
    participant U as SPA
    participant API as crm-api
    participant DB as PostgreSQL crm
    participant MQ as RabbitMQ
    participant RC as reporting-consumer
    participant RW as reporting-worker
    participant RDB as PostgreSQL reporting
    participant CC as crm-consumer
    participant N as notification-worker
    U->>API: POST /api/v1/reports report_type, filters
    API->>API: filtre doğrulama, kapsam ekleme
    API->>DB: INSERT report_requests queued + outbox ReportRequested, COMMIT
    API-->>U: 202 id, status queued, Location, Retry-After 5
    Note over DB,MQ: relay yayınlar, report.requested
    MQ->>RC: ReportRequested
    RC->>RDB: INSERT report_jobs queued ON CONFLICT request_id DO NOTHING + processed_messages
    RC->>MQ: ack
    RW->>RDB: SELECT report_jobs queued FOR UPDATE SKIP LOCKED, status running
    RW->>RDB: sales_facts sorgusu filtre ve kapsamla, yield_per
    RW->>RW: openpyxl write_only, report_files volume
    alt başarılı
        RW->>RDB: status completed + outbox ReportCompleted, COMMIT
    else hata
        RW->>RDB: status failed + outbox ReportFailed, COMMIT
    end
    RW->>MQ: reporting outbox relay, report.completed veya report.failed
    MQ->>CC: report.completed
    CC->>DB: UPDATE report_requests completed WHERE status queued + processed_messages
    MQ->>N: report.completed
    N->>N: talep edene bildirim
    loop kullanıcı Location'ı Retry-After arayla izler
        U->>API: GET /api/v1/reports/ID
        API-->>U: status, row_count, download_url
    end
    U->>U: GET /files/reports/ID ile indirme
```

### 9.d WebSocket bildirimi

```mermaid
sequenceDiagram
    autonumber
    participant U as SPA
    participant GW as gateway
    participant NA as notification-api
    participant R as Redis
    participant NW as notification-worker
    participant NDB as PostgreSQL notification
    participant MQ as RabbitMQ
    U->>GW: GET /ws Upgrade
    GW->>NA: proxy
    NA->>NA: Origin izin listesinde mi
    alt Origin geçersiz
        NA-->>U: close 1008
    end
    NA-->>U: accept
    U->>NA: type auth, token
    alt 5 sn içinde geçerli token yok
        NA-->>U: close 1008
    else RS256 doğrulandı
        NA->>NA: bağlantıyı user_id ile kaydet
        NA-->>U: type auth_ok, unread_count
    end
    MQ->>NW: lead.assigned
    NW->>NDB: BEGIN, processed_messages + notifications + email_deliveries, COMMIT
    NW->>MQ: ack
    NW->>R: PUBLISH notifications.user.ID
    R->>NA: mesaj
    NA-->>U: type notification, data
    Note over U,NA: Kullanıcı bağlı değilse veya Redis yayını kaybolursa bildirim GET /api/v1/notifications ile görülür
    Note over NA: access token süresi dolunca 4401 ile kapatılır, SPA yeni token ile yeniden bağlanır
```

### 9.e Teklif PDF önizleme (RabbitMQ RPC, senkron)

Ayrıntı: [ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md), sözleşme: [events.md §8](../api/events.md#8-rpc-teklif-pdf-önizleme).

```mermaid
sequenceDiagram
    autonumber
    participant U as SPA
    participant API as crm-api
    participant DB as PostgreSQL crm
    participant EX as pdf.rpc exchange
    participant Q as pdf.rpc.render-preview
    participant S as pdf-rpc
    U->>API: POST /api/v1/quotes/ID/versions/N/preview
    API->>DB: SELECT teklif versiyonu WHERE id AND scope, kilitsiz, transaction yok
    alt kapsam dışı veya yok
        API-->>U: 404 resource_not_found
    end
    alt circuit breaker açık
        API-->>U: 503 pdf_preview_unavailable
    end
    API->>API: snapshot hazırla, correlation_id yeni UUID
    API->>EX: publish reply_to amq.rabbitmq.reply-to, expiration 5000, mandatory, delivery_mode 1
    alt başarılı yol
        EX->>Q: routing key pdf.rpc.render-preview
        Q->>S: deliver, prefetch 1
        S->>S: WeasyPrint, ÖNİZLEME filigranı, boyut en fazla 5 MB
        S-->>API: reply-to, aynı correlation_id, application/pdf
        S->>Q: ack
        API->>API: correlation_id eşleşir, breaker sayacı sıfırlanır
        API-->>U: 200 application/pdf, saklanmaz
    else servis kapalı, kuyruk yok
        EX--xAPI: basic.return NO_ROUTE
        API->>API: breaker hata sayacı artar
        API-->>U: 503 pdf_preview_unavailable
    else 5 sn timeout
        Note over API: yanıt gelmedi, bekleme kesilir
        API->>API: breaker hata sayacı artar
        API-->>U: 503 pdf_preview_unavailable
        Note over API,S: geç gelen yanıt tanınmaz ve atılır, süresi geçen istek broker tarafından atılır
    end
```

## 10. Transaction ve tutarlılık kuralları

| Kural | Uygulama |
|---|---|
| İstek başına tek transaction | `UnitOfWork` use case sonunda commit eder; hata durumunda rollback. Outbox ve audit aynı transaction'da. |
| Komutlarda aggregate kilidi | Durum değiştiren use case'ler aggregate kökünü `SELECT ... FOR UPDATE` ile yükler (lead geçişi, teklif submit/onay, satış, iptal, görev). İzolasyon: READ COMMITTED + açık kilitler. |
| Deadlock önleme | Birden çok ürün satırı her zaman `id` sırasıyla kilitlenir; kilit sırası: teklif → ürünler (satış), satış → ürünler (iptal). |
| Commit sonrası yan etkiler | Redis cache invalidation, Redis lock bırakma, WebSocket push yalnızca commit'ten sonra; başarısızlıkları iş sonucunu değiştirmez (TTL güvencesi). |
| Event yayını | Yalnızca outbox üzerinden; doğrudan broker'a yayın yok (Reporting dahil). |
| Tüketici tarafı | İş + `processed_messages` aynı transaction; ack commit'ten sonra. |

## 11. Güvenlik

- JWT RS256, access 15 dk, refresh 7 gün (httpOnly, `Secure`, `SameSite=Strict`, `Path=/api/v1/auth` cookie, rotasyon + tekrar kullanım tespiti) — [ADR-0004](../adr/0004-jwt-rs256-kimlik-dogrulama.md).
- İzin (403) + kapsam (404) iki aşamalı kontrol; kapsam filtresi repository'de zorunlu parametre — [ADR-0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md).
- Parola bcrypt; giriş denemesi Redis ile sınırlanır (e-posta+IP başına 15 dk'da 5).
- Girdi doğrulama Pydantic (uzunluk, format, enum, sayı aralıkları) + domain kuralları; sıralama alanları beyaz listeli; tüm SQL bağlı parametrelerle (ORM).
- Dosya yolları kullanıcı girdisinden değil, DB kaydından türetilir (path traversal yok).
- Konfigürasyon pydantic-settings; prod modunda varsayılan/zayıf secret ile başlatma reddedilir. Hassas alanlar (parola, token, TCKN) loglarda maskelenir.
- Tek origin (gateway) olduğundan CORS kapalı; WebSocket'te Origin izin listesi.

## 12. Gözlemlenebilirlik

- Tüm servisler stdout'a tek satır JSON log yazar: `timestamp`, `level`, `service`, `correlation_id`, `user_id`, `message` (+ `logger`, `event_type`, `message_id` gibi bağlamsal alanlar). Graylog'a GELF ile gider ([ADR-0019](../adr/0019-gozlemlenebilirlik.md)).
- Correlation ID zinciri: gateway/middleware `X-Correlation-ID` → yanıt header'ı → `outbox.correlation_id` → AMQP `headers.x-correlation-id` + zarf → consumer log context'i → consumer'ın ürettiği yeni event'ler (ör. `ReportCompleted`) aynı ID'yi taşır. RPC isteklerinde de aynı header kullanılır; AMQP `correlation_id` özelliği yalnızca RPC istek/yanıt eşleştirmesi içindir ([ADR-0019](../adr/0019-gozlemlenebilirlik.md)).
- Relay metrikleri log olarak: yayınlanmamış kayıt sayısı, en eski kaydın yaşı (her döngüde, eşik aşılınca WARN).
- Health: `/health/live`, `/health/ready`; admin için toplu görünüm `GET /api/v1/admin/system-status` (servis durumu + kuyruk/DLQ sayıları).

## 13. Test stratejisi

| Seviye | Kapsam | Araç / ortam |
|---|---|---|
| Domain unit | Durum makineleri (tüm geçiş tablosu), tutar hesabı ve yuvarlama, indirim eşiği, mükerrer politikası, iptal penceresi, iş günü hesabı, AccessScope | pytest, DB'siz, saniyeler içinde |
| Application unit | Use case'ler sahte portlarla (in-memory repository; sahte EventPublisher = **in-process sync adapter**: event kuyruğa gitmeden aynı process'te hemen işlenir/kaydedilir; sahte `QuotePreviewRenderer`) | pytest |
| Integration | Repository'ler, migration'lar, constraint'ler, partial unique index'ler, outbox yazımı, relay, consumer çatısı | **Gerçek PostgreSQL 16 ve RabbitMQ 4.4** (CI service container'ları); SQLite kullanılmaz (FOR UPDATE, partial index, CHECK davranışı) |
| Eş zamanlılık | Aynı teklif iki paralel bağlantıdan satış → tek satış + 409; aynı ürünü içeren iki teklif toplam stoğu aşacak şekilde → stok ≥ 0 | İki ayrı DB bağlantısı + barrier |
| Kesinti senaryoları | RabbitMQ kapalıyken işlem → outbox'ta bekler, açılınca yayınlanır; PDF/Notification kapalıyken işlem → servis açılınca işlenir; aynı mesaj iki kez → tek kayıt; hep hata veren handler → 3 deneme sonra DLQ; `pdf-rpc` + `pdf-worker` kapalı → önizleme 503, teklif 201, PDF event'i kuyrukta; servis kapalıyken system-status 200 + `down` | `tests/e2e/test_outage.py`: compose'da container durdur/başlat (`E2E_OUTAGE=1`), RabbitMQ'ya doğrudan yayın |
| Sözleşme | Producer çıktısı `crm_contracts` şemasına uyar; consumer örnek payload'ları kabul eder | JSON Schema |
| Yetki (IDOR) | Route listesinden üretilen parametrik test: 2 ekip × 2 temsilci; liste, detay, güncelleme, alt kaynak, PDF, rapor; yeni route kapsanmazsa test kırılır. Kapsam dışı kayıt 404; rol yetkisi yoksa 403, ancak var olmayan kayıtta da aynı 403 dönmeli (varlık sızmaz) | `tests/e2e/test_idor.py` (OpenAPI'den) |
| API koleksiyonları | Giriş/token aktarımı, lead→teklif→onay→satış akışı ve tutarlar, negatif senaryolar (yetkisiz erişim, başka ekibin kaydı 404, onaysız/ikinci satış 409, geçmiş tarihli teklif 422, mükerrer lead 409) | api-test-platform `run-collection` komutu; koleksiyonlar `tests/api-collections/` (platformdan içe aktarılabilir) |
| Uçtan uca | AC-01 demo senaryosu ve event zinciri (onay bildirimi, nihai teklif ve satış PDF'i, satış bildirimi, Excel rapor) | `tests/e2e/test_demo_flow.py` + API koleksiyonu |

## 14. CI/CD (GitHub Actions)

| Job | Adımlar | Tetik |
|---|---|---|
| lint | `uv sync --frozen`, `ruff check`, `ruff format --check`, `lint-imports` (her paket) | PR, main |
| unit | `pytest tests/unit` (tüm paketler) | PR, main |
| integration | PostgreSQL 16, RabbitMQ 4.4, Redis 8 service container'ları ile `pytest tests/integration` | PR, main |
| frontend | `npm ci`, lint, unit test, `vite build` (Node 24) | PR, main |
| build | Her servis için Docker image build (main'de GHCR'a push) | PR (build), main (push) |
| e2e (`e2e.yml`) | Compose ayağa kalkar, demo verisi yüklenir; api-test-platform koleksiyonları, ardından `tests/e2e` (gateway, IDOR, AC-01, kesinti); JUnit raporları artifact | PR, main, her gece |

## 15. Senkron ve asenkron: üç eksen

Değerlendirici notundaki "async ve sync queue" ifadesi birbirinden bağımsız üç soruya karşılık gelebilir. Tasarım üçünü ayrı ayrı yanıtlar:

| Eksen | Soru | Bizdeki varsayılan | Karar |
|---|---|---|---|
| 1. İletişim stili | Çağıran, karşı tarafın yanıtını bekliyor mu? | Asenkron event; senkron yalnızca dört koşulla | [ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md) |
| 2. İşleme zamanı | İş HTTP isteğinin içinde mi, kuyruktan arka planda mı yapılıyor? | Kısa iş kuralları istek içinde; PDF, rapor, bildirim arka planda | [ADR-0014](../adr/0014-raporlama-mimarisi.md), NFR-11 |
| 3. İstemci I/O modeli | Kuyruk/DB/HTTP kütüphanesi bloklayan mı, event loop'lu mu? | Senkron (pika, SQLAlchemy, httpx) | [ADR-0002](../adr/0002-teknoloji-yigini-ve-senkron-model.md) |

### 15.1 İletişim stili

- **Senkron istek/yanıt** (REST, RabbitMQ RPC): çağıran yanıtı bekler; karşı taraf o anda ayakta olmalıdır.
- **Asenkron mesajlaşma** (event, fire-and-forget): üretici yayınlar ve devam eder; tüketici sonra, kendi hızında işler.
- **Varsayılan asenkron event.** Servisler arası senkron çağrı ancak şu dört koşul birlikte sağlanınca: kullanıcı sonucu bekliyor, yanıt gerekli, durum değiştirmiyor, kritik iş akışında değil. Yardımcı servisler CRM'i senkron çağırmaz; zincirleme senkron çağrı yasak.

**Senkron etkileşimler (tamamı)**

| # | Çağıran → çağrılan | Protokol | Amaç | Timeout / fallback | Not |
|---|---|---|---|---|---|
| S1 | İstemci → `crm-api` | REST (gateway `/api/`) | Tüm CRM işlemleri | Hata problem+json | İstemci–servis, servisler arası değil |
| S2 | İstemci → `notification-api` | REST `/api/v1/notifications`, WebSocket `/ws` | Bildirim listesi/okundu, anlık push | WS kopunca yeniden bağlanma; liste REST ile | Push içeriği event'ten gelir |
| S3 | İstemci → `pdf-api` / `reporting-api` | REST `/files/pdf/`, `/files/reports/` | Kalıcı dosya indirme | Yoksa 404, arayüz "hazırlanıyor" | Yetki servisteki snapshot'tan |
| S4 | `crm-api` → `pdf-rpc` | RabbitMQ RPC (`pdf.rpc`) | Teklif PDF önizleme | 5 sn → 503 `pdf_preview_unavailable`; retry yok; breaker 3 hata / 30 sn | **Yeni**, [ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md) |
| S5 | `crm-api` → `notification-api`, `pdf-api`, `reporting-api`, RabbitMQ Management | REST (`httpx`) | Sistem durumu (`GET /api/v1/admin/system-status`) | 2 sn → `"status": "down"`, yanıt yine 200; retry yok | **Yeni**, [ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md) |

Servisler arası senkron çağrı yalnızca S4 ve S5'tir: ikisi de CRM'den çıkar, okuma amaçlıdır ve hiçbir yazma transaction'ının içinde çağrılmaz.

**Asenkron etkileşimler (tamamı)**

| Event | Üretici → tüketiciler | Amaç |
|---|---|---|
| `LeadAssigned` | crm → `crm-consumer`, `notification-worker` | İlk arama görevi, bildirim + e-posta |
| `QuoteCreated`, `QuoteRevised` | crm → `pdf-worker`, `reporting-consumer` | Filigranlı taslak PDF, `quote_facts` |
| `QuoteApprovalRequested` | crm → `notification-worker` | Onaylayıcı bildirimi |
| `QuoteDecided` | crm → `notification-worker`, `pdf-worker` | Teklif sahibine onay/ret bildirimi, onaylıysa resmi PDF |
| `SaleCompleted` | crm → `notification-worker`, `reporting-consumer`, `pdf-worker` | Bildirim, projeksiyon, satış belgesi |
| `SaleCancelled` | crm → `reporting-consumer`, `notification-worker` | Projeksiyon, bildirim |
| `ReportRequested` | crm → `reporting-consumer` | Rapor işi |
| `ReportCompleted`, `ReportFailed` | reporting → `crm-consumer`, `notification-worker` | Talep durumu, bildirim |
| `TaskOverdue` | crm (scheduler) → `notification-worker` | Gecikme bildirimi |

Servis içi: `notification-worker` → `notification-api` Redis pub/sub (en iyi çaba push; doğruluk kaynağı DB).

**Gerekçe:** event üreticiyi tüketicinin ayakta olmasından bağımsız kılar (AC-06), outbox ile kayıpsızdır (AC-04) ve bir tüketicinin hatası diğerlerini etkilemez (servis başına kuyruk, DLQ). Senkron çağrı yalnızca kullanıcının o anda bir okuma sonucunu beklediği ve başarısızlığın yalnızca o isteği etkilediği yerde kullanılır.

| Ölçüt | Senkron (REST / RPC) | Asenkron (event) |
|---|---|---|
| Bağımlılık | Zamansal: karşı taraf o anda ayakta olmalı | Yalnızca broker'a; tüketici sonra işleyebilir |
| Hata izolasyonu | Hata çağırana yayılır; timeout, fallback, breaker gerekir | Hata kuyrukta kalır; retry ve DLQ ile ayrıştırılır |
| Gecikme | Düşük ve anlık; zincirde en yavaş halka kadar | Teslim gecikmesi (saniyeler); kullanıcı sonucu sonra görür |
| Tutarlılık | Çağrı anındaki güncel yanıt | Nihai tutarlılık (projeksiyonlar geride kalabilir) |
| Karmaşıklık | Basit programlama modeli; dayanıklılık kodu gerekir | Outbox, idempotency, retry/DLQ, sözleşme sürümleme gerekir |
| Bizde | S1–S5 | Tüm durum değişikliği yayılımı |

### 15.2 İşleme zamanı

- **İstek içinde (senkron işleme):** lead, müşteri, teklif, onay, satış, iptal. Kısa, ACID ve kullanıcı sonucu hemen görmeli; tek transaction ([§10](#10-transaction-ve-tutarlılık-kuralları)).
- **Kuyrukla arka planda:**
  - **Rapor:** Azure *Asynchronous Request-Reply* kalıbı. `POST /api/v1/reports` → `202 Accepted` + `Location: /api/v1/reports/{id}` + `Retry-After: 5`; istemci `Location`'ı izler; isteğe bağlı `Idempotency-Key` header'ı tekrar gönderimde ikinci talep açılmasını önler. CRM → Reporting → CRM adımları event koreografisiyle basit bir saga oluşturur ([§9.c](#9c-rapor-talebi-ve-durum-takibi)).
  - **PDF:** teklif/satış 201 döner, belge `pdf-worker`'da üretilir.
  - **Bildirim ve e-posta:** `notification-worker`; SMTP gönderimi ayrıca servis içi outbox ve gönderici thread'iyle.
- **İstisna:** PDF önizleme kısa (≤5 sn) ve kullanıcı bekliyor; başka serviste ama senkron işlenir (S4).

**Gerekçe:** belge "kullanıcı PDF/rapor için beklemez" diyor (NFR-11); uzun işlerin consumer dışında, worker'da yapılması RabbitMQ heartbeat ve `consumer_timeout` sorunlarını önler.

### 15.3 İstemci I/O modeli

- **Senkron (bloklayan) kütüphane:** pika (`pika.Connection`), SQLAlchemy sync, httpx sync. **Async:** aio-pika, SQLAlchemy asyncio, `async def` endpoint'ler.
- **Seçim senkron** ([ADR-0002](../adr/0002-teknoloji-yigini-ve-senkron-model.md)): relay/consumer/worker doğası gereği senkron döngülerdir; crm-api endpoint'leri `def` olduğu için FastAPI onları thread pool'da çalıştırır, event loop bloklanmaz. İstisna: notification-api WebSocket ucu async.
- **Async I/O bir uygulama detayıdır, async protokol mimari bir karardır; HTTP async istemciyle kullanılsa da senkron bir protokoldür** (Azure Architecture Center, *Interservice communication*). Yani pika ile yazılmış consumer yine asenkron mesajlaşmadır; aio-pika ile yazılsaydı RPC yine senkron etkileşim olurdu.
- **Testte "sync queue":** application unit testlerinde sahte `EventPublisher` bir **in-process sync adapter**'dır (Laravel'deki `sync` queue driver benzeri): iş kuyruğa gitmeden aynı process'te hemen çalışır. Üretimde aynı port outbox adaptörüne bağlanır; senkron kuyruk yalnızca test kolaylığıdır, üretim davranışı değildir ([ADR-0020](../adr/0020-test-stratejisi.md)).

## 16. Mikroservis yaklaşımı

**Neden ana CRM monolith?** Belge ana CRM'i modüler monolith olarak istiyor (NFR-01). Martin Fowler'ın *Microservice Premium* / *MonolithFirst* yaklaşımı da aynı sonuca varır: mikroservislerin dağıtık sistem maliyeti (ağ hataları, nihai tutarlılık, operasyon, gözlemlenebilirlik) ancak sistem ve ekip karmaşıklığı büyüdüğünde karşılığını verir; tek ekip ve onlarca kullanıcı ölçeğinde vermez. Kritik iş (satış + stok + teklif) tek veritabanında ACID kalır; dağıtık transaction veya saga gerekmez ([ADR-0001](../adr/0001-moduler-monolith-ve-hexagonal-mimari.md)).

**Neden üç iş ayrı servis?** Notification, PDF ve Reporting arka planda çalışan, ana işlemden veri olarak ayrışabilen (ihtiyaçları event snapshot'ında), bağımsız ölçeklenen (PDF CPU yoğun, rapor uzun süreli) ve çöktüğünde CRM'i durdurmaması gereken işlerdir. Mikroservis ilkelerinin maliyetini yalnızca bu sınırlarda öderiz.

| İlke | Bizdeki uygulama |
|---|---|
| Database per service | Servis başına veritabanı + kullanıcı; `crm`'e `CONNECT` yok, **DB yetkisiyle** zorlanır ([ADR-0003](../adr/0003-veri-sahipligi-ve-veritabani-ayrimi.md)) |
| Asenkron iletişim varsayılan | Event'ler; senkron yalnızca dört koşulla ([ADR-0025](../adr/0025-servisler-arasi-iletisim-stili.md)) |
| Outbox (dağıtık transaction yerine) | İş + event aynı transaction'da, relay ile yayın ([ADR-0011](../adr/0011-transactional-outbox.md)) |
| Saga | Rapor akışı: event koreografisi, telafi `ReportFailed` ([ADR-0014](../adr/0014-raporlama-mimarisi.md)) |
| Idempotent consumer | `processed_messages` + doğal anahtarlar ([ADR-0013](../adr/0013-idempotent-consumer.md)) |
| Retry / DLQ | TTL'li retry kuyruğu, 3 deneme, DLQ + CLI ([ADR-0012](../adr/0012-rabbitmq-topolojisi-retry-dlq.md)) |
| Timeout + circuit breaker | Senkron çağrılarda: önizleme 5 sn + breaker, sağlık sorgusu 2 sn ([ADR-0026](../adr/0026-teklif-pdf-onizleme-rpc.md)) |
| API gateway | nginx, tek origin ([ADR-0015](../adr/0015-dosya-indirme-ve-gateway.md)) |
| Servis keşfi | Compose DNS adları yeterli; Consul vb. gereksiz |
| Gözlemlenebilirlik | Uçtan uca correlation ID, merkezi JSON log; OpenTelemetry kapsam dışı ([ADR-0019](../adr/0019-gozlemlenebilirlik.md)) |
| Versiyonlu sözleşmeler | `event_version`, JSON Schema (`crm_contracts`), bilinmeyen alan toleransı ([events.md §7](../api/events.md#7-sıralama-ve-sürümleme)) |
| Bağımsız deploy | Servis başına image, migration ve container; kuyruklar önceden declare edildiğinden servisler herhangi bir sırada açılabilir |

**"Distributed monolith" riski ve önlemi.** Çalışma zamanında risk düşüktür: senkron zincir yoktur, her servisin kendi veritabanı vardır, yardımcı servis kapalıyken CRM çalışır. Tasarım zamanında ise ortak paketler (`crm_contracts`, `crm_messaging`) ve tek `uv.lock` servisleri birlikte (lockstep) deploy etmeye itebilir. Kural: sözleşmeler geriye uyumlu değişir (yalnızca opsiyonel alan eklenir); kırıcı değişiklikte yeni `event_version` açılır ve önce her iki sürümü okuyan consumer'lar dağıtılır; CI'daki sözleşme testi producer çıktısını ve consumer örneklerini JSON Schema'ya karşı doğrular.

**Kaynaklar**
- microservices.io: [Database per service](https://microservices.io/patterns/data/database-per-service.html), [Messaging](https://microservices.io/patterns/communication-style/messaging.html), [Remote Procedure Invocation](https://microservices.io/patterns/communication-style/rpi.html), [Circuit breaker](https://microservices.io/patterns/reliability/circuit-breaker.html)
- Martin Fowler: [Microservice Premium](https://martinfowler.com/bliki/MicroservicePremium.html), [MonolithFirst](https://martinfowler.com/bliki/MonolithFirst.html)
- Azure Architecture Center: [Interservice communication](https://learn.microsoft.com/en-us/azure/architecture/microservices/design/interservice-communication), [Asynchronous Request-Reply](https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply)
- RabbitMQ: [RPC tutorial](https://www.rabbitmq.com/tutorials/tutorial-six-python), [Direct Reply-To](https://www.rabbitmq.com/docs/direct-reply-to)
