# ADR-0013: Idempotent consumer

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** NFR-17, AC-05

## Bağlam
At-least-once teslimde aynı mesaj birden fazla kez gelebilir; mükerrer PDF, görev veya bildirim oluşmamalı.

## Karar
- Her serviste `processed_messages (consumer, message_id)` PK'lı tablo. İşleme, aynı transaction içinde `INSERT ... ON CONFLICT DO NOTHING RETURNING` ile başlar; satır dönmezse mesaj ack'lenip atlanır. İş yazımları ve bu kayıt birlikte commit edilir, ack commit'ten sonra.
- **Doğal anahtarlar** ikinci savunmadır: `tasks.source_message_id UNIQUE`, `notifications (source_message_id, recipient_user_id)`, `email_deliveries (source_message_id, recipient_email)`, `documents (document_type, entity_id, version_no)`, `report_jobs.request_id UNIQUE`, projeksiyonlarda PK + `ON CONFLICT` monoton upsert.
- DB dışı yan etkiler: PDF dosyası deterministik yola atomik yazılır; e-posta servis içi outbox (`email_deliveries`) ile gönderilir; WebSocket push commit sonrası en iyi çaba.
- `processed_messages` 30 gün saklanır.

## Gerekçe
- `processed_messages` genel ve event türünden bağımsızdır; doğal anahtarlar ise temizlik sonrası çok geç tekrarlarda veya farklı `message_id` ile aynı işin gelmesinde korur.
- Aynı transaction kuralı "işlendi ama kaydedilmedi" ve "kaydedildi ama işlenmedi" durumlarını ortadan kaldırır.

## Sonuçlar
- (+) AC-05 testleri: aynı mesajı iki kez yayınlayıp tek kayıt doğrulanır.
- (−) E-posta için tam "exactly-once" yoktur: SMTP gönderimi ile `sent` işareti arasında çökme olursa e-posta bir kez daha gidebilir (kabul edilen sınır).

## Değerlendirilen alternatifler
- **Yalnızca doğal anahtarlar:** her consumer için ayrı tasarım gerekir; genel çatı kurulamaz.
- **Redis'te işlenmiş mesaj seti:** DB transaction'ı ile atomik değildir.
- **Broker deduplication eklentisi:** yalnızca yayın tarafındaki tekrarı yakalar, tüketici tekrarını değil.
