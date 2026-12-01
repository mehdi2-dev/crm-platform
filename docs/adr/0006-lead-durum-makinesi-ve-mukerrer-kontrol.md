# ADR-0006: Lead durum makinesi ve mükerrer lead kuralı

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-05…FR-09, BR-06

## Bağlam
Belge lead durum takibini, geçişlerin kurallarla sınırlanmasını ve mükerrer kayıt kontrolünü istiyor; durumları ve eşleşme kuralını tanımlamıyor.

## Karar
- Durumlar: `new → contacted → qualified → converted`; her açık durumdan `unqualified` (gerekçe zorunlu). `unqualified → contacted` yalnızca manager/admin. `converted` son durumdur ve yalnızca dönüştürme use case'iyle girilir. Geçiş tablosu: [is-kurallari §1](../analiz/is-kurallari.md#1-lead-durum-makinesi).
- Durum makinesi domain'de (`Lead` aggregate) saf Python; her geçiş `lead_status_history` ve audit'e yazılır.
- Mükerrer kuralı: normalize e-posta veya vergi no **açık lead ya da müşteriyle** birebir eşleşirse 409 `duplicate_lead` (engel). Telefon eşleşmesinde 409 `possible_duplicate` (uyarı); manager/admin `duplicate_override_reason` ile devam edebilir.
- Açık lead'ler için e-posta ve vergi no partial unique index ile DB seviyesinde de korunur.

## Gerekçe
- Sıralı geçişler satış hunisini ölçülebilir kılar; geri açmayı yöneticiye bırakmak huninin manipülasyonunu engeller.
- E-posta ve vergi no kimlik niteliğindedir; telefon (santral, ortak hat) paylaşılabildiği için kesin engel yanlış pozitif üretir.
- Partial unique index, uygulama kontrolü ile commit arasındaki yarış koşulunu kapatır.

## Sonuçlar
- (+) Unit testle tamamen kapsanabilen, açık bir durum modeli.
- (−) Müşteri tablosuyla çapraz eşleşme DB constraint'i ile değil uygulamada kontrol edilir (iki tablo); dar bir yarış penceresi kalır, düşük risk.
- (−) `new → qualified` gibi atlamalar yoktur; ihtiyaç halinde iki geçiş yapılır.

## Değerlendirilen alternatifler
- **Serbest durum alanı:** belge geçişlerin sınırlanmasını istiyor.
- **Tüm eşleşmelerde yalnızca uyarı:** mükerrer kontrolünün amacını zayıflatır.
- **Bulanık (fuzzy) ad eşleşmesi:** yanlış pozitif yüksek; kapsam dışı (ileride `duplicate-check` ucuna eklenebilir).
