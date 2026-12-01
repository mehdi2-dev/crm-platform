# Veri Modeli (ER)

> PostgreSQL 16. Tek instance, servis başına ayrı veritabanı ve DB kullanıcısı ([ADR-0003](../adr/0003-veri-sahipligi-ve-veritabani-ayrimi.md)). Migration'lar her serviste Alembic ile.

## 0. Ortak kurallar

| Kural | Açıklama |
|---|---|
| Birincil anahtar | `uuid` (uygulamada üretilir). Yüksek hacimli, yalnızca eklenen tablolar (`audit_logs`, `stock_movements`, geçmiş tabloları) `bigint GENERATED ALWAYS AS IDENTITY`. |
| Zaman | `timestamptz`, UTC. `created_at`/`updated_at` `NOT NULL DEFAULT now()`. Yalnızca tarih anlamı taşıyan alanlar `date` (`valid_until`). |
| Para / oran | `NUMERIC(14,2)` / `NUMERIC(5,2)` (yüzde). Miktar `integer`. |
| Enum'lar | `varchar` + `CHECK (... IN (...))` (PostgreSQL enum tipi yerine; migration'da değer eklemek kolay). |
| Soft delete | `deleted_at timestamptz NULL`, `deleted_by uuid NULL FK users`. Varsayılan sorgular `deleted_at IS NULL` filtreler; unique index'ler partial. |
| Kapsam kolonları | Sahiplenilen kayıtlarda `owner_id` (görevde `assignee_id`) ve `team_id`; `team_id` sahibin o anki ekibinin kopyasıdır (sorgu filtresini tek tabloda tutar, [ADR-0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md)). |
| İsimlendirme | `pk_<tablo>`, `fk_<tablo>_<kolon>_<hedef>`, `uq_<tablo>_<kolon>`, `ix_<tablo>_<kolonlar>`, `ck_<tablo>_<ad>` (Alembic naming convention). |
| FK silme davranışı | Tüm FK'lar `ON DELETE RESTRICT` (fiziksel silme zaten yok). |

## 1. CRM veritabanı (`crm`) – diyagram

```mermaid
erDiagram
    teams ||--o{ users : "üye"
    users |o--o| teams : "yönetir"
    roles ||--o{ users : "rol"
    roles ||--o{ role_permissions : ""
    permissions ||--o{ role_permissions : ""
    users ||--o{ refresh_tokens : ""
    users ||--o{ leads : "sahip"
    teams ||--o{ leads : "kapsam"
    leads ||--o{ lead_status_history : ""
    leads ||--o{ lead_assignments : ""
    leads |o--o| customers : "dönüştü"
    users ||--o{ customers : "sahip"
    customers ||--o{ customer_contacts : ""
    customers ||--o{ interactions : ""
    leads ||--o{ interactions : ""
    customers ||--o{ notes : ""
    leads ||--o{ notes : ""
    product_categories ||--o{ products : ""
    products ||--o{ stock_movements : ""
    customers ||--o{ quotes : ""
    users ||--o{ quotes : "sahip"
    quotes ||--|{ quote_versions : "versiyon"
    quote_versions ||--|{ quote_lines : "kalem"
    products ||--o{ quote_lines : "snapshot kaynağı"
    quotes ||--o| sales : "en fazla bir satış"
    quote_versions ||--o| sales : ""
    sales ||--|{ sale_lines : ""
    products ||--o{ sale_lines : ""
    sales ||--o{ stock_movements : ""
    users ||--o{ tasks : "atanan"
    leads ||--o{ tasks : ""
    customers ||--o{ tasks : ""
    users ||--o{ report_requests : "talep eden"
    users ||--o{ audit_logs : "aktör"

    teams {
        uuid id PK
        varchar name
        uuid manager_id FK "UK"
    }
    users {
        uuid id PK
        varchar email "UK lower(email)"
        varchar role FK
        uuid team_id FK
        bool is_active
    }
    roles {
        varchar code PK
    }
    permissions {
        varchar code PK
    }
    role_permissions {
        varchar role_code PK, FK
        varchar permission_code PK, FK
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        char token_hash UK
        uuid family_id
    }
    leads {
        uuid id PK
        varchar status
        varchar email_normalized
        varchar tax_number
        uuid owner_id FK
        uuid team_id FK
        uuid converted_customer_id FK
    }
    lead_status_history {
        bigint id PK
        uuid lead_id FK
        varchar to_status
    }
    lead_assignments {
        bigint id PK
        uuid lead_id FK
        uuid to_owner_id FK
    }
    customers {
        uuid id PK
        varchar type
        varchar tax_number
        uuid owner_id FK
        uuid team_id FK
        uuid source_lead_id FK "UK"
    }
    customer_contacts {
        uuid id PK
        uuid customer_id FK
    }
    interactions {
        uuid id PK
        uuid lead_id FK
        uuid customer_id FK
        timestamptz occurred_at
    }
    notes {
        uuid id PK
        uuid lead_id FK
        uuid customer_id FK
    }
    product_categories {
        uuid id PK
        varchar name
    }
    products {
        uuid id PK
        uuid category_id FK
        varchar sku UK
        varchar type
        numeric unit_price
        int stock "CHECK >= 0"
    }
    stock_movements {
        bigint id PK
        uuid product_id FK
        uuid sale_id FK
        int quantity_delta
    }
    quotes {
        uuid id PK
        varchar quote_number UK
        uuid customer_id FK
        uuid owner_id FK
        varchar status
        int current_version_no
    }
    quote_versions {
        uuid id PK
        uuid quote_id FK
        int version_no "UK (quote_id, version_no)"
        varchar status
        date valid_until
    }
    quote_lines {
        uuid id PK
        uuid quote_version_id FK
        uuid product_id FK
        numeric unit_price "snapshot"
    }
    sales {
        uuid id PK
        uuid quote_id FK "UK"
        uuid quote_version_id FK
        varchar status
    }
    sale_lines {
        uuid id PK
        uuid sale_id FK
        uuid product_id FK
    }
    tasks {
        uuid id PK
        uuid assignee_id FK
        uuid lead_id FK
        uuid customer_id FK
        uuid source_message_id UK
        varchar status
    }
    report_requests {
        uuid id PK
        uuid requested_by FK
        varchar status
    }
    audit_logs {
        bigint id PK
        uuid actor_id FK
        varchar entity_type
        varchar entity_id
    }
    system_settings {
        varchar key PK
        jsonb value
    }
    outbox {
        uuid id PK
        varchar event_type
        timestamptz published_at
    }
    processed_messages {
        varchar consumer PK
        uuid message_id PK
    }
```

