# İş Kuralları

> Bu doküman domain katmanında uygulanacak kuralların tek kaynağıdır. Kuralların gerekçeleri ADR'lerde, tablo karşılıkları [er.md](../mimari/er.md)'de, hata kodları [rest.md](../api/rest.md#15-hata-formatı-ve-hata-kodları)'de.
>
> Roller: `admin`, `manager` (ekip yöneticisi), `sales_rep` (satış temsilcisi). "Kapsam içinde" = kayıt kullanıcının görünürlük kapsamında ([§9](#9-kayıt-görünürlüğü)).

## 1. Lead durum makinesi

Gereksinim: FR-07, BR-06 · Karar: [ADR-0006](../adr/0006-lead-durum-makinesi-ve-mukerrer-kontrol.md)

```mermaid
stateDiagram-v2
    [*] --> new : oluşturma
    new --> contacted : iletişim kuruldu
    contacted --> qualified : nitelikli
    new --> unqualified : gerekçe zorunlu
    contacted --> unqualified : gerekçe zorunlu
    qualified --> unqualified : gerekçe zorunlu
    unqualified --> contacted : yeniden açma (manager/admin)
    qualified --> converted : müşteriye dönüştürme
    converted --> [*]
```

| Kimden | Kime | Kim yapabilir | Koşul / yan etki |
|---|---|---|---|
| – | `new` | sales_rep, manager, admin | Mükerrer kontrolü geçmeli ([§3](#3-mükerrer-lead-kuralı)). Temsilci oluşturursa sahip kendisidir. |
| `new` | `contacted` | Kapsam içinde `leads.update` sahibi | Lead'in sahibi olmalı (havuzdaki lead önce atanır). |
| `contacted` | `qualified` | Kapsam içinde `leads.update` sahibi | – |
| `new`, `contacted`, `qualified` | `unqualified` | Kapsam içinde `leads.update` sahibi | `reason` zorunlu → `leads.unqualified_reason`. |
| `unqualified` | `contacted` | manager, admin (`leads.reopen`) | Mükerrer kontrolü tekrar çalışır (açık başka lead aynı e-posta/vergi no'ya sahipse 409). |
| `qualified` | `converted` | Kapsam içinde `leads.convert` sahibi | Yalnızca `POST /leads/{id}/convert` ile; sahip atanmış olmalı. Tek transaction'da müşteri oluşur/bağlanır, lead'in görüşme, not ve açık görevleri müşteriye bağlanır. |
| `converted` | – | – | Son durum; lead salt okunur hale gelir, silinemez. |

Diğer kurallar:
- Açık durumlar: `new`, `contacted`, `qualified`. Atama yalnızca açık lead'lerde yapılır.
- Her geçiş `lead_status_history`'ye (from, to, reason, changed_by) ve audit'e yazılır.
- İzinsiz geçiş → 409 `invalid_state_transition`; rol izni yoksa → 403 `permission_denied`.

## 2. Teklif durum makinesi

Gereksinim: FR-17…FR-21, BR-07, BR-10, BR-11, BR-13, BR-14 · Karar: [ADR-0007](../adr/0007-teklif-versiyonlama-ve-snapshot.md), [ADR-0008](../adr/0008-indirim-esigi-ve-onay.md)

Teklif (`quotes`) bir veya daha fazla **değişmez versiyondan** (`quote_versions`) oluşur. Durum makinesi **güncel versiyon** üzerinde işler; `quotes.status` güncel versiyonun durumunun kopyasıdır (liste/filtre için, aynı transaction'da güncellenir). Önceki versiyonlar `superseded` durumuna geçer ve bir daha değişmez.

```mermaid
stateDiagram-v2
    [*] --> draft : oluşturma veya revizyon
    draft --> approved : submit, indirim <= eşik (otomatik)
    draft --> pending_approval : submit, indirim > eşik
    pending_approval --> approved : onay (ekip yöneticisi/admin)
    pending_approval --> rejected : ret (gerekçe zorunlu)
    approved --> converted : satış
    draft --> expired : valid_until geçti
    pending_approval --> expired : valid_until geçti
    approved --> expired : valid_until geçti
    draft --> superseded : revizyon
    approved --> superseded : revizyon
    rejected --> superseded : revizyon
    converted --> [*]
    expired --> [*]
    superseded --> [*]
```

| Kimden | Kime | Kim yapabilir | Koşul / yan etki |
|---|---|---|---|
| – | `draft` (v1) | Kapsam içinde `quotes.create` | Müşteri kapsam içinde; ≥1 kalem; ürünler aktif; `valid_until ≥ bugün` (İstanbul). `QuoteCreated`. |
| `draft` | `approved` | Kapsam içinde `quotes.submit` | Efektif indirim ≤ eşik. `approval_required=false`, eşik snapshot'ı `discount_threshold`'a yazılır. `QuoteDecided` (`approved`, `auto_approved=true`): resmi PDF üretilir, bildirim gitmez. |
| `draft` | `pending_approval` | Kapsam içinde `quotes.submit` | Efektif indirim > eşik. `QuoteApprovalRequested` (alıcılar: onaylayabilecek kişiler). |
| `pending_approval` | `approved` | Teklif sahibinin ekip yöneticisi veya admin (`quotes.approve`) | Kendi teklifini kimse onaylayamaz (403 `self_approval_forbidden`). Süre dolmamış olmalı. `QuoteDecided` (`approved`): teklif sahibine bildirim + e-posta, resmi PDF üretilir. |
| `pending_approval` | `rejected` | Aynı onaylayıcılar | `reason` zorunlu → `decision_reason`. `QuoteDecided` (`rejected`): teklif sahibine gerekçeli bildirim + e-posta. |
| `approved` | `converted` | Kapsam içinde `sales.create` | Yalnızca satış use case'i içinde ([§5](#5-satış-kuralları)). |
| `draft`, `pending_approval`, `approved` | `expired` | Sistem (scheduler) veya satış/submit/onay anındaki kontrol | `valid_until` gün sonu (Europe/Istanbul) geçti. |
| `draft`, `approved`, `rejected` | `superseded` + yeni `draft` | Kapsam içinde `quotes.update` | `POST /quotes/{id}/revisions` tam içerikle yeni versiyon açar; `version_no + 1`; onay süreci sıfırlanır. `QuoteRevised`. |
| `pending_approval` | revizyon | – | 409: önce onay/ret sonuçlanmalı. |
| `converted`, `expired` | revizyon | – | 409 `invalid_state_transition`. Süresi dolan teklif için yeni teklif açılır. |

Diğer kurallar:
- Versiyonlar **yerinde düzenlenmez**; taslağı değiştirmek de revizyondur. Böylece her versiyonun PDF'i içeriğiyle birebir eşleşir.
- **Taslak ve resmi PDF** ([ADR-0028](../adr/0028-taslak-ve-resmi-teklif-pdf.md)): `QuoteCreated`/`QuoteRevised` ile üretilen PDF her sayfada "TASLAK – ONAYLANMAMIŞTIR" filigranı taşır. Filigransız **resmi** PDF yalnızca versiyon `approved` olduğunda (`QuoteDecided`, `approved`) üretilir. İndirme ucu resmi belge varsa onu, yoksa filigranlı taslağı verir. Böylece onay bekleyen veya reddedilen bir indirim müşteriye resmi belge olarak gönderilemez.
- Teklifler silinmez (silme endpoint'i yoktur).
- Satış iptal edilse de teklif `converted` kalır; aynı tekliften yeni satış açılamaz ([§6](#6-satış-iptali)).
- `pending_approval` ve `approved` durumundaki teklifte içerik değişikliği istenirse → 409 `resource_not_editable` (yalnızca revizyon).

## 3. Mükerrer lead kuralı

Gereksinim: FR-08 · Karar: [ADR-0006](../adr/0006-lead-durum-makinesi-ve-mukerrer-kontrol.md)

Normalizasyon: e-posta `trim + lower`; telefon E.164 (varsayılan bölge TR, ör. `0532 111 22 33` → `+905321112233`); vergi no yalnızca rakam.

| Eşleşen alan | Karşılaştırılan kayıtlar | Sonuç | Devam edilebilir mi? |
|---|---|---|---|
| E-posta (normalize) | Açık lead'ler (`new`, `contacted`, `qualified`), müşteriler (`customers.email_normalized`, `customer_contacts.email_normalized`) | 409 `duplicate_lead` (engel) | Hayır |
| Vergi no | Açık lead'ler, müşteriler | 409 `duplicate_lead` (engel) | Hayır |
| Telefon (normalize) | Açık lead'ler, müşteriler, müşteri iletişim kişileri | 409 `possible_duplicate` (uyarı) | Yalnızca manager/admin (`leads.override_duplicate`), `duplicate_override_reason` ile; gerekçe lead'e ve audit'e yazılır |

- Silinmiş (soft delete) ve `unqualified`/`converted` lead'ler kontrol dışıdır (converted lead'in müşterisi zaten kontrol edilir).
- Kontrol lead oluşturma, lead e-posta/telefon/vergi no güncelleme ve `unqualified → contacted` geri açmada çalışır. Doğrudan müşteri oluşturmada da müşteri ↔ açık lead/müşteri için aynı e-posta/vergi no kuralı uygulanır.
- Yarış koşulu: açık lead'ler için e-posta ve vergi no **partial unique index** ile DB seviyesinde de korunur (IntegrityError → 409).
- Yanıtta eşleşen kayıt kullanıcının kapsamındaysa `id` ve görünen adı döner; değilse yalnızca `match_field` döner (varlık bilgisi sızdırılmaz, sahibi gösterilmez).
- `POST /leads/duplicate-check` aynı kontrolü kayıt oluşturmadan çalıştırır (form doldururken uyarı için).

## 4. Teklif tutarı, indirim ve onay kuralı

Gereksinim: FR-18, FR-20, BR-08, BR-09, BR-12 · Karar: [ADR-0008](../adr/0008-indirim-esigi-ve-onay.md), [ADR-0021](../adr/0021-zaman-ve-para.md)

**Hesaplama** (Python `Decimal`, her adımda 2 haneye `ROUND_HALF_UP`; para birimi TRY; miktar pozitif tam sayı):

| Alan | Formül |
|---|---|
| `line_subtotal` | `quantity × unit_price` |
| `line_discount` | `line_subtotal × (1 − (1 − discount_rate/100) × (1 − header_discount_rate/100))` |
| `line_net` | `line_subtotal − line_discount` |
| `line_vat` | `line_net × vat_rate/100` |
| `line_total` | `line_net + line_vat` |
| `subtotal`, `discount_total`, `net_total`, `vat_total`, `grand_total` | Kalemlerin toplamı |
| `effective_discount_rate` | `discount_total / subtotal × 100` (subtotal 0 ise 0) |

- Kalem indirimi (`quote_lines.discount_rate`) ve genel indirim (`quote_versions.header_discount_rate`) 0–100 arasıdır; genel indirim her kaleme çarpımsal uygulanır, böylece KDV kalem bazında doğru kalır.
- Kalemler ürünün o anki **adı, SKU'su, türü, kategorisi, birim fiyatı ve KDV oranını** snapshot olarak saklar. Ürün fiyatı sonradan değişirse mevcut versiyonlar etkilenmez; revizyonda kalemler ürünün **güncel** fiyatıyla yeniden snapshot'lanır.
- **Onay eşiği:** tek eşik, efektif indirim yüzdesine uygulanır; `system_settings.discount_approval_threshold` (varsayılan `15.00`). `effective_discount_rate > eşik` ise onay gerekir; eşitse gerekmez. Submit anındaki eşik versiyona yazılır (sonradan eşik değişse de karar izlenebilir).
- **Onaylayıcılar:** teklif sahibinin ekip yöneticisi ve admin'ler. Sahibin kendisi onaylayamaz; sahip yöneticinin kendisiyse yalnızca admin onaylar. Ret gerekçesi zorunludur.
- **Örnek:** 2 × Konveksiyonel fırın 10 tepsi (150.000,00 TRY, KDV %20) kalem indirimi %10 + 1 × Kurulum hizmeti (12.000,00 TRY, KDV %20) kalem indirimi %0; genel indirim %5. Fırın satırı: subtotal 300.000,00, indirim 300.000 × (1 − 0,90 × 0,95) = 43.500,00. Kurulum: 12.000 × 0,05 = 600,00. Toplam indirim 44.100,00 / 312.000,00 = **%14,13 ≤ %15 → otomatik onay**.

## 5. Satış kuralları

Gereksinim: FR-23, FR-24, BR-13…BR-16, BR-18 · Karar: [ADR-0009](../adr/0009-es-zamanli-satis-ve-stok.md)

Satış yalnızca teklifin **güncel versiyonu** `approved` ve süresi geçmemişse oluşturulur. Adımlar tek transaction'dadır:

1. Teklif kapsamlı ve kilitsiz okunur (kapsam dışı → 404). Ardından (opsiyonel) Redis `lock:sale:quote:{quote_id}` alınmaya çalışılır; alınamazsa 409 `sale_in_progress`; Redis erişilemezse adım atlanır (fail-open).
2. `quotes` satırı `SELECT ... FOR UPDATE` ile kilitlenir; güncel versiyon okunur. İstekte `version_no` verildiyse güncel versiyonla eşleşmeli (aksi 409 `quote_version_mismatch`).
3. Durum kontrolü: `converted` → 409 `quote_already_converted`; `approved` değil → 409 `quote_not_approved`; `valid_until` gün sonu geçmiş → versiyon `expired` yapılır, transaction bu değişiklikle commit edilir ve 409 `quote_expired` döner.
4. Fiziksel ürün kalemleri ürün bazında toplanır; ürün satırları **id sırasıyla** `SELECT ... FOR UPDATE` ile kilitlenir (deadlock önleme).
5. Her ürün için `stock ≥ istenen miktar` kontrol edilir; biri bile yetersizse hiçbir değişiklik yapılmadan 409 `insufficient_stock` (eksik ürünler ve mevcut stok ile).
6. Stok düşülür, her ürün için `stock_movements (sale, -miktar, stock_after)` yazılır.
7. `sales` ve `sale_lines` teklif versiyonundaki snapshot değerlerle oluşturulur (`owner_id`, `team_id` teklifinkidir). Versiyon ve teklif `converted` olur.
8. Audit + `SaleCompleted` outbox kaydı aynı transaction'da. Commit.

Savunma katmanları: `CHECK (stock >= 0)` (stok asla negatif olamaz), `sales.quote_id UNIQUE` (IntegrityError → 409 `quote_already_converted`). Pasif ürün yeni teklif ve revizyona eklenemez, ancak daha önce onaylanmış teklifteki pasif ürün stok varsa satılabilir. Hizmet ürünleri için stok kontrolü yapılmaz.

## 6. Satış iptali

Gereksinim: FR-25, BR-17 · Karar: [ADR-0010](../adr/0010-satis-iptali.md)

| Kural | Ayrıntı |
|---|---|
| Kapsam | Yalnızca **tam iptal**; kısmi iptal/iade yok. |
| Kim | `sold_at`'ten itibaren 30 gün (720 saat) içinde kapsam içinde `sales.cancel` sahibi (temsilci kendi satışı). 30 günden sonra yalnızca `sales.cancel_late` (manager kendi ekibi, admin). Temsilci süre dışında → 403 `cancel_window_expired`. |
| Gerekçe | `reason` zorunlu → `sales.cancel_reason`. |
| Durum | `completed → cancelled`; `cancelled` satış tekrar iptal edilemez (409 `invalid_state_transition`). |
| Stok | Satış satırı `FOR UPDATE`; fiziksel ürünler id sırasıyla kilitlenir; stok artırılır; `stock_movements (cancel_return, +miktar)`. |
| Teklif | `converted` kalır; aynı tekliften ikinci satış açılmaz. Müşteri yeniden almak isterse yeni teklif açılır. |
| Event | `SaleCancelled` (Reporting ciro ve dönüşümden düşer; Notification sahip ve yöneticiye bildirir). Audit kaydı. |

## 7. Görev kuralları

Gereksinim: FR-26…FR-28, BR-03…BR-05 · Karar: [ADR-0022](../adr/0022-gorev-kurallari.md)

| Konu | Kural |
|---|---|
| Alanlar | `type`: call, meeting, email, other · `priority`: low, medium, high · `status`: open, done, cancelled · `due_at` · `assignee_id` · ilişkili `lead_id` veya `customer_id` (opsiyonel). |
| Atama yetkisi | sales_rep yalnızca kendine görev açar; manager ekibindeki kullanıcılara; admin herkese (`tasks.assign`). İlişkili kayıt varsa atanan kişi o kaydın sahibi veya o ekibin yöneticisi olmalı (aksi 422 `invalid_assignee`). |
| Durum geçişleri | `open → done` (atanan kişi veya kapsam içi yönetici/admin), `open → cancelled` (oluşturan, yönetici, admin). `done`/`cancelled` son durumdur. Görevler silinmez. |
| Otomatik arama görevi | `LeadAssigned` işlendiğinde crm-consumer atanan temsilciye `type=call`, `priority=high`, başlık "İlk arama: {firma veya kişi}", `source=lead_assigned`, `source_message_id=message_id` görevi açar. `due_at` = atanma anından sonraki ilk iş gününün 18:00'i (Europe/Istanbul; Pazartesi–Cuma, resmi tatiller hariç tutulmaz). |
| Tekrar/eski event | Lead'in sahibi artık event'teki temsilci değilse görev açılmaz. Lead'de bu temsilciye ait açık bir `source=lead_assigned` görevi zaten varsa (ör. devirle gelmiş) yeni görev açılmaz. `source_message_id UNIQUE` mükerrer görevi DB seviyesinde engeller. |
| Devir | Lead veya müşteri yeniden atandığında, kayda bağlı **açık** görevler aynı transaction'da yeni temsilciye (ve yeni `team_id`'ye) aktarılır. Aktarılan her görevde `overdue_notified_at` sıfırlanır; gecikmiş bir görev varsa yeni sahip en geç bir scheduler turunda (5 dk) `TaskOverdue` bildirimi alır. `source=lead_assigned` görevin `due_at`'i yeni atanma anına göre yeniden hesaplanır (sonraki ilk iş günü 18:00), çünkü yeni temsilcinin ilk aramayı yapmak için kendi süresi olmalıdır; manuel görevlerin `due_at`'i korunur. `done`/`cancelled` görevler eski sahibinde kalır. Lead dönüştürüldüğünde açık görevlere `customer_id` de yazılır. |
| Gecikme | `status=open AND due_at < now()` görev gecikmiştir (`overdue=true` filtresi). Scheduler her 5 dakikada bu görevlerden `overdue_notified_at IS NULL` olanları işaretler ve görev başına **bir kez** `TaskOverdue` yazar. |
| Son tarih değişimi | `due_at` ileri alınırsa `overdue_notified_at` sıfırlanır (yeni gecikmede tekrar hatırlatılır). |

## 8. Rol ve izin matrisi

Gereksinim: FR-01…FR-04, NFR-24 · Karar: [ADR-0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md)

Roller sabittir (görünürlük semantiği role bağlı). Rollerin **izin setleri** admin tarafından düzenlenebilir; aşağıdaki tablo seed edilen varsayılandır. `admin` rolünden `roles.manage` kaldırılamaz (kilitlenme önlemi).

| İzin kodu | Açıklama | admin | manager | sales_rep |
|---|---|:-:|:-:|:-:|
| `users.manage` | Kullanıcı oluşturma/güncelleme/pasife alma | ✓ | – | – |
| `users.read` | Kullanıcı listesi (manager: kendi ekibi) | ✓ | ✓ | – |
| `teams.manage` | Ekip ve yönetici yönetimi | ✓ | – | – |
| `roles.manage` | Rol izinlerini düzenleme | ✓ | – | – |
| `settings.manage` | Sistem ayarları (indirim eşiği) | ✓ | – | – |
| `audit.read` | Denetim kayıtları (manager: ekibi) | ✓ | ✓ | – |
| `leads.read`, `leads.create`, `leads.update`, `leads.convert` | Lead işlemleri | ✓ | ✓ | ✓ |
| `leads.assign` | Lead atama/yeniden atama | ✓ | ✓ | – |
| `leads.reopen` | `unqualified → contacted` | ✓ | ✓ | – |
| `leads.override_duplicate` | Telefon eşleşmesinde gerekçeyle devam | ✓ | ✓ | – |
| `leads.delete` | Lead soft delete | ✓ | ✓ | – |
| `customers.read`, `customers.create`, `customers.update` | Müşteri ve iletişim kişileri | ✓ | ✓ | ✓ |
| `customers.assign` | Müşteri yeniden atama | ✓ | ✓ | – |
| `customers.delete` | Müşteri soft delete | ✓ | ✓ | – |
| `activities.write` | Görüşme ve not ekleme | ✓ | ✓ | ✓ |
| `catalog.read` | Kategori/ürün görüntüleme | ✓ | ✓ | ✓ |
| `catalog.manage` | Kategori/ürün/fiyat/aktiflik | ✓ | – | – |
| `stock.adjust` | Manuel stok düzeltme | ✓ | ✓ | – |
| `quotes.read`, `quotes.create`, `quotes.update`, `quotes.submit` | Teklif işlemleri | ✓ | ✓ | ✓ |
| `quotes.approve` | Teklif onay/ret | ✓ | ✓ | – |
| `sales.read`, `sales.create`, `sales.cancel` | Satış ve 30 gün içi iptal | ✓ | ✓ | ✓ |
| `sales.cancel_late` | 30 gün sonrası iptal | ✓ | ✓ | – |
| `tasks.read`, `tasks.create`, `tasks.update` | Görev işlemleri | ✓ | ✓ | ✓ |
| `tasks.assign` | Başkasına görev atama | ✓ | ✓ | – |
| `reports.request` | Rapor talebi ve kendi/kapsam taleplerini görme | ✓ | ✓ | ✓ |

İzin kontrolü iki aşamalıdır: (1) endpoint'in gerektirdiği izin rolde yoksa **403 `permission_denied`**; (2) kayıt kapsam dışındaysa **404 `resource_not_found`**. Bazı kurallar izinden bağımsız domain kuralıdır (ör. kendi teklifini onaylayamama, 30 gün kuralı) ve kendi hata kodlarıyla 403 döner.

## 9. Kayıt görünürlüğü

Gereksinim: BR-01, BR-02, AC-02 · Karar: [ADR-0005](../adr/0005-yetki-modeli-ve-kayit-gorunurlugu.md)

Her istek bir `Actor(user_id, role, team_id, permissions)` taşır. Repository'ler kapsamlı sorgularda `AccessScope` almak **zorundadır**; filtre merkezi olarak eklenir.

| Kayıt | Sahiplik kolonu | sales_rep | manager | admin |
|---|---|---|---|---|
| Lead | `owner_id`, `team_id` | `owner_id = me` | `team_id = my_team` (havuzdaki ekip lead'leri dahil) | Tümü |
| Müşteri | `owner_id`, `team_id` | `owner_id = me` | `team_id = my_team` | Tümü |
| Teklif | `owner_id`, `team_id` | `owner_id = me` | `team_id = my_team` | Tümü |
| Satış | `owner_id`, `team_id` | `owner_id = me` | `team_id = my_team` | Tümü |
| Görev | `assignee_id`, `team_id` | `assignee_id = me` | `team_id = my_team` | Tümü |
| Rapor talebi | `requested_by`, `team_id` | `requested_by = me` | `team_id = my_team` | Tümü |
| Audit kaydı | `team_id` (snapshot) | – | `team_id = my_team` | Tümü |
| Alt kayıtlar (iletişim kişisi, görüşme, not, teklif versiyonu, satış kalemi) | Üst kayıt | Üst kayda erişim varsa | Üst kayda erişim varsa | Tümü |
| Ürün, kategori, stok hareketi | – | Tümü (okuma) | Tümü | Tümü |
| PDF belgesi, rapor dosyası (yardımcı servisler) | Belgedeki `owner_id`/`team_id` snapshot'ı | Aynı kural | Aynı kural | Tümü |
| Bildirim | `recipient_user_id` | Yalnızca kendi | Yalnızca kendi | Yalnızca kendi |

- Kapsam dışı kayıt **yok sayılır**: listede görünmez, detay/güncelleme/alt kaynak istekleri **404** döner.
- Sahiplik değişikliği: kayıt yeniden atandığında `owner_id` ve `team_id` birlikte güncellenir. Kullanıcının ekibi değişirse, sahip olduğu **açık** kayıtların (açık lead, müşteri, `draft`/`pending_approval`/`approved` teklif, açık görev) `team_id`'si aynı transaction'da yeni ekibe taşınır; satışlar ve kapanmış teklifler satış/kapanış anındaki ekipte kalır (EK-12).
- Müşteri yeniden atandığında yalnızca açık görevler aktarılır; mevcut teklif ve satışlar eski sahibinde kalır (onay paketi §6, karar 3).

## 10. Silme ve denetim kuralları

Gereksinim: BR-19, BR-20, FR-34 · Karar: [ADR-0018](../adr/0018-soft-delete-ve-audit-log.md)

| Kayıt | Silme davranışı |
|---|---|
| Kullanıcı | Silinmez; pasife alınır (`is_active=false`), refresh token'ları iptal edilir. |
| Ekip, kategori | Soft delete; aktif üye/ürün varsa 409 `resource_in_use`. |
| Lead | Soft delete (`leads.delete`); `converted` lead silinemez. |
| Müşteri | Teklif veya satışı varsa 409 `resource_in_use`; yoksa soft delete. |
| Ürün | Teklif/satışta kullanıldıysa 409 `resource_in_use` (pasife alınır); yoksa soft delete. SKU tekrar kullanılamaz. |
| Teklif, satış, görev, görüşme, stok hareketi, audit | Silinmez (silme endpoint'i yok). Görev `cancelled`, satış `cancelled` olur. |
| Not, iletişim kişisi | Soft delete. |

- Fiziksel silme, iş tablolarında uygulama DB kullanıcısının `DELETE` yetkisi olmamasıyla da engellenir (yalnızca `outbox`, `processed_messages`, `refresh_tokens` temizliği hariç).
- **Audit kapsamı (kritik işlemler):** kullanıcı/ekip/rol-izin/ayar değişiklikleri (giriş/çıkış gibi oturum olayları audit'e değil uygulama loguna yazılır); lead oluşturma, atama, durum değişikliği, dönüştürme, mükerrer override, silme; müşteri oluşturma, güncelleme, atama, silme; ürün fiyat/KDV/aktiflik değişikliği, ürün silme, stok düzeltme; teklif oluşturma, revizyon, submit, onay, ret, süre dolumu; satış oluşturma ve iptal; görev atama/devir.
- Audit kaydı iş değişikliğiyle **aynı transaction'da** yazılır; `before`/`after` yalnızca değişen alanları içerir; parola hash'i, token gibi alanlar maskelenir. Audit kayıtları API'den değiştirilemez ve silinemez (DB kullanıcısının yalnızca `INSERT, SELECT` yetkisi var).

## 11. Zaman ve para kuralları

Karar: [ADR-0021](../adr/0021-zaman-ve-para.md)

- Tüm zaman damgaları DB'de `timestamptz` ve UTC; API ISO 8601 (`Z` ile) döner.
- İş tarihi yorumları **Europe/Istanbul**: `valid_until` tarihinin 23:59:59.999'una kadar geçerlidir; "1 iş günü" Pazartesi–Cuma takvimine göre; rapor tarih filtreleri İstanbul günü olarak yorumlanır.
- Para: tek para birimi TRY; `NUMERIC(14,2)`; Python'da `Decimal`; JSON'da string (`"12500.00"`). Oranlar `NUMERIC(5,2)` yüzde (ör. `"15.00"`).
