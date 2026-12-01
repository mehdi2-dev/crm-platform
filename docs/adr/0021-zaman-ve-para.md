# ADR-0021: Zaman dilimi ve para temsili

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-17…FR-19, BR-13

## Bağlam
Teklif geçerlilik tarihi, iş günü bazlı görev son tarihi ve rapor tarih filtreleri kullanıcının yerel takvimine göre anlaşılır; tutar hesapları kuruş hatasız olmalı.

## Karar
- DB'de tüm zaman damgaları `timestamptz`, UTC; API ISO 8601 UTC döner, arayüz yerel saate çevirir.
- İş takvimi yorumları **Europe/Istanbul** (`zoneinfo`): `valid_until` (date) o günün sonuna kadar geçerlidir; "1 iş günü" Pazartesi–Cuma; rapor `date_from`/`date_to` İstanbul günleri olarak UTC aralığına çevrilir. `BusinessCalendar` ve `Clock` domain'de/portta, test edilebilir.
- Para: tek para birimi **TRY**; `NUMERIC(14,2)`; Python `Decimal`; her ara adımda 2 haneye `ROUND_HALF_UP`; JSON'da string. Oranlar `NUMERIC(5,2)` yüzde. Miktarlar pozitif tam sayı.

## Gerekçe
- UTC saklama yaz saati ve sunucu saat dilimi sorunlarını önler; iş kuralları ise kullanıcının takvimiyle tanımlıdır.
- `Decimal` + string serileştirme kayan nokta hatalarını ve JSON istemcilerindeki hassasiyet kaybını önler.
- Kalem bazında yuvarlama, PDF'teki satır tutarlarıyla toplamların birebir tutmasını sağlar.

## Sonuçlar
- (+) Teklif, satış ve rapor tutarları her yerde aynıdır.
- (−) Resmi tatiller iş günü hesabında dikkate alınmaz, yalnızca hafta sonu atlanır (onay paketi §6, karar 5).
- (−) Çoklu para birimi yoktur; `currency` kolonu ileride genişleme için `CHECK = 'TRY'` ile tutulur.

## Değerlendirilen alternatifler
- **Kuruş cinsinden integer:** doğru ama KDV/oran hesaplarında okunabilirlik düşük.
- **Sunucu yerel saatiyle saklama:** taşınabilirlik ve yaz saati sorunları.