## 2. CRM tabloları

Kısaltmalar: **NN** NOT NULL, **D** default. Modül sütunu tablonun sahibi olan modülü gösterir; bir modül başka modülün tablosuna yazmaz.

### 2.1 identity

**`teams`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| name | varchar(100) | NN |
| manager_id | uuid | FK → users.id, NULL |
| created_at, updated_at | timestamptz | NN |
| deleted_at, deleted_by | timestamptz, uuid | NULL, FK → users.id |

Index/kısıt: `uq_teams_name` UNIQUE (lower(name)) WHERE deleted_at IS NULL · `uq_teams_manager_id` UNIQUE (manager_id) WHERE manager_id IS NOT NULL (bir kişi tek ekibe yönetici).

**`roles`** · `code varchar(32) PK` (`admin`, `manager`, `sales_rep`), `name varchar(100) NN`, `description text`. Seed ile gelir, API'den eklenmez.

**`permissions`** · `code varchar(64) PK`, `description text NN`. Seed ile gelir ([is-kurallari §8](../analiz/is-kurallari.md#8-rol-ve-izin-matrisi)).

**`role_permissions`** · `role_code varchar(32) FK → roles.code`, `permission_code varchar(64) FK → permissions.code`, PK (role_code, permission_code).

**`users`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| email | varchar(254) | NN |
| full_name | varchar(150) | NN |
| password_hash | varchar(255) | NN (bcrypt) |
| role | varchar(32) | NN, FK → roles.code |
| team_id | uuid | FK → teams.id, NULL |
| is_active | boolean | NN, D true |
| last_login_at | timestamptz | NULL |
| created_at, updated_at | timestamptz | NN |

Index/kısıt: `uq_users_email` UNIQUE (lower(email)) · `ix_users_team_id` · `ck_users_admin_no_team` CHECK (role <> 'admin' OR team_id IS NULL). Kullanıcı silinmez (soft delete kolonu yok).

**`refresh_tokens`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | NN, FK → users.id |
| token_hash | char(64) | NN, UNIQUE (SHA-256) |
| family_id | uuid | NN (rotasyon zinciri) |
| expires_at | timestamptz | NN |
| revoked_at | timestamptz | NULL |
| replaced_by_id | uuid | FK → refresh_tokens.id, NULL |
| created_at | timestamptz | NN |

Index: `ix_refresh_tokens_user_id`, `ix_refresh_tokens_family_id`, `ix_refresh_tokens_expires_at` (temizlik).

**`system_settings`** · `key varchar(64) PK`, `value jsonb NN`, `description text`, `updated_by uuid FK → users.id NULL`, `updated_at timestamptz NN`. Seed: `discount_approval_threshold = "15.00"`.

### 2.2 leads

**`leads`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| contact_name | varchar(150) | NN |
| company_name | varchar(200) | NULL |
| email | varchar(254) | NULL |
| email_normalized | varchar(254) | NULL |
| phone | varchar(32) | NULL |
| phone_normalized | varchar(20) | NULL (E.164) |
| tax_number | varchar(11) | NULL, CHECK `^[0-9]{10,11}$` |
| source | varchar(20) | NN, CHECK IN (website, referral, phone, event, social, other) |
| status | varchar(20) | NN, D 'new', CHECK IN (new, contacted, qualified, unqualified, converted) |
| unqualified_reason | text | NULL |
| duplicate_override_reason | text | NULL |
| owner_id | uuid | FK → users.id, NULL (havuz) |
| team_id | uuid | FK → teams.id, NULL |
| converted_customer_id | uuid | FK → customers.id, NULL |
| converted_at | timestamptz | NULL |
| created_by | uuid | NN, FK → users.id |
| created_at, updated_at | timestamptz | NN |
| deleted_at, deleted_by | timestamptz, uuid | NULL |

Kısıtlar: `ck_leads_contact` CHECK (email IS NOT NULL OR phone IS NOT NULL) · `ck_leads_unqualified_reason` CHECK (status <> 'unqualified' OR unqualified_reason IS NOT NULL) · `ck_leads_converted` CHECK ((status = 'converted') = (converted_customer_id IS NOT NULL)).

Index'ler:
- `uq_leads_open_email` UNIQUE (email_normalized) WHERE status IN ('new','contacted','qualified') AND deleted_at IS NULL AND email_normalized IS NOT NULL
- `uq_leads_open_tax_number` UNIQUE (tax_number) WHERE aynı koşul AND tax_number IS NOT NULL
- `ix_leads_phone_normalized` (phone_normalized) WHERE deleted_at IS NULL
- `ix_leads_owner_status` (owner_id, status) WHERE deleted_at IS NULL
- `ix_leads_team_status` (team_id, status) WHERE deleted_at IS NULL
- `ix_leads_created_at` (created_at DESC)
- `ix_leads_search_trgm` GIN ((contact_name || ' ' || coalesce(company_name,'')) gin_trgm_ops) — `q` araması (pg_trgm)

**`lead_status_history`** · `id bigint PK`, `lead_id uuid NN FK → leads.id`, `from_status varchar(20) NULL`, `to_status varchar(20) NN`, `reason text NULL`, `changed_by uuid FK → users.id NULL` (sistem), `changed_at timestamptz NN`. Index `ix_lead_status_history_lead_id_changed_at`.

**`lead_assignments`** · `id bigint PK`, `lead_id uuid NN FK`, `from_owner_id uuid NULL FK → users.id`, `to_owner_id uuid NN FK → users.id`, `assigned_by uuid NN FK → users.id`, `transferred_task_count integer NN D 0`, `assigned_at timestamptz NN`. Index `ix_lead_assignments_lead_id_assigned_at`.

### 2.3 customers

**`customers`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| type | varchar(20) | NN, CHECK IN (individual, corporate) |
| display_name | varchar(200) | NN (bireysel: ad soyad, kurumsal: unvan) |
| first_name, last_name | varchar(100) | NULL |
| national_id | varchar(11) | NULL (TCKN, loglarda maskelenir) |
| company_name | varchar(200) | NULL |
| tax_office | varchar(100) | NULL |
| tax_number | varchar(11) | NULL, CHECK `^[0-9]{10,11}$` |
| email, email_normalized | varchar(254) | NULL |
| phone | varchar(32) | NULL |
| phone_normalized | varchar(20) | NULL |
| address | text | NULL |
| city | varchar(80) | NULL |
| owner_id | uuid | NN, FK → users.id |
| team_id | uuid | FK → teams.id, NULL |
| source_lead_id | uuid | FK → leads.id, NULL, UNIQUE |
| created_by | uuid | NN, FK → users.id |
| created_at, updated_at | timestamptz | NN |
| deleted_at, deleted_by | timestamptz, uuid | NULL |

Kısıtlar: `ck_customers_individual` CHECK (type <> 'individual' OR (first_name IS NOT NULL AND last_name IS NOT NULL)) · `ck_customers_corporate` CHECK (type <> 'corporate' OR (company_name IS NOT NULL AND tax_office IS NOT NULL AND tax_number IS NOT NULL)).

Index'ler: `uq_customers_tax_number` UNIQUE (tax_number) WHERE deleted_at IS NULL AND tax_number IS NOT NULL · `uq_customers_email` UNIQUE (email_normalized) WHERE deleted_at IS NULL AND email_normalized IS NOT NULL · `ix_customers_phone_normalized` · `ix_customers_owner_id` · `ix_customers_team_id` · `ix_customers_display_name_trgm` GIN (display_name gin_trgm_ops).

**`customer_contacts`** · `id uuid PK`, `customer_id uuid NN FK`, `full_name varchar(150) NN`, `title varchar(100)`, `email varchar(254)`, `email_normalized varchar(254)`, `phone varchar(32)`, `phone_normalized varchar(20)`, `is_primary boolean NN D false`, `created_at`, `updated_at`, `deleted_at`, `deleted_by`. Index: `ix_customer_contacts_customer_id`, `ix_customer_contacts_email_normalized`, `ix_customer_contacts_phone_normalized`, `uq_customer_contacts_primary` UNIQUE (customer_id) WHERE is_primary AND deleted_at IS NULL.

### 2.4 tasks (görev ve aktivite)

**`tasks`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| title | varchar(200) | NN |
| description | text | NULL |
| type | varchar(20) | NN, CHECK IN (call, meeting, email, other) |
| priority | varchar(10) | NN, D 'medium', CHECK IN (low, medium, high) |
| status | varchar(10) | NN, D 'open', CHECK IN (open, done, cancelled) |
| due_at | timestamptz | NN |
| assignee_id | uuid | NN, FK → users.id |
| team_id | uuid | FK → teams.id, NULL |
| lead_id | uuid | FK → leads.id, NULL |
| customer_id | uuid | FK → customers.id, NULL |
| source | varchar(20) | NN, D 'manual', CHECK IN (manual, lead_assigned) |
| source_message_id | uuid | NULL, UNIQUE |
| overdue_notified_at | timestamptz | NULL |
| completed_at, completed_by | timestamptz, uuid | NULL |
| cancelled_at, cancelled_by | timestamptz, uuid | NULL |
| created_by | uuid | FK → users.id, NULL (sistem) |
| created_at, updated_at | timestamptz | NN |

Kısıtlar: `ck_tasks_done` CHECK ((status = 'done') = (completed_at IS NOT NULL)) · `ck_tasks_cancelled` CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL)) · `ck_tasks_source` CHECK (source <> 'lead_assigned' OR (source_message_id IS NOT NULL AND lead_id IS NOT NULL)).

