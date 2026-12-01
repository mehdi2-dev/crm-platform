# ADR-0007: Teklif versiyonlama, durum makinesi ve fiyat snapshot'ı

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-17, FR-19, FR-21, FR-22, BR-07, BR-10…BR-12

## Bağlam
Onaylı teklifler doğrudan değiştirilememeli, revizyon geçmişi korunmalı, ürün fiyatı değişince eski teklifler etkilenmemeli; `QuoteCreated`/`QuoteRevised` PDF üretimini tetikliyor.

## Karar
- Teklif (`quotes`) **değişmez versiyonlardan** (`quote_versions` + `quote_lines`) oluşur. Versiyonlar yerinde düzenlenmez; taslak dahil her içerik değişikliği `POST /quotes/{id}/revisions` ile yeni versiyondur. Önceki versiyon `superseded` olur.
- Revizyon yalnızca `draft`, `approved`, `rejected` durumundan yapılabilir; onay süreci sıfırlanır. `pending_approval`, `converted`, `expired` revize edilemez.
- Durum makinesi güncel versiyon üzerinde çalışır; `quotes.status` güncel versiyonun kopyasıdır. `quotes (id, current_version_no)` → `quote_versions (quote_id, version_no)` deferrable FK ile bağlıdır.
- Kalemler ürün adı, SKU, tür, kategori, birim fiyat ve KDV oranını **snapshot** olarak saklar; tutarlar versiyonda saklanır (yeniden hesaplanmaz).
- Her versiyon için tek PDF üretilir (`QuoteCreated` v1, `QuoteRevised` vN).

## Gerekçe
- Değişmezlik, "onaylı teklif değiştirilemez" ve "geçmiş korunur" kurallarını tek mekanizmayla sağlar; PDF her zaman içerikle birebir eşleşir.
- Snapshot, fiyat değişikliğinden etkilenmemeyi veri modeliyle garanti eder.
- Durumu versiyonda tutmak satışın hangi versiyondan yapıldığını kesinleştirir.

## Sonuçlar
- (+) Tam revizyon geçmişi, iki versiyon arasında fark alınabilir.
- (−) Taslağa küçük değişiklik bile yeni versiyon ve yeni PDF üretir (kabul edilebilir maliyet).
- (−) `quotes.status` denormalizedir; yalnızca aggregate üzerinden ve aynı transaction'da güncellenir.

## Değerlendirilen alternatifler
- **Taslağı yerinde düzenleme, onaydan sonra versiyonlama:** taslak PDF'i ile içerik ayrışır, iki farklı düzenleme yolu oluşur.
- **Teklif satırlarını ürün tablosuna referansla tutmak:** fiyat değişikliğinde eski teklifler değişir.
- **Event sourcing:** gerekli geçmişi sağlar ama bu kapsam için fazla karmaşık.
