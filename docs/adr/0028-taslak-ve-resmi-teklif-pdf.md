# ADR-0028: Taslak ve resmi teklif PDF'i

- **Durum:** Kabul edildi
- **Tarih:** 2026-12-01
- **İlgili:** FR-22, UC-13, EK-18, BR (indirim onayı), [ADR-0026](0026-teklif-pdf-onizleme-rpc.md), [ADR-0027](0027-teklif-karar-eventi.md)

## Bağlam
`QuoteCreated` gelince kalıcı PDF hemen üretiliyor ve bu PDF'te filigran yoktu; filigran yalnızca önizlemede vardı. Temsilci, %25 indirimli bir taslağın PDF'ini yönetici onayından önce indirip müşteriye gönderebiliyordu. Bu da indirim onayı kuralını fiilen deliyordu (değerlendirici notu, 2026-12-01). Belge, PDF üretiminin `QuoteCreated` ile tetiklenmesini istiyor.

## Karar
- `QuoteCreated` ve `QuoteRevised` gelince PDF Service **taslak** belge üretir (`variant=draft`). Taslağın her sayfasında çapraz "TASLAK – ONAYLANMAMIŞTIR" filigranı ve "Bu belge bir teklif değildir" ibaresi yer alır.
- `QuoteDecided` (`approved`) gelince filigransız **resmi** belge üretilir (`variant=final`).
- `documents` tablosunda `variant` kolonu bulunur. Unique anahtar `(document_type, entity_id, version_no, variant)`, dosya yolu `quote/{id}/v{n}-{variant}.pdf`.
- `GET /files/pdf/quotes/{id}/versions/{n}` resmi belge varsa onu, yoksa taslağı döner ve `X-Document-Variant` başlığını ekler. Resmi belge yalnızca onaylı versiyon için var olabileceğinden, bu kontrol için CRM'e sormaya gerek yoktur.
- Satış belgesi her zaman `final` olarak üretilir. Önizleme RPC'si değişmeden "ÖNİZLEME" filigranıyla kalır.

## Gerekçe
- Belgedeki "QuoteCreated → PDF" tetiklemesi korunuyor, ama onaysız bir belge resmi görünümde müşteriye gidemiyor.
- Onaydan sonra resmi PDF hazırlanana kadar taslak verilir. Bu güvenli yöndeki bir gecikmedir.

## Sonuçlar
- (+) İndirim onayı kuralı belge düzeyinde de korunuyor; reddedilen ve süresi dolan versiyonlar filigranlı kalıyor.
- (−) Onaylanan versiyon için iki PDF üretilir; disk kullanımı küçük bir miktar artar.

## Değerlendirilen alternatifler
- **Taslağın indirilmesini tamamen kapatmak:** temsilci teklifi müşteriyle görüşürken iç taslak olarak kullanamaz, ayrıca belgedeki `QuoteCreated` → PDF akışı anlamsızlaşır.
- **PDF Service'in indirme anında CRM'e durum sorması:** indirme işi CRM'in ayakta olmasına bağımlı hale gelir ve yeni bir senkron bağımlılık eklenir.