Index'ler: `ix_tasks_assignee_status_due` (assignee_id, status, due_at) · `ix_tasks_team_status_due` (team_id, status, due_at) · `ix_tasks_overdue_candidates` (due_at) WHERE status = 'open' AND overdue_notified_at IS NULL · `ix_tasks_open_lead` (lead_id) WHERE status = 'open' · `ix_tasks_open_customer` (customer_id) WHERE status = 'open'.

**`interactions`** (görüşmeler; değişmez, yalnızca eklenir)

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| lead_id | uuid | FK → leads.id, NULL |
| customer_id | uuid | FK → customers.id, NULL |
| type | varchar(20) | NN, CHECK IN (call, meeting, email, visit, other) |
| occurred_at | timestamptz | NN |
| subject | varchar(200) | NN |
| summary | text | NN |
| created_by | uuid | NN, FK → users.id |
| created_at | timestamptz | NN |

Kısıt: `ck_interactions_parent` CHECK (lead_id IS NOT NULL OR customer_id IS NOT NULL). Index: `ix_interactions_customer_occurred` (customer_id, occurred_at DESC) · `ix_interactions_lead_occurred` (lead_id, occurred_at DESC).

**`notes`** · `id uuid PK`, `lead_id uuid FK NULL`, `customer_id uuid FK NULL`, `body text NN`, `created_by uuid NN FK`, `created_at`, `updated_at`, `deleted_at`, `deleted_by`. Aynı `ck_notes_parent` kısıtı ve (lead_id, created_at DESC), (customer_id, created_at DESC) index'leri. Lead dönüştürülünce görüşme ve notlara `customer_id` yazılır (lead_id korunur).

