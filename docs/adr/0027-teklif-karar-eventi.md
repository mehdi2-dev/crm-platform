# ADR-0027: Teklif onay/ret sonucu için `QuoteDecided` event'i

- **Durum:** Kabul edildi
- **Tarih:** 2026-12-01
- **İlgili:** FR-20, FR-21, UC-10, UC-11, EK-17, [ADR-0008](0008-indirim-esigi-ve-onay.md), [ADR-0028](0028-taslak-ve-resmi-teklif-pdf.md)

## Bağlam
`QuoteApprovalRequested` yöneticiye gider, ama onay veya ret sonucu için bir event yoktu. Temsilci teklifinin onaylandığını ancak listeye bakarak öğreniyordu. Ayrıca resmi (filigransız) PDF'in üretilmesi için onay anını bilen bir tetikleyici gerekiyor (değerlendirici notu, 2026-12-01).

## Karar
- Tek event, iki routing key: `QuoteDecided` v1, `quote.decided.approved` veya `quote.decided.rejected`. Aynı transaction'da outbox'a yazılır.
- Üç noktada üretilir: yöneticinin onayı, yöneticinin reddi ve submit'te eşik altı otomatik onay (`auto_approved=true`).
- Tüketiciler:
  - `notification.quote-decided` (`quote.decided.*`): teklif sahibine sistem içi bildirim ve e-posta gönderir. Reddedilen teklifte gerekçe de gider. Otomatik onayda bildirim atlanır, çünkü işlemi sahibi kendisi yapmıştır.
  - `pdf.quote-approved` (`quote.decided.approved`): resmi PDF'i üretir.
- `approved` payload'ı `QuoteCreated` ile aynı içeriği taşır. Böylece PDF Service CRM'e senkron soru sormaz.

## Gerekçe
- Onay ve ret aynı iş olayının iki sonucu, bu yüzden tek bir şema ve tek bir bildirim şablonu yeterli. Routing key'deki sonek, PDF'in reddedilen teklifleri hiç almamasını sağlıyor.
- Otomatik onayda da event üretilmesi, resmi PDF için tek bir tetikleyici bırakıyor.

## Sonuçlar
- (+) Temsilci sonucu anında öğrenir. Bu event, belgedeki event listesine ek olarak tanımlandı.
- (−) Bir event tipi, bir bildirim tipi (`quote_decided`) ve iki kuyruk daha eklenir.

## Değerlendirilen alternatifler
- **`QuoteApproved` ve `QuoteRejected` adında iki event:** daha açık bir isimlendirme sağlar, ancak şema ve consumer sayısı iki katına çıkar.
- **Bildirimi CRM'in senkron göndermesi:** diğer bildirimlerle tutarsız olur ve AC-06'ya aykırıdır.
