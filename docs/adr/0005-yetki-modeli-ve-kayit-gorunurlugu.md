# ADR-0005: Yetki modeli ve kayıt görünürlüğü

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-01…FR-04, BR-01, BR-02, AC-02

## Bağlam
Temsilci yalnızca yetkili olduğu kayıtları görmeli, yönetici ekibini takip etmeli ve bu kural API'de de (IDOR) geçerli olmalı. Belge rol ve izin tanımlamayı da istiyor.

## Karar
- **Roller sabit:** `admin`, `manager`, `sales_rep`. Her temsilci tek ekipte, her ekibin tek yöneticisi var. **İzin setleri** admin tarafından düzenlenebilir (`role_permissions`); varsayılan matris [is-kurallari §8](../analiz/is-kurallari.md#8-rol-ve-izin-matrisi).
- **Görünürlük role bağlı:** sales_rep `owner_id = me`, manager `team_id = my_team`, admin hepsi.
- Her istek bir **`Actor`** (user_id, role, team_id, permissions) domain nesnesi üretir. Kapsamlı kayıt döndüren tüm repository metotları zorunlu bir **`AccessScope`** parametresi alır (`AccessScope.for_actor(actor)` → all/team/owner) ve filtreyi merkezi olarak SQL'e ekler. Kapsamsız okuma yalnızca sistem process'lerinde, adı açıkça `unscoped_` ile başlayan metotlarla yapılır.
- Sahiplenilen tablolarda `owner_id` ve **`team_id`** birlikte tutulur (sahibin ekibinin kopyası); filtre tek tabloda, join'siz çalışır.
- **403** yalnızca rol izni yokken; kapsam dışı kayıt her zaman **404**.
- Yardımcı servisler aynı kuralı kendi kayıtlarındaki `owner_id`/`team_id` snapshot'ı ve JWT claim'leriyle uygular.

## Gerekçe
- Merkezi ve zorunlu kapsam parametresi, endpoint bazında unutulabilecek kontrolleri ortadan kaldırır; route listesinden üretilen IDOR testleri kalan boşlukları yakalar.
- 404 politikası kaydın varlığını sızdırmaz.
- Rolleri sabit tutmak görünürlük semantiğini belirsizleştirmeden "rol ve izin tanımlama" ihtiyacını karşılar.

## Sonuçlar
- (+) Tek noktada denetlenebilir yetki, kolay test.
- (−) `team_id` denormalizasyonu: yeniden atamada ve kullanıcının ekip değişikliğinde açık kayıtların `team_id`'si aynı transaction'da güncellenir (EK-12).
- (−) Özel (yeni) rol tanımlanamaz; ihtiyaç doğarsa kapsam türü rol tanımına eklenerek genişletilebilir.

## Değerlendirilen alternatifler
- **PostgreSQL Row Level Security:** güçlü ama bağlantı başına oturum değişkeni, havuzlama ve test karmaşıklığı getirir; ileride ek savunma olarak eklenebilir.
- **Endpoint içinde elle kontrol:** unutulmaya açık.
- **Tam dinamik rol + ABAC politika motoru:** bu kapsam için fazla.
- **Kapsam dışına 403:** kaydın varlığını sızdırır.