### 2.5 catalog

**`product_categories`** · `id uuid PK`, `name varchar(100) NN`, `description text`, `is_active boolean NN D true`, `created_at`, `updated_at`, `deleted_at`, `deleted_by`. `uq_product_categories_name` UNIQUE (lower(name)) WHERE deleted_at IS NULL.

**`products`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| category_id | uuid | NN, FK → product_categories.id |
| sku | varchar(40) | NN, UNIQUE (silinmişler dahil) |
| name | varchar(200) | NN |
| description | text | NULL |
| type | varchar(10) | NN, CHECK IN (physical, service) |
| unit_price | numeric(14,2) | NN, CHECK ≥ 0 |
| vat_rate | numeric(5,2) | NN, CHECK BETWEEN 0 AND 100 |
| stock | integer | NULL |
| is_active | boolean | NN, D true |
| created_at, updated_at | timestamptz | NN |
| deleted_at, deleted_by | timestamptz, uuid | NULL |

Kısıtlar: `ck_products_stock_non_negative` CHECK (stock >= 0) · `ck_products_stock_by_type` CHECK ((type = 'physical' AND stock IS NOT NULL) OR (type = 'service' AND stock IS NULL)).
Index'ler: `ix_products_category_id` · `ix_products_active` (is_active) WHERE deleted_at IS NULL · `ix_products_name_trgm` GIN (name gin_trgm_ops).

**`stock_movements`** (değişmez)

| Kolon | Tip | Kısıt |
|---|---|---|
| id | bigint | PK, identity |
| product_id | uuid | NN, FK → products.id |
| movement_type | varchar(20) | NN, CHECK IN (sale, cancel_return, manual_adjustment) |
| quantity_delta | integer | NN, CHECK <> 0 |
| stock_after | integer | NN, CHECK ≥ 0 |
| sale_id | uuid | FK → sales.id, NULL |
| reason | text | NULL |
| created_by | uuid | FK → users.id, NULL |
| created_at | timestamptz | NN |

