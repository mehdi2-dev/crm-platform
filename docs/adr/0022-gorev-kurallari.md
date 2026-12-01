# ADR-0022: Görev kuralları: otomatik arama görevi, devir ve gecikme

- **Durum:** Kabul edildi (2026-12-01)
- **Tarih:** 2026-11-30
- **İlgili:** FR-26…FR-28, BR-03…BR-05, EV-01, EV-07

## Bağlam
Yeni lead atandığında arama görevi oluşturulmalı, geciken görevler için hatırlatma gönderilmeli, temsilci değiştiğinde açık görevler aktarılmalı. Görevler CRM tablosudur; yardımcı servisler yazamaz.

## Karar
- **Otomatik görev:** `LeadAssigned` event'ini CRM'in kendi `crm-consumer` process'i tüketir ve atanan temsilciye `call`/`high` "İlk arama" görevi açar; son tarih atanma anından sonraki ilk iş gününün 18:00'i (İstanbul). `tasks.source_message_id UNIQUE` + `processed_messages` mükerrer görevi engeller.
- Eski veya gereksiz event'te görev açılmaz: lead'in güncel sahibi event'teki kişi değilse ya da lead'de bu kişiye ait açık `lead_assigned` görevi zaten varsa (devirle gelmiş).
- **Devir:** lead veya müşteri yeniden atandığında kayda bağlı **açık** görevler aynı transaction'da yeni sahibe ve yeni `team_id`'ye aktarılır; tamamlanmış/iptal görevler eski sahibinde kalır. Aktarılan görevlerde `overdue_notified_at = NULL` yapılır (gecikmiş görev yeni sahibe bir kez bildirilir). `source=lead_assigned` görevin `due_at`'i yeni atanma anına göre yeniden hesaplanır; manuel görevlerin son tarihi korunur.
- **Gecikme:** scheduler görev başına bir kez `overdue_notified_at` işaretler ve `TaskOverdue` yazar; `due_at` ileri alınırsa işaret sıfırlanır. Notification atanan kişiye bildirim ve e-posta gönderir.

## Gerekçe
- Görevi event ile (senkron değil) açmak belgedeki "LeadAssigned görev ve bildirim sürecini tetikler" tanımına uyar ve bildirimle aynı mekanizmayı kullanır; outbox sayesinde kayıp olmaz.
- Görev CRM verisi olduğundan tüketici CRM'in içindedir (yardımcı servisler CRM'e yazamaz).
- Devrin atamayla aynı transaction'da olması "eski temsilcide açık görev kaldı" durumunu engeller.
- İşaret sıfırlanmazsa yeni sahip gecikmiş ama hiç bildirimi gelmeyecek bir görev devralır; `lead_assigned` görev de mevcut olduğu için yeni görev açılmaz. Sıfırlama ve son tarihin yeniden hesaplanması bu boşluğu kapatır (değerlendirici notu, 2026-12-01).

## Sonuçlar
- (+) Aynı mesaj iki kez işlense de tek görev; event gecikse de yanlış kişiye görev açılmaz.
- (−) Görev atamadan birkaç saniye sonra görünür (asenkron).

## Değerlendirilen alternatifler
- **Görevi atama use case'inde senkron açmak:** daha basit, ancak belgedeki event tabanlı tetikleme gösterilmez ve görev/bildirim iki farklı mekanizmaya bölünür.
- **Görevi Notification Service'in açması:** CRM tablosuna yazma yasağına aykırı.