Kısıtlar: `ck_stock_movements_reason` CHECK (movement_type <> 'manual_adjustment' OR reason IS NOT NULL) · `ck_stock_movements_sale` CHECK (movement_type = 'manual_adjustment' OR sale_id IS NOT NULL). Index: `ix_stock_movements_product_created` (product_id, created_at DESC), `ix_stock_movements_sale_id`.

### 2.6 quotes

**`quotes`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| quote_number | varchar(20) | NN, UNIQUE (`TKF-2026-000123`, `quote_number_seq`) |
| customer_id | uuid | NN, FK → customers.id |
| owner_id | uuid | NN, FK → users.id |
| team_id | uuid | FK → teams.id, NULL |
| status | varchar(20) | NN, CHECK IN (draft, pending_approval, approved, rejected, expired, converted) — güncel versiyonun kopyası |
| current_version_no | integer | NN |
| created_by | uuid | NN, FK → users.id |
| created_at, updated_at | timestamptz | NN |

FK: `fk_quotes_current_version` (id, current_version_no) → quote_versions (quote_id, version_no) DEFERRABLE INITIALLY DEFERRED. Index: `ix_quotes_owner_status` (owner_id, status) · `ix_quotes_team_status` (team_id, status) · `ix_quotes_customer_id` · `ix_quotes_created_at`. Silme yok.

**`quote_versions`** (değişmez; yalnızca durum alanları ve karar alanları güncellenir)

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| quote_id | uuid | NN, FK → quotes.id |
| version_no | integer | NN, CHECK ≥ 1 |
| status | varchar(20) | NN, CHECK IN (draft, pending_approval, approved, rejected, expired, converted, superseded) |
| valid_until | date | NN |
| currency | char(3) | NN, D 'TRY', CHECK = 'TRY' |
| header_discount_rate | numeric(5,2) | NN, D 0, CHECK BETWEEN 0 AND 100 |
| subtotal, discount_total, net_total, vat_total, grand_total | numeric(14,2) | NN, CHECK ≥ 0 |
| effective_discount_rate | numeric(5,2) | NN |
| notes | text | NULL |
| approval_required | boolean | NULL (submit'te dolar) |
| discount_threshold | numeric(5,2) | NULL (submit anındaki eşik) |
| submitted_by, submitted_at | uuid, timestamptz | NULL |
| decided_by, decided_at | uuid, timestamptz | NULL (onay/ret) |
| decision_reason | text | NULL |
| created_by | uuid | NN, FK → users.id |
| created_at | timestamptz | NN |

Kısıtlar: `uq_quote_versions_quote_version` UNIQUE (quote_id, version_no) · `ck_quote_versions_rejected_reason` CHECK (status <> 'rejected' OR decision_reason IS NOT NULL). Index: `ix_quote_versions_expiry` (valid_until) WHERE status IN ('draft','pending_approval','approved').

**`quote_lines`** (değişmez)

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| quote_version_id | uuid | NN, FK → quote_versions.id |
| line_no | smallint | NN |
| product_id | uuid | NN, FK → products.id |
| sku, product_name | varchar | NN (snapshot) |
| product_type | varchar(10) | NN (snapshot) |
| category_id, category_name | uuid, varchar | NN (snapshot) |
| unit_price | numeric(14,2) | NN (snapshot) |
| vat_rate | numeric(5,2) | NN (snapshot) |
| quantity | integer | NN, CHECK > 0 |
| discount_rate | numeric(5,2) | NN, D 0, CHECK BETWEEN 0 AND 100 |
| line_subtotal, line_discount, line_net, line_vat, line_total | numeric(14,2) | NN |

`uq_quote_lines_version_line` UNIQUE (quote_version_id, line_no) · `ix_quote_lines_product_id`.

### 2.7 sales

**`sales`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| sale_number | varchar(20) | NN, UNIQUE (`STS-2026-000045`, `sale_number_seq`) |
| quote_id | uuid | NN, FK → quotes.id, **UNIQUE** |
| quote_version_id | uuid | NN, FK → quote_versions.id |
| customer_id | uuid | NN, FK → customers.id |
| owner_id | uuid | NN, FK → users.id |
| team_id | uuid | FK → teams.id, NULL |
| status | varchar(10) | NN, CHECK IN (completed, cancelled) |
| currency | char(3) | NN, D 'TRY' |
| header_discount_rate | numeric(5,2) | NN |
| subtotal, discount_total, net_total, vat_total, grand_total | numeric(14,2) | NN |
| effective_discount_rate | numeric(5,2) | NN |
| sold_at | timestamptz | NN |
| created_by | uuid | NN, FK → users.id |
| cancelled_at, cancelled_by | timestamptz, uuid | NULL |
| cancel_reason | text | NULL |
| created_at, updated_at | timestamptz | NN |

Kısıtlar: `uq_sales_quote_id` UNIQUE (quote_id) · `ck_sales_cancelled` CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL AND cancel_reason IS NOT NULL)). Index: `ix_sales_owner_sold_at` (owner_id, sold_at DESC) · `ix_sales_team_sold_at` (team_id, sold_at DESC) · `ix_sales_customer_id` · `ix_sales_status_sold_at`.

**`sale_lines`** · `quote_lines` ile aynı snapshot kolonları (`line_no`, `product_id`, `sku`, `product_name`, `product_type`, `category_id`, `category_name`, `unit_price`, `vat_rate`, `quantity`, `discount_rate`, `line_subtotal`, `line_discount`, `line_net`, `line_vat`, `line_total`) + `id uuid PK`, `sale_id uuid NN FK → sales.id`. `uq_sale_lines_sale_line` UNIQUE (sale_id, line_no) · `ix_sale_lines_product_id`.

### 2.8 reporting_requests

**`report_requests`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK (= Reporting'deki `request_id`) |
| report_type | varchar(30) | NN, CHECK IN (sales, rep_performance) |
| filters | jsonb | NN (doğrulanmış kullanıcı filtreleri) |
| scope | jsonb | NN (CRM'in eklediği kapsam: `{"type":"owner","owner_id":...}` / `{"type":"team","team_id":...}` / `{"type":"all"}`) |
| status | varchar(10) | NN, D 'queued', CHECK IN (queued, completed, failed) |
| requested_by | uuid | NN, FK → users.id |
| team_id | uuid | FK → teams.id, NULL |
| requested_at | timestamptz | NN |
| finished_at | timestamptz | NULL (completed veya failed anı) |
| row_count | integer | NULL |
| file_name | varchar(200) | NULL |
| file_size | bigint | NULL |
| error_code | varchar(50) | NULL |
| error_message | text | NULL |
| idempotency_key | varchar(64) | NULL (isteğe bağlı `Idempotency-Key` header'ı; [ADR-0014](../adr/0014-raporlama-mimarisi.md)) |
| request_hash | char(64) | NULL (anahtarla gelen gövdenin SHA-256'sı; aynı anahtar + farklı gövde 422) |
| updated_at | timestamptz | NN |

`uq_report_requests_idempotency` UNIQUE (requested_by, idempotency_key) WHERE idempotency_key IS NOT NULL.

Index: `ix_report_requests_requested_by` (requested_by, requested_at DESC) · `ix_report_requests_team` (team_id, requested_at DESC).

### 2.9 audit

**`audit_logs`** (yalnızca eklenir; `crm_app` kullanıcısının `UPDATE`/`DELETE` yetkisi yok)

| Kolon | Tip | Kısıt |
|---|---|---|
| id | bigint | PK, identity |
| actor_type | varchar(10) | NN, CHECK IN (user, system) |
| actor_id | uuid | FK → users.id, NULL (sistem) |
| actor_role | varchar(32) | NULL |
| action | varchar(64) | NN (ör. `lead.assigned`, `quote.approved`, `sale.cancelled`) |
| entity_type | varchar(40) | NN |
| entity_id | varchar(64) | NN (uuid veya ayar anahtarı) |
| team_id | uuid | NULL (yönetici kapsamı için varlığın ekip snapshot'ı) |
| before | jsonb | NULL |
| after | jsonb | NULL |
| correlation_id | varchar(64) | NULL |
| created_at | timestamptz | NN |

Index: `ix_audit_logs_entity` (entity_type, entity_id, created_at DESC) · `ix_audit_logs_actor` (actor_id, created_at DESC) · `ix_audit_logs_team` (team_id, created_at DESC) · `ix_audit_logs_created_at` (created_at DESC).

### 2.10 Platform tabloları (messaging)

**`outbox`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK (= `message_id`) |
| event_type | varchar(64) | NN (`LeadAssigned`) |
| event_version | smallint | NN, D 1 |
| routing_key | varchar(64) | NN (`lead.assigned`) |
| aggregate_type | varchar(40) | NN |
| aggregate_id | varchar(64) | NN |
| payload | jsonb | NN |
| correlation_id | varchar(64) | NULL |
| occurred_at | timestamptz | NN |
| created_at | timestamptz | NN |
| published_at | timestamptz | NULL |
| attempts | integer | NN, D 0 |
| next_attempt_at | timestamptz | NN, D now() |
| last_error | text | NULL |

Index: `ix_outbox_pending` (next_attempt_at, created_at) WHERE published_at IS NULL · `ix_outbox_published_at` (published_at) WHERE published_at IS NOT NULL (7 gün temizliği).

**`processed_messages`** · `consumer varchar(64)`, `message_id uuid`, `event_type varchar(64) NN`, `processed_at timestamptz NN`; PK (consumer, message_id); `ix_processed_messages_processed_at`. Saklama 30 gün.

**Sequence'ler:** `quote_number_seq`, `sale_number_seq`.

## 3. Yardımcı servis veritabanları

Her servis kendi veritabanına kendi kullanıcısıyla bağlanır ve `processed_messages` tablosunu (yukarıdaki yapıyla) içerir.

### 3.1 Notification (`notification` veritabanı)

```mermaid
erDiagram
    notifications ||--o{ email_deliveries : "e-posta"
    notifications {
        uuid id PK
        uuid recipient_user_id
        varchar type
        uuid source_message_id "UK (source_message_id, recipient_user_id)"
        timestamptz read_at
    }
    email_deliveries {
        uuid id PK
        uuid notification_id FK
        uuid source_message_id "UK (source_message_id, recipient_email)"
        varchar status
    }
    processed_messages {
        varchar consumer PK
        uuid message_id PK
    }
```

**`notifications`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| recipient_user_id | uuid | NN (CRM kullanıcı id'si; FK yok, farklı DB) |
| type | varchar(40) | NN, CHECK IN (lead_assigned, quote_approval_requested, quote_decided, sale_completed, sale_cancelled, report_completed, report_failed, task_overdue) |
| title | varchar(200) | NN |
| body | text | NN |
| entity_type | varchar(40) | NN (lead, quote, sale, task, report) |
| entity_id | uuid | NN |
| data | jsonb | NULL (arayüz için ek alanlar) |
| source_message_id | uuid | NN |
| correlation_id | varchar(64) | NULL |
| read_at | timestamptz | NULL |
| created_at | timestamptz | NN |

`uq_notifications_message_recipient` UNIQUE (source_message_id, recipient_user_id) · `ix_notifications_recipient_created` (recipient_user_id, created_at DESC) · `ix_notifications_unread` (recipient_user_id) WHERE read_at IS NULL.

**`email_deliveries`** (servis içi e-posta outbox'ı)

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| notification_id | uuid | FK → notifications.id, NULL |
| source_message_id | uuid | NN |
| recipient_user_id | uuid | NN |
| recipient_email | varchar(254) | NN |
| subject | varchar(200) | NN |
| body_text, body_html | text | NN |
| status | varchar(10) | NN, D 'pending', CHECK IN (pending, sent, failed) |
| attempts | smallint | NN, D 0 |
| next_attempt_at | timestamptz | NN |
| last_error | text | NULL |
| sent_at | timestamptz | NULL |
| created_at | timestamptz | NN |

`uq_email_deliveries_message_recipient` UNIQUE (source_message_id, recipient_email) · `ix_email_deliveries_pending` (next_attempt_at) WHERE status = 'pending'.

### 3.2 PDF (`pdf` veritabanı)

**`documents`** (satır varsa dosya hazırdır)

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| document_type | varchar(10) | NN, CHECK IN (quote, sale) |
| entity_id | uuid | NN (quote_id veya sale_id) |
| version_no | integer | NN (teklif versiyonu; satış için 1) |
| variant | varchar(10) | NN, CHECK IN (draft, final). Teklifte `draft` = "TASLAK – ONAYLANMAMIŞTIR" filigranlı, `final` = onaylı versiyonun resmi belgesi; satış belgesi her zaman `final` |
| document_number | varchar(20) | NN (quote_number / sale_number) |
| file_path | varchar(300) | NN (volume içi göreli yol, deterministik: `quote/{entity_id}/v{n}-{variant}.pdf`) |
| file_size | bigint | NN |
| sha256 | char(64) | NN |
| owner_id | uuid | NN (yetki snapshot'ı) |
| team_id | uuid | NULL (yetki snapshot'ı) |
| source_message_id | uuid | NN |
| correlation_id | varchar(64) | NULL |
| generated_at | timestamptz | NN |

`uq_documents_type_entity_version_variant` UNIQUE (document_type, entity_id, version_no, variant).

### 3.3 Reporting (`reporting` veritabanı)

```mermaid
erDiagram
    sales_facts ||--|{ sale_line_facts : ""
    quote_facts |o--o| sales_facts : "dönüşüm"
    sales_facts {
        uuid sale_id PK
        uuid owner_id
        uuid team_id
        varchar status
        timestamptz sold_at
    }
    sale_line_facts {
        uuid sale_id PK, FK
        smallint line_no PK
        uuid product_id
        uuid category_id
    }
    quote_facts {
        uuid quote_id PK
        uuid owner_id
        timestamptz created_at
        timestamptz converted_at
    }
    report_jobs {
        uuid id PK
        uuid request_id UK
        varchar status
    }
    outbox {
        uuid id PK
        timestamptz published_at
    }
    processed_messages {
        varchar consumer PK
        uuid message_id PK
    }
```

**`sales_facts`** (`SaleCompleted`/`SaleCancelled` projeksiyonu)

| Kolon | Tip | Kısıt |
|---|---|---|
| sale_id | uuid | PK |
| sale_number | varchar(20) | NN |
| quote_id | uuid | NN |
| owner_id, owner_name | uuid, varchar(150) | NN |
| team_id, team_name | uuid, varchar(100) | NULL |
| customer_id, customer_name | uuid, varchar(200) | NN |
| status | varchar(10) | NN, CHECK IN (completed, cancelled) |
| sold_at | timestamptz | NN |
| cancelled_at | timestamptz | NULL |
| subtotal, discount_total, net_total, vat_total, grand_total | numeric(14,2) | NN |
| effective_discount_rate | numeric(5,2) | NN |
| updated_at | timestamptz | NN |

Index: `ix_sales_facts_sold_at`, `ix_sales_facts_owner_sold_at`, `ix_sales_facts_team_sold_at`, `ix_sales_facts_customer_id`. `SaleCancelled`, `SaleCompleted`'tan önce gelirse kısmi satır `status=cancelled` ile açılır; sonra gelen `SaleCompleted` `cancelled` durumunu ezmez (durum monoton).

**`sale_line_facts`** · PK (sale_id, line_no), `product_id`, `sku`, `product_name`, `category_id`, `category_name`, `quantity`, `line_net`, `line_total`. Index `ix_sale_line_facts_product_id`, `ix_sale_line_facts_category_id`.

**`quote_facts`** (dönüşüm oranı için)

| Kolon | Tip | Kısıt |
|---|---|---|
| quote_id | uuid | PK |
| quote_number | varchar(20) | NULL (satış event'i önce gelirse) |
| owner_id, owner_name | uuid, varchar(150) | NN |
| team_id, team_name | uuid, varchar(100) | NULL |
| customer_id | uuid | NN |
| created_at | timestamptz | NULL (teklifin oluşturulma anı; `QuoteCreated`'dan) |
| latest_version_no | integer | NULL |
| latest_effective_discount_rate | numeric(5,2) | NULL |
| latest_net_total | numeric(14,2) | NULL |
| converted_at | timestamptz | NULL |
| sale_id | uuid | NULL |
| sale_cancelled_at | timestamptz | NULL |
| updated_at | timestamptz | NN |

Index: `ix_quote_facts_owner_created` (owner_id, created_at), `ix_quote_facts_team_created` (team_id, created_at). Tüm yazımlar `INSERT ... ON CONFLICT DO UPDATE` ve monoton kurallarla (ör. `latest_version_no = GREATEST(...)`) yapılır; event sırası önemsizdir.

**`report_jobs`**

| Kolon | Tip | Kısıt |
|---|---|---|
| id | uuid | PK |
| request_id | uuid | NN, UNIQUE (CRM `report_requests.id`) |
| report_type | varchar(30) | NN |
| filters, scope | jsonb | NN |
| status | varchar(10) | NN, CHECK IN (queued, running, completed, failed) |
| attempts | smallint | NN, D 0 |
| requested_by | uuid | NN (yetki snapshot'ı = owner) |
| requested_by_name, requested_by_email | varchar | NN (bildirim için) |
| team_id | uuid | NULL (yetki snapshot'ı) |
| file_path, file_name | varchar(300), varchar(200) | NULL |
| file_size | bigint | NULL |
| row_count | integer | NULL |
| error_code, error_message | varchar(50), text | NULL |
| correlation_id | varchar(64) | NULL |
| created_at, started_at, finished_at, heartbeat_at | timestamptz | created_at NN |

Index: `ix_report_jobs_runnable` (status, created_at) WHERE status IN ('queued','running').

**`outbox`** · CRM `outbox` ile aynı yapı (Reporting `ReportCompleted`/`ReportFailed` yayınlar).

## 4. DB kullanıcıları ve yetkiler

| Kullanıcı | Veritabanı | Yetki |
|---|---|---|
| `crm_migrator` | crm | Şema sahibi; yalnızca Alembic migration adımı kullanır |
| `crm_app` | crm | İş tablolarında `SELECT, INSERT, UPDATE`; `audit_logs`, `stock_movements`, `interactions`, `lead_status_history`, `lead_assignments` için yalnızca `SELECT, INSERT`; `DELETE` yalnızca `outbox`, `processed_messages`, `refresh_tokens`, `role_permissions` (ilişki tablosu; değişiklik audit'e yazılır); `roles` ve `permissions` salt okunur |
| `notification_migrator`, `pdf_migrator`, `reporting_migrator` | kendi veritabanı | Şema sahibi; yalnızca ilgili `*-migrate` adımı |
| `notification_app` | notification | Kendi tabloları; `crm`'e `CONNECT` yok |
| `pdf_app` | pdf | Kendi tabloları; `crm`'e `CONNECT` yok |
| `reporting_app` | reporting | Kendi tabloları; `crm`'e `CONNECT` yok |

Tüm veritabanlarında `REVOKE CONNECT ... FROM PUBLIC`; her `*_app` kullanıcısına yalnızca kendi veritabanında `CONNECT` verilir. Yetkiler PostgreSQL init script'i ve migration'larla kod olarak tutulur.
